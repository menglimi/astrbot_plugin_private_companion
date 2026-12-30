"""Regression tests for unified L0 background prefix, foreground sticky cache-key sharing,
background group vision thinking decoupling, and unsupported reasoning_effort fallback.
"""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace as NS
import unittest

from astrbot_host.aux_llm import (
    _UNSUPPORTED_MINIMAL_EFFORT_KEYS,
    safe_aux_text_chat,
)
from astrbot_host.group_vision_runtime import (
    DEFAULT_GROUP_VISION_THINKING_EFFORT,
    make_host_vision_caller,
    resolve_group_vision_provider,
    resolve_group_vision_thinking_effort,
)
from companion_v2.adapters.astrbot.model_wire import build_wire
from companion_v2.adapters.astrbot.provider import _background_prompt_cache_key
from companion_v2.conversation.foreground import (
    BackgroundPromptTrigger,
    PromptMaterial,
    PromptRequest,
    SealedForegroundContext,
)
from companion_v2.conversation.media.vision_cache import STICKER_CAPTION_PROMPT
from companion_v2.foundation.refs import ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, RoleBinding
from companion_v2.model_gateway.models import ModelEnvelope
from companion_v2.role_work.background_prefix import (
    build_background_zone_a,
    clear_foreground_sticky_cache_keys,
    lookup_foreground_sticky_cache_key,
    normalize_l0_background_prefix,
    record_foreground_sticky_cache_key,
    split_background_role_instruction,
)


AT = datetime(2026, 12, 29, 15, 0, tzinfo=timezone.utc)


def _bg_envelope(
    role_id: str,
    output_format: str = "role_state",
    *,
    shared_system_prefix: str | None = None,
    role_instruction: str = "你是星野千夏",
) -> ModelEnvelope:
    scope = ScopeRef("inst-1", "qq", ScopeKind.PRIVATE, "u-1", "b-1", "a-1", "c-1", "s-1")
    principal = AuthenticatedHostPrincipal("inst-1", "host-1", "qq", "u-1", "b-1", "a-1")
    binding = RoleBinding(scope, SubjectRef("inst-1", SubjectKind.BOT, role_id), 1)
    trigger = BackgroundPromptTrigger("req-bg-1", principal, scope, AT)
    req = PromptRequest(
        trigger,
        role_instruction,
        SealedForegroundContext((PromptMaterial("state", "basis", "{}"),), (), ()),
        "state",
        binding,
        output_format=output_format,
        shared_system_prefix=shared_system_prefix,
    )
    return ModelEnvelope(req, "task-bg", 512, "cfg-1")


