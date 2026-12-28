"""Regression #protocol-mro: anthropic-compatible host providers inherit ProviderAnthropic.

AstrBot 4.27.4 registers ``xiaomi_token_plan``, ``minimax_token_plan`` and
``kimi_code_chat_completion`` as subclasses of ``ProviderAnthropic`` whose config
type, class name and module name contain neither ``anthropic`` nor ``claude``.
The explicit OpenAI/Gemini exclusion still wins, and the pre-existing
protocol-string positives keep working.
"""

import unittest

from companion_v2.adapters.astrbot.anthropic_compat import is_anthropic_provider


class ProviderAnthropic:
    __module__ = "astrbot.core.provider.sources.anthropic_source"
    provider_config = {"type": "anthropic_chat_completion"}


class ProviderXiaomiTokenPlan(ProviderAnthropic):
    __module__ = "astrbot.core.provider.sources.xiaomi_token_plan_source"
    provider_config = {"type": "xiaomi_token_plan"}


class ProviderMiniMaxTokenPlan(ProviderAnthropic):
    __module__ = "astrbot.core.provider.sources.minimax_token_plan_source"
    provider_config = {"type": "minimax_token_plan"}


class ProviderKimiCode(ProviderAnthropic):
    __module__ = "astrbot.core.provider.sources.kimi_code_source"
    provider_config = {"type": "kimi_code_chat_completion"}


class ProviderKimiCodeNoType(ProviderAnthropic):
    __module__ = "astrbot.core.provider.sources.kimi_code_source"
    provider_config = {"model": "kimi-for-coding"}


class ProviderAnthropicBehindOpenAI(ProviderAnthropic):
    __module__ = "astrbot.core.provider.sources.xiaomi_token_plan_source"
    provider_config = {"type": "openai_chat_completion"}


class ProviderAnthropicBehindGemini(ProviderAnthropic):
    __module__ = "astrbot.core.provider.sources.xiaomi_token_plan_source"
    provider_config = {"type": "googlegenai_chat_completion"}


class ProtocolMroTests(unittest.TestCase):
    def test_provider_anthropic_subclasses_are_anthropic(self):
        for cls in (ProviderXiaomiTokenPlan, ProviderMiniMaxTokenPlan, ProviderKimiCode):
            with self.subTest(cls=cls.__name__):
                self.assertTrue(is_anthropic_provider(cls()))

    def test_inherited_subclass_without_config_type_is_anthropic(self):
        self.assertTrue(is_anthropic_provider(ProviderKimiCodeNoType()))

    def test_openai_and_gemini_exclusion_precedes_mro(self):
        self.assertFalse(is_anthropic_provider(ProviderAnthropicBehindOpenAI()))
        self.assertFalse(is_anthropic_provider(ProviderAnthropicBehindGemini()))

    def test_existing_protocol_string_positives_are_unchanged(self):
        class ClaudeWrapper:
            __module__ = "demo.gateway"
            provider_config = {"type": "openai_chat_completion"}

        wrapper = ClaudeWrapper()
        self.assertFalse(is_anthropic_provider(wrapper))
        wrapper.provider_config = {"type": "custom_gateway"}
        self.assertTrue(is_anthropic_provider(wrapper))

        class ExplicitAnthropicKind:
            __module__ = "demo.gateway"
            provider_config = {"type": "anthropic_chat_completion"}

        self.assertTrue(is_anthropic_provider(ExplicitAnthropicKind()))

    def test_plain_non_anthropic_provider_is_false(self):
        class PlainProvider:
            __module__ = "astrbot.core.provider.sources.openai_source"
            provider_config = {"type": "custom_gateway"}

        self.assertFalse(is_anthropic_provider(PlainProvider()))
        self.assertFalse(is_anthropic_provider(None))


if __name__ == "__main__":
    unittest.main()
