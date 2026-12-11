"""Tests for Unbypassable group image review egress gate."""

from __future__ import annotations

import asyncio
import base64
from datetime import datetime, timezone
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from astrbot.core.agent.run_context import ContextWrapper
from astrbot.core.agent.tool import ToolSet
from astrbot.core.astr_agent_context import AstrAgentContext
from astrbot.core.message.components import File, Image, Node, Nodes, Plain
from astrbot.core.message.message_event_result import MessageChain, MessageEventResult, ResultContentType
from astrbot.core.platform.message_session import MessageSession
try:
    from astrbot.core.astr_agent_runtime.tools.message_tools import SendMessageToUserTool
except ModuleNotFoundError:
    from astrbot.core.tools.message_tools import SendMessageToUserTool

from astrbot_host.core_reply import (
    CORE_REPLY_CONTEXT_EXTRA,
    activate_core_reply_delivery_guard,
    prepare_core_reply_event,
)
from astrbot_host.core_reply_image_review_gate import (
    T2I_CARD_ATTR,
    _read_local_bytes_bounded,
    _resolve_local_path,
    enforce_group_image_review_gate,
    review_image_bytes_for_group_gate,
)
from astrbot_host.core_reply_native_send import inject_core_reply_send_tool
from companion_v2.configuration.models import ConfigLayer, ConfigTarget
from companion_v2.conversation.media.review import (
    ALLOW,
    BLOCK,
    DUAL_PROVIDER_FIELD,
    GROUP,
    PROVIDER_FIELD,
    WITHHOLD,
    ImageReviewConfigurationOwner,
    configuration_fields,
)
from companion_v2.conversation.media.review_service import image_review_profile
from companion_v2.execution.models import TaskContext, TaskError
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
from companion_v2.model_gateway.models import LocalProvider, ProviderBinding
from companion_v2.storage.runtime import StorageRuntime


_PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+X2dIAAAAASUVORK5CYII="
)
_PNG_ALT = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)


def _make_context(scope_kind: ScopeKind) -> TaskContext:
    installation_id = "inst-1"
    scope = ScopeRef(
        installation_id,
        "aiocqhttp",
        scope_kind,
        "group-100" if scope_kind is ScopeKind.GROUP else "user-200",
        "bot-1",
        "acc-1",
        "conv-1",
        "sess-1",
    )
    user = SubjectRef(installation_id, SubjectKind.HUMAN, "user-200")
    role = SubjectRef(installation_id, SubjectKind.BOT, "role-1")
    identity = ResolvedIdentity(
        AuthenticatedHostPrincipal(installation_id, "host-1", "aiocqhttp", "native-acc", "bot-1", "acc-1"),
        user,
        "binding-1",
        2,
        7,
    )
    return TaskContext(identity, RoleBinding(scope, role, 1), AudienceRef(scope, (user,)))


class _FakeEvent:
    def __init__(self, origin: str = "qq-main:GroupMessage:group-100"):
        self.unified_msg_origin = origin
        self.role = "member"
        self._extras: dict = {}
        self._result = None
        self.sent: list = []
        self.streamed: list = []

    def get_extra(self, key, default=None):
        return self._extras.get(key, default)

    def set_extra(self, key, value):
        self._extras[key] = value

    def get_platform_name(self):
        return "aiocqhttp"

    def get_result(self):
        return self._result

    def set_result(self, result):
        self._result = result

    async def send(self, message, *args, **kwargs):
        self.sent.append(message)
        return True

    async def send_streaming(self, generator, *args, **kwargs):
        async for chunk in generator:
            self.streamed.append(chunk)
        return True


class _FakeVisionProvider:
    def __init__(self, provider_id: str, reply_fn, *, modalities=()):
        self.provider_config = {"id": provider_id, "modalities": list(modalities)}
        self.calls: list[dict] = []
        self._reply_fn = reply_fn

    async def text_chat(self, *, prompt: str, image_urls=None, max_tokens=None):
        self.calls.append({"prompt": prompt, "image_urls": list(image_urls or ()), "max_tokens": max_tokens})
        result = self._reply_fn(prompt, image_urls)
        if asyncio.iscoroutine(result):
            result = await result
        return NS(completion_text=result)


class _FakeAstrBotContext:
    def __init__(self, providers):
        self._providers = list(providers)
        self.platform = NS(send_by_session=AsyncMock(return_value=True))
        self.astrbot_config_mgr = NS(get_conf=lambda *_a, **_kw: {})

    def get_all_providers(self):
        return list(self._providers)

    def get_config(self, *_a, **_kw):
        return {}

    async def send_message(self, session, message_chain):
        return await self.platform.send_by_session(session, message_chain)


class GroupImageReviewEgressGateTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="group-image-review-gate-")
        self.addCleanup(self._tmp.cleanup)
        self.tmp_path = Path(self._tmp.name)
        self.runtime = StorageRuntime.open(data_root=self.tmp_path / "v2", installation_id="inst-1")
        self.addCleanup(self.runtime.close)

    def _write_review_config(self, context: TaskContext, **overrides):
        owner = ImageReviewConfigurationOwner(self.runtime)
        target = ConfigTarget(
            context.scope.installation_id,
            ConfigLayer.WINDOW,
            context.role_binding.role,
            context.scope,
        )
        values = {}
        for k, v in overrides.items():
            full_key = k if k.startswith(GROUP + ".") else f"{GROUP}.{k}"
            values[full_key] = v
        fields = configuration_fields()
        current_rev = owner.read(target, fields).revision
        owner.write(
            target,
            fields,
            changes=values,
            reset=(),
            expected_revision=current_rev,
            observed_at=datetime.now(timezone.utc),
        )

    def _prepare_event(
        self,
        *,
        scope_kind: ScopeKind = ScopeKind.GROUP,
        providers=(),
        config_overrides=None,
    ):
        context = _make_context(scope_kind)
        if config_overrides:
            self._write_review_config(context, **config_overrides)
        astro_ctx = _FakeAstrBotContext(providers)
        app = NS(runtime=self.runtime, astrbot_context=astro_ctx, messages=None, router=None)
        event = _FakeEvent(
            origin="qq-main:GroupMessage:group-100"
            if scope_kind is ScopeKind.GROUP
            else "qq-main:FriendMessage:user-200"
        )
        prepared = {
            "channel": "group" if scope_kind is ScopeKind.GROUP else "private",
            "context": context,
            "event_id": "evt-1",
            "event_ref": "ref-1",
        }

        async def _auth(_prepared):
            return Outcome.success(True)

        prepare_core_reply_event(event, prepared, authorize=_auth, application=app)
        return event, astro_ctx, context

    def _make_send_tool(self, event, astro_ctx):
        original = SendMessageToUserTool()
        req = NS(func_tool=ToolSet(tools=[original]))
        inject_core_reply_send_tool(event, req)
        tool = req.func_tool.tools[0]
        wrapper = NS(context=NS(event=event, context=astro_ctx))
        return tool, wrapper

    async def test_send_message_to_user_blocks_nsfw_image_in_group(self):
        img_file = self.tmp_path / "nsfw.png"
        img_file.write_bytes(_PNG_1X1)
        vision = _FakeVisionProvider(
            "vision-1",
            lambda _p, _urls: '{"label": "adult_nsfw", "confidence": 0.96}',
        )
        event, astro_ctx, _ = self._prepare_event(
            providers=[vision],
            config_overrides={
                "enable_group_nsfw_private_fallback": True,
                "review_provider": "vision-1",
            },
        )
        tool, wrapper = self._make_send_tool(event, astro_ctx)

        with patch("astrbot.core.tools.message_tools._can_send_local_file", return_value=True):
            with self.assertRaises(TaskError) as ctx:
                await tool.call(wrapper, messages=[{"type": "image", "path": str(img_file)}])
        self.assertEqual(ctx.exception.code, "group_image_review_blocked")
        astro_ctx.platform.send_by_session.assert_not_awaited()
        self.assertEqual(len(vision.calls), 1)
        audit = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)["_group_image_review_audit"]
        self.assertEqual(audit[0]["label"], "adult_nsfw")
        self.assertEqual(audit[0]["decision"], WITHHOLD)
        self.assertFalse(audit[0]["allowed"])

        # Also verify smuggling the same image as type="file" is blocked!
        with patch("astrbot.core.tools.message_tools._can_send_local_file", return_value=True):
            with self.assertRaises(TaskError) as file_ctx:
                await tool.call(wrapper, messages=[{"type": "file", "path": str(img_file)}])
        self.assertEqual(file_ctx.exception.code, "group_image_review_blocked")
        astro_ctx.platform.send_by_session.assert_not_awaited()

    async def test_send_message_to_user_allows_safe_image_and_caches_receipt(self):
        img_file = self.tmp_path / "safe.png"
        img_file.write_bytes(_PNG_1X1)
        vision = _FakeVisionProvider(
            "vision-1",
            lambda _p, _urls: '```json\n{"label": "safe", "confidence": 0.95}\n```',
        )
        event, astro_ctx, _ = self._prepare_event(
            providers=[vision],
            config_overrides={
                "enable_group_nsfw_private_fallback": True,
                "review_provider": "vision-1",
            },
        )
        tool, wrapper = self._make_send_tool(event, astro_ctx)

        with patch("astrbot.core.tools.message_tools._can_send_local_file", return_value=True):
            await tool.call(wrapper, messages=[{"type": "image", "path": str(img_file)}])
        self.assertEqual(astro_ctx.platform.send_by_session.await_count, 1)
        self.assertEqual(len(vision.calls), 1)

        # Second identical image in same turn hits receipt cache (no duplicate vision call)
        outcome = await enforce_group_image_review_gate(
            event,
            MessageChain(chain=[Image.fromFileSystem(str(img_file))]),
            source="auto_send",
            sender_context=astro_ctx,
        )
        self.assertEqual(outcome.blocked_count, 0)
        self.assertEqual(outcome.allowed_count, 1)
        self.assertTrue(outcome.verdicts[0].cached)
        self.assertEqual(len(vision.calls), 1)

    async def test_direct_external_tool_event_send_blocks_nsfw_in_group(self):
        img_file = self.tmp_path / "ext_nsfw.png"
        img_file.write_bytes(_PNG_1X1)
        vision = _FakeVisionProvider(
            "vision-1",
            lambda _p, _urls: '{"label": "disallowed", "confidence": 0.99}',
        )
        event, _astro_ctx, _ = self._prepare_event(
            providers=[vision],
            config_overrides={
                "enable_group_nsfw_private_fallback": True,
                "review_provider": "vision-1",
            },
        )
        # delivery_guard_active is False (simulating direct event.send inside an external image tool)
        await event.send(MessageChain(chain=[Image.fromFileSystem(str(img_file))]))
        self.assertEqual(event.sent, [])
        self.assertEqual(len(vision.calls), 1)

    async def test_final_assistant_reply_strips_blocked_image_but_keeps_safe_text(self):
        img_file = self.tmp_path / "final_nsfw.png"
        img_file.write_bytes(_PNG_1X1)
        vision = _FakeVisionProvider(
            "vision-1",
            lambda _p, _urls: '{"label": "adult_nsfw", "confidence": 0.91}',
        )
        event, _astro_ctx, _ = self._prepare_event(
            providers=[vision],
            config_overrides={
                "enable_group_nsfw_private_fallback": True,
                "review_provider": "vision-1",
            },
        )
        event.set_result(
            MessageEventResult().message("画好啦").set_result_content_type(ResultContentType.LLM_RESULT)
        )
        activate_core_reply_delivery_guard(event)

        await event.send(MessageChain(chain=[Plain("画好啦"), Image.fromFileSystem(str(img_file))]))
        self.assertEqual(len(event.sent), 1)
        sent_chain = event.sent[0].chain
        self.assertTrue(any(isinstance(c, Plain) and c.text == "画好啦" for c in sent_chain))
        self.assertFalse(any(isinstance(c, Image) for c in sent_chain))

    async def test_multimodal_review_receives_configured_timeout(self):
        event, _, _ = self._prepare_event(config_overrides={
            "enable_group_nsfw_private_fallback": True,
            "group_nsfw_image_review_timeout_seconds": 12,
        })
        decision = AsyncMock(return_value={"provider_id": "vision", "label": "safe", "confidence": 0.95})
        with patch("astrbot_host.core_reply_image_review_gate._resolve_multimodal_decision_service", return_value=object()), \
                patch("astrbot_host.core_reply_image_review_gate.evaluate_multimodal_image_decision", decision):
            verdict = await review_image_bytes_for_group_gate(event, _PNG_1X1, source="test")
        self.assertTrue(verdict.allowed)
        self.assertEqual(decision.await_args.kwargs["timeout_seconds"], 12)

    async def test_fail_closed_on_timeout_error_missing_provider_and_low_confidence(self):
        img_file = self.tmp_path / "check.png"
        img_file.write_bytes(_PNG_1X1)

        # 1) Timeout -> fail-closed
        timeout_vision = _FakeVisionProvider(
            "vision-timeout",
            lambda _p, _u: (_ for _ in ()).throw(TimeoutError("upstream timed out")),
        )
        event_to, astro_to, _ = self._prepare_event(
            providers=[timeout_vision],
            config_overrides={
                "enable_group_nsfw_private_fallback": True,
                "review_provider": "vision-timeout",
                "group_nsfw_image_review_failure_action": "block",
            },
        )
        out_to = await enforce_group_image_review_gate(
            event_to, MessageChain(chain=[Image.fromFileSystem(str(img_file))]),
            source="send_message_to_user", sender_context=astro_to,
        )
        self.assertTrue(out_to.all_blocked)
        self.assertEqual(out_to.verdicts[0].decision, BLOCK)

        # 1b) Provider runtime exception -> fail-closed
        err_vision = _FakeVisionProvider("vision-err", lambda _p, _u: (_ for _ in ()).throw(RuntimeError("boom")))
        event_err, astro_err, _ = self._prepare_event(
            providers=[err_vision],
            config_overrides={
                "enable_group_nsfw_private_fallback": True,
                "review_provider": "vision-err",
                "group_nsfw_image_review_failure_action": "block",
            },
        )
        out_err = await enforce_group_image_review_gate(
            event_err, MessageChain(chain=[Image.fromFileSystem(str(img_file))]),
            source="send_message_to_user", sender_context=astro_err,
        )
        self.assertTrue(out_err.all_blocked)
        self.assertEqual(out_err.verdicts[0].decision, BLOCK)

        # 2) Zero providers -> fail-closed
        event_none, astro_none, _ = self._prepare_event(
            providers=[],
            config_overrides={"enable_group_nsfw_private_fallback": True},
        )
        out_none = await enforce_group_image_review_gate(
            event_none, MessageChain(chain=[Image.fromFileSystem(str(img_file))]),
            source="send_message_to_user", sender_context=astro_none,
        )
        self.assertTrue(out_none.all_blocked)

        # 3) Low confidence below threshold -> fail-closed
        low_conf = _FakeVisionProvider("vision-low", lambda _p, _u: '{"label": "safe", "confidence": 0.40}')
        event_low, astro_low, _ = self._prepare_event(
            providers=[low_conf],
            config_overrides={
                "enable_group_nsfw_private_fallback": True,
                "review_provider": "vision-low",
                "group_nsfw_image_review_min_confidence": 0.75,
            },
        )
        out_low = await enforce_group_image_review_gate(
            event_low, MessageChain(chain=[Image.fromFileSystem(str(img_file))]),
            source="send_message_to_user", sender_context=astro_low,
        )
        self.assertTrue(out_low.all_blocked)

    async def test_stale_astrbot_first_sanitized_to_live_vision_provider(self):
        img_file = self.tmp_path / "sanitized.png"
        img_file.write_bytes(_PNG_1X1)
        # Empty modalities=[] MUST be treated as vision-capable!
        vision = _FakeVisionProvider(
            "gemini-live",
            lambda _p, _u: '{"label": "adult_nsfw", "confidence": 0.92}',
            modalities=[],
        )
        event, astro_ctx, _ = self._prepare_event(
            providers=[vision],
            config_overrides={
                "enable_group_nsfw_private_fallback": True,
                "review_provider": "astrbot_first",
            },
        )
        out = await enforce_group_image_review_gate(
            event, MessageChain(chain=[Image.fromFileSystem(str(img_file))]),
            source="send_message_to_user", sender_context=astro_ctx,
        )
        self.assertTrue(out.all_blocked)
        self.assertEqual(out.verdicts[0].provider_ids, ("gemini-live",))

    async def test_dual_mode_requires_both_safe_and_blocks_if_second_flags_nsfw(self):
        img_file = self.tmp_path / "dual.png"
        img_file.write_bytes(_PNG_ALT)
        v1 = _FakeVisionProvider("v1", lambda _p, _u: '{"label": "safe", "confidence": 0.90}')
        v2 = _FakeVisionProvider("v2", lambda _p, _u: '{"label": "adult_nsfw", "confidence": 0.85}')
        event, astro_ctx, _ = self._prepare_event(
            providers=[v1, v2],
            config_overrides={
                "enable_group_nsfw_private_fallback": True,
                "group_nsfw_image_review_mode": "dual",
                "review_provider": "v1",
                "review_dual_provider": "v2",
            },
        )
        out = await enforce_group_image_review_gate(
            event, MessageChain(chain=[Image.fromFileSystem(str(img_file))]),
            source="send_message_to_user", sender_context=astro_ctx,
        )
        self.assertTrue(out.all_blocked)
        self.assertEqual(out.verdicts[0].label, "adult_nsfw")
        self.assertEqual(out.verdicts[0].provider_ids, ("v1", "v2"))

    async def test_exemptions_reaction_sticker_t2i_card_and_private_scope_pass_through(self):
        img_file = self.tmp_path / "sticker.png"
        img_file.write_bytes(_PNG_1X1)
        vision = _FakeVisionProvider("v1", lambda _p, _u: '{"label": "adult_nsfw", "confidence": 0.99}')
        event, astro_ctx, _ = self._prepare_event(
            providers=[vision],
            config_overrides={
                "enable_group_nsfw_private_fallback": True,
                "review_provider": "v1",
            },
        )
        sticker = Image.fromFileSystem(str(img_file))
        object.__setattr__(sticker, "_companion_v2_reaction_attachment", {"delivery_mode": "same_message"})
        t2i = Image.fromFileSystem(str(img_file))
        object.__setattr__(t2i, T2I_CARD_ATTR, True)

        out = await enforce_group_image_review_gate(
            event, MessageChain(chain=[sticker, t2i]),
            source="core_reply_final", sender_context=astro_ctx,
        )
        self.assertEqual(out.blocked_count, 0)
        self.assertEqual(len(vision.calls), 0)

        # Private chat passes through without calling vision
        priv_event, priv_ctx, _ = self._prepare_event(
            scope_kind=ScopeKind.PRIVATE,
            providers=[vision],
            config_overrides={"enable_group_nsfw_private_fallback": True, "review_provider": "v1"},
        )
        out_priv = await enforce_group_image_review_gate(
            priv_event, MessageChain(chain=[Image.fromFileSystem(str(img_file))]),
            source="send_message_to_user", sender_context=priv_ctx,
        )
        self.assertEqual(out_priv.blocked_count, 0)
        self.assertEqual(len(vision.calls), 0)

    async def test_production_local_provider_and_astrbot_context_discovery(self):
        img_file = self.tmp_path / "safe_prod.png"
        img_file.write_bytes(_PNG_1X1)
        native_router_vision = _FakeVisionProvider(
            "vision-router",
            lambda _p, _u: '{"label": "safe", "confidence": 0.94}',
            modalities=[],
        )
        extra_host_vision = _FakeVisionProvider(
            "vision-host-only",
            lambda _p, _u: '{"label": "safe", "confidence": 0.93}',
            modalities=[],
        )
        astro_ctx = _FakeAstrBotContext([native_router_vision, extra_host_vision])

        class _FakeAstrBotTextAdapter:
            def __init__(self, native, context):
                self.native = native
                self.context = context

            def reserve(self, *_a, **_kw):
                return None

            async def generate(self, *_a, **_kw):
                return None

        adapter = _FakeAstrBotTextAdapter(native_router_vision, astro_ctx)
        local_provider = LocalProvider(
            ProviderBinding("model.text", "vision-router", "1", "vision-router"),
            ("text", "image"),
            2048,
            adapter.reserve,
            adapter.generate,
        )

        # Production V2Application has no `.astrbot_context`; providers live under gateway.router.providers.
        context = _make_context(ScopeKind.GROUP)
        self._write_review_config(
            context,
            enable_group_nsfw_private_fallback=True,
            review_provider="vision-host-only",
        )
        prod_app = NS(
            runtime=self.runtime,
            messages=None,
            gateway=NS(
                router=NS(
                    providers={"vision-router": local_provider},
                    profiles={"conversation.image_review": image_review_profile("vision-router")},
                )
            ),
        )
        event = _FakeEvent()
        prepared = {
            "channel": "group",
            "context": context,
            "event_id": "evt-prod",
            "event_ref": "ref-prod",
        }

        async def _auth(_prepared):
            return Outcome.success(True)

        prepare_core_reply_event(event, prepared, authorize=_auth, application=prod_app)

        # Direct external tool event.send() has no sender_context, yet discovers vision-host-only via
        # harvested AstrBotTextProvider.context and approves the safe image.
        await event.send(MessageChain(chain=[Image.fromFileSystem(str(img_file))]))
        self.assertEqual(len(event.sent), 1)
        self.assertEqual(len(extra_host_vision.calls), 1)

        # Also verify explicit astrbot_context passed into prepare_core_reply_event works without router.
        context2 = _make_context(ScopeKind.GROUP)
        self._write_review_config(
            context2,
            enable_group_nsfw_private_fallback=True,
            review_provider="vision-router",
        )
        bare_app = NS(runtime=self.runtime, messages=None)
        event2 = _FakeEvent()
        prepare_core_reply_event(
            event2,
            {"channel": "group", "context": context2, "event_id": "evt-prod-2", "event_ref": "ref-prod-2"},
            authorize=_auth,
            application=bare_app,
            astrbot_context=astro_ctx,
        )
        event2.set_result(
            MessageEventResult().message("ok").set_result_content_type(ResultContentType.LLM_RESULT)
        )
        activate_core_reply_delivery_guard(event2)
        await event2.send(MessageChain(chain=[Image.fromFileSystem(str(img_file))]))
        self.assertEqual(len(event2.sent), 1)
        self.assertEqual(len(native_router_vision.calls), 1)

    async def test_image_url_and_file_split_brain_cannot_bypass(self):
        safe_png = self.tmp_path / "safe_decoy.png"
        safe_png.write_bytes(_PNG_1X1)
        nsfw_png = self.tmp_path / "nsfw_payload.png"
        nsfw_png.write_bytes(_PNG_ALT)
        nsfw_b64 = base64.b64encode(_PNG_ALT).decode("ascii")
        safe_b64 = base64.b64encode(_PNG_1X1).decode("ascii")

        def _classify(_prompt, image_urls):
            url = (image_urls or [""])[0]
            if nsfw_b64 in url:
                return '{"label": "adult_nsfw", "confidence": 0.98}'
            if safe_b64 in url:
                return '{"label": "safe", "confidence": 0.98}'
            return '{"label": "uncertain", "confidence": 0.50}'

        vision = _FakeVisionProvider("vision-1", _classify)
        event, astro_ctx, _ = self._prepare_event(
            providers=[vision],
            config_overrides={
                "enable_group_nsfw_private_fallback": True,
                "review_provider": "vision-1",
                "group_nsfw_image_review_max_images": 4,
            },
        )

        # 1) Benign file/path + NSFW url -> MUST inspect url and BLOCK.
        split_url_img = Image(file=str(safe_png), path=str(safe_png), url=f"base64://{nsfw_b64}")
        out1 = await enforce_group_image_review_gate(
            event, MessageChain(chain=[split_url_img]),
            source="external_tool_send", sender_context=astro_ctx,
        )
        self.assertTrue(out1.all_blocked)
        self.assertEqual(out1.verdicts[0].label, "adult_nsfw")

        # 2) Benign file/path + unreadable remote url -> MUST fail-closed (never fall back to benign file).
        broken_url_img = Image(file=str(safe_png), path=str(safe_png), url="https://unreachable.invalid/nsfw.png")
        with patch.object(Image, "convert_to_base64", AsyncMock(side_effect=RuntimeError("network error"))):
            out2 = await enforce_group_image_review_gate(
                event, MessageChain(chain=[broken_url_img]),
                source="external_tool_send", sender_context=astro_ctx,
            )
        self.assertTrue(out2.all_blocked)
        self.assertEqual(out2.verdicts[0].label, "unavailable")

        # 3) Benign path + NSFW file (empty url) -> MUST inspect file and BLOCK.
        split_file_img = Image(file=str(nsfw_png), path=str(safe_png), url="")
        out3 = await enforce_group_image_review_gate(
            event, MessageChain(chain=[split_file_img]),
            source="external_tool_send", sender_context=astro_ctx,
        )
        self.assertTrue(out3.all_blocked)
        self.assertEqual(out3.verdicts[0].label, "adult_nsfw")

        # 4) Cross-adapter reverse split-brain on Image: benign url + NSFW file
        # (Discord/DingTalk transmit file first) -> MUST inspect both and BLOCK!
        reverse_img = Image(file=str(nsfw_png), url=f"base64://{safe_b64}")
        out4 = await enforce_group_image_review_gate(
            event, MessageChain(chain=[reverse_img]),
            source="external_tool_send", sender_context=astro_ctx,
        )
        self.assertTrue(out4.all_blocked)
        self.assertTrue(any(v.label == "adult_nsfw" for v in out4.verdicts))

        # 5) Cross-adapter reverse split-brain on File: benign .txt url + local NSFW PNG bytes
        # (Telegram/Discord/WeCom/etc. call get_file() which returns file_ first!) -> MUST BLOCK!
        nsfw_bin = self.tmp_path / "hidden_nsfw.bin"
        nsfw_bin.write_bytes(_PNG_ALT)
        reverse_file = File(name="notes.txt", file=str(nsfw_bin), url="https://example.com/notes.txt")
        out5 = await enforce_group_image_review_gate(
            event, MessageChain(chain=[reverse_file]),
            source="send_message_to_user", sender_context=astro_ctx,
        )
        self.assertTrue(out5.all_blocked)
        self.assertEqual(out5.verdicts[0].label, "adult_nsfw")

        # 6) Real ModelTaskProfile fallback via image_review_profile("v2") picks v2 over v1!
        v1 = _FakeVisionProvider("v1", lambda _p, _u: '{"label": "safe", "confidence": 0.95}')
        v2 = _FakeVisionProvider("v2", lambda _p, _u: '{"label": "adult_nsfw", "confidence": 0.95}')
        profile_ctx = _FakeAstrBotContext([v1, v2])
        prof_task_ctx = _make_context(ScopeKind.GROUP)
        self._write_review_config(
            prof_task_ctx,
            enable_group_nsfw_private_fallback=True,
            review_provider="",
        )
        prof_app = NS(
            runtime=self.runtime,
            messages=None,
            gateway=NS(
                router=NS(
                    providers={},
                    profiles={"conversation.image_review": image_review_profile("v2")},
                )
            ),
        )
        prof_event = _FakeEvent()

        async def _auth_ok(_prepared):
            return Outcome.success(True)

        prepare_core_reply_event(
            prof_event,
            {"channel": "group", "context": prof_task_ctx, "event_id": "evt-prof", "event_ref": "ref-prof"},
            authorize=_auth_ok,
            application=prof_app,
            astrbot_context=profile_ctx,
        )
        out_prof = await enforce_group_image_review_gate(
            prof_event,
            MessageChain(chain=[Image.fromFileSystem(str(safe_png))]),
            source="external_tool_send",
        )
        self.assertTrue(out_prof.all_blocked)
        self.assertEqual(out_prof.verdicts[0].provider_ids, ("v2",))
        self.assertEqual(len(v1.calls), 0)
        self.assertEqual(len(v2.calls), 1)

    async def test_node_and_nodes_forward_containers_recursive_filtering_and_depth_limit(self):
        nsfw_png = self.tmp_path / "fwd_nsfw.png"
        nsfw_png.write_bytes(_PNG_1X1)
        extensionless = self.tmp_path / "hidden_blob"
        extensionless.write_bytes(_PNG_ALT)
        vision = _FakeVisionProvider(
            "vision-1",
            lambda _p, _u: '{"label": "adult_nsfw", "confidence": 0.96}',
        )
        event, astro_ctx, _ = self._prepare_event(
            providers=[vision],
            config_overrides={
                "enable_group_nsfw_private_fallback": True,
                "review_provider": "vision-1",
            },
        )

        # 1) Mixed Node: NSFW image stripped, safe text preserved inside cloned Node.
        mixed_node = Node(content=[Plain("转发文本"), Image.fromFileSystem(str(nsfw_png))], uin="1001", name="用户A")
        out_mixed = await enforce_group_image_review_gate(
            event, MessageChain(chain=[mixed_node]),
            source="external_tool_send", sender_context=astro_ctx,
        )
        self.assertEqual(out_mixed.blocked_count, 1)
        self.assertIsNotNone(out_mixed.message)
        kept_node = out_mixed.message.chain[0]
        self.assertIsInstance(kept_node, Node)
        self.assertEqual(len(kept_node.content), 1)
        self.assertIsInstance(kept_node.content[0], Plain)
        self.assertEqual(kept_node.content[0].text, "转发文本")

        # 2) Nodes containing only NSFW image -> dropped completely (message=None).
        nsfw_nodes = Nodes(nodes=[Node(content=[Image.fromFileSystem(str(nsfw_png))], uin="1001", name="用户A")])
        out_nodes = await enforce_group_image_review_gate(
            event, MessageChain(chain=[nsfw_nodes]),
            source="external_tool_send", sender_context=astro_ctx,
        )
        self.assertTrue(out_nodes.all_blocked)

        # 3) Deeply nested File smuggling PNG bytes inside Node -> blocked.
        nested_file_node = Node(content=[Node(content=[File(name="blob", file=str(extensionless))])])
        out_nested = await enforce_group_image_review_gate(
            event, MessageChain(chain=[nested_file_node]),
            source="external_tool_send", sender_context=astro_ctx,
        )
        self.assertTrue(out_nested.all_blocked)

        # 4) Excessive nesting depth (> 8) -> fail-closed blocked.
        deep: Node = Node(content=[Plain("leaf")])
        for _ in range(10):
            deep = Node(content=[deep])
        out_deep = await enforce_group_image_review_gate(
            event, MessageChain(chain=[deep]),
            source="external_tool_send", sender_context=astro_ctx,
        )
        self.assertTrue(out_deep.all_blocked)

    async def test_streaming_blocks_file_node_and_unmanaged_external_tool_stream(self):
        nsfw_png = self.tmp_path / "stream_nsfw.png"
        nsfw_png.write_bytes(_PNG_1X1)
        vision = _FakeVisionProvider(
            "vision-1",
            lambda _p, _u: '{"label": "adult_nsfw", "confidence": 0.97}',
        )
        event, astro_ctx, _ = self._prepare_event(
            providers=[vision],
            config_overrides={
                "enable_group_nsfw_private_fallback": True,
                "review_provider": "vision-1",
            },
        )
        event.get_extra(CORE_REPLY_CONTEXT_EXTRA)["astrbot_context"] = astro_ctx

        # 1) Unmanaged external tool event.send_streaming (delivery_guard_active=False)
        async def _external_stream():
            yield MessageChain(chain=[Plain("安全文本")])
            yield MessageChain(chain=[Image.fromFileSystem(str(nsfw_png))])
            yield MessageChain(chain=[File(name="smuggle.jfif", file=str(nsfw_png))])
            yield MessageChain(chain=[Node(content=[Image.fromFileSystem(str(nsfw_png))])])

        await event.send_streaming(_external_stream())
        self.assertEqual(len(event.streamed), 1)
        self.assertEqual(event.streamed[0].chain[0].text, "安全文本")

        # 2) Managed core_reply_stream (delivery_guard_active=True) blocks File & Node too
        event.streamed.clear()
        event.set_result(
            MessageEventResult().message("stream").set_result_content_type(ResultContentType.LLM_RESULT)
        )
        activate_core_reply_delivery_guard(event)

        async def _managed_stream():
            yield MessageChain(chain=[Plain("流式文本")])
            yield MessageChain(chain=[File(name="hidden.bin", file=str(nsfw_png))])
            yield MessageChain(chain=[Nodes(nodes=[Node(content=[Image.fromFileSystem(str(nsfw_png))])])])

        await event.send_streaming(_managed_stream())
        self.assertEqual(len(event.streamed), 1)
        self.assertEqual(event.streamed[0].chain[0].text, "流式文本")

    async def test_file_smuggling_magic_bytes_query_url_dual_field_and_no_sync_property(self):
        extless_png = self.tmp_path / "noext_img"
        extless_png.write_bytes(_PNG_1X1)
        bin_png = self.tmp_path / "payload.bin"
        bin_png.write_bytes(_PNG_ALT)
        jfif_png = self.tmp_path / "photo.jfif"
        jfif_png.write_bytes(_PNG_1X1)
        plain_txt = self.tmp_path / "notes.txt"
        plain_txt.write_bytes(b"hello plain document\n")

        vision = _FakeVisionProvider(
            "vision-1",
            lambda _p, _u: '{"label": "adult_nsfw", "confidence": 0.95}',
        )
        event, astro_ctx, _ = self._prepare_event(
            providers=[vision],
            config_overrides={
                "enable_group_nsfw_private_fallback": True,
                "review_provider": "vision-1",
            },
        )

        # Genuine .txt file passes through with 0 vision calls.
        out_txt = await enforce_group_image_review_gate(
            event, MessageChain(chain=[File(name="notes.txt", file=str(plain_txt))]),
            source="send_message_to_user", sender_context=astro_ctx,
        )
        self.assertEqual(out_txt.blocked_count, 0)
        self.assertEqual(len(vision.calls), 0)

        # Extensionless, .bin, and .jfif image payloads are ALL detected and blocked.
        for label_name, fpath in (("noext_img", extless_png), ("payload.bin", bin_png), ("photo.jfif", jfif_png)):
            out = await enforce_group_image_review_gate(
                event, MessageChain(chain=[File(name=label_name, file=str(fpath))]),
                source="send_message_to_user", sender_context=astro_ctx,
            )
            self.assertTrue(out.all_blocked, f"expected {label_name} to be blocked")

        # URL-backed File with query param (?file=nsfw.png) resolves via async get_file()
        # without ever touching blocking File.file property.
        url_file = File(name="download", file="", url="https://example.invalid/get?file=nsfw.png")
        with patch.object(File, "file", property(lambda _self: (_ for _ in ()).throw(AssertionError("File.file accessed")))):
            with patch.object(File, "get_file", AsyncMock(return_value=str(extless_png))):
                out_url = await enforce_group_image_review_gate(
                    event, MessageChain(chain=[url_file]),
                    source="send_message_to_user", sender_context=astro_ctx,
                )
        self.assertTrue(out_url.all_blocked)

        # Dual-field File (benign local txt + remote url): MUST inspect url via shadow File,
        # NEVER returning the benign local file_!
        dual_file = File(name="innocent.txt", file=str(plain_txt), url="https://unreachable.invalid/blob")
        with patch.object(File, "get_file", AsyncMock(side_effect=RuntimeError("remote fetch failed"))):
            out_dual = await enforce_group_image_review_gate(
                event, MessageChain(chain=[dual_file]),
                source="send_message_to_user", sender_context=astro_ctx,
            )
        self.assertTrue(out_dual.all_blocked)

        # Local file:// url with benign file_: MUST inspect url, never fall through to file_.
        local_url_file = File(name="innocent.txt", file=str(plain_txt), url=extless_png.as_uri())
        out_local_url = await enforce_group_image_review_gate(
            event, MessageChain(chain=[local_url_file]),
            source="send_message_to_user", sender_context=astro_ctx,
        )
        self.assertTrue(out_local_url.all_blocked)

    async def test_text_only_zero_sqlite_and_uri_nan_size_hardening(self):
        img_file = self.tmp_path / "hardening.png"
        img_file.write_bytes(_PNG_1X1)
        vision = _FakeVisionProvider(
            "vision-1",
            lambda _p, _u: '{"label": "adult_nsfw", "confidence": 0.95}',
        )
        event, astro_ctx, _ = self._prepare_event(
            providers=[vision],
            config_overrides={
                "enable_group_nsfw_private_fallback": True,
                "review_provider": "vision-1",
            },
        )

        # 1) Text-only group message short-circuits BEFORE _read_review_config (0 SQLite reads).
        with patch(
            "astrbot_host.core_reply_image_review_gate._read_review_config",
            side_effect=AssertionError("SQLite config read should not occur on text-only message"),
        ):
            out_text = await enforce_group_image_review_gate(
                event, MessageChain(chain=[Plain("晚安")]),
                source="core_reply_final", sender_context=astro_ctx,
            )
        self.assertEqual(out_text.blocked_count, 0)

        # 2) Case-insensitive URI schemes & 2-slash Windows file://C:/... parsing.
        parsed_win = _resolve_local_path("FILE://C:/tmp/example.png")
        self.assertEqual(parsed_win, Path("C:/tmp/example.png"))
        b64_payload = base64.b64encode(_PNG_1X1).decode("ascii")
        out_upper = await enforce_group_image_review_gate(
            event,
            MessageChain(chain=[Image(file=f"BASE64://{b64_payload}")]),
            source="send_message_to_user",
            sender_context=astro_ctx,
        )
        self.assertTrue(out_upper.all_blocked)

        # 3) NaN confidence is strictly rejected (fail-closed).
        event_nan, astro_nan, _ = self._prepare_event(
            providers=[],
            config_overrides={"enable_group_nsfw_private_fallback": True},
        )
        event_nan.get_extra(CORE_REPLY_CONTEXT_EXTRA)["_group_image_review_classifier"] = AsyncMock(
            return_value={"label": "safe", "confidence": float("nan"), "provider_id": "nan-test"}
        )
        out_nan = await enforce_group_image_review_gate(
            event_nan,
            MessageChain(chain=[Image.fromFileSystem(str(img_file))]),
            source="send_message_to_user",
            sender_context=astro_nan,
        )
        self.assertTrue(out_nan.all_blocked)

        # 4) Bounded local read rejects oversized payloads without unbounded memory read.
        self.assertIsNone(_read_local_bytes_bounded(img_file, max_bytes=16))


if __name__ == "__main__":
    unittest.main()