class UnifiedBackgroundPrefixAndStickyKeyTests(unittest.TestCase):
    def tearDown(self):
        clear_foreground_sticky_cache_keys()

    def test_l0_normalization_unifies_cold_fallback_while_preserving_shared_prefix_verbatim(self):
        v1 = "【角色稳定档案】\n职业：钢琴家"
        v2 = "\n\n【角色稳定档案】\n职业：钢琴家\n\n"
        v3 = (
            "【角色稳定档案】\n职业：钢琴家\n\n"
            "以下为人格的对话示例，用于保持说话风格，不代表本会话发生过的事情：\n"
            '[{"role":"user","content":"怎么练好肖邦练习曲"},{"role":"assistant","content":"练"}]\n\n'
            "【回复表达】\n短句自然"
        )
        n1 = normalize_l0_background_prefix(v1)
        n2 = normalize_l0_background_prefix(v2)
        s3, expr = split_background_role_instruction(v3)
        self.assertEqual(n1, n2)
        self.assertEqual(n1, s3)
        self.assertIn("【回复表达】", expr)
        self.assertNotIn("肖邦练习曲", s3)

        scope = ScopeRef("inst-1", "qq", ScopeKind.PRIVATE, "u-1", "b-1", "a-1", "c-1", "s-1")
        binding = RoleBinding(scope, SubjectRef("inst-1", SubjectKind.BOT, "role-alpha"), 1)
        b1, _ = build_background_zone_a(binding, v1)
        b2, _ = build_background_zone_a(binding, v2)
        b3, _ = build_background_zone_a(binding, v3)
        self.assertEqual(b1.rendered_system_text, b2.rendered_system_text)
        self.assertEqual(b1.rendered_system_text, b3.rendered_system_text)

        # Captured foreground shared_system_prefix MUST stay byte-for-byte verbatim (never altered)!
        exact_fg_prefix = "\n\n# Persona\n星野千夏\n\n【回复表达】\n保留前景完整前缀\n"
        env_warm = _bg_envelope("role-alpha", output_format="proactive_prose", shared_system_prefix=exact_fg_prefix)
        wire_warm = build_wire(env_warm)
        self.assertEqual(wire_warm.messages[0]["content"], exact_fg_prefix)

        # Cold fallback (no shared_system_prefix) normalizes cleanly to L0 (strips begin_dialogs)
        env_cold = _bg_envelope("role-alpha", output_format="proactive_prose", shared_system_prefix=None, role_instruction=v3)
        wire_cold = build_wire(env_cold)
        self.assertEqual(wire_cold.messages[0]["content"], normalize_l0_background_prefix(v3))
        self.assertNotIn("肖邦练习曲", wire_cold.messages[0]["content"])

    def test_cold_background_tasks_share_foreground_sticky_cache_key_on_same_provider(self):
        env_state = _bg_envelope("role-alpha", output_format="role_state")
        env_journal = _bg_envelope("role-alpha", output_format="calendar_planning")
        fallback_key = _background_prompt_cache_key(env_state, provider_id="relay-oai")
        self.assertTrue(fallback_key.startswith("pc-bg:"))

        record_foreground_sticky_cache_key("role-alpha", "relay-oai", "fg-sticky-role-alpha-001", is_explicit=True)
        self.assertEqual(lookup_foreground_sticky_cache_key("role-alpha", "relay-oai"), ("fg-sticky-role-alpha-001", True))

        self.assertEqual(_background_prompt_cache_key(env_state, provider_id="relay-oai"), "fg-sticky-role-alpha-001")
        self.assertEqual(_background_prompt_cache_key(env_journal, provider_id="relay-oai"), "fg-sticky-role-alpha-001")
        self.assertEqual(_background_prompt_cache_key(env_state, provider_id="deepseek"), fallback_key)


