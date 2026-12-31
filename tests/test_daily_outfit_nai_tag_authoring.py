"""Tests for backend-aware background image prompt authoring and NAI defensive sanitization."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock

from astrbot_host.native_extensions.image_native.nai_backend import NAIImageBackend
from astrbot_host.native_extensions.image_native.output_routing import OutputRoutingBackend
from astrbot_host.native_extensions.image_native.types import ImageInvocation
from companion_v2.capabilities.models import CapabilityAuthorizationState
from companion_v2.capabilities.repositories import CapabilityRepository
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.conversation.foreground import ModelDraft
from companion_v2.execution.models import TaskContext, encode_prompt
from companion_v2.foundation.refs import AudienceRef
from companion_v2.model_gateway.image_prompt_profile import image_prompt_authoring_profile
from companion_v2.model_gateway.models import Amount, BudgetPolicy, ProviderResponse
from companion_v2.model_gateway.routing import configuration_fields
from companion_v2.proactive.generated_images import DIAGNOSTIC_PROMPT, ProactiveImages
from companion_v2.references.daily_outfit import PROMPT as DAILY_OUTFIT_PROMPT
from companion_v2.references.prompt_authoring import (
    author_daily_outfit_prompt,
    author_scene_image_prompt,
    build_deterministic_daily_outfit_tags,
    build_deterministic_scene_tags,
    compact_visual_persona,
    detect_image_prompt_mode,
    extract_appearance_tags,
    extract_persona_character_tag,
    normalize_and_validate_tag_prompt,
    sanitize_polluted_nai_prompt,
)
from tests.native_image_support import NativeImageFixture
from tests.test_conversation_images import image_bytes
from tests.test_host_application import HostFixture
from tests.test_management_access import NOW, SCOPE

_CJK_RE = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]")


def _bloated_chinese_persona() -> str:
    rules = (
        "系统规则：你是一个温柔体贴的陪伴角色，请严格遵守以下扮演要求和对话原则。"
        "不要暴露你是AI大模型，每次回复控制在两句话以内，不要输出JSON或Markdown格式，"
        "严禁违反行为准则和字数限制，工具调用失败时请自然安抚对方。"
    ) * 28
    return (
        "角色名：林晴\n"
        "<Appearance>\n"
        "1girl, solo, silver hair, long wavy hair, ahoge, amber eyes, fair skin, slender\n"
        "</Appearance>\n"
        "性格：安静温柔，喜欢逛美术馆和喝热茶。\n"
        + rules
    )


def _persona_with_explicit_tag_past_preview() -> str:
    """Chinese-only appearance fields, with the explicit role tag beyond the 3,200-char preview."""
    rules = "系统规则：保持温柔克制的日常交流，不输出格式说明或内部设定。" * 140
    persona = (
        "角色档案：林晴，银灰色长发，蓝色眼睛，发尾微卷，日常偏好浅色针织衫。\n"
        + rules
        + "\n角色 tag「cloudchaser \\\\(star rail: origin\\\\)」：需要明确角色时使用。\n"
    )
    assert persona.index("角色 tag") > 4000
    return persona


def _sample_explicit_tag_daily_outfit_material() -> dict:
    return {
        "date": "2026-12-29",
        "character": {
            "name": "林晴",
            "gender": "女",
            "hair": "银灰色长发",
            "eyes": "蓝色眼睛",
            "appearance": "清秀",
            "clothing": "浅色针织衫",
            "persona": _persona_with_explicit_tag_past_preview()[:3200],
        },
        "agenda": [],
        "weather": {"condition": "晴", "temperature_c": 18, "wind_kph": 8},
        "wardrobe": {
            "suggested_garment": {
                "name": "light jacket",
                "details": "knit top, long pants, layered transitional outfit",
            },
        },
        "outfit_prompt": "",
    }


def _sample_daily_outfit_material() -> dict:
    return {
        "date": "2026-11-18",
        "character": {
            "name": "林晴",
            "gender": "女",
            "hair": "银白长卷发",
            "eyes": "琥珀瞳",
            "clothing": "日系温柔简约风",
            "persona": _bloated_chinese_persona()[:3200],
        },
        "agenda": [
            {"time": "10:00", "activity": "去美术馆看画展", "detail": "上午步行穿过林荫广场"},
            {"time": "15:00", "activity": "窗边咖啡馆看书", "detail": "点一杯热茶整理笔记"},
        ],
        "weather": {
            "role_location": "海风港",
            "condition": "小雨",
            "temperature_c": 13,
            "wind_kph": 19,
        },
        "wardrobe": {
            "preferences": "偏爱米白针织开衫和深蓝百褶裙，轻便好走",
            "garment_tags_en": [
                "khaki trench coat",
                "cream white knit cardigan",
                "navy blue pleated skirt",
                "loafers",
            ],
            "suggested_garment": {
                "name": "米白针织开衫配卡其风衣",
                "details": "内搭白衬衫、深蓝百褶裙与棕色乐福鞋，拎帆布包",
            },
        },
        "outfit_prompt": "卡其风衣叠穿米白针织开衫，深蓝百褶裙，乐福鞋，透明伞",
    }


def _nai_port_stub(*, prompt_format: str = "nai", available: bool = True):
    return NS(
        image_extension_api=lambda: NS(
            output_configuration=lambda: {
                "settings": {
                    "enabled": True,
                    "backend": "nai",
                    "operation_routes": {"generate": ["nai"], "edit": ["nai"]},
                },
                "nai": {
                    "available": available,
                    "prompt_format": prompt_format,
                    "operations": ["generate", "edit"],
                },
            }
        )
    )


def _online_natural_port_stub(platform: str = "gemini", model: str = "gemini-2.5-flash-image"):
    return NS(
        image_extension_api=lambda: NS(
            output_configuration=lambda: {
                "settings": {
                    "enabled": True,
                    "backend": "online_api",
                    "endpoints": [
                        {"id": "ep1", "enabled": True, "platform": platform, "model": model},
                    ],
                    "operation_routes": {"generate": ["online:ep1"], "edit": ["online:ep1"]},
                },
                "nai": {"available": False},
            }
        )
    )


class PromptAuthoringUnitTests(unittest.IsolatedAsyncioTestCase):
    def test_extract_appearance_tags_from_xml_bracket_lines_and_profile(self):
        persona = _bloated_chinese_persona() + "\n[appearance]\nhair ribbon, small earrings\n"
        tags = extract_appearance_tags(
            persona,
            {"hair": "银白长发", "eyes": "amber eyes", "appearance_points": "mole under eye, https://secret.example 123456789"},
        )
        lowered = {t.lower() for t in tags}
        self.assertIn("1girl", lowered)
        self.assertIn("silver hair", lowered)
        self.assertIn("long wavy hair", lowered)
        self.assertIn("ahoge", lowered)
        self.assertIn("amber eyes", lowered)
        self.assertIn("hair ribbon", lowered)
        self.assertIn("mole under eye", lowered)
        for tag in tags:
            self.assertFalse(_CJK_RE.search(tag), f"unexpected CJK in extracted tag: {tag!r}")
            self.assertNotIn("{", tag)
            self.assertNotIn("http", tag.lower())
            self.assertNotIn("123456789", tag)

    def test_extract_appearance_tags_handles_chinese_only_persona_without_xml(self):
        from companion_v2.role_work.soul_compiled_card import SoulCompiledCard

        persona = "你是星野，一位留着齐肩黑发、蓝瞳、头顶有呆毛、戴圆框眼镜的少女，平时喜欢休闲便装。"
        card = SoulCompiledCard(
            appearance_tags_en=("shoulder-length hair", "black hair", "blue eyes", "ahoge", "round eyewear"),
        )
        tags = extract_appearance_tags(persona, {}, soul_card=card)
        lowered = {t.lower() for t in tags}
        self.assertIn("shoulder-length hair", lowered)
        self.assertIn("black hair", lowered)
        self.assertIn("blue eyes", lowered)
        self.assertIn("ahoge", lowered)
        self.assertIn("round eyewear", lowered)
        for tag in tags:
            self.assertFalse(_CJK_RE.search(tag))

    def test_detect_image_prompt_mode_across_backends(self):
        self.assertTrue(detect_image_prompt_mode(port=_nai_port_stub(prompt_format="nai")).is_tag_based)
        self.assertTrue(detect_image_prompt_mode(port=_nai_port_stub(prompt_format="")).is_tag_based)
        self.assertFalse(detect_image_prompt_mode(port=_nai_port_stub(prompt_format="natural")).is_tag_based)

        sd_port = NS(
            image_extension_api=lambda: NS(
                output_configuration=lambda: {
                    "settings": {
                        "enabled": True,
                        "backend": "sd_webui",
                        "sd_webui": {"base_url": "http://127.0.0.1:7860"},
                        "operation_routes": {"generate": ["sd_webui"], "edit": ["sd_webui"]},
                    },
                    "nai": {"available": False},
                }
            )
        )
        sd_profile = detect_image_prompt_mode(port=sd_port)
        self.assertTrue(sd_profile.is_tag_based)
        self.assertEqual(sd_profile.backend, "sd_webui")

        comfy_tag_port = NS(
            image_extension_api=lambda: NS(
                output_configuration=lambda: {
                    "settings": {
                        "enabled": True,
                        "backend": "comfyui",
                        "comfyui": {"base_url": "http://127.0.0.1:8188"},
                        "operation_routes": {"generate": ["comfyui"], "edit": ["comfyui"]},
                    },
                    "nai": {"available": False},
                }
            )
        )
        comfy_profile = detect_image_prompt_mode(port=comfy_tag_port)
        self.assertTrue(comfy_profile.is_tag_based)
        self.assertEqual(comfy_profile.backend, "comfyui")

        comfy_flux_port = NS(
            image_extension_api=lambda: NS(
                output_configuration=lambda: {
                    "settings": {
                        "enabled": True,
                        "backend": "comfyui",
                        "comfyui": {
                            "base_url": "http://127.0.0.1:8188",
                            "workflows": {
                                "generate": {
                                    "mapping": {"fields": {"positive_prompt": {"kind": "prompt", "format": "natural"}}},
                                },
                            },
                        },
                        "operation_routes": {"generate": ["comfyui"], "edit": ["comfyui"]},
                    },
                    "nai": {"available": False},
                }
            )
        )
        self.assertFalse(detect_image_prompt_mode(port=comfy_flux_port).is_tag_based)

        self.assertFalse(detect_image_prompt_mode(port=_online_natural_port_stub("gemini", "gemini-2.5-flash-image")).is_tag_based)
        self.assertFalse(detect_image_prompt_mode(port=_online_natural_port_stub("openai", "gpt-image-1")).is_tag_based)
        self.assertFalse(detect_image_prompt_mode(port=_online_natural_port_stub("openrouter", "black-forest-labs/flux-1.1-pro")).is_tag_based)

    async def test_daily_outfit_llm_tag_authoring_produces_pure_english_danbooru_tags(self):
        material = _sample_daily_outfit_material()
        seen_inputs = []

        async def fake_llm(*, system_prompt, user_payload, max_output_tokens):
            seen_inputs.append((system_prompt, user_payload, max_output_tokens))
            return json.dumps({
                "prompt": (
                    "1girl, solo, full body, standing, looking at viewer, silver hair, long wavy hair, "
                    "ahoge, amber eyes, fair skin, slender, khaki trench coat, cream white knit cardigan, "
                    "white collared shirt, navy blue pleated skirt, brown loafers, tote bag, clear umbrella, "
                    "layered autumn outfit, rainy day, overcast soft light, art gallery plaza, wet pavement, "
                    "gentle breeze, calm expression, natural pose, detailed clothing, clean composition, no text"
                )
            })

        authored = await author_daily_outfit_prompt(
            app=None,
            port=_nai_port_stub(),
            context=None,
            material=material,
            fallback_instruction=DAILY_OUTFIT_PROMPT,
            identity=None,
            at=datetime(2026, 11, 18, 8, 0, tzinfo=timezone.utc),
            author_llm=fake_llm,
        )
        self.assertEqual(authored.mode, "tag")
        self.assertEqual(authored.strategy, "llm_tag")
        self.assertEqual(authored.backend, "nai")
        self.assertFalse(_CJK_RE.search(authored.prompt))
        self.assertNotIn("{", authored.prompt)
        self.assertNotIn("}", authored.prompt)
        self.assertNotIn("```", authored.prompt)
        self.assertIn("silver hair", authored.prompt)
        self.assertIn("khaki trench coat", authored.prompt)
        self.assertEqual(len(seen_inputs), 1)
        # Bloated 3,200-char system rules were stripped before even reaching the authoring LLM.
        self.assertNotIn("行为准则", json.dumps(seen_inputs[0][1], ensure_ascii=False))
        self.assertIn("silver hair", seen_inputs[0][1]["extracted_appearance_tags"])

    async def test_daily_outfit_zero_token_fallback_when_llm_unavailable_or_invalid(self):
        material = _sample_daily_outfit_material()

        # 1. LLM completely unavailable (e.g. standalone deployment or missing profile)
        authored_no_llm = await author_daily_outfit_prompt(
            app=None,
            port=_nai_port_stub(),
            context=None,
            material=material,
            fallback_instruction=DAILY_OUTFIT_PROMPT,
        )
        self.assertEqual(authored_no_llm.mode, "tag")
        self.assertEqual(authored_no_llm.strategy, "fallback_tag")
        self.assertLessEqual(len(authored_no_llm.prompt), 600)
        self.assertFalse(_CJK_RE.search(authored_no_llm.prompt))
        self.assertNotIn("{", authored_no_llm.prompt)
        self.assertNotIn("}", authored_no_llm.prompt)
        self.assertIn("1girl", authored_no_llm.prompt)
        self.assertIn("silver hair", authored_no_llm.prompt)
        self.assertIn("amber eyes", authored_no_llm.prompt)
        self.assertIn("trench coat", authored_no_llm.prompt)
        self.assertIn("rainy day", authored_no_llm.prompt)

        # 2. LLM raises TimeoutError
        async def timeout_llm(**kwargs):
            raise TimeoutError("authoring timed out")

        authored_timeout = await author_daily_outfit_prompt(
            app=None,
            port=_nai_port_stub(),
            context=None,
            material=material,
            fallback_instruction=DAILY_OUTFIT_PROMPT,
            author_llm=timeout_llm,
        )
        self.assertEqual(authored_timeout.strategy, "fallback_tag")
        self.assertFalse(_CJK_RE.search(authored_timeout.prompt))
        self.assertNotIn("{", authored_timeout.prompt)

        # 3. LLM returns Chinese prose or raw JSON blob -> rejected, falls back cleanly
        async def polluted_llm(**kwargs):
            return '{"character":{"name":"林晴"},"prompt":"一个穿着米白色风衣的银发女孩站在美术馆广场"}'

        authored_invalid = await author_daily_outfit_prompt(
            app=None,
            port=_nai_port_stub(),
            context=None,
            material=material,
            fallback_instruction=DAILY_OUTFIT_PROMPT,
            author_llm=polluted_llm,
        )
        self.assertEqual(authored_invalid.strategy, "fallback_tag")
        self.assertFalse(_CJK_RE.search(authored_invalid.prompt))
        self.assertNotIn("{", authored_invalid.prompt)

    async def test_natural_language_backend_strips_persona_bloat_and_supports_llm_authoring(self):
        material = _sample_daily_outfit_material()
        raw_legacy_len = len(DAILY_OUTFIT_PROMPT + "\n" + encode_prompt(material))
        self.assertGreater(raw_legacy_len, 2500)

        # Without LLM authoring: strips 3,200-char system-rule noise cleanly.
        compact = await author_daily_outfit_prompt(
            app=None,
            port=_online_natural_port_stub("gemini", "gemini-2.5-flash-image"),
            context=None,
            material=material,
            fallback_instruction=DAILY_OUTFIT_PROMPT,
        )
        self.assertEqual(compact.mode, "natural")
        self.assertEqual(compact.strategy, "compact_natural")
        self.assertLess(len(compact.prompt), raw_legacy_len - 1000)
        self.assertNotIn("行为准则", compact.prompt)
        self.assertNotIn("不要暴露你是AI", compact.prompt)
        self.assertIn("silver hair", compact.prompt)

        # With LLM authoring: emits crisp concise natural scene prompt with zero raw JSON.
        async def natural_llm(**kwargs):
            return json.dumps({
                "prompt": (
                    "Full-length portrait of a slender young woman with long wavy silver hair, "
                    "an ahoge, and warm amber eyes, wearing a khaki trench coat layered over a cream "
                    "knit cardigan, white collared shirt, navy pleated skirt, and brown loafers, "
                    "holding a clear umbrella on a misty art gallery plaza under soft overcast daylight."
                )
            })

        authored = await author_daily_outfit_prompt(
            app=None,
            port=_online_natural_port_stub("openai", "gpt-image-1"),
            context=None,
            material=material,
            fallback_instruction=DAILY_OUTFIT_PROMPT,
            author_llm=natural_llm,
        )
        self.assertEqual(authored.mode, "natural")
        self.assertEqual(authored.strategy, "llm_natural")
        self.assertNotIn("{", authored.prompt)
        self.assertIn("khaki trench coat", authored.prompt)
        self.assertLess(len(authored.prompt), 500)

    def test_compact_visual_persona_keeps_short_clean_persona_intact(self):
        short_clean = "你是澄汐，留着齐肩黑发，平时喜欢宽松便装。"
        self.assertEqual(compact_visual_persona(short_clean), short_clean)
        bloated = _bloated_chinese_persona()
        compacted = compact_visual_persona(bloated)
        self.assertIn("silver hair", compacted)
        self.assertNotIn("严禁违反行为准则", compacted)
        self.assertLessEqual(len(compacted), 480)

    def test_normalize_and_validate_tag_prompt_rejects_cjk_and_raw_json(self):
        self.assertIsNone(normalize_and_validate_tag_prompt('{"character": {"name": "林晴"}, "weather": "rain"}'))
        self.assertIsNone(normalize_and_validate_tag_prompt("银发女孩，穿着白色风衣，站在雨中，看画展，温柔微笑"))
        valid = normalize_and_validate_tag_prompt(
            "```json\n{\"prompt\": \"1girl, solo, silver hair, amber eyes, trench coat, rainy day, no text\"}\n```"
        )
        self.assertEqual(valid, "1girl, solo, silver hair, amber eyes, trench coat, rainy day, no text")

    async def test_proactive_body_reaches_author_even_for_comma_separated_english(self):
        from unittest.mock import AsyncMock, patch
        body = "换上蓝色外套，在车站等你。"
        llm = AsyncMock(return_value='{"prompt":"1girl, solo, blue coat, train station, standing, sunset, no text"}')
        with patch("companion_v2.references.prompt_authoring._invoke_prompt_authoring_llm", llm):
            result = await author_scene_image_prompt(
                app=None, port=_nai_port_stub(), context=None, message_body=body, include_character=True,
                scene_prompt="Anime slice-of-life illustration, soft morning indoor lighting, warm and cute atmosphere",
            )
        self.assertEqual(llm.call_args.kwargs["user_payload"]["message_body"], body)
        self.assertIn("blue coat", result.prompt)

    async def test_scene_authoring_handles_qzone_life_and_proactive_for_nai_vs_natural(self):
        # 1. NAI backend + Chinese scenery prompt (include_character=False) -> pure English tags with no humans
        authored_scenery = await author_scene_image_prompt(
            app=None,
            port=_nai_port_stub(),
            context=None,
            scene_prompt="傍晚雨停后的安静老街，湿润石板路倒映暖黄色路灯",
            include_character=False,
            source="qzone_life_image",
        )
        self.assertEqual(authored_scenery.mode, "tag")
        self.assertEqual(authored_scenery.strategy, "fallback_tag")
        self.assertFalse(_CJK_RE.search(authored_scenery.prompt))
        self.assertNotIn("{", authored_scenery.prompt)
        self.assertIn("no humans", authored_scenery.prompt)
        self.assertIn("scenery", authored_scenery.prompt)
        self.assertIn("no text", authored_scenery.prompt)

        # 2. NAI backend + Chinese character scene prompt (include_character=True) -> injects <Appearance> tags
        authored_char = await author_scene_image_prompt(
            app=None,
            port=_nai_port_stub(),
            context=None,
            scene_prompt="傍晚在河边散步的自拍，穿着浅蓝针织开衫",
            include_character=True,
            persona=_bloated_chinese_persona(),
            role_profile={"eyes": "amber eyes"},
            source="qzone_life_image",
        )
        self.assertEqual(authored_char.mode, "tag")
        self.assertFalse(_CJK_RE.search(authored_char.prompt))
        self.assertIn("1girl", authored_char.prompt)
        self.assertIn("silver hair", authored_char.prompt)
        self.assertIn("amber eyes", authored_char.prompt)
        self.assertNotIn("no humans", authored_char.prompt)

        # 3. NAI backend + Proactive DIAGNOSTIC_PROMPT -> pure English still-life tags
        authored_diag = await author_scene_image_prompt(
            app=None,
            port=_nai_port_stub(),
            context=None,
            scene_prompt=DIAGNOSTIC_PROMPT,
            include_character=False,
            source="proactive_image",
        )
        self.assertEqual(authored_diag.mode, "tag")
        self.assertFalse(_CJK_RE.search(authored_diag.prompt))
        self.assertIn("no humans", authored_diag.prompt)
        self.assertIn("still life", authored_diag.prompt)
        self.assertIn("no text", authored_diag.prompt)

        # 4. Natural-language backend -> untouched passthrough
        authored_nat = await author_scene_image_prompt(
            app=None,
            port=_online_natural_port_stub(),
            context=None,
            scene_prompt="傍晚雨停后的安静老街，湿润石板路倒映暖黄色路灯",
            include_character=False,
            source="qzone_life_image",
        )
        self.assertEqual(authored_nat.strategy, "passthrough_natural")
        self.assertEqual(authored_nat.prompt, "傍晚雨停后的安静老街，湿润石板路倒映暖黄色路灯")

    async def test_model_routing_primary_to_fallback_failover_via_host_text_chat(self):
        primary_chat = AsyncMock(side_effect=TimeoutError("primary provider timed out"))
        fallback_chat = AsyncMock(
            return_value=NS(
                completion_text=json.dumps({
                    "prompt": (
                        "1girl, solo, three-quarter shot, standing, silver hair, long wavy hair, "
                        "amber eyes, khaki trench coat, cream knit cardigan, navy pleated skirt, "
                        "loafers, clear umbrella, rainy plaza, overcast soft daylight, natural pose, no text"
                    )
                })
            )
        )
        host_providers = {
            "primary_p": NS(text_chat=primary_chat),
            "fallback_p": NS(text_chat=fallback_chat),
        }
        fake_router = NS(
            profiles={"image.prompt_authoring": object()},
            selected_route=lambda ctx, kind, req, *, at: (
                "primary_p",
                "custom-model-v1",
                (
                    NS(binding=NS(provider="primary_p"), model="primary-model", maximum_output_tokens=1024),
                    NS(binding=NS(provider="fallback_p"), model="fallback-model", maximum_output_tokens=1024),
                ),
            ),
        )
        port = _nai_port_stub()
        port.context = NS(get_provider_by_id=lambda pid: host_providers.get(pid))
        authored = await author_daily_outfit_prompt(
            app=NS(router=fake_router),
            port=port,
            context=NS(),
            material=_sample_daily_outfit_material(),
            fallback_instruction=DAILY_OUTFIT_PROMPT,
            identity="identity-ref-1",
            at=datetime(2026, 11, 18, 8, 0, tzinfo=timezone.utc),
        )
        self.assertEqual(authored.strategy, "llm_tag")
        self.assertFalse(_CJK_RE.search(authored.prompt))
        self.assertNotIn("{", authored.prompt)
        self.assertIn("khaki trench coat", authored.prompt)
        primary_chat.assert_awaited_once()
        fallback_chat.assert_awaited_once()
        # Verify has_identity_reference=True reached the fallback prompt payload.
        sent_user_json = json.loads(fallback_chat.await_args.kwargs["prompt"])
        self.assertTrue(sent_user_json["has_identity_reference"])

    def test_deterministic_daily_outfit_tags_respect_male_subject_and_identity_reference(self):
        material = {
            "date": "2026-11-18",
            "character": {
                "gender": "男",
                "hair": "短黑发",
                "eyes": "深灰瞳",
                "persona": "<Appearance>1boy, short black hair, grey eyes, glasses</Appearance>",
            },
            "weather": {"condition": "晴朗", "temperature_c": 6, "wind_kph": 10},
            "wardrobe": {},
            "agenda": [{"time": "09:00", "activity": "图书馆学习", "detail": "上午自习", "room_category": "study"}],
        }
        tags = build_deterministic_daily_outfit_tags(material, has_identity_reference=True)
        self.assertFalse(_CJK_RE.search(tags))
        self.assertNotIn("{", tags)
        self.assertLessEqual(len(tags), 600)
        self.assertTrue(tags.startswith("1boy, solo"))
        self.assertIn("warm winter coat", tags)
        self.assertIn("study room", tags)

    def test_explicit_character_tag_is_read_past_visual_persona_truncation(self):
        persona = _persona_with_explicit_tag_past_preview()
        self.assertEqual(extract_persona_character_tag(persona), r"cloudchaser \(star rail: origin\)")

    def test_deterministic_scene_tags_prepend_explicit_character_tag(self):
        persona = _persona_with_explicit_tag_past_preview()
        tags = build_deterministic_scene_tags(
            "傍晚在窗边安静看书的日常场景",
            include_character=True,
            persona=persona,
            role_profile={"gender": "女", "hair": "银灰色长发", "eyes": "蓝色眼睛"},
        )
        self.assertTrue(tags.startswith(r"cloudchaser \(star rail: origin\), 1girl, solo"), tags)
        self.assertLessEqual(len(tags), 600)

    async def test_scene_tag_passthrough_prepends_missing_explicit_character_tag(self):
        authored = await author_scene_image_prompt(
            app=None,
            port=_nai_port_stub(),
            context=None,
            scene_prompt="1girl, solo, reading book, warm lamp light, cozy room, window, evening, no text",
            include_character=True,
            persona=_persona_with_explicit_tag_past_preview(),
            role_profile={"gender": "女", "hair": "银灰色长发", "eyes": "蓝色眼睛"},
        )
        self.assertEqual(authored.strategy, "passthrough_tag")
        self.assertTrue(authored.prompt.startswith(r"cloudchaser \(star rail: origin\), 1girl, solo"), authored.prompt)
        self.assertIn("reading book", authored.prompt)

    def test_deterministic_daily_outfit_tags_prepend_explicit_character_tag(self):
        persona = _persona_with_explicit_tag_past_preview()
        material = _sample_explicit_tag_daily_outfit_material()
        # The 3,200-char preview alone has no tag; the pre-extracted field must supply it.
        self.assertEqual(extract_persona_character_tag(material["character"]["persona"]), "")
        material["character"]["character_tag"] = extract_persona_character_tag(persona)
        tags = build_deterministic_daily_outfit_tags(material)
        self.assertTrue(tags.startswith(r"cloudchaser \(star rail: origin\), 1girl, solo, full body"), tags)
        self.assertIn("light jacket", tags)
        self.assertIn("sunny day", tags)
        self.assertLessEqual(len(tags), 600)

        # Direct callers that pass the full persona without pre-extraction still get the tag.
        del material["character"]["character_tag"]
        material["character"]["persona"] = persona
        direct = build_deterministic_daily_outfit_tags(material)
        self.assertTrue(direct.startswith(r"cloudchaser \(star rail: origin\), 1girl, solo"), direct)

        # A role without an explicit tag keeps the original output order.
        plain = _sample_explicit_tag_daily_outfit_material()
        self.assertTrue(build_deterministic_daily_outfit_tags(plain).startswith("1girl, solo"))

    async def test_daily_outfit_fallback_keeps_explicit_tag_when_authoring_output_is_invalid(self):
        material = _sample_explicit_tag_daily_outfit_material()
        material["character"]["character_tag"] = extract_persona_character_tag(
            _persona_with_explicit_tag_past_preview(),
        )

        async def invalid_llm(**kwargs):
            return "一个银灰色长发女孩站在窗边，请画得温柔一些。"

        authored = await author_daily_outfit_prompt(
            app=None,
            port=_nai_port_stub(),
            context=None,
            material=material,
            fallback_instruction=DAILY_OUTFIT_PROMPT,
            author_llm=invalid_llm,
        )
        self.assertEqual(authored.strategy, "fallback_tag")
        self.assertTrue(authored.prompt.startswith(r"cloudchaser \(star rail: origin\), 1girl, solo"), authored.prompt)
        self.assertLessEqual(len(authored.prompt), 600)
        self.assertFalse(_CJK_RE.search(authored.prompt))


class NAIBackendSanitizerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.captured_requests = []

        async def _generate(owner, request):
            self.captured_requests.append(request)
            out = self.root / "out.png"
            out.write_bytes(image_bytes("blue"))
            return {"handled": True, "image_path": str(out)}

        self.api = NS(
            status=lambda: {"call_mode": "novelai", "prompt_format": "nai", "operations": ["generate", "edit"]},
            capability_status=lambda owner: {"available": True, "operations": ["generate", "edit"]},
            generate_for_companion=AsyncMock(side_effect=_generate),
        )
        self.ctx = NS(get_registered_star=lambda name: NS(activated=True, star_cls=NS(extension_api=self.api)))
        self.backend = NAIImageBackend(self.ctx, self.root / "nai")

    async def _noop_dispatch(self):
        return None

    def _inv(self, prompt: str):
        return ImageInvocation(
            "scope", "req", "inv", "origin", "generate", prompt,
            envelope={"nai_prompt": {"positive": prompt, "negative": ""}},
        )

    async def test_nai_backend_sanitizes_raw_daily_outfit_json_blob_and_logs_warning(self):
        polluted = DAILY_OUTFIT_PROMPT + "\n" + encode_prompt(_sample_daily_outfit_material())
        self.assertGreater(len(polluted), 2500)
        with self.assertLogs("astrbot_host.native_extensions.image_native.nai_backend", level="WARNING") as logs:
            await self.backend.execute(self._inv(polluted), (), self._noop_dispatch)
        sent = self.captured_requests[0]["prompt_text"]
        self.assertFalse(_CJK_RE.search(sent), f"NAI received CJK: {sent!r}")
        self.assertNotIn("{", sent)
        self.assertNotIn("}", sent)
        self.assertLessEqual(len(sent), 600)
        self.assertIn("silver hair", sent)
        self.assertIn("trench coat", sent)
        self.assertTrue(any("sanitized polluted NAI prompt" in line and "raw_json_blob" in line for line in logs.output))
        # Ensure raw persona content is never leaked into warning logs.
        self.assertFalse(any("行为准则" in line or "林晴" in line for line in logs.output))

    async def test_nai_backend_sanitizes_oversized_chinese_instruction_dump(self):
        oversized = "请生成一张角色全身穿搭图，注意不要出现文字和水印。" + ("根据日程天气和人物设定自由发挥细节。" * 120)
        self.assertGreater(len(oversized), 1800)
        with self.assertLogs("astrbot_host.native_extensions.image_native.nai_backend", level="WARNING") as logs:
            await self.backend.execute(self._inv(oversized), (), self._noop_dispatch)
        sent = self.captured_requests[0]["prompt_text"]
        self.assertFalse(_CJK_RE.search(sent))
        self.assertNotIn("{", sent)
        self.assertLessEqual(len(sent), 600)
        self.assertTrue(any("oversized_cjk_or_meta_dump" in line for line in logs.output))

    async def test_nai_backend_preserves_valid_nai_tags_and_short_prompts_unchanged(self):
        valid_weighted = "1girl, solo, {silver hair}, [[amber eyes]], 1.2::trench coat::, rainy day, no text"
        with self.assertNoLogs("astrbot_host.native_extensions.image_native.nai_backend", level="WARNING"):
            await self.backend.execute(self._inv(valid_weighted), (), self._noop_dispatch)
        self.assertEqual(self.captured_requests[-1]["prompt_text"], valid_weighted)

        short_zh = "银发女孩坐在窗边"
        with self.assertNoLogs("astrbot_host.native_extensions.image_native.nai_backend", level="WARNING"):
            await self.backend.execute(self._inv(short_zh), (), self._noop_dispatch)
        self.assertEqual(self.captured_requests[-1]["prompt_text"], short_zh)

    def test_truncated_json_blob_is_sanitized_without_leaking_braces_or_keys(self):
        truncated = (
            DAILY_OUTFIT_PROMPT + '\n{"date":"2026-11-18","character":{"name":"林晴",'
            '"persona":"<Appearance>1girl, black hair, green eyes</Appearance> 系统规则：禁止'
        )
        sanitized, reason = sanitize_polluted_nai_prompt(truncated)
        self.assertEqual(reason, "raw_json_blob")
        self.assertFalse(_CJK_RE.search(sanitized))
        self.assertNotIn("{", sanitized)
        self.assertNotIn("}", sanitized)
        self.assertNotIn('"date"', sanitized)
        self.assertIn("black hair", sanitized)
        self.assertIn("green eyes", sanitized)


class BackgroundImageNAIIntegrationTests(NativeImageFixture, HostFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.image_directory = self.root.parent / "image-native-nai-authoring"
        self.native_registry = self.create_image_port(self.image_directory, self.clock.now)
        self.package = self.native_registry.declarations()[0].descriptor.package
        self.capabilities = CapabilityRepository(self.runtime)
        self.capabilities.register_descriptor(self.package, registered_at=NOW).unwrap()
        self.capabilities.acquire(
            extension_id=self.package.extension_id,
            package_id=self.package.package_id,
            package_version=self.package.package_version,
            expected_revision=0,
            observed_at=NOW,
        ).unwrap()
        self.capabilities.set_role_enabled(
            extension_id=self.package.extension_id,
            role=self.window.role,
            bot_id=SCOPE.bot_id,
            enabled=True,
            expected_revision=0,
            observed_at=NOW,
        ).unwrap()
        for capability in self.package.capabilities:
            self.capabilities.set_authorization(
                extension_id=self.package.extension_id,
                capability_id=capability,
                subject=self.important.subject,
                scope=SCOPE,
                state=CapabilityAuthorizationState.ACTIVE,
                expected_revision=0,
                observed_at=self.clock.now(),
            ).unwrap()
        self.grant(self.important, SCOPE, "extension.tool.invoke")

    def _enable_nai_backend(self):
        self.nai_requests = []
        out_path = self.root.parent / "nai-authored.png"

        async def _generate(owner, request):
            self.nai_requests.append(request)
            out_path.write_bytes(image_bytes("red"))
            return {"handled": True, "image_path": str(out_path)}

        self.nai_api = NS(
            status=lambda: {"call_mode": "direct", "prompt_format": "nai"},
            capability_status=lambda owner: {"available": True, "operations": ["generate"]},
            generate_for_companion=AsyncMock(side_effect=_generate),
        )
        self.image_context.get_registered_star = lambda name: NS(
            activated=True, star_cls=NS(extension_api=self.nai_api),
        )
        self.image_owner.backend = OutputRoutingBackend(
            {"enabled": True, "backend": "nai", "operation_routes": {"generate": ["nai"], "edit": []}},
            self.root.parent / "nai-transport",
            context=self.image_context,
        )

    def _unbudgeted(self):
        return BudgetPolicy(*(Amount(100000, 100000) for _ in range(5)), enabled=False)

    async def test_daily_outfit_e2e_with_nai_and_image_prompt_authoring_route(self):
        from companion_v2.references.configuration import configuration_fields as reference_fields

        self._enable_nai_backend()
        self.profiles += (image_prompt_authoring_profile("primary", max_output_tokens=512),)
        self.registry = FieldRegistry(version="outfit-nai-llm", fields=configuration_fields(self.profiles))

        authoring_calls = []

        async def _model_behavior(envelope):
            authoring_calls.append(envelope)
            return ProviderResponse(
                "generated",
                ModelDraft(
                    json.dumps({
                        "prompt": (
                            "1girl, solo, full body, standing, looking at viewer, silver hair, "
                            "long wavy hair, ahoge, amber eyes, beige trench coat, knit cardigan, "
                            "navy pleated skirt, loafers, soft overcast daylight, gallery walkway, "
                            "calm smile, detailed clothing, clean composition, no text"
                        )
                    }),
                    (),
                ),
                Amount(120, 90),
                "authoring-rcpt",
            )

        self.model_behavior = _model_behavior
        host = await self.start(self.host(tool_port=self.native_registry, budget=self._unbudgeted()))
        app = host.application
        context = TaskContext(
            self.important,
            self.identity.resolve_role(SCOPE, observed_at=NOW).unwrap(),
            AudienceRef(SCOPE, (self.important.subject,)),
        )
        app.state_maintenance.bind(context, _bloated_chinese_persona())
        settings = app.reference_settings
        target, fields = settings.target(context), reference_fields()
        settings.owner.write(
            target,
            fields,
            changes={"photo.reference.daily_outfit_enabled": True},
            reset=(),
            expected_revision=settings.owner.read(target, fields).revision,
            observed_at=NOW,
        )

        # Confirm NativeExtensionRegistry detects NAI as tag-based.
        backend_info = self.native_registry.image_prompt_backend_info(context, operation="generate")
        self.assertTrue(backend_info["tag_based"])
        self.assertEqual(backend_info["backend"], "nai")

        app.daily_outfit.request(context)
        await self.until(lambda: not app.daily_outfit.workers)

        status = app.daily_outfit.status(context, at=NOW)
        self.assertEqual(status["state"], "succeeded", status)
        self.assertEqual(len(authoring_calls), 1)
        self.assertEqual(len(self.nai_requests), 1)
        sent_prompt = self.nai_requests[0]["prompt_text"]
        self.assertFalse(_CJK_RE.search(sent_prompt), f"CJK leaked to NAI: {sent_prompt!r}")
        self.assertNotIn("{", sent_prompt)
        self.assertNotIn("}", sent_prompt)
        self.assertIn("silver hair", sent_prompt)
        self.assertIn("beige trench coat", sent_prompt)
        self.assertNotIn("行为准则", sent_prompt)

    async def test_daily_outfit_e2e_with_nai_falls_back_cleanly_when_llm_fails(self):
        from companion_v2.references.configuration import configuration_fields as reference_fields

        self._enable_nai_backend()
        self.profiles += (image_prompt_authoring_profile("primary", max_output_tokens=512),)
        self.registry = FieldRegistry(version="outfit-nai-fallback", fields=configuration_fields(self.profiles))

        async def _broken_authoring(envelope):
            raise RuntimeError("authoring model unavailable")

        self.model_behavior = _broken_authoring
        host = await self.start(self.host(tool_port=self.native_registry, budget=self._unbudgeted()))
        app = host.application
        context = TaskContext(
            self.important,
            self.identity.resolve_role(SCOPE, observed_at=NOW).unwrap(),
            AudienceRef(SCOPE, (self.important.subject,)),
        )
        app.state_maintenance.bind(context, _bloated_chinese_persona())
        settings = app.reference_settings
        target, fields = settings.target(context), reference_fields()
        settings.owner.write(
            target,
            fields,
            changes={"photo.reference.daily_outfit_enabled": True},
            reset=(),
            expected_revision=settings.owner.read(target, fields).revision,
            observed_at=NOW,
        )

        app.daily_outfit.request(context)
        await self.until(lambda: not app.daily_outfit.workers)

        status = app.daily_outfit.status(context, at=NOW)
        self.assertEqual(status["state"], "succeeded", status)
        self.assertEqual(len(self.nai_requests), 1)
        sent_prompt = self.nai_requests[0]["prompt_text"]
        self.assertFalse(_CJK_RE.search(sent_prompt), f"CJK leaked to NAI fallback: {sent_prompt!r}")
        self.assertNotIn("{", sent_prompt)
        self.assertNotIn("}", sent_prompt)
        self.assertLessEqual(len(sent_prompt), 700)
        self.assertIn("silver hair", sent_prompt)
        self.assertIn("amber eyes", sent_prompt)

    async def test_daily_outfit_e2e_fallback_keeps_explicit_tag_past_persona_preview(self):
        from companion_v2.references.configuration import configuration_fields as reference_fields

        self._enable_nai_backend()
        self.profiles += (image_prompt_authoring_profile("primary", max_output_tokens=512),)
        self.registry = FieldRegistry(version="outfit-nai-explicit-tag-fallback", fields=configuration_fields(self.profiles))

        async def _broken_authoring(envelope):
            raise RuntimeError("authoring model unavailable")

        self.model_behavior = _broken_authoring
        host = await self.start(self.host(tool_port=self.native_registry, budget=self._unbudgeted()))
        app = host.application
        context = TaskContext(
            self.important,
            self.identity.resolve_role(SCOPE, observed_at=NOW).unwrap(),
            AudienceRef(SCOPE, (self.important.subject,)),
        )
        app.state_maintenance.bind(context, _persona_with_explicit_tag_past_preview())
        settings = app.reference_settings
        target, fields = settings.target(context), reference_fields()
        settings.owner.write(
            target,
            fields,
            changes={"photo.reference.daily_outfit_enabled": True},
            reset=(),
            expected_revision=settings.owner.read(target, fields).revision,
            observed_at=NOW,
        )

        app.daily_outfit.request(context)
        await self.until(lambda: not app.daily_outfit.workers)

        status = app.daily_outfit.status(context, at=NOW)
        self.assertEqual(status["state"], "succeeded", status)
        self.assertEqual(len(self.nai_requests), 1)
        sent_prompt = self.nai_requests[0]["prompt_text"]
        tag = r"cloudchaser \(star rail: origin\)"
        self.assertIn(tag, sent_prompt)
        self.assertLess(sent_prompt.index(tag), sent_prompt.index("1girl"))
        self.assertFalse(_CJK_RE.search(sent_prompt), f"CJK leaked to NAI fallback: {sent_prompt!r}")
        self.assertNotIn("{", sent_prompt)
        self.assertLessEqual(len(sent_prompt), 700)

    async def test_qzone_life_images_e2e_with_nai_sends_pure_english_tags(self):
        self._enable_nai_backend()
        host = await self.start(self.host(tool_port=self.native_registry, budget=self._unbudgeted()))
        app = host.application
        context = TaskContext(
            self.important,
            self.identity.resolve_role(SCOPE, observed_at=NOW).unwrap(),
            AudienceRef(SCOPE, (self.important.subject,)),
        )
        app.state_maintenance.bind(context, _bloated_chinese_persona())

        # Scenery-only QZone life image (include_character=False)
        img_scenery = await app.qzone_life_images.generate(
            context,
            "傍晚雨停后的安静老街，湿润石板路倒映暖黄色路灯",
            operation_key="qzone-nai-scenery-1",
            include_character=False,
        )
        self.assertIsNotNone(img_scenery)
        sent_scenery = self.nai_requests[0]["prompt_text"]
        self.assertFalse(_CJK_RE.search(sent_scenery), f"CJK leaked to NAI qzone scenery: {sent_scenery!r}")
        self.assertNotIn("{", sent_scenery)
        self.assertIn("no humans", sent_scenery)

        # Character QZone life image (include_character=True)
        img_char = await app.qzone_life_images.generate(
            context,
            "傍晚在公园散步，穿着浅蓝针织开衫",
            operation_key="qzone-nai-char-1",
            include_character=True,
        )
        self.assertIsNotNone(img_char)
        sent_char = self.nai_requests[1]["prompt_text"]
        self.assertFalse(_CJK_RE.search(sent_char), f"CJK leaked to NAI qzone character: {sent_char!r}")
        self.assertNotIn("{", sent_char)
        self.assertIn("silver hair", sent_char)
        self.assertNotIn("no humans", sent_char)

    async def test_proactive_images_diagnostic_on_nai_sends_pure_english_tags(self):
        self._enable_nai_backend()
        host = await self.start(self.host(tool_port=self.native_registry, budget=self._unbudgeted()))
        app = host.application
        context = TaskContext(
            self.important,
            self.identity.resolve_role(SCOPE, observed_at=NOW).unwrap(),
            AudienceRef(SCOPE, (self.important.subject,)),
        )
        captured_prompts = []

        async def _fake_generate_role_image(run, prompt, identity, *, invocation_id, call_id, on_dispatch=None):
            captured_prompts.append(prompt)
            if callable(on_dispatch):
                on_dispatch()
            return NS(
                state="succeeded",
                effect="committed",
                source=NS(reference=NS()),
                images=(NS(content=image_bytes("red"), descriptor=NS(mime_type="image/png", content_hash="0" * 64, width=8, height=8, byte_count=64)),),
            )

        proactive_images = ProactiveImages(self.runtime)
        proactive_images.quota = NS(
            admit_proactive_message=lambda *a, **k: None,
            reserve_proactive_message=lambda *a, **k: "slot",
            release_proactive_message=lambda *a, **k: None,
        )
        proactive_images.port = NS(
            application=app,
            role_image_route=lambda ctx: True,
            image_prompt_backend_info=self.native_registry.image_prompt_backend_info,
            generate_role_image=AsyncMock(side_effect=_fake_generate_role_image),
        )
        fake_run = NS(
            task=NS(spec=NS(context=context)),
            supervisor=NS(now=lambda: NOW),
            validate=lambda: None,
            begin_effect=lambda: None,
        )
        # Note: store_image / image_manifest are exercised downstream; assert the prompt handed to generate_role_image.
        await proactive_images.generate(fake_run, "contact-diag-1", DIAGNOSTIC_PROMPT, "hash-1", diagnostic=True)
        self.assertEqual(len(captured_prompts), 1)
        self.assertFalse(_CJK_RE.search(captured_prompts[0]), f"CJK leaked from proactive image: {captured_prompts[0]!r}")
        self.assertNotIn("{", captured_prompts[0])
        self.assertIn("no humans", captured_prompts[0])
        self.assertIn("still life", captured_prompts[0])


class ComfyUIProactiveAndSafetyHardeningTests(unittest.IsolatedAsyncioTestCase):
    """Dedicated tests for ComfyUI tag-vs-natural proactive authoring, pure-scene fixed-prompt guard,
    embedded snapshot append warnings, and cross-backend NAI weight syntax diagnostics.
    """

    @staticmethod
    def _make_comfy_workflow(*, ckpt_name="anima-turbo.safetensors", positive_text="",
                             class_type="CheckpointLoaderSimple", input_key="ckpt_name",
                             extra_nodes=None):
        wf = {
            "1": {"class_type": class_type, "inputs": {input_key: ckpt_name}},
            "2": {"class_type": "CLIPTextEncode", "inputs": {"text": positive_text, "clip": ["1", 1]}},
            "3": {"class_type": "CLIPTextEncode", "inputs": {"text": "lowres, watermark", "clip": ["1", 1]}},
            "4": {"class_type": "KSampler", "inputs": {
                "model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0], "seed": 42,
            }},
            "5": {"class_type": "SaveImage", "inputs": {"images": ["4", 0]}},
        }
        if extra_nodes:
            wf.update(extra_nodes)
        return wf

    async def test_comfyui_tag_vs_natural_checkpoints_and_proactive_pure_scene_guard(self):
        from companion_v2.conversation.media.output_settings import DEFAULTS as OUTPUT_DEFAULTS, apply_prompts
        from companion_v2.references.prompt_authoring import _profile_from_output_configuration

        # 1. Tag-based ComfyUI checkpoints (ANIMA, Illustrious, NoobAI, Pony, SDXL) classify as tag mode.
        for ckpt in (
            "anima_turbo_v1.safetensors",
            "illustrious-xl-v2.safetensors",
            "noobai-xl-eps.safetensors",
            "ponyDiffusionV6XL.safetensors",
            "sdxl_base_1.0.safetensors",
        ):
            wf = self._make_comfy_workflow(ckpt_name=ckpt)
            cfg = {
                "settings": {
                    "backend": "comfyui",
                    "operation_routes": {"generate": ["comfyui"], "edit": []},
                    "comfyui": {
                        "base_url": "http://127.0.0.1:8188",
                        "workflows": {
                            "generate": {
                                "workflow": wf,
                                "mapping": {"fields": {"positive_prompt": {
                                    "node_id": "2", "input_name": "text", "kind": "prompt", "mode": "replace",
                                }}, "output_node": "5"},
                            }
                        },
                    },
                }
            }
            profile = _profile_from_output_configuration(cfg, operation="generate")
            self.assertIsNotNone(profile, ckpt)
            self.assertTrue(profile.is_tag_based, f"Expected tag mode for ComfyUI checkpoint {ckpt}")
            self.assertEqual(profile.backend, "comfyui")

        # 2. Natural-language ComfyUI checkpoints (Flux, Qwen-Image) stay natural mode even when mapping omits format.
        for ckpt, loader, key in (
            ("moss_image.safetensors", "UNETLoader", "unet_name"),
            ("flux1-dev.safetensors", "UNETLoader", "unet_name"),
            ("qwen-image-v1.safetensors", "UNETLoader", "unet_name"),
        ):
            wf = self._make_comfy_workflow(ckpt_name=ckpt, class_type=loader, input_key=key)
            cfg = {
                "settings": {
                    "backend": "comfyui",
                    "operation_routes": {"generate": ["comfyui"], "edit": []},
                    "comfyui": {
                        "base_url": "http://127.0.0.1:8188",
                        "workflows": {
                            "generate": {
                                "workflow": wf,
                                "mapping": {"fields": {"positive_prompt": {
                                    "node_id": "2", "input_name": "text", "kind": "prompt", "mode": "replace",
                                }}, "output_node": "5"},
                            }
                        },
                    },
                }
            }
            profile = _profile_from_output_configuration(cfg, operation="generate")
            self.assertIsNotNone(profile, ckpt)
            self.assertFalse(profile.is_tag_based, f"Expected natural mode for ComfyUI checkpoint {ckpt}")
            self.assertEqual(profile.mode, "natural")
            self.assertEqual(profile.backend, "comfyui")

        # 3. With no authoring model, a tag-based checkpoint needs concrete scene tags.
        # It must forward only English tags with no humans and subject_mode='scene_only',
        # AND apply_prompts() NEVER forces character text2img_fixed_prompt!
        scene_cn = "夜晚的小房间一角，桌上斜放着画板与铅笔，台灯发出暖光，窗外有夜色"
        tag_calls = []

        async def _fake_comfy_gen(run, prompt, identity, *, invocation_id, call_id,
                                  on_dispatch=None, subject_mode=None):
            tag_calls.append({"prompt": prompt, "subject_mode": subject_mode})
            if callable(on_dispatch):
                on_dispatch()
            return NS(state="failed", effect="not_committed", images=(), error_code="mock")

        fake_context = NS(key="ctx-comfy-proactive")
        fake_run = NS(
            task=NS(spec=NS(context=fake_context)),
            supervisor=NS(now=lambda: NOW),
            validate=lambda: None,
            begin_effect=lambda: None,
        )
        from contextlib import nullcontext
        proactive_tag = ProactiveImages(NS(transaction=nullcontext))
        proactive_tag.check = lambda *a, **k: 1
        proactive_tag.quota = NS(
            admit_proactive_message=lambda *a, **k: None,
            reserve_proactive_message=lambda *a, **k: "slot",
            release_proactive_message=lambda *a, **k: None,
        )
        proactive_tag.port = NS(
            application=None,
            role_image_route=lambda ctx: True,
            image_prompt_backend_info=lambda ctx, operation="generate": {
                "mode": "tag", "backend": "comfyui", "prompt_format": "traditional", "tag_based": True,
            },
            generate_role_image=_fake_comfy_gen,
        )
        skipped, _ = await proactive_tag.generate(
            fake_run, "contact-no-tags", scene_cn, "h-no-tags", diagnostic=False, visual_worthy=True
        )
        self.assertEqual(skipped["code"], "proactive_image_no_visual_subject")
        self.assertEqual(tag_calls, [])
        tagged_scene = scene_cn + ", desk, drawing board, pencil, warm light"
        await proactive_tag.generate(
            fake_run, "contact-comfy-tag", tagged_scene, "h-tag", diagnostic=False, visual_worthy=True
        )
        self.assertEqual(len(tag_calls), 1)
        sent_tag = tag_calls[0]["prompt"]
        self.assertFalse(_CJK_RE.search(sent_tag), f"Chinese leaked to ComfyUI ANIMA: {sent_tag!r}")
        self.assertIn("no humans", sent_tag)
        self.assertEqual(tag_calls[0]["subject_mode"], "scene_only")

        # Verify apply_prompts() never forces character text2img_fixed_prompt on pure room/still-life scene.
        role_prefs = {
            **OUTPUT_DEFAULTS,
            "prompt_format": "traditional",
            "style": "custom",
            "style_prompt": "",
            "text2img_fixed_prompt": "1girl, pink hair, leaning against wall, signature character",
            "apply_fixed_prompt_only_for_character": True,
        }
        applied_pure = apply_prompts(
            {"prompt": sent_tag, "subject_mode": tag_calls[0]["subject_mode"]},
            "image.generate",
            role_prefs,
        )
        self.assertNotIn("pink hair", applied_pure["prompt"])
        self.assertNotIn("leaning against wall", applied_pure["prompt"])
        self.assertIn("no humans", applied_pure["prompt"])

        # Even if subject_mode were omitted, `no humans` alone still prevents text2img_fixed_prompt injection.
        applied_no_humans_only = apply_prompts({"prompt": sent_tag}, "image.generate", role_prefs)
        self.assertNotIn("pink hair", applied_no_humans_only["prompt"])

        # 4. ProactiveImages.generate() on Flux/Qwen-Image keeps natural language intact while STILL
        # marking pure room/still-life scenes as `subject_mode='scene_only'`.
        natural_calls = []

        async def _fake_flux_gen(run, prompt, identity, *, invocation_id, call_id,
                                 on_dispatch=None, subject_mode=None):
            natural_calls.append({"prompt": prompt, "subject_mode": subject_mode})
            if callable(on_dispatch):
                on_dispatch()
            return NS(state="failed", effect="not_committed", images=(), error_code="mock")

        proactive_nat = ProactiveImages(NS(transaction=nullcontext))
        proactive_nat.check = lambda *a, **k: 1
        proactive_nat.quota = proactive_tag.quota
        proactive_nat.port = NS(
            application=None,
            role_image_route=lambda ctx: True,
            image_prompt_backend_info=lambda ctx, operation="generate": {
                "mode": "natural", "backend": "comfyui", "prompt_format": "natural", "tag_based": False,
            },
            generate_role_image=_fake_flux_gen,
        )
        await proactive_nat.generate(
            fake_run, "contact-comfy-flux", scene_cn, "h-flux", diagnostic=False, visual_worthy=True
        )
        self.assertEqual(len(natural_calls), 1)
        self.assertEqual(natural_calls[0]["prompt"], scene_cn)
        self.assertEqual(natural_calls[0]["subject_mode"], "scene_only")
        applied_flux = apply_prompts(
            {"prompt": natural_calls[0]["prompt"], "subject_mode": natural_calls[0]["subject_mode"]},
            "image.generate",
            {**role_prefs, "prompt_format": "natural"},
        )
        self.assertNotIn("pink hair", applied_flux["prompt"])
        self.assertIn("画板与铅笔", applied_flux["prompt"])

    def test_comfyui_embedded_snapshot_append_warnings_surfaced(self):
        from astrbot_host.native_extensions.image_native.comfyui_service import ComfyUIService
        from astrbot_host.native_extensions.image_native.comfyui_workflows import (
            append_prompt_warnings,
            infer_mapping,
        )

        stale_artist_text = "0.65::artist:sample_a::, 1.2::artist:sample_b::, masterpiece"
        wf = self._make_comfy_workflow(positive_text=stale_artist_text)
        inferred = infer_mapping(wf)
        self.assertEqual(inferred["fields"]["positive_prompt"]["mode"], "append")
        self.assertTrue(any("append" in w and "positive_prompt" in w for w in inferred["warnings"]))
        self.assertTrue(any("sample_a" in w for w in inferred["warnings"]))
        pos_append = [item for item in inferred["append_warnings"] if item["slot"] == "positive_prompt"]
        self.assertEqual(len(pos_append), 1)
        self.assertTrue(pos_append[0]["has_nai_weight_syntax"])
        self.assertIn("0.65::artist:sample_a::", pos_append[0]["nai_weight_samples"])

        with TemporaryDirectory(prefix="comfy-append-warn-") as tmp:
            svc = ComfyUIService(
                {
                    "base_url": "http://127.0.0.1:8188",
                    "workflows": [{"name": "anima_plain.json", "workflow": wf}],
                },
                Path(tmp),
            )
            inspection = svc.inspect_workflow("anima_plain.json")
            self.assertTrue(any("append" in msg and "2.text" in msg for msg in inspection["warnings"]))
            self.assertTrue(any(item["slot"] == "positive_prompt" for item in inspection["append_warnings"]))

            validated = svc.validate_mapping("anima_plain.json", inferred, save=False)
            self.assertTrue(validated["ok"])
            self.assertTrue(any("append" in msg for msg in validated["warnings"]))

            # Switching mode to "replace" eliminates the positive_prompt append warning.
            replaced = {
                "output_node": inferred["output_node"],
                "fields": {
                    **inferred["fields"],
                    "positive_prompt": {**inferred["fields"]["positive_prompt"], "mode": "replace"},
                },
            }
            self.assertEqual(
                [item for item in append_prompt_warnings(wf, replaced) if not item["is_negative"]],
                [],
            )

    def test_cross_backend_nai_weight_guard_in_diagnostics_and_prompt_capture(self):
        from astrbot_host.native_extensions.image_prompt_capture import (
            capture_turn,
            detail,
            listing,
            settings as capture_settings,
            write_submission,
        )
        from companion_v2.references.prompt_authoring import (
            detect_cross_backend_nai_weight_warnings,
            find_nai_weight_expressions,
        )

        sample_style = "0.65::artist:alpha_one::, 1.2::artist:beta two::, 0.7::artist:gamma, artist:delta::"
        found = find_nai_weight_expressions(sample_style)
        self.assertEqual(len(found), 3)
        self.assertIn("0.65::artist:alpha_one::", found)
        self.assertIn("1.2::artist:beta two::", found)
        self.assertIn("0.7::artist:gamma, artist:delta::", found)
        # Standard ComfyUI weight syntax, plain Danbooru tags, URLs, and clocks must NOT false-positive.
        self.assertEqual(find_nai_weight_expressions("(masterpiece:1.2), artist:plain_tag, 12:30:00"), [])

        prefs = {
            "style_prompt": sample_style,
            "text2img_fixed_prompt": "1.5::detailed lighting::, clean composition",
        }
        comfy_warns = detect_cross_backend_nai_weight_warnings(prefs, backend="comfyui", prompt_format="traditional")
        self.assertEqual({w["field"] for w in comfy_warns}, {"style_prompt", "text2img_fixed_prompt"})
        # Valid NAI workflows produce ZERO warnings.
        self.assertEqual(detect_cross_backend_nai_weight_warnings(prefs, backend="nai", prompt_format="nai"), [])

        with TemporaryDirectory(prefix="nai-weight-capture-") as tmp:
            root = Path(tmp)
            scope = "role-cross-backend-scope"
            capture_settings(root, scope, True)

            # Non-NAI ComfyUI capture flags style_prompt, text2img_fixed_prompt, and workflow_text_inputs.
            with capture_turn(
                root, scope, "call-comfy-1", "no humans, cozy desk", "lowres", "generate", {},
                prompt_sources={
                    "style_prompt": sample_style,
                    "text2img_fixed_prompt": "1.5::clean_lines::",
                    "prompt_format": "traditional",
                },
            ):
                write_submission(
                    "comfyui",
                    {"workflow_text_inputs": {"2": {"text": sample_style + ", no humans, cozy desk"}}},
                    boundary="prompt_workflow",
                )

            # Valid NAI capture records ZERO NAI-weight warnings.
            with capture_turn(
                root, scope, "call-nai-1", "1girl, solo", "lowres", "generate", {},
                prompt_sources={
                    "style_prompt": sample_style,
                    "text2img_fixed_prompt": "1.5::clean_lines::",
                    "prompt_format": "nai",
                },
            ):
                write_submission(
                    "nai",
                    {"positive": "1.2::artist:alpha_one::, 1girl, solo", "negative": "lowres"},
                    boundary="provider_request",
                )

            listed = listing(root, scope)["items"]
            by_inv = {item["invocation_id"]: item for item in listed}
            self.assertGreaterEqual(by_inv["call-comfy-1"]["warning_count"], 2)
            self.assertEqual(by_inv["call-nai-1"]["warning_count"], 0)

            comfy_detail = detail(root, scope, by_inv["call-comfy-1"]["id"])
            self.assertTrue(any(w["code"] == "nai_weight_syntax_on_non_nai_backend" for w in comfy_detail["warnings"]))
            nai_detail = detail(root, scope, by_inv["call-nai-1"]["id"])
            self.assertEqual(nai_detail.get("warnings", []), [])


if __name__ == "__main__":
    unittest.main()