class GroupVisionThinkingDecouplingTests(unittest.IsolatedAsyncioTestCase):
    def tearDown(self):
        _UNSUPPORTED_MINIMAL_EFFORT_KEYS.clear()

    async def test_group_vision_prefers_dedicated_caption_provider_and_honors_config_effort(self):
        class _CaptionProvider:
            provider_config = {"id": "relay/vision-caption", "model": "vision-fast"}

            def get_model(self):
                return "vision-fast"

            async def text_chat(self, **kwargs):
                return NS(completion_text="猫猫疑惑表情包")

        class _MainHighThinkProvider:
            provider_config = {
                "id": "relay-oai/thinking-model-v1",
                "model": "thinking-model-v1",
                "custom_extra_body": {"reasoning_effort": "high"},
            }

            def get_model(self):
                return "thinking-model-v1"

            async def text_chat(self, **kwargs):
                return NS(completion_text="主模型回复")

        caption_prov = _CaptionProvider()
        main_prov = _MainHighThinkProvider()
        ctx = NS(
            get_config=lambda umo=None: {
                "provider_settings": {"default_image_caption_provider_id": "relay/vision-caption"}
            },
            get_provider_by_id=lambda pid: caption_prov if pid == "relay/vision-caption" else None,
            get_using_provider=lambda umo=None: main_prov,
        )
        pid, resolved = resolve_group_vision_provider(ctx)
        self.assertEqual(pid, "relay/vision-caption")
        self.assertIs(resolved, caption_prov)

        # Config override under media.group_vision_thinking_effort
        ctrl = NS(config={"media": {"group_vision_thinking_effort": "low"}})
        self.assertEqual(resolve_group_vision_thinking_effort(ctrl), "low")
        self.assertEqual(resolve_group_vision_thinking_effort(None), DEFAULT_GROUP_VISION_THINKING_EFFORT)

        # Fallback thinking provider decouples effort while keeping foreground config untouched
        main_calls = []

        class _FallbackThinkingProvider:
            provider_config = {
                "id": "relay-oai/thinking-model-v1",
                "model": "thinking-model-v1",
                "custom_extra_body": {"reasoning_effort": "high"},
            }

            def get_model(self):
                return "thinking-model-v1"

            async def text_chat(self, **kwargs):
                main_calls.append(kwargs)
                return NS(completion_text="小猫歪头")

        fb_prov = _FallbackThinkingProvider()
        fb_ctx = NS(get_config=lambda umo=None: {}, get_using_provider=lambda umo=None: fb_prov)
        caller = make_host_vision_caller(fb_ctx)
        caption, _ = await caller(b"\x89PNG\r\n\x1a\n", "image/png", STICKER_CAPTION_PROMPT, 10.0)
        self.assertEqual(caption, "小猫歪头")
        self.assertEqual(main_calls[0].get("reasoning_effort"), "minimal")
        self.assertEqual(fb_prov.provider_config["custom_extra_body"]["reasoning_effort"], "high")

    async def test_aux_llm_downgrades_and_caches_when_provider_rejects_minimal_reasoning_effort(self):
        attempts: list[dict] = []

        class _StrictProxyProvider:
            provider_config = {"id": "strict-proxy", "model": "o3-mini"}

            def get_model(self):
                return "o3-mini"

            async def text_chat(self, **kwargs):
                attempts.append(dict(kwargs))
                if kwargs.get("reasoning_effort") == "minimal":
                    raise RuntimeError("Error code: 400 - Invalid value for reasoning_effort: 'minimal' not supported")
                return NS(completion_text="小猫表情")

        prov = _StrictProxyProvider()
        # First call fails 400 on minimal -> automatically retries without reasoning_effort and succeeds
        res1 = await safe_aux_text_chat(prov, prompt="看图", thinking_effort="minimal")
        self.assertEqual(res1.completion_text, "小猫表情")
        self.assertEqual(len(attempts), 2)
        self.assertEqual(attempts[0].get("reasoning_effort"), "minimal")
        self.assertNotIn("reasoning_effort", attempts[1])

        # Second call remembers strict-proxy/o3-mini and automatically downgrades minimal -> low
        res2 = await safe_aux_text_chat(prov, prompt="再看图", thinking_effort="minimal")
        self.assertEqual(res2.completion_text, "小猫表情")
        self.assertEqual(len(attempts), 3)
        self.assertEqual(attempts[2].get("reasoning_effort"), "low")

    async def test_aux_llm_ignores_unrelated_400_and_caches_none_when_all_efforts_rejected(self):
        # 1. Unrelated HTTP 400 ("Invalid image payload") MUST NOT retry or pollute downgrade cache
        unrelated_attempts: list[dict] = []

        class _BadImageProvider:
            provider_config = {"id": "img-proxy", "model": "vision-x"}

            def get_model(self):
                return "vision-x"

            async def text_chat(self, **kwargs):
                unrelated_attempts.append(dict(kwargs))
                err = RuntimeError("Invalid image payload: unsupported mime")
                setattr(err, "status_code", 400)
                raise err

        with self.assertRaises(RuntimeError):
            await safe_aux_text_chat(_BadImageProvider(), prompt="看图", thinking_effort="minimal")
        self.assertEqual(len(unrelated_attempts), 1)
        self.assertNotIn(("img-proxy", "vision-x"), _UNSUPPORTED_MINIMAL_EFFORT_KEYS)

        # 2. Proxy rejecting ALL reasoning_effort values ("minimal" AND "low") caches None after low fails
        no_effort_attempts: list[dict] = []

        class _NoEffortProxyProvider:
            provider_config = {"id": "no-effort-proxy", "model": "legacy-vlm"}

            def get_model(self):
                return "legacy-vlm"

            async def text_chat(self, **kwargs):
                no_effort_attempts.append(dict(kwargs))
                if "reasoning_effort" in kwargs:
                    raise RuntimeError("Error code: 400 - Unknown parameter reasoning_effort")
                return NS(completion_text="猫猫")

        prov_no_eff = _NoEffortProxyProvider()
        # Call 1: minimal -> 400 -> retry without effort -> caches "low"
        await safe_aux_text_chat(prov_no_eff, prompt="图1", thinking_effort="minimal")
        self.assertEqual(len(no_effort_attempts), 2)
        self.assertEqual(_UNSUPPORTED_MINIMAL_EFFORT_KEYS.get(("no-effort-proxy", "legacy-vlm")), "low")
        # Call 2: tries "low" -> 400 -> retry without effort -> caches None
        await safe_aux_text_chat(prov_no_eff, prompt="图2", thinking_effort="minimal")
        self.assertEqual(len(no_effort_attempts), 4)
        self.assertIn(("no-effort-proxy", "legacy-vlm"), _UNSUPPORTED_MINIMAL_EFFORT_KEYS)
        self.assertIsNone(_UNSUPPORTED_MINIMAL_EFFORT_KEYS[("no-effort-proxy", "legacy-vlm")])
        # Call 3: skips reasoning_effort directly on first attempt (zero wasted 400!)
        await safe_aux_text_chat(prov_no_eff, prompt="图3", thinking_effort="minimal")
        self.assertEqual(len(no_effort_attempts), 5)
        self.assertNotIn("reasoning_effort", no_effort_attempts[4])

        # 3. HTTP 422 Pydantic validation rejection on reasoning_effort also downgrades & caches!
        vllm_attempts: list[dict] = []

        class _Vllm422Provider:
            provider_config = {"id": "vllm-422", "model": "qwen-vl"}

            def get_model(self):
                return "qwen-vl"

            async def text_chat(self, **kwargs):
                vllm_attempts.append(dict(kwargs))
                if kwargs.get("reasoning_effort") == "minimal":
                    err = RuntimeError("literal_error on reasoning_effort")
                    setattr(err, "status_code", 422)
                    raise err
                return NS(completion_text="猫猫422")

        res_422 = await safe_aux_text_chat(_Vllm422Provider(), prompt="图422", thinking_effort="minimal")
        self.assertEqual(res_422.completion_text, "猫猫422")
        self.assertEqual(len(vllm_attempts), 2)
        self.assertEqual(_UNSUPPORTED_MINIMAL_EFFORT_KEYS.get(("vllm-422", "qwen-vl")), "low")

        # 4. TypeError on unexpected reasoning_effort kwarg directly caches None (0 wasted "low" probe)
        type_err_calls: list[dict] = []

        class _NoKwargProvider:
            provider_config = {"id": "custom-sdk", "model": "v1"}

            def get_model(self):
                return "v1"

            async def text_chat(self, prompt=None, **kwargs):
                type_err_calls.append(dict(kwargs))
                if "reasoning_effort" in kwargs:
                    raise TypeError("text_chat() got an unexpected keyword argument 'reasoning_effort'")
                return NS(completion_text="ok-nokwarg")

        prov_te = _NoKwargProvider()
        await safe_aux_text_chat(prov_te, prompt="图A", thinking_effort="minimal")
        self.assertIn(("custom-sdk", "v1"), _UNSUPPORTED_MINIMAL_EFFORT_KEYS)
        self.assertIsNone(_UNSUPPORTED_MINIMAL_EFFORT_KEYS[("custom-sdk", "v1")])
        await safe_aux_text_chat(prov_te, prompt="图B", thinking_effort="minimal")
        self.assertEqual(len(type_err_calls), 3)
        self.assertNotIn("reasoning_effort", type_err_calls[2])

        # 5. Anonymous provider with empty ("", "") key MUST NOT pollute downgrade cache
        class _AnonProvider:
            async def text_chat(self, **kwargs):
                if "reasoning_effort" in kwargs:
                    raise TypeError("text_chat() got an unexpected keyword argument 'reasoning_effort'")
                return NS(completion_text="ok-anon")

        await safe_aux_text_chat(_AnonProvider(), prompt="匿名", thinking_effort="minimal")
        self.assertNotIn(("", ""), _UNSUPPORTED_MINIMAL_EFFORT_KEYS)


if __name__ == "__main__":
    unittest.main()
