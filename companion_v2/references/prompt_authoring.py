"""Backend-aware prompt authoring for background image generation tasks.

Tag-based diffusion backends (NovelAI, Stable Diffusion WebUI, ComfyUI) expect
concise, comma-separated English Danbooru tags rather than raw Chinese JSON
payloads or multi-thousand-character persona documents. Natural-language
backends (OpenAI, Gemini, Flux, etc.) benefit from concise visual prompts free
of raw system-rule noise.

This module provides a shared three-layer authoring pipeline:
  1. Backend format detection (tag-based vs natural-language).
  2. Structured <Appearance> and visual-profile tag extraction + optional
     background LLM synthesis via the ``image.prompt_authoring`` model route.
  3. Zero-token deterministic fallback that never dumps raw JSON blobs or
     long Chinese instruction payloads into tag-based image backends.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
import inspect
import json
import logging
import re
from types import SimpleNamespace
from typing import Any

from companion_v2.conversation.foreground import (
    BackgroundPromptTrigger,
    PromptMaterial,
    PromptRequest,
    SealedForegroundContext,
)
from companion_v2.conversation.media.output_settings import (
    NON_CHARACTER_PROMPT_RE as _NON_CHARACTER_SCENE_RE,
    SELFIE_OR_ROLE_RE as _SELFIE_SCENE_RE,
)
from companion_v2.execution.models import TaskError, encode_prompt
from companion_v2.model_gateway.models import ModelEnvelope
from companion_v2.role_work.soul_compiled_card import SoulCompiledCard, coerce_soul_compiled_card

try:
    from companion_v2.model_gateway.image_prompt_profile import KIND as PROMPT_AUTHORING_KIND
except ImportError:
    PROMPT_AUTHORING_KIND = "image.prompt_authoring"

logger = logging.getLogger(__name__)

TAG_BASED_BACKENDS = frozenset({"nai", "nai_image", "novelai", "sd", "sd_webui", "comfy", "comfyui"})
NATURAL_ONLINE_PLATFORMS = frozenset({
    "openai", "openrouter", "gemini", "xai", "minimax", "bailian", "doubao", "agnes", "sensenova",
})
NATURAL_MODEL_HINTS = (
    "gpt-image", "chatgpt-image", "dall-e", "dalle", "gemini", "imagen",
    "flux", "grok-imagine", "seedream", "doubao", "wanx", "qwen-image", "minimax",
)
TAG_MODEL_HINTS = (
    "nai", "novelai", "anima", "sdxl", "sd15", "sd-1", "stable-diffusion", "pony",
    "illustrious", "noobai", "animagine", "comfy",
)
_COMFY_TAG_MODEL_HINTS = (
    "anima", "illustrious", "noobai", "pony", "sdxl", "sd15", "sd-1",
    "animagine", "wai", "nai", "novelai", "kohaku", "hassaku", "counterfeit",
)
_COMFY_NATURAL_MODEL_HINTS = (
    "flux", "qwen-image", "qwen_image", "qwenimage", "hidream", "sd3",
    "auraflow", "lumina", "kolors", "hunyuan", "chroma", "z-image", "z_image",
    "moss_image", "moss-image", "mossimage",
)
_COMFY_NATURAL_NODE_CLASSES = frozenset({
    "EmptyFlux2LatentImage", "FluxGuidance", "ModelSamplingFlux",
    "CLIPTextEncodeFlux", "CLIPTextEncodeQwenImage",
})
_COMFY_TAG_NODE_CLASSES = frozenset({
    "AnimaPromptPlusClipEncode",
})
NAI_WEIGHT_SYNTAX_RE = re.compile(r"(?<!\w)-?\d+(?:\.\d+)?::(?:(?!::)[^\r\n])+::")
_INJECTED_HOST_SUFFIX_RE = re.compile(
    r"\n\n(?:用户原话（最高优先）：|从属于原请求的可选画面细节：|当前拍摄时段（|当前角色地点天气（)",
)

MAX_TAG_COUNT = 55
MIN_LLM_TAG_COUNT = 5
MAX_LLM_TAG_PROMPT_CHARS = 900
MAX_FALLBACK_TAG_PROMPT_CHARS = 600
MAX_NATURAL_LLM_PROMPT_CHARS = 900
MAX_VISUAL_PERSONA_CHARS = 480
DEFAULT_LLM_MAX_OUTPUT_TOKENS = 512
DEFAULT_LLM_TIMEOUT_SECONDS = 20.0

_CJK_CHAR_RE = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]")
_RAW_JSON_OBJECT_RE = re.compile(r'\{\s*"[^"\r\n]{1,64}"\s*:')
_CODE_FENCE_RE = re.compile(r"\A```[A-Za-z0-9_+.-]*[ \t]*\r?\n?(.*?)\r?\n?```[ \t]*\Z", re.S)
_LABEL_PREFIX_RE = re.compile(
    r"^(?:positive(?:\s+prompt)?|prompt|tags?|danbooru\s+tags?|output|result)\s*[:：]\s*",
    re.IGNORECASE,
)
_APPEARANCE_XML_RE = re.compile(
    r"<(appearance|visual|visual_tags|character_tags|char_tags|nai_tags|prompt_tags|image_tags)\b[^>]*>"
    r"(.*?)</\1>",
    re.IGNORECASE | re.DOTALL,
)
_APPEARANCE_BRACKET_RE = re.compile(
    r"(?im)^\s*\[(?:appearance|visual|visual[_\s-]*tags|character[_\s-]*tags|nai[_\s-]*tags|"
    r"外貌(?:设定|特征|标签)?|外观(?:设定|特征|标签)?|形象(?:设定|标签)?|画图标签|生图标签|nai标签)\]\s*$"
    r"([\s\S]{1,1200}?)(?=^\s*(?:\[[^\]]+\]|#+\s|</)|\Z)",
)
_APPEARANCE_LINE_RE = re.compile(
    r"(?im)^\s*(?:[-*•]\s*)?(?:appearance|visual(?:\s+tags)?|character\s+tags|nai\s+tags|"
    r"外貌(?:特征|设定|标签)?|外观(?:特征|设定|标签)?|形象(?:特征|标签)?|画图标签|生图标签|nai标签|"
    r"发型|发色|瞳色|穿着|穿搭|衣着)\s*[:：]\s*(.+?)\s*$",
)
_SAFE_ENGLISH_TAG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _\-()/.:'+#]{0,58}$")
_LONG_DIGIT_RE = re.compile(r"\b\d{5,}\b")
_URL_OR_SECRET_RE = re.compile(r"(?:https?://|www\.|@|sk-[A-Za-z0-9]|pst-[A-Za-z0-9])", re.IGNORECASE)
_TAG_META_NOISE_RE = re.compile(
    r"\b(?:json|persona|system\s+prompt|assistant|instruction|outfit_prompt|wardrobe|"
    r"agenda|role_location|temperature_c|wind_kph|local_date|suggested_garment|"
    r"material|character_source|prompt_text|output\s+only|do\s+not|treat\s+the\s+material|"
    r"create\s+one\s+image|newly\s+designed\s+outfit|visual\s+reference|recognizable\s+facial|"
    r"collage\s+panels|free\s+of\s+text|cohesive\s+outfit)\b",
    re.IGNORECASE,
)
_PERSONA_SYSTEM_NOISE_RE = re.compile(
    r"(?:system\s*prompt|输出格式|回复风格|回复要求|禁止|绝对不要|不得|必须遵守|工具调用|"
    r"不要暴露|你是\s*ai|人工智能|大模型|语言模型|json|markdown|提示词|规则如下|注意事项|"
    r"扮演要求|对话原则|行为准则|字数限制|分段发送|不要使用|严禁)",
    re.IGNORECASE,
)
_PERSONA_VISUAL_CUE_RE = re.compile(
    r"(?:发|瞳|眼|眸|肤|身高|体型|身材|脸|眉|唇|耳|尾|角|翼|穿|衣|裙|裤|鞋|帽|袜|"
    r"饰|眼镜|发卡|蝴蝶结|丸子头|双马尾|马尾|刘海|短发|长发|齐肩|卷发|直发|外观|外貌|形象|造型|穿搭|"
    r"hair|eyes?|skin|tall|petite|slender|wear|dress|skirt|coat|jacket|shirt|sweater|glasses|"
    r"1girl|1boy|ears|tail|ribbon|uniform|casual)",
    re.IGNORECASE,
)
_CHARACTER_HINT_RE = re.compile(
    r"(?:自拍|合照|本人|自己|穿着|穿搭|散步|看书|读书|喝茶|喝咖啡|伸懒腰|微笑|回头|站在|坐在|趴在|"
    r"selfie|portrait|1girl|1boy|wearing|smiling|holding|standing|sitting|walking)",
    re.IGNORECASE,
)
_MALE_GENDER_RE = re.compile(r"\b(?:1boy|male|man|boy)\b|男性|少年|男生|青年男子|男主", re.IGNORECASE)
_FEMALE_GENDER_RE = re.compile(r"\b(?:1girl|female|woman|girl)\b|女性|少女|女生|女孩|女主", re.IGNORECASE)

# Structured English-only scene/room fallback tags (sourced from schedule
# room_category / outing_kind enums instead of Chinese translation lexicons).
_ROOM_CATEGORY_SCENE_TAGS: dict[str, str] = {
    "bedroom": "cozy bedroom interior",
    "study": "quiet study room, wooden desk",
    "living": "warm living room interior",
    "kitchen": "warm home kitchen interior",
    "balcony": "sunlit balcony, soft window light",
    "studio": "creative studio interior",
    "music": "music room, piano, warm lighting",
    "cafe": "cozy cafe interior, window light",
    "outdoor": "peaceful outdoor walkway, natural daylight",
    "transit": "commute scene, city transit",
}
_OUTING_KIND_SCENE_TAGS: dict[str, str] = {
    "stay_in": "cozy indoor room",
    "walk": "casual stroll outdoors, dappled light",
    "cafe": "cozy cafe interior, cup of coffee",
    "dining": "warm casual restaurant",
    "travel": "scenic travel background",
    "social": "bright city street",
}


@dataclass(frozen=True)
class ImageBackendProfile:
    """Resolved prompt-authoring mode for the active image route."""

    mode: str  # "tag" or "natural"
    backend: str = "unknown"
    prompt_format: str = ""

    @property
    def is_tag_based(self) -> bool:
        return self.mode == "tag"


@dataclass(frozen=True)
class AuthoredPrompt:
    """Result of background prompt authoring."""

    prompt: str
    mode: str  # "tag" or "natural"
    backend: str
    strategy: str  # "llm_tag", "fallback_tag", "passthrough_tag", "llm_natural", "compact_natural", "passthrough_natural"


def _clean_text(value: Any, *, max_chars: int = 4000) -> str:
    if not isinstance(value, str):
        return ""
    return value.replace("\x00", "").strip()[:max_chars]


def _cjk_count(text: str) -> int:
    return len(_CJK_CHAR_RE.findall(text or ""))


def _has_cjk(text: str) -> bool:
    return bool(_CJK_CHAR_RE.search(text or ""))


def _looks_like_raw_json_blob(text: str) -> bool:
    if not isinstance(text, str) or not text:
        return False
    return bool(_RAW_JSON_OBJECT_RE.search(text))


def _dedupe_tags(tags: list[str] | tuple[str, ...]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for raw in tags:
        cleaned = " ".join(str(raw or "").strip().strip(".,;:!?\"'`").split())
        if not cleaned:
            continue
        key = cleaned.casefold()
        if key in seen:
            continue
        seen.add(key)
        result.append(cleaned)
    return result


def _is_valid_english_tag(segment: str) -> bool:
    cleaned = " ".join(str(segment or "").strip().strip(".,;:!?\"'`").split())
    if not cleaned or len(cleaned) > 58:
        return False
    if _has_cjk(cleaned):
        return False
    if any(ch in cleaned for ch in ("{", "}", "[", "]", "\n", "\r", "\t", "\\", '"')):
        return False
    if _URL_OR_SECRET_RE.search(cleaned) or _LONG_DIGIT_RE.search(cleaned):
        return False
    if _TAG_META_NOISE_RE.search(cleaned):
        return False
    if not _SAFE_ENGLISH_TAG_RE.match(cleaned):
        return False
    # Reject full prose sentences masquerading as a tag.
    words = cleaned.split()
    if len(words) > 7:
        return False
    return True


def _split_tag_candidates(text: str) -> list[str]:
    if not isinstance(text, str) or not text.strip():
        return []
    parts = re.split(r"[,，;；\n|]+", text)
    return [part.strip() for part in parts if part and part.strip()]


def _structured_scene_tags_from_agenda(agenda: list | tuple) -> list[str]:
    tags: list[str] = []
    for item in agenda[:6]:
        if not isinstance(item, Mapping):
            continue
        room = str(item.get("room_category") or "").strip().lower()
        outing = str(item.get("outing_kind") or "").strip().lower()
        if room in _ROOM_CATEGORY_SCENE_TAGS:
            tags.extend(part.strip() for part in _ROOM_CATEGORY_SCENE_TAGS[room].split(",") if part.strip())
        if outing in _OUTING_KIND_SCENE_TAGS:
            tags.extend(part.strip() for part in _OUTING_KIND_SCENE_TAGS[outing].split(",") if part.strip())
    return _dedupe_tags(tags)


def extract_appearance_tags(
    persona: str = "",
    role_profile: Mapping[str, Any] | None = None,
    *,
    soul_card: SoulCompiledCard | Mapping[str, Any] | None = None,
    max_tags: int = 24,
) -> list[str]:
    """Extract clean English Danbooru appearance tags from ``SoulCompiledCard``, persona, and profile.

    Prefers pre-compiled ``SoulCompiledCard.appearance_tags_en`` (SHA-256 cached)
    and explicit English tag blocks (``<Appearance>``, ``[appearance]``, labeled
    English tag lines, ``role_profile.appearance_tags_en``) without running large
    Chinese translation dictionaries.
    """
    extracted: list[str] = []
    bounded_persona = _clean_text(persona, max_chars=4000)

    def _consume_english_tags(raw: Any) -> None:
        if isinstance(raw, (list, tuple)):
            for item in raw:
                if isinstance(item, str):
                    normalized = item.replace("_", " ").strip()
                    if _is_valid_english_tag(normalized):
                        extracted.append(normalized)
            return
        if not isinstance(raw, str) or not raw:
            return
        for part in _split_tag_candidates(raw):
            normalized = part.replace("_", " ").strip()
            if _is_valid_english_tag(normalized):
                extracted.append(normalized)

    # 0. Pre-compiled SoulCompiledCard English appearance tags (authoritative, 0ms cached).
    card = coerce_soul_compiled_card(soul_card) if soul_card is not None else None
    if card is None and isinstance(role_profile, Mapping) and role_profile.get("soul_compiled_card") is not None:
        card = coerce_soul_compiled_card(role_profile.get("soul_compiled_card"))
    if card is not None and card.appearance_tags_en:
        _consume_english_tags(card.appearance_tags_en)

    # 1. Explicit XML-like visual blocks: <Appearance>...</Appearance>, <Visual>...</Visual>, etc.
    for match in _APPEARANCE_XML_RE.finditer(bounded_persona):
        _consume_english_tags(match.group(2))

    # 2. Explicit bracket sections: [appearance] ... / [外貌标签] ...
    for match in _APPEARANCE_BRACKET_RE.finditer(bounded_persona):
        _consume_english_tags(match.group(1))

    # 3. Labeled single lines: Appearance: ... / 外貌标签：... / 发型：... / 瞳色：...
    for match in _APPEARANCE_LINE_RE.finditer(bounded_persona):
        _consume_english_tags(match.group(1))

    # 4. Standalone pure-English Danbooru tag lines already present in persona
    for line in bounded_persona.splitlines()[:120]:
        stripped = line.strip().lstrip("-*• ").strip()
        if not stripped or len(stripped) > 400 or _has_cjk(stripped) or _looks_like_raw_json_blob(stripped):
            continue
        if stripped.startswith(("<", "[", "{", "#")):
            continue
        candidates = _split_tag_candidates(stripped)
        if len(candidates) >= 3:
            valid = [c.replace("_", " ").strip() for c in candidates if _is_valid_english_tag(c.replace("_", " "))]
            if len(valid) >= 3 and len(valid) >= len(candidates) * 0.7:
                extracted.extend(valid)

    # 5. Structured role.profile visual fields
    if isinstance(role_profile, Mapping):
        if role_profile.get("appearance_tags_en"):
            _consume_english_tags(role_profile.get("appearance_tags_en"))
        for field_name in ("appearance_points", "hair", "eyes", "appearance", "species"):
            raw_val = role_profile.get(field_name)
            if isinstance(raw_val, str) and raw_val.strip():
                _consume_english_tags(raw_val[:600])

    return _dedupe_tags(extracted)[:max_tags]


_PERSONA_CHARACTER_TAG_RE = re.compile(
    r"角色\s*[Tt][Aa][Gg]\s*[：:]?\s*[「『\"']([^」』\"'\n]{1,120})[」』\"']"
)


def extract_persona_character_tag(persona: str, *, max_chars: int = 24000) -> str:
    """读取 persona 里显式写出的「角色 tag「...」」整句（不按 4000 字截断）。"""
    if not isinstance(persona, str) or not persona:
        return ""
    match = _PERSONA_CHARACTER_TAG_RE.search(persona[:max_chars])
    if not match:
        return ""
    tag = " ".join(match.group(1).split())[:120]
    return tag.replace("\\\\", "\\")


def compact_visual_persona(persona: str, *, max_chars: int = MAX_VISUAL_PERSONA_CHARS) -> str:
    """Strip bloated system/chat rules from persona, keeping only concise visual cues."""
    cleaned = _clean_text(persona, max_chars=4000)
    if not cleaned:
        return ""
    if len(cleaned) <= 240 and not _PERSONA_SYSTEM_NOISE_RE.search(cleaned) and not _looks_like_raw_json_blob(cleaned):
        return cleaned

    kept_parts: list[str] = []
    # Keep explicit <Appearance> / [appearance] blocks first.
    for match in _APPEARANCE_XML_RE.finditer(cleaned):
        snippet = " ".join(match.group(2).split())
        if snippet:
            kept_parts.append(snippet)
    for match in _APPEARANCE_BRACKET_RE.finditer(cleaned):
        snippet = " ".join(match.group(1).split())
        if snippet:
            kept_parts.append(snippet)

    # Keep visual/appearance lines while dropping system-rule / chat-policy noise.
    for line in cleaned.splitlines()[:160]:
        stripped = " ".join(line.strip().split())
        if not stripped or _looks_like_raw_json_blob(stripped):
            continue
        if _PERSONA_SYSTEM_NOISE_RE.search(stripped):
            continue
        if _APPEARANCE_LINE_RE.match(stripped) or _PERSONA_VISUAL_CUE_RE.search(stripped):
            kept_parts.append(stripped)

    if not kept_parts:
        # Fall back to extracted English tags if persona was mostly non-visual rules.
        tags = extract_appearance_tags(cleaned, max_tags=16)
        if tags:
            return ", ".join(tags)[:max_chars]
        return ""

    deduped = _dedupe_tags(kept_parts)
    joined = "; ".join(deduped)
    if len(joined) > max_chars:
        joined = joined[:max_chars].rsplit(";", 1)[0].strip() or joined[:max_chars].strip()
    return joined


def _classify_comfyui_workflow_mode(workflows: Any, *, operation: str = "generate",
                                    fallback: str = "tag") -> str:
    """Classify a ComfyUI workflow config as ``'tag'`` or ``'natural'``."""
    if isinstance(workflows, str):
        try:
            workflows = json.loads(workflows)
        except (TypeError, ValueError):
            return "tag"
    entries: list[Mapping[str, Any]] = []
    if isinstance(workflows, Mapping):
        if "workflow" in workflows or "mapping" in workflows:
            entries.append(workflows)
        else:
            op_key = "generate" if operation == "generate" else operation
            preferred = workflows.get(op_key)
            if isinstance(preferred, Mapping):
                entries.append(preferred)
            else:
                entries.extend(value for value in workflows.values() if isinstance(value, Mapping))
    elif isinstance(workflows, (list, tuple)):
        for item in workflows:
            if isinstance(item, Mapping):
                entries.append(item)
    if not entries:
        return fallback

    # 1. Explicit prompt mapping format declaration takes highest priority.
    formats: set[str] = set()
    for op_cfg in entries:
        mapping = op_cfg.get("mapping")
        fields = mapping.get("fields") if isinstance(mapping, Mapping) else None
        if isinstance(fields, Mapping):
            for field in fields.values():
                if isinstance(field, Mapping) and field.get("kind") == "prompt":
                    fmt = str(field.get("format") or "").strip().lower()
                    if fmt in {"natural", "tags"}:
                        formats.add(fmt)
    if formats == {"natural"}:
        return "natural"
    if "tags" in formats:
        return "tag"

    # 2. Inspect checkpoint / UNET / node-class hints in the active ComfyUI graph.
    saw_tag_hint = False
    saw_natural_hint = False
    for op_cfg in entries:
        graph = op_cfg.get("workflow") if isinstance(op_cfg.get("workflow"), Mapping) else op_cfg
        if not isinstance(graph, Mapping):
            continue
        for node in graph.values():
            if not isinstance(node, Mapping):
                continue
            cls = str(node.get("class_type") or "").strip()
            if cls in _COMFY_TAG_NODE_CLASSES or "anima" in cls.lower():
                saw_tag_hint = True
            elif cls in _COMFY_NATURAL_NODE_CLASSES or "flux" in cls.lower() or "qwenimage" in cls.lower():
                saw_natural_hint = True
            inputs = node.get("inputs")
            if not isinstance(inputs, Mapping):
                continue
            for key, value in inputs.items():
                if not isinstance(value, str) or not value.strip():
                    continue
                k_low = str(key).lower()
                if not any(tok in k_low for tok in ("ckpt", "unet", "model", "checkpoint", "diffusion", "clip", "type")):
                    continue
                v_low = value.strip().lower()
                if any(hint in v_low for hint in _COMFY_TAG_MODEL_HINTS):
                    saw_tag_hint = True
                if any(hint in v_low for hint in _COMFY_NATURAL_MODEL_HINTS):
                    saw_natural_hint = True
        if saw_tag_hint or saw_natural_hint:
            break
    if saw_natural_hint and not saw_tag_hint:
        return "natural"
    return "tag" if saw_tag_hint else fallback


def infer_scene_includes_character(scene_prompt: str, *, subject_mode: str = "") -> bool:
    """Return whether a background/proactive scene description implies the character appears.

    An explicit structured ``subject_mode`` (``"character"`` / ``"scene_only"`` /
    ``"edit_preserve"``) always takes precedence over text heuristics.
    """
    normalized_mode = str(subject_mode or "").strip().lower()
    if normalized_mode == "character":
        return True
    if normalized_mode in {"scene_only", "edit_preserve"}:
        return False
    cleaned = " ".join(str(scene_prompt or "").split())
    if not cleaned:
        return False
    if _SELFIE_SCENE_RE.search(cleaned):
        return True
    if _NON_CHARACTER_SCENE_RE.search(cleaned):
        return False
    return bool(_CHARACTER_HINT_RE.search(cleaned))


def find_nai_weight_expressions(text: str, *, limit: int = 5) -> list[str]:
    """Return NovelAI weight expressions (e.g. ``1.2::artist:foo::``) found in ``text``."""
    if not isinstance(text, str) or "::" not in text:
        return []
    found: list[str] = []
    for match in NAI_WEIGHT_SYNTAX_RE.finditer(text):
        snippet = match.group(0).strip()
        if snippet and snippet not in found:
            found.append(snippet[:90])
            if len(found) >= limit:
                break
    return found


def detect_cross_backend_nai_weight_warnings(
    preferences: Mapping[str, Any] | None,
    *,
    backend: str = "",
    prompt_format: str = "",
) -> list[dict[str, Any]]:
    """Detect NAI numeric ``::`` weight syntax in role prompts when targeting non-NAI backends."""
    backend_low = str(backend or "").strip().lower()
    format_low = str(prompt_format or "").strip().lower()
    if backend_low in {"nai", "nai_image", "novelai"} or format_low == "nai":
        return []
    if not isinstance(preferences, Mapping):
        return []
    target_label = backend_low or "non-nai"
    warnings: list[dict[str, Any]] = []
    for field in ("style_prompt", "text2img_fixed_prompt", "selfie_fixed_prompt", "edit_fixed_prompt"):
        raw = preferences.get(field)
        samples = find_nai_weight_expressions(raw) if isinstance(raw, str) else []
        if not samples:
            continue
        warnings.append({
            "code": "nai_weight_syntax_on_non_nai_backend",
            "field": field,
            "backend": target_label,
            "samples": samples,
            "message": (
                f"角色生图配置 {field} 包含 NovelAI 权重语法（{', '.join(samples[:3])}），"
                f"但当前生图后端为 {target_label}（非 NAI）；这些前缀会被原样拼进提示词并干扰画面，请清理或改用当前后端语法。"
            ),
        })
    return warnings


MAX_PREFERRED_ROUTE_CHARS = 64
_PREFERRED_ROUTE_ALIASES = {
    "novelai": "nai",
    "novel-ai": "nai",
    "novel_ai": "nai",
    "nai_image": "nai",
    "comfy-ui": "comfyui",
    "comfy_ui": "comfyui",
    "sd-webui": "sd_webui",
    "sdwebui": "sd_webui",
}


def normalize_preferred_route(value: Any) -> str:
    """Pure-domain validation for an optional preferred image route token."""
    if value is None:
        return ""
    if (type(value) is not str or len(value) > MAX_PREFERRED_ROUTE_CHARS
            or any(ch in value for ch in ("\x00", "\r", "\n"))):
        raise ValueError("invalid preferred_route")
    return value.strip()


def _resolve_preferred_route_token(preferred_route: str | None, candidate_routes) -> str | None:
    if not isinstance(preferred_route, str):
        return None
    raw = preferred_route.strip()
    if not raw:
        return None
    candidates = [route for route in candidate_routes if isinstance(route, str) and route]
    if not candidates:
        return None
    if raw in candidates:
        return raw
    lowered = raw.casefold()
    ci_matches = [route for route in candidates if route.casefold() == lowered]
    if len(ci_matches) == 1:
        return ci_matches[0]
    alias = _PREFERRED_ROUTE_ALIASES.get(lowered)
    if alias and alias in candidates:
        return alias
    exact_short = [route for route in candidates if route.startswith("online:") and route[7:] == raw]
    if len(exact_short) == 1:
        return exact_short[0]
    ci_short = [route for route in candidates if route.startswith("online:") and route[7:].casefold() == lowered]
    if len(ci_short) == 1:
        return ci_short[0]
    return None


def _classify_route_name(
    route: str,
    *,
    settings: Mapping[str, Any],
    nai: Mapping[str, Any],
    operation: str = "generate",
    comfy_fallback: str = "tag",
) -> ImageBackendProfile | None:
    if not isinstance(route, str) or not route:
        return None
    normalized = route.strip().lower()
    normalized = _PREFERRED_ROUTE_ALIASES.get(normalized, normalized)
    if normalized in ("nai", "nai_image", "novelai"):
        if nai and nai.get("available") is False:
            return None
        nai_format = str(nai.get("prompt_format") or "").strip().lower()
        if nai_format == "natural":
            return ImageBackendProfile(mode="natural", backend="nai", prompt_format="natural")
        return ImageBackendProfile(mode="tag", backend="nai", prompt_format="nai")
    if normalized in ("sd_webui", "sd"):
        sd_cfg = settings.get("sd_webui")
        if isinstance(sd_cfg, Mapping) and not sd_cfg.get("base_url") and settings.get("backend") != "sd_webui":
            return None
        return ImageBackendProfile(mode="tag", backend="sd_webui", prompt_format="traditional")
    if normalized in ("comfyui", "comfy"):
        comfy_cfg = settings.get("comfyui")
        if isinstance(comfy_cfg, Mapping) and not comfy_cfg.get("base_url") and settings.get("backend") != "comfyui":
            return None
        if isinstance(comfy_cfg, Mapping):
            mode = _classify_comfyui_workflow_mode(comfy_cfg.get("workflows"), operation=operation,
                                                  fallback=comfy_fallback)
            if mode == "natural":
                return ImageBackendProfile(mode="natural", backend="comfyui", prompt_format="natural")
        return ImageBackendProfile(mode="tag", backend="comfyui", prompt_format="traditional")
    if normalized.startswith("online:"):
        endpoint_id = route[7:]
        endpoints = settings.get("endpoints") or ()
        endpoint = next(
            (item for item in endpoints if isinstance(item, Mapping) and item.get("id") == endpoint_id),
            None,
        )
        if isinstance(endpoint, Mapping):
            if endpoint.get("enabled") is False:
                return None
            platform = str(endpoint.get("platform") or "").strip().lower()
            model = str(endpoint.get("model") or "").strip().lower()
            if any(hint in model for hint in NATURAL_MODEL_HINTS):
                return ImageBackendProfile(mode="natural", backend=platform or "online_api", prompt_format="natural")
            if any(hint in model for hint in TAG_MODEL_HINTS) and platform not in NATURAL_ONLINE_PLATFORMS:
                return ImageBackendProfile(mode="tag", backend=platform or "online_api", prompt_format="nai")
            return ImageBackendProfile(mode="natural", backend=platform or "online_api", prompt_format="natural")
        return ImageBackendProfile(mode="natural", backend="online_api", prompt_format="natural")
    return None


def _profile_from_output_configuration(
    config: Mapping[str, Any],
    *,
    operation: str = "generate",
    preferred_route: str | None = None,
    comfy_fallback: str = "tag",
) -> ImageBackendProfile | None:
    if not isinstance(config, Mapping):
        return None
    settings = config.get("settings") if isinstance(config.get("settings"), Mapping) else config
    if not isinstance(settings, Mapping):
        return None
    nai = config.get("nai") if isinstance(config.get("nai"), Mapping) else {}
    route_op = "generate" if operation == "generate" else "edit"
    op_routes = settings.get("operation_routes")
    routes: list[str] = []
    if isinstance(op_routes, Mapping):
        raw_routes = op_routes.get(route_op) or op_routes.get("generate") or ()
        if isinstance(raw_routes, (list, tuple)):
            routes = [r for r in raw_routes if isinstance(r, str)]
    if not routes:
        selected = str(settings.get("backend") or "").strip().lower()
        if selected in ("nai", "sd_webui", "comfyui"):
            routes = [selected]
        elif selected in ("auto", "online_api"):
            for endpoint in settings.get("endpoints") or ():
                if isinstance(endpoint, Mapping) and endpoint.get("enabled") is True and endpoint.get("id"):
                    routes.append("online:" + str(endpoint["id"]))
            if selected == "auto":
                for local in ("comfyui", "sd_webui"):
                    if isinstance(settings.get(local), Mapping) and settings[local].get("base_url"):
                        routes.append(local)
    cleaned_preferred = preferred_route.strip() if isinstance(preferred_route, str) else ""
    if cleaned_preferred:
        matched = _resolve_preferred_route_token(cleaned_preferred, routes)
        if matched is not None:
            routes = [matched, *(r for r in routes if r != matched)]
        elif not routes:
            direct = _classify_route_name(cleaned_preferred, settings=settings, nai=nai, operation=operation,
                                          comfy_fallback=comfy_fallback)
            if direct is not None:
                return direct
    for route in routes:
        profile = _classify_route_name(route, settings=settings, nai=nai, operation=operation,
                                       comfy_fallback=comfy_fallback)
        if profile is not None:
            return profile
    return None


def _profile_from_backend_object(
    backend: Any,
    *,
    operation: str = "generate",
    preferred_route: str | None = None,
) -> ImageBackendProfile | None:
    if backend is None:
        return None
    cls_name = type(backend).__name__.lower()
    if "naiimagebackend" in cls_name:
        status_fn = getattr(backend, "status", None)
        status = status_fn() if callable(status_fn) else {}
        fmt = str(status.get("prompt_format") or "").strip().lower() if isinstance(status, Mapping) else ""
        if fmt == "natural":
            return ImageBackendProfile(mode="natural", backend="nai", prompt_format="natural")
        return ImageBackendProfile(mode="tag", backend="nai", prompt_format="nai")
    backend_attr = str(getattr(backend, "backend", "") or "").strip().lower()
    if "nativetransportbackend" in cls_name and backend_attr in ("sd_webui", "comfyui"):
        return _classify_route_name(
            backend_attr,
            settings={backend_attr: getattr(backend, "config", {})},
            nai={},
            operation=operation,
        )
    if "onlineimagebackend" in cls_name:
        cfg = getattr(backend, "config", {})
        platform = str(cfg.get("platform") or "online_api").strip().lower() if isinstance(cfg, Mapping) else "online_api"
        return ImageBackendProfile(mode="natural", backend=platform, prompt_format="natural")
    if "outputroutingbackend" in cls_name:
        routes_fn = getattr(backend, "_routes", None)
        if callable(routes_fn):
            try:
                cleaned_preferred = preferred_route.strip() if isinstance(preferred_route, str) and preferred_route.strip() else None
                try:
                    candidates = routes_fn(operation, preferred_route=cleaned_preferred) if cleaned_preferred else routes_fn(operation)
                except TypeError:
                    candidates = routes_fn(operation)
                for sub in candidates:
                    sub_ops = getattr(sub, "operations", ())
                    if operation in sub_ops or not sub_ops:
                        sub_profile = _profile_from_backend_object(sub, operation=operation)
                        if sub_profile is not None:
                            return sub_profile
            except Exception:
                pass
        cfg = getattr(backend, "config", None)
        if isinstance(cfg, Mapping):
            return _profile_from_output_configuration(cfg, operation=operation, preferred_route=preferred_route)
    return None


def detect_image_prompt_mode(
    *,
    app: Any = None,
    port: Any = None,
    context: Any = None,
    operation: str = "generate",
    preferred_route: str | None = None,
) -> ImageBackendProfile:
    """Detect whether the active image route expects English Danbooru tags or natural language."""
    cleaned_route = preferred_route.strip() if isinstance(preferred_route, str) and preferred_route.strip() else None
    # 1. Explicit helper exposed on the host port (e.g. NativeExtensionRegistry.image_prompt_backend_info)
    info_fn = getattr(port, "image_prompt_backend_info", None)
    if callable(info_fn):
        try:
            if cleaned_route is not None:
                try:
                    info = info_fn(context, operation=operation, preferred_route=cleaned_route)
                except TypeError:
                    info = info_fn(context, operation=operation)
            else:
                info = info_fn(context, operation=operation)
            if isinstance(info, Mapping):
                if info.get("mode") in ("tag", "natural"):
                    return ImageBackendProfile(
                        mode=str(info["mode"]),
                        backend=str(info.get("backend") or "unknown"),
                        prompt_format=str(info.get("prompt_format") or ""),
                    )
                if type(info.get("tag_based")) is bool:
                    return ImageBackendProfile(
                        mode="tag" if info["tag_based"] else "natural",
                        backend=str(info.get("backend") or "unknown"),
                        prompt_format=str(info.get("prompt_format") or ""),
                    )
        except Exception:
            pass

    # 2. Public image_extension_api().output_configuration()
    api_getter = getattr(port, "image_extension_api", None)
    if callable(api_getter):
        try:
            api = api_getter()
            cfg_reader = getattr(api, "output_configuration", None)
            if callable(cfg_reader):
                profile = _profile_from_output_configuration(
                    cfg_reader(), operation=operation, preferred_route=cleaned_route,
                )
                if profile is not None:
                    return profile
        except Exception:
            pass

    # 3. Direct inspection of bundled native image backend lease on the port
    entries = getattr(port, "_entries", None)
    if isinstance(entries, Mapping):
        for declaration, lease in entries.values():
            action = getattr(getattr(getattr(declaration, "descriptor", None), "tool", None), "action", "")
            if action not in ("image.generate", "image.edit"):
                continue
            owner = getattr(getattr(lease, "port", None), "owner", None)
            backend = getattr(owner, "backend", None)
            profile = _profile_from_backend_object(
                backend, operation=operation, preferred_route=cleaned_route,
            )
            if profile is not None:
                return profile

    # 4. Direct classification of an explicit preferred_route when backend details are unavailable
    if cleaned_route is not None:
        direct_profile = _classify_route_name(cleaned_route, settings={}, nai={}, operation=operation)
        if direct_profile is not None:
            return direct_profile

    # 5. Explicit role preference override (only explicit "nai" forces tag mode when backend is unknown)
    runtime = getattr(app, "runtime", None) or getattr(port, "runtime", None)
    if runtime is not None and context is not None:
        try:
            from companion_v2.conversation.media.output_settings import effective_settings
            settings = effective_settings(runtime, context)
            fmt = str(settings.get("prompt_format") or "").strip().lower()
            if fmt == "nai":
                return ImageBackendProfile(mode="tag", backend="nai", prompt_format="nai")
        except Exception:
            pass

    return ImageBackendProfile(mode="natural", backend="unknown", prompt_format="")


def normalize_and_validate_tag_prompt(
    raw_output: str,
    *,
    min_tags: int = MIN_LLM_TAG_COUNT,
    max_tags: int = MAX_TAG_COUNT,
    max_chars: int = MAX_LLM_TAG_PROMPT_CHARS,
) -> str | None:
    """Validate and clean an LLM-authored English Danbooru tag string.

    Returns a pure, comma-separated English tag string (0 CJK, 0 raw JSON
    braces, 0 markdown fences) or ``None`` if validation fails.
    """
    if not isinstance(raw_output, str) or not raw_output.strip():
        return None
    text = raw_output.strip()
    fence = _CODE_FENCE_RE.match(text)
    if fence is not None:
        text = fence.group(1).strip()

    # Unwrap {"prompt": "..."} or {"tags": "..."} JSON envelope if returned.
    if text.startswith("{") and text.endswith("}"):
        try:
            parsed = json.loads(text)
        except (TypeError, ValueError):
            parsed = None
        if isinstance(parsed, dict):
            candidate = parsed.get("prompt") or parsed.get("positive") or parsed.get("tags")
            if isinstance(candidate, list):
                text = ", ".join(str(item).strip() for item in candidate if isinstance(item, str))
            elif isinstance(candidate, str):
                text = candidate.strip()
            else:
                return None

    text = _LABEL_PREFIX_RE.sub("", text).strip().strip("\"'")
    if not text or _looks_like_raw_json_blob(text):
        return None

    raw_parts = _split_tag_candidates(text)
    valid_tags: list[str] = []
    rejected = 0
    for part in raw_parts:
        candidate = part.strip().strip("\"'").strip()
        if not candidate:
            continue
        if _is_valid_english_tag(candidate):
            valid_tags.append(candidate)
        else:
            rejected += 1

    deduped = _dedupe_tags(valid_tags)[:max_tags]
    if len(deduped) < min_tags:
        return None
    # Reject noisy outputs where more than half of segments were invalid/Chinese/prose.
    if rejected > len(deduped):
        return None

    joined = _join_tags_bounded(deduped, max_chars=max_chars)
    if not joined or _has_cjk(joined) or _looks_like_raw_json_blob(joined):
        return None
    return joined


def normalize_and_validate_natural_prompt(
    raw_output: str,
    *,
    max_chars: int = MAX_NATURAL_LLM_PROMPT_CHARS,
) -> str | None:
    """Validate an LLM-authored concise natural-language visual prompt."""
    if not isinstance(raw_output, str) or not raw_output.strip():
        return None
    text = raw_output.strip()
    fence = _CODE_FENCE_RE.match(text)
    if fence is not None:
        text = fence.group(1).strip()
    if text.startswith("{") and text.endswith("}"):
        try:
            parsed = json.loads(text)
        except (TypeError, ValueError):
            parsed = None
        if isinstance(parsed, dict):
            candidate = parsed.get("prompt") or parsed.get("positive") or parsed.get("description")
            if isinstance(candidate, str):
                text = candidate.strip()
            else:
                return None
    text = _LABEL_PREFIX_RE.sub("", text).strip().strip("\"'")
    text = " ".join(text.split())
    if len(text) < 16 or _looks_like_raw_json_blob(text) or _TAG_META_NOISE_RE.search(text):
        return None
    if len(text) > max_chars:
        text = text[:max_chars].rsplit(" ", 1)[0].strip() or text[:max_chars].strip()
    return text


def _join_tags_bounded(tags: list[str], *, max_chars: int) -> str:
    kept: list[str] = []
    total = 0
    for tag in _dedupe_tags(tags):
        extra = len(tag) + (2 if kept else 0)
        if total + extra > max_chars:
            break
        kept.append(tag)
        total += extra
    return ", ".join(kept)


def _infer_subject_tag(role: Mapping[str, Any], appearance_tags: list[str]) -> str:
    lowered = {tag.casefold() for tag in appearance_tags}
    if "1boy" in lowered:
        return "1boy"
    if "1girl" in lowered:
        return "1girl"
    gender_text = " ".join(
        str(role.get(key) or "") for key in ("gender", "appearance", "appearance_points", "persona")
    )[:800]
    if _MALE_GENDER_RE.search(gender_text) and not _FEMALE_GENDER_RE.search(gender_text):
        return "1boy"
    return "1girl"


def _weather_tags(weather: Mapping[str, Any] | None) -> list[str]:
    if not isinstance(weather, Mapping):
        return []
    tags: list[str] = []
    condition = str(weather.get("condition") or "").strip().lower()
    if any(tok in condition for tok in ("雷", "暴", "storm", "thunder")):
        tags.extend(("stormy sky", "overcast soft light"))
    elif any(tok in condition for tok in ("雨", "rain", "drizzle", "shower")):
        tags.extend(("rainy day", "overcast soft light"))
    elif any(tok in condition for tok in ("雪", "snow", "sleet")):
        tags.extend(("snowy day", "cool winter light"))
    elif any(tok in condition for tok in ("雾", "霾", "fog", "mist", "haze")):
        tags.extend(("misty atmosphere", "soft diffused light"))
    elif any(tok in condition for tok in ("阴", "云", "overcast", "cloud")):
        tags.extend(("cloudy sky", "soft ambient daylight"))
    elif any(tok in condition for tok in ("晴", "clear", "sun")):
        tags.extend(("sunny day", "natural daylight"))

    wind = weather.get("wind_kph")
    if isinstance(wind, (int, float)) and wind >= 18:
        tags.append("light breeze")
    return _dedupe_tags(tags)


def _temperature_outfit_fallback(weather: Mapping[str, Any] | None) -> list[str]:
    temp = weather.get("temperature_c") if isinstance(weather, Mapping) else None
    if isinstance(temp, (int, float)):
        if temp <= 8:
            return ["warm winter coat", "knit sweater", "scarf", "layered cold-weather outfit"]
        if temp <= 17:
            return ["light jacket", "knit top", "long pants", "layered transitional outfit"]
        if temp <= 25:
            return ["light collared shirt", "casual everyday outfit"]
        return ["lightweight summer outfit", "breathable fabric", "short sleeves"]
    return ["stylish casual daily outfit", "cohesive layered clothing"]


def build_deterministic_daily_outfit_tags(
    material: Mapping[str, Any],
    *,
    has_identity_reference: bool = False,
    max_chars: int = MAX_FALLBACK_TAG_PROMPT_CHARS,
) -> str:
    """Zero-token deterministic Danbooru tag fallback for daily outfit generation.

    Strictly bounded (<= 600 chars), zero Chinese characters, zero raw JSON.
    """
    role = material.get("character") if isinstance(material.get("character"), Mapping) else {}
    persona = str(role.get("persona") or "")
    weather = material.get("weather") if isinstance(material.get("weather"), Mapping) else None
    wardrobe = material.get("wardrobe") if isinstance(material.get("wardrobe"), Mapping) else {}
    agenda = material.get("agenda") if isinstance(material.get("agenda"), (list, tuple)) else ()
    outfit_prompt = str(material.get("outfit_prompt") or "").strip()

    appearance_tags = extract_appearance_tags(persona, role, max_tags=14 if has_identity_reference else 20)
    subject = _infer_subject_tag(role, appearance_tags)
    character_tag = str(role.get("character_tag") or "").strip()[:120]
    if not character_tag:
        character_tag = extract_persona_character_tag(persona)

    # Collect garment tags from outfit_prompt -> suggested_garment -> preferences -> role.clothing
    garment_sources: list[str] = []
    if outfit_prompt:
        garment_sources.append(outfit_prompt)
    suggested = wardrobe.get("suggested_garment")
    if isinstance(suggested, Mapping):
        for key in ("name", "details"):
            val = suggested.get(key)
            if isinstance(val, str) and val.strip():
                garment_sources.append(val.strip())
    prefs = wardrobe.get("preferences")
    if isinstance(prefs, str) and prefs.strip():
        garment_sources.append(prefs.strip())
    if isinstance(role.get("clothing"), str) and role["clothing"].strip():
        garment_sources.append(role["clothing"].strip())
    garment_text = " , ".join(garment_sources)

    garment_tags: list[str] = []
    # Consume structured English garment tags emitted by daily wardrobe JSON first.
    for raw_tag_list in (
        wardrobe.get("garment_tags_en"),
        suggested.get("garment_tags_en") if isinstance(suggested, Mapping) else None,
        material.get("garment_tags_en"),
    ):
        if isinstance(raw_tag_list, (list, tuple)):
            for item in raw_tag_list:
                if isinstance(item, str):
                    normalized = item.replace("_", " ").strip()
                    if _is_valid_english_tag(normalized):
                        garment_tags.append(normalized)
    for part in _split_tag_candidates(garment_text):
        normalized = part.replace("_", " ").strip()
        if _is_valid_english_tag(normalized):
            garment_tags.append(normalized)
    garment_tags = _dedupe_tags(garment_tags)
    if not garment_tags:
        garment_tags = _temperature_outfit_fallback(weather)

    # Extract scene / occasion tags from structured agenda enums (room_category / outing_kind).
    scene_tags = _structured_scene_tags_from_agenda(agenda)
    weather_tags = _weather_tags(weather)

    tags: list[str] = [character_tag] if character_tag else []
    tags.extend((subject, "solo", "full body", "standing", "looking at viewer"))
    # When identity reference exists, keep core appearance anchors concise to avoid fighting reference.
    tags.extend(appearance_tags[:8] if has_identity_reference else appearance_tags[:16])
    tags.extend(garment_tags[:14])
    tags.extend(scene_tags[:4] if scene_tags else ["simple natural background"])
    tags.extend(weather_tags[:3] if weather_tags else ["soft natural daylight"])
    tags.extend(("detailed clothing", "natural pose", "clean composition", "no text"))

    return _join_tags_bounded(tags, max_chars=max_chars)


def build_deterministic_scene_tags(
    scene_prompt: str,
    *,
    include_character: bool = False,
    persona: str = "",
    role_profile: Mapping[str, Any] | None = None,
    max_chars: int = MAX_FALLBACK_TAG_PROMPT_CHARS,
    allow_generic_fallback: bool = True,
) -> str:
    """Zero-token deterministic Danbooru tag fallback for scene/life/proactive images."""
    cleaned = _clean_text(scene_prompt, max_chars=1500)
    # If already clean English tags, preserve directly.
    existing = normalize_and_validate_tag_prompt(cleaned, min_tags=3, max_chars=max_chars)
    if existing is not None:
        if include_character:
            character_tag = extract_persona_character_tag(persona)
            extra = []
            if character_tag and character_tag.casefold() not in existing.casefold():
                extra.append(character_tag)
            appearance = extract_appearance_tags(persona, role_profile, max_tags=12)
            existing_lower = existing.casefold()
            extra.extend(tag for tag in appearance if tag.casefold() not in existing_lower)
            if extra:
                return _join_tags_bounded([*extra[:8], *_split_tag_candidates(existing)], max_chars=max_chars)
        elif not _NON_CHARACTER_SCENE_RE.search(existing) and not _CHARACTER_HINT_RE.search(existing):
            return _join_tags_bounded(["no humans", *_split_tag_candidates(existing)], max_chars=max_chars)
        return existing

    # Extract any valid English fragments (semantic scene/garment tags come from
    # SoulCompiledCard, structured schedule enums, or LLM prompt authoring).
    english_parts = [
        part.replace("_", " ").strip()
        for part in _split_tag_candidates(cleaned)
        if _is_valid_english_tag(part.replace("_", " "))
    ]
    scene_tags: list[str] = []
    garment_tags: list[str] = []

    if not allow_generic_fallback and not english_parts and not scene_tags:
        return ""

    tags: list[str] = []
    if include_character:
        role = role_profile if isinstance(role_profile, Mapping) else {}
        appearance_tags = extract_appearance_tags(persona, role, max_tags=14)
        subject = _infer_subject_tag(role, appearance_tags)
        character_tag = extract_persona_character_tag(persona)
        if character_tag:
            tags.append(character_tag)
        tags.extend((subject, "solo"))
        tags.extend(appearance_tags[:12])
        tags.extend(garment_tags[:6])
    else:
        still_life_hint = any(k in cleaned.casefold() for k in ("still life", "静物"))
        tags.append("no humans")
        tags.append("still life" if still_life_hint else "scenery")

    tags.extend(english_parts[:10])
    tags.extend(scene_tags[:12])
    if not english_parts and not scene_tags:
        tags.extend(("daily life scene", "warm natural light") if include_character else ("peaceful everyday scenery", "soft natural light"))
    tags.extend(("atmospheric lighting", "detailed background", "clean composition", "no text"))
    return _join_tags_bounded(tags, max_chars=max_chars)


def _compact_daily_outfit_material(material: Mapping[str, Any]) -> dict[str, Any]:
    """Strip bloated 3,200-char system-rule persona noise from daily_outfit material."""
    role = material.get("character") if isinstance(material.get("character"), Mapping) else {}
    compact_role: dict[str, Any] = {}
    for key, value in role.items():
        if key == "persona":
            compact = compact_visual_persona(str(value or ""))
            if compact:
                compact_role["persona"] = compact
        elif isinstance(value, str) and value.strip():
            compact_role[key] = value.strip()[:300]
        elif value:
            compact_role[key] = value

    compact: dict[str, Any] = {
        "date": material.get("date", ""),
        "character": compact_role,
        "agenda": list(material.get("agenda") or ())[:6],
        "weather": material.get("weather"),
        "wardrobe": material.get("wardrobe") or {},
    }
    if material.get("outfit_prompt"):
        compact["outfit_prompt"] = str(material["outfit_prompt"]).strip()[:400]
    return compact


_DAILY_OUTFIT_TAG_SYSTEM_PROMPT = (
    "You are an expert NovelAI / Danbooru image prompt author.\n"
    "Convert the provided character appearance, daily outfit/wardrobe, weather, and schedule into "
    "30 to 55 pure, comma-separated English Danbooru tags for ONE cohesive daily outfit portrait.\n"
    "Strict rules:\n"
    "1. Return ONLY a JSON object with a single key: {\"prompt\": \"tag1, tag2, ...\"}.\n"
    "2. Inside \"prompt\", output ONLY lowercase English Danbooru tags separated by commas.\n"
    "3. STRICTLY NO Chinese/CJK characters, NO JSON braces/brackets, NO markdown fences, "
    "NO commentary, NO dates, NO character names, and NO full sentences.\n"
    "4. Preserve all extracted_appearance_tags accurately (hair, eyes, species, build). "
    "When has_identity_reference is true, keep identity tags concise and emphasize today's outfit.\n"
    "5. Follow outfit_prompt and wardrobe details closely (colors, fabrics, layers, footwear, accessories) "
    "and match weather/temperature and the day's main occasion with fitting lighting and background.\n"
    "6. Include natural three-quarter or full-body portrait framing, natural pose, lighting, and \"no text\"."
)

_DAILY_OUTFIT_NATURAL_SYSTEM_PROMPT = (
    "You are an expert visual prompt author for natural-language image generation models.\n"
    "Distill the provided character visual details, daily outfit/wardrobe, weather, and agenda into "
    "ONE concise, vivid English visual scene prompt (60-110 words) showing the character in a natural "
    "three-quarter or full-length portrait wearing today's cohesive outfit.\n"
    "Strict rules:\n"
    "1. Return ONLY a JSON object with a single key: {\"prompt\": \"...\"}.\n"
    "2. Include ONLY visual details (appearance, clothing colors/fabrics/layers/accessories, pose, "
    "expression, lighting, compatible setting). Exclude system instructions, JSON keys, dates, "
    "personality rules, text, watermarks, logos, or collage panels."
)

_MESSAGE_BODY_GUIDANCE = (
    "Treat message_body as dialogue data. Its concrete clothing, action, setting and participants "
    "take priority over stale background details. Respect include_character and do not render dialogue as text.\n"
)

_SCENE_TAG_SYSTEM_PROMPT = (
    "You are an expert NovelAI / Danbooru image prompt author.\n"
    "Convert the provided scene description (and optional character appearance) into "
    "25 to 50 pure, comma-separated English Danbooru tags.\n"
    "Strict rules:\n"
    "1. Return ONLY a JSON object with a single key: {\"prompt\": \"tag1, tag2, ...\"}.\n"
    "2. Inside \"prompt\", output ONLY lowercase English Danbooru tags separated by commas.\n"
    "3. STRICTLY NO Chinese/CJK characters, NO JSON braces/brackets, NO markdown fences, "
    "NO commentary, and NO full sentences.\n"
    "4. If include_character is true, include the character's appearance tags and natural pose/action; "
    "if include_character is false, include \"no humans\" and focus purely on scenery/still-life/lighting.\n"
    "5. End with clean composition/lighting tags and \"no text\"."
)


async def _call_text_chat_provider(
    provider: Any,
    *,
    system_prompt: str,
    user_text: str,
    max_tokens: int,
    model_override: str = "",
    timeout_seconds: float = DEFAULT_LLM_TIMEOUT_SECONDS,
) -> str | None:
    text_chat = getattr(provider, "text_chat", None)
    if not callable(text_chat):
        return None
    from companion_v2.model_gateway.aux_dispatch import resolve_aux_text_chat_max_tokens

    kwargs: dict[str, Any] = {
        "prompt": user_text,
        "system_prompt": system_prompt,
        "contexts": [],
    }
    effective_tokens = resolve_aux_text_chat_max_tokens(
        provider,
        max(64, int(max_tokens)),
        model_name=model_override,
    )
    if effective_tokens is not None:
        kwargs["max_tokens"] = effective_tokens
    if model_override:
        try:
            sig = inspect.signature(text_chat)
            accepts_var_kw = any(p.kind is inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())
            if accepts_var_kw or "model" in sig.parameters:
                kwargs["model"] = model_override
        except (TypeError, ValueError):
            pass
    response = await asyncio.wait_for(text_chat(**kwargs), timeout=timeout_seconds)
    text = getattr(response, "completion_text", response)
    return text.strip() if isinstance(text, str) and text.strip() else None


async def _call_local_provider(
    local_provider: Any,
    *,
    context: Any,
    at: datetime,
    system_prompt: str,
    user_payload: Mapping[str, Any],
    max_tokens: int,
    model_override: str = "",
    timeout_seconds: float = DEFAULT_LLM_TIMEOUT_SECONDS,
) -> str | None:
    generate = getattr(local_provider, "generate", None)
    if not callable(generate):
        return None
    scope = getattr(context, "scope", None)
    actor = getattr(context, "actor", None)
    role_binding = getattr(context, "role_binding", None)
    principal = getattr(actor, "principal", None)
    if scope is None or principal is None or role_binding is None:
        return None
    trigger = BackgroundPromptTrigger(
        cause_id="image-prompt-authoring",
        principal=principal,
        scope=scope,
        observed_at=at if isinstance(at, datetime) else datetime.now(timezone.utc),
    )
    sealed = SealedForegroundContext(
        materials=(PromptMaterial(PROMPT_AUTHORING_KIND, "visual_brief", encode_prompt(user_payload)),),
        deferred=(),
        unavailable=(),
    )
    request = PromptRequest(
        event=trigger,
        role_instruction="",
        context=sealed,
        instruction=system_prompt,
        role_binding=role_binding,
        output_format="content_authoring",
        response_format="json_object",
    )
    provider_limit = getattr(local_provider, "maximum_output_tokens", max_tokens)
    capped_tokens = max(64, min(int(max_tokens), int(provider_limit) if isinstance(provider_limit, int) and provider_limit > 0 else int(max_tokens)))
    envelope = ModelEnvelope(
        original=request,
        task_prompt=system_prompt,
        max_output_tokens=capped_tokens,
        configuration_token="image-prompt-authoring",
        model_override=model_override or "",
    )
    response = await asyncio.wait_for(generate(envelope), timeout=timeout_seconds)
    if getattr(response, "status", "") != "generated":
        return None
    draft = getattr(response, "draft", None)
    if draft is not None and isinstance(getattr(draft, "text", None), str) and draft.text.strip():
        return draft.text.strip()
    captured = getattr(response, "captured_output", None)
    if captured is not None and isinstance(getattr(captured, "text", None), str) and captured.text.strip():
        return captured.text.strip()
    return None


async def _invoke_prompt_authoring_llm(
    *,
    app: Any,
    port: Any,
    context: Any,
    at: datetime,
    system_prompt: str,
    user_payload: Mapping[str, Any],
    max_output_tokens: int = DEFAULT_LLM_MAX_OUTPUT_TOKENS,
    timeout_seconds: float = DEFAULT_LLM_TIMEOUT_SECONDS,
    author_llm: Any = None,
) -> str | None:
    """Invoke ``image.prompt_authoring`` respecting model_routing; fail open on any error."""
    if callable(author_llm):
        try:
            call = author_llm(system_prompt=system_prompt, user_payload=dict(user_payload), max_output_tokens=max_output_tokens)
            result = await asyncio.wait_for(call, timeout=timeout_seconds) if inspect.isawaitable(call) else call
            return result.strip() if isinstance(result, str) and result.strip() else None
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.warning("[CompanionV2][image_prompt_authoring] custom author_llm failed error_type=%s", type(error).__name__)
            return None

    router = getattr(app, "router", None) or getattr(getattr(app, "gateway", None), "router", None)
    profiles = getattr(router, "profiles", None)
    if router is None or not isinstance(profiles, Mapping) or PROMPT_AUTHORING_KIND not in profiles:
        return None

    try:
        probe_request = SimpleNamespace(event=SimpleNamespace(), context=SimpleNamespace(materials=()))
        _provider_id, model_override, providers = router.selected_route(
            context, PROMPT_AUTHORING_KIND, probe_request, at=at,
        )
    except (TaskError, TypeError, ValueError, AttributeError) as error:
        logger.debug("[CompanionV2][image_prompt_authoring] route unavailable error_type=%s", type(error).__name__)
        return None
    except Exception as error:
        logger.debug("[CompanionV2][image_prompt_authoring] route resolution failed error_type=%s", type(error).__name__)
        return None

    host_context = getattr(port, "context", None)
    get_host_provider = getattr(host_context, "get_provider_by_id", None)
    user_text = encode_prompt(user_payload)

    for idx, local_provider in enumerate(providers or ()):
        provider_id = getattr(getattr(local_provider, "binding", None), "provider", "")
        chosen_model = (model_override if idx == 0 and model_override else getattr(local_provider, "model", "")) or ""
        # Prefer host text_chat when available (lightweight, zero gateway ledger conflict with image task).
        if provider_id and callable(get_host_provider):
            try:
                host_provider = get_host_provider(provider_id)
                if host_provider is not None and callable(getattr(host_provider, "text_chat", None)):
                    text = await _call_text_chat_provider(
                        host_provider,
                        system_prompt=system_prompt,
                        user_text=user_text,
                        max_tokens=max_output_tokens,
                        model_override=chosen_model,
                        timeout_seconds=timeout_seconds,
                    )
                    if text:
                        return text
            except asyncio.CancelledError:
                raise
            except Exception as error:
                logger.warning(
                    "[CompanionV2][image_prompt_authoring] host provider failed provider=%s error_type=%s",
                    provider_id, type(error).__name__,
                )
        # Otherwise invoke the V2 LocalProvider directly (e.g. standalone gateway or unit fixtures).
        try:
            text = await _call_local_provider(
                local_provider,
                context=context,
                at=at,
                system_prompt=system_prompt,
                user_payload=user_payload,
                max_tokens=max_output_tokens,
                model_override=chosen_model,
                timeout_seconds=timeout_seconds,
            )
            if text:
                return text
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.warning(
                "[CompanionV2][image_prompt_authoring] local provider failed provider=%s error_type=%s",
                provider_id, type(error).__name__,
            )
    return None


async def author_daily_outfit_prompt(
    *,
    app: Any,
    port: Any,
    context: Any,
    material: Mapping[str, Any],
    fallback_instruction: str,
    identity: str | None = None,
    at: datetime | None = None,
    author_llm: Any = None,
) -> AuthoredPrompt:
    """Author a backend-appropriate daily outfit prompt with deterministic fallback."""
    observed_at = at if isinstance(at, datetime) else datetime.now(timezone.utc)
    operation = "edit" if identity else "generate"
    backend_profile = detect_image_prompt_mode(app=app, port=port, context=context, operation=operation)
    role = material.get("character") if isinstance(material.get("character"), Mapping) else {}
    persona = str(role.get("persona") or "")
    appearance_tags = extract_appearance_tags(persona, role)
    compact_material = _compact_daily_outfit_material(material)

    if backend_profile.is_tag_based:
        llm_payload = {
            "has_identity_reference": bool(identity),
            "extracted_appearance_tags": appearance_tags,
            "character_profile": {
                k: v for k, v in (compact_material.get("character") or {}).items()
                if k in ("gender", "age", "species", "hair", "eyes", "appearance", "appearance_points", "clothing", "persona")
            },
            "outfit_prompt": compact_material.get("outfit_prompt", ""),
            "wardrobe": compact_material.get("wardrobe") or {},
            "weather": compact_material.get("weather"),
            "agenda": compact_material.get("agenda") or [],
        }
        raw = await _invoke_prompt_authoring_llm(
            app=app,
            port=port,
            context=context,
            at=observed_at,
            system_prompt=_DAILY_OUTFIT_TAG_SYSTEM_PROMPT,
            user_payload=llm_payload,
            max_output_tokens=DEFAULT_LLM_MAX_OUTPUT_TOKENS,
            author_llm=author_llm,
        )
        if raw:
            validated = normalize_and_validate_tag_prompt(raw)
            if validated is not None:
                return AuthoredPrompt(
                    prompt=validated,
                    mode="tag",
                    backend=backend_profile.backend,
                    strategy="llm_tag",
                )
            logger.warning("[CompanionV2][image_prompt_authoring] daily_outfit tag output invalid; using deterministic fallback")

        fallback_tags = build_deterministic_daily_outfit_tags(
            material,
            has_identity_reference=bool(identity),
            max_chars=MAX_FALLBACK_TAG_PROMPT_CHARS,
        )
        return AuthoredPrompt(
            prompt=fallback_tags,
            mode="tag",
            backend=backend_profile.backend,
            strategy="fallback_tag",
        )

    # Natural-language backend (OpenAI / Gemini / Flux / generic)
    llm_payload = {
        "has_identity_reference": bool(identity),
        "extracted_appearance_tags": appearance_tags,
        "material": compact_material,
    }
    raw = await _invoke_prompt_authoring_llm(
        app=app,
        port=port,
        context=context,
        at=observed_at,
        system_prompt=_DAILY_OUTFIT_NATURAL_SYSTEM_PROMPT,
        user_payload=llm_payload,
        max_output_tokens=DEFAULT_LLM_MAX_OUTPUT_TOKENS,
        author_llm=author_llm,
    )
    if raw:
        validated = normalize_and_validate_natural_prompt(raw)
        if validated is not None:
            return AuthoredPrompt(
                prompt=validated,
                mode="natural",
                backend=backend_profile.backend,
                strategy="llm_natural",
            )

    compact_prompt = fallback_instruction + "\n" + encode_prompt(compact_material)
    return AuthoredPrompt(
        prompt=compact_prompt,
        mode="natural",
        backend=backend_profile.backend,
        strategy="compact_natural",
    )


def _is_explicit_empty_prompt_response(raw_output: str | None) -> bool:
    """Return True when an authoring LLM explicitly signals no visual subject (``""`` or ``{"prompt": ""}``)."""
    if raw_output is None:
        return False
    text = str(raw_output).strip()
    if not text:
        return True
    fence = _CODE_FENCE_RE.match(text)
    if fence is not None:
        text = fence.group(1).strip()
    if text.startswith("{") and text.endswith("}"):
        try:
            parsed = json.loads(text)
        except (TypeError, ValueError):
            return False
        if isinstance(parsed, dict):
            for key in ("prompt", "positive", "description", "tags"):
                if key in parsed:
                    val = parsed[key]
                    if val is None:
                        return True
                    if isinstance(val, str) and not val.strip():
                        return True
                    if isinstance(val, list) and not any(isinstance(item, str) and item.strip() for item in val):
                        return True
                    return False
    return False


_SCENE_NATURAL_SYSTEM_PROMPT = (
    "You are an expert visual prompt author for natural-language image generation models.\n"
    "Translate and distill the provided scene description into one concise, vivid English visual prompt "
    "(1 to 3 sentences, under 120 words).\n"
    "Strict rules:\n"
    "1. Return ONLY a JSON object with a single key: {\"prompt\": \"...\"}.\n"
    "2. Write clean natural English visual details (subject, setting, lighting, composition) with NO Chinese/CJK characters, "
    "NO chat framing, NO dates/timestamps, and NO on-image text.\n"
    "3. When include_character is false, depict pure scenery or still life with no humans.\n"
    "4. When include_character is true, naturally incorporate extracted_appearance_tags if provided.\n"
    "5. If the input lacks any concrete visual subject or scene (pure abstract chatter), return {\"prompt\": \"\"}."
)


async def author_scene_image_prompt(
    *,
    app: Any,
    port: Any,
    context: Any,
    scene_prompt: str,
    message_body: str = "",
    include_character: bool | None = None,
    role_profile: Mapping[str, Any] | None = None,
    persona: str = "",
    identity: str | None = None,
    at: datetime | None = None,
    source: str = "background_scene",
    author_llm: Any = None,
    allow_generic_fallback: bool = True,
    preferred_route: str | None = None,
) -> AuthoredPrompt:
    """Author a backend-appropriate prompt for sibling background scene generators.

    Covers ``qzone.life_image`` and proactive generated images. On natural-language
    backends, clean English prompts pass through while Chinese prose is translated
    into concise English visual descriptions; on tag-based backends (NAI / SD WebUI /
    ComfyUI), Chinese prose or JSON is converted into pure comma-separated English
    Danbooru tags via ``image.prompt_authoring``. When ``allow_generic_fallback`` is
    False, vague/non-visual inputs return an empty prompt so the caller can skip
    rather than emitting unrelated generic scenery.
    """
    cleaned = " ".join(str(scene_prompt or "").split())[:1500]
    observed_at = at if isinstance(at, datetime) else datetime.now(timezone.utc)
    operation = "edit" if identity else "generate"
    backend_profile = detect_image_prompt_mode(
        app=app,
        port=port,
        context=context,
        operation=operation,
        preferred_route=preferred_route,
    )
    effective_include_char = (
        include_character if type(include_character) is bool
        else infer_scene_includes_character(cleaned)
    )

    llm_payload = {
        "source": source,
        "include_character": effective_include_char,
        "has_identity_reference": bool(identity),
        "scene_description": cleaned[:800],
        "extracted_appearance_tags": extract_appearance_tags(persona, role_profile) if effective_include_char else [],
    }
    if message_body:
        llm_payload["message_body"] = message_body[:1500]
    guidance = _MESSAGE_BODY_GUIDANCE if message_body else ""
    if not backend_profile.is_tag_based:
        if message_body or _has_cjk(cleaned) or _looks_like_raw_json_blob(cleaned):
            raw_nat = await _invoke_prompt_authoring_llm(
                app=app,
                port=port,
                context=context,
                at=observed_at,
                system_prompt=guidance + _SCENE_NATURAL_SYSTEM_PROMPT,
                user_payload=llm_payload,
                max_output_tokens=DEFAULT_LLM_MAX_OUTPUT_TOKENS,
                author_llm=author_llm,
            )
            if raw_nat is not None:
                if _is_explicit_empty_prompt_response(raw_nat) and not allow_generic_fallback:
                    return AuthoredPrompt(
                        prompt="",
                        mode="natural",
                        backend=backend_profile.backend,
                        strategy="skipped_no_visual_subject",
                    )
                validated_nat = normalize_and_validate_natural_prompt(raw_nat)
                if validated_nat:
                    return AuthoredPrompt(
                        prompt=validated_nat,
                        mode="natural",
                        backend=backend_profile.backend,
                        strategy="llm_natural",
                    )
        return AuthoredPrompt(
            prompt=cleaned,
            mode="natural",
            backend=backend_profile.backend,
            strategy="passthrough_natural",
        )

    # If the prompt is already pure English Danbooru tags and does not need character injection, reuse directly.
    if not message_body and not _has_cjk(cleaned) and not _looks_like_raw_json_blob(cleaned):
        already_tags = normalize_and_validate_tag_prompt(cleaned, min_tags=3, max_chars=MAX_LLM_TAG_PROMPT_CHARS)
        if already_tags is not None:
            if effective_include_char:
                lowered = already_tags.casefold()
                missing = []
                character_tag = extract_persona_character_tag(persona)
                if character_tag and character_tag.casefold() not in lowered:
                    missing.append(character_tag)
                appearance = extract_appearance_tags(persona, role_profile, max_tags=10)
                missing.extend(tag for tag in appearance if tag.casefold() not in lowered)
                if missing:
                    already_tags = _join_tags_bounded(
                        [*missing[:8], *_split_tag_candidates(already_tags)],
                        max_chars=MAX_LLM_TAG_PROMPT_CHARS,
                    )
            elif not _NON_CHARACTER_SCENE_RE.search(already_tags) and not _CHARACTER_HINT_RE.search(already_tags):
                already_tags = _join_tags_bounded(
                    ["no humans", *_split_tag_candidates(already_tags)],
                    max_chars=MAX_LLM_TAG_PROMPT_CHARS,
                )
            return AuthoredPrompt(
                prompt=already_tags,
                mode="tag",
                backend=backend_profile.backend,
                strategy="passthrough_tag",
            )

    raw = await _invoke_prompt_authoring_llm(
        app=app,
        port=port,
        context=context,
        at=observed_at,
        system_prompt=guidance + _SCENE_TAG_SYSTEM_PROMPT,
        user_payload=llm_payload,
        max_output_tokens=DEFAULT_LLM_MAX_OUTPUT_TOKENS,
        author_llm=author_llm,
    )
    if raw:
        if _is_explicit_empty_prompt_response(raw) and not allow_generic_fallback:
            return AuthoredPrompt(
                prompt="",
                mode="tag",
                backend=backend_profile.backend,
                strategy="skipped_no_visual_subject",
            )
        validated = normalize_and_validate_tag_prompt(raw)
        if validated is not None:
            if (
                not effective_include_char
                and not _NON_CHARACTER_SCENE_RE.search(validated)
                and not re.search(r"\b(?:1girl|1boy|solo|portrait|selfie)\b", validated, re.IGNORECASE)
            ):
                validated = _join_tags_bounded(
                    ["no humans", *_split_tag_candidates(validated)],
                    max_chars=MAX_LLM_TAG_PROMPT_CHARS,
                )
            return AuthoredPrompt(
                prompt=validated,
                mode="tag",
                backend=backend_profile.backend,
                strategy="llm_tag",
            )
        logger.warning(
            "[CompanionV2][image_prompt_authoring] %s tag output invalid; using deterministic fallback",
            source,
        )

    fallback = build_deterministic_scene_tags(
        cleaned,
        include_character=effective_include_char,
        persona=persona,
        role_profile=role_profile,
        max_chars=MAX_FALLBACK_TAG_PROMPT_CHARS,
        allow_generic_fallback=allow_generic_fallback,
    )
    if not fallback:
        return AuthoredPrompt(
            prompt="",
            mode="tag",
            backend=backend_profile.backend,
            strategy="skipped_no_visual_subject",
        )
    return AuthoredPrompt(
        prompt=fallback,
        mode="tag",
        backend=backend_profile.backend,
        strategy="fallback_tag",
    )


_SINGLE_FRAME_POSITIVE_RE = re.compile(
    r"\b(?:single\s+(?:continuous\s+)?(?:frame|scene|image)|full\s+frame|one\s+continuous\s+scene|unified\s+scene)\b",
    re.IGNORECASE,
)
_EXPLICIT_PANEL_INTENT_RE = re.compile(
    r"\b(?:4koma|2koma|comic(?:\s+strip)?|manga|split[\s-]*screen|multi[\s-]*panel|"
    r"two\s+panels?|diptych|collage|storyboard|grid\s+layout)\b"
    r"|四格|两格|二格|漫画分镜|多格分镜|拼图|分镜",
    re.IGNORECASE,
)
_SINGLE_FRAME_ANTI_SPLIT_NEGATIVE_TAGS = (
    "split screen",
    "2koma",
    "4koma",
    "comic",
    "manga",
    "multiple panels",
    "two panels",
    "diptych",
    "collage",
    "grid",
)
_EN_ORDINAL_GE2 = r"(?:second|third|fourth|fifth|2nd|3rd|4th|5th)"
_EN_ORDINAL_1 = r"(?:first|1st)"
_EN_ORDINAL_ANY = r"(?:first|second|third|fourth|fifth|1st|2nd|3rd|4th|5th)"
_EN_REF_NOUN = r"(?:image|img|photo|picture|pic)"
_EN_NUM_ANY = r"(?:1[0-2]|[1-9])(?![\dA-Za-z]|[./:]\d|-[A-Za-z])"
_EN_NUM_GE2 = r"(?:1[0-2]|[2-9])(?![\dA-Za-z]|[./:]\d|-[A-Za-z])"
_CJK_ORDINAL_NUM_ANY = r"(?:十[一二]?|[一二三四五六七八九]|1[0-2]|[1-9])(?!\d)"
_CJK_ORDINAL_NUM_GE2 = r"(?:十[一二]?|[二三四五六七八九]|1[0-2]|[2-9])(?!\d)"
# Structural boundary grammar (zero fragile character wordlists):
# - Chinese numerals (一..十二) require an explicit structural particle or punctuation boundary
#   right after the numeral so natural compounds like 原图五官/八字刘海/二人合照/四肢/十字架/
#   三角形/一模一样/图一乐 can never match.
# - Arabic digits (1..12) reject resolution/ratio/unit suffixes (2D/3D/4K/2.5D/3:4/3/4/1张/3个).
_CJK_HAN_BOUNDARY = r"(?=$|[\s,，。；;：:、!！?？\)）\]】]|[中里内上]?的|[中里内上和与及为是])"
_CJK_ARABIC_BOUNDARY = r"(?![\dA-Za-z张个位名只种幅号]|[./:]\d|-[A-Za-z])"
_CJK_NUM_ANY = rf"(?:(?:十[一二]?|[一二三四五六七八九]){_CJK_HAN_BOUNDARY}|(?:1[0-2]|[1-9]){_CJK_ARABIC_BOUNDARY})"
_CJK_NUM_GE2 = rf"(?:(?:十[一二]?|[二三四五六七八九]){_CJK_HAN_BOUNDARY}|(?:1[0-2]|[2-9]){_CJK_ARABIC_BOUNDARY})"
_CJK_LONG_NOUN = r"(?:图片|照片|底图|原图|图)"
_CJK_MULTI_NOUN = r"(?:图片|照片|底图|原图)"
_CJK_NON_REF_TU_STEM = r"(?<![意视构地企版试星插拼蓝画热路线截草配美修生发看改绘图])"

# Unambiguous English reference pointers (explicit ref/reference, image/img + 1..12, or #1..12).
_EN_REF_EXPLICIT = (
    rf"(?:(?:the\s+)?{_EN_ORDINAL_ANY}\s+ref(?:erence)?(?:\s+{_EN_REF_NOUN})?"
    rf"|ref(?:erence)?(?:\s+{_EN_REF_NOUN})?\s*#?\s*{_EN_NUM_ANY}"
    rf"|(?:image|img)\s*#?\s*{_EN_NUM_ANY}"
    rf"|(?:photo|picture|pic)\s*#\s*{_EN_NUM_ANY})"
)
# Contextual English ordinal image pointer ("the first image", "the second image") used only
# when multi-ref context is already established (references_trimmed or paired ordinals).
_EN_REF_ORDINAL_IMAGE = rf"(?:the\s+{_EN_ORDINAL_ANY}\s+(?:image|img))"
_EN_REF_CORE = rf"(?:{_EN_REF_EXPLICIT}|{_EN_REF_ORDINAL_IMAGE})"

# CJK reference pointers: longest-first noun alternation + compound-stem exclusion on bare 图.
_CJK_ORDINAL_CARD = rf"第\s*{_CJK_ORDINAL_NUM_ANY}\s*张\s*(?:参考)?{_CJK_LONG_NOUN}"
_CJK_EXPLICIT_REF = rf"参考{_CJK_LONG_NOUN}\s*{_CJK_NUM_ANY}"
_CJK_STANDALONE_REF = rf"(?:{_CJK_MULTI_NOUN}|{_CJK_NON_REF_TU_STEM}图)\s*{_CJK_NUM_ANY}"
_CJK_REF_IN_PAREN = rf"(?:{_CJK_ORDINAL_CARD}|{_CJK_EXPLICIT_REF}|(?:图片|照片|底图|原图|图)\s*{_CJK_NUM_ANY})"

_MULTI_REF_EXPLICIT_GE2_RE = re.compile(
    rf"(?:"
    rf"\b(?:the\s+)?{_EN_ORDINAL_GE2}\s+ref(?:erence)?(?:\s+{_EN_REF_NOUN})?\b"
    rf"|\bref(?:erence)?(?:\s+{_EN_REF_NOUN})?\s*#?\s*{_EN_NUM_GE2}\b"
    rf"|\b(?:image|img)\s*#?\s*{_EN_NUM_GE2}\b"
    rf"|\b(?:photo|picture|pic)\s*#\s*{_EN_NUM_GE2}\b"
    rf"|第\s*{_CJK_ORDINAL_NUM_GE2}\s*张\s*(?:参考)?{_CJK_LONG_NOUN}"
    rf"|参考{_CJK_LONG_NOUN}\s*{_CJK_NUM_GE2}"
    rf"|(?:{_CJK_MULTI_NOUN}|{_CJK_NON_REF_TU_STEM}图)\s*{_CJK_NUM_GE2}"
    rf")",
    re.IGNORECASE,
)
_EN_PAIRED_ORDINAL_1_RE = re.compile(rf"\bthe\s+{_EN_ORDINAL_1}\s+(?:image|img)\b", re.IGNORECASE)
_EN_PAIRED_ORDINAL_GE2_RE = re.compile(rf"\bthe\s+{_EN_ORDINAL_GE2}\s+(?:image|img)\b", re.IGNORECASE)

_PAREN_REF_INDEX_RE = re.compile(
    rf"\s*[\(（]\s*(?:{_EN_REF_CORE}|{_CJK_REF_IN_PAREN})\s*[\)）]",
    re.IGNORECASE,
)
_EN_PREP_REF_PHRASE_RE = re.compile(
    rf"(?:^|\s+)(?:as\s+)?(?:shown\s+in|seen\s+in|depicted\s+in|taken\s+from|based\s+on|"
    rf"referencing|matching|from|in|of|per|using)\s+{_EN_REF_CORE}\b",
    re.IGNORECASE,
)
_EN_POSSESSIVE_REF_RE = re.compile(rf"\b{_EN_REF_CORE}(?:'s|’s)\s+", re.IGNORECASE)
_EN_LEAD_LABEL_REF_RE = re.compile(
    rf"\b{_EN_REF_CORE}\s*(?::|\b(?:is|shows|depicts|provides|represents)\b)\s*",
    re.IGNORECASE,
)
_EN_BARE_REF_RE = re.compile(rf"\b{_EN_REF_CORE}\b", re.IGNORECASE)
_CJK_PREFIX_STRIP_RE = re.compile(
    rf"(?:来自|取自|参照|参考|按照|根据|采用|使用|用|从|以)(?:{_CJK_ORDINAL_CARD}|(?:参考)?{_CJK_LONG_NOUN}\s*{_CJK_NUM_ANY})"
    rf"(?:\s*(?:[中里内上]?的|[:：为是]))?"
)
_CJK_KEEP_PREP_REF_RE = re.compile(
    rf"(搭配|[在和与及把将按])(?:{_CJK_ORDINAL_CARD}|(?:参考)?{_CJK_LONG_NOUN}\s*{_CJK_NUM_ANY})"
    rf"(?:\s*(?:[中里内上]?的|[:：为是]))?"
)
_CJK_STANDALONE_REF_PHRASE_RE = re.compile(
    rf"(?:{_CJK_ORDINAL_CARD}|{_CJK_EXPLICIT_REF}|{_CJK_STANDALONE_REF})(?:\s*(?:[中里内上]?的|[:：为是]))?"
)


def detect_multi_reference_prompt(prompt: str) -> bool:
    """Return True when *prompt* structurally references multiple numbered reference images."""
    if not isinstance(prompt, str) or not prompt.strip():
        return False
    if _EXPLICIT_PANEL_INTENT_RE.search(prompt):
        return False
    if _MULTI_REF_EXPLICIT_GE2_RE.search(prompt):
        return True
    return bool(_EN_PAIRED_ORDINAL_1_RE.search(prompt) and _EN_PAIRED_ORDINAL_GE2_RE.search(prompt))


def _merge_anti_split_negative(negative: str) -> str:
    seen: set[str] = set()
    ordered: list[str] = []
    for raw in (negative, ", ".join(_SINGLE_FRAME_ANTI_SPLIT_NEGATIVE_TAGS)):
        if not isinstance(raw, str) or not raw.strip():
            continue
        for chunk in re.split(r"[,，\n]+", raw):
            token = " ".join(chunk.split()).strip()
            if not token:
                continue
            key = token.casefold()
            if key not in seen:
                seen.add(key)
                ordered.append(token)
    return ", ".join(ordered)


def adapt_prompt_for_single_reference_fallback(
    prompt: str,
    negative: str = "",
    *,
    references_trimmed: bool = False,
) -> tuple[str, str, bool]:
    """Rewrite multi-reference edit prompts when dispatched to a single-reference backend.

    When a multi-reference edit request is downgraded/trimmed to a single-reference
    backend (such as NAI dropping a secondary ``scene`` or ``pose`` reference),
    leaving ordinal reference pointers (e.g. ``first reference image (图一)`` /
    ``second reference image (图二)``) in the prompt encourages split-screen or
    multi-panel outputs. This structural rewrite strips numbered reference-image
    pointers, appends a single-frame composition constraint, and merges
    anti-split-panel exclusions into the negative prompt unless the user prompt
    explicitly requests comic/manga/panel framing.
    """
    if not isinstance(prompt, str) or not prompt.strip():
        return prompt, negative, False
    has_multi_ref = detect_multi_reference_prompt(prompt)
    if not references_trimmed and not has_multi_ref:
        return prompt, negative, False

    explicit_panel_intent = bool(_EXPLICIT_PANEL_INTENT_RE.search(prompt))
    if explicit_panel_intent:
        return prompt, negative, False
    cleaned = prompt
    cleaned = _PAREN_REF_INDEX_RE.sub("", cleaned)
    cleaned = _EN_POSSESSIVE_REF_RE.sub("", cleaned)
    cleaned = _EN_PREP_REF_PHRASE_RE.sub("", cleaned)
    cleaned = _EN_LEAD_LABEL_REF_RE.sub("", cleaned)
    cleaned = _EN_BARE_REF_RE.sub("", cleaned)
    cleaned = _CJK_PREFIX_STRIP_RE.sub("", cleaned)
    cleaned = _CJK_KEEP_PREP_REF_RE.sub(r"\1", cleaned)
    cleaned = _CJK_STANDALONE_REF_PHRASE_RE.sub("", cleaned)

    # Collapse residual whitespace, orphaned connectors and punctuation cleanly.
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"\s+([,.;:!?，。；：！？])", r"\1", cleaned)
    cleaned = re.sub(r"(?:^|(?<=[,，。；;：:]))\s*[把将]\s*[、,，和与及]+\s*", "", cleaned)
    cleaned = re.sub(r"(?:^|(?<=[,，。；;：:]))\s*[和与及、]+\s*", "", cleaned)
    cleaned = re.sub(r"([,，、])\s*([,，、])+", r"\1", cleaned)
    cleaned = re.sub(r"\(\s*\)|（\s*）", "", cleaned)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned).strip(" ,，;；、")
    if not cleaned:
        cleaned = prompt.strip()

    if not explicit_panel_intent and not _SINGLE_FRAME_POSITIVE_RE.search(cleaned):
        if cleaned.endswith((".", "!", "?", "。")):
            cleaned = f"{cleaned} Single continuous scene, full frame."
        else:
            cleaned = f"{cleaned}, single continuous scene, full frame"

    adapted_negative = negative if explicit_panel_intent else _merge_anti_split_negative(negative)
    return cleaned, adapted_negative, (cleaned != prompt or adapted_negative != negative)


def sanitize_polluted_nai_prompt(prompt: str) -> tuple[str, str]:
    """Defensive sanitizer for NAI prompts that accidentally carry raw JSON or massive CJK dumps.

    Normal NAI tag prompts and short natural prompts (including short Chinese
    prompts) are returned untouched with reason ``""``. Only raw structured JSON
    blobs (e.g. ``{"character": ...}``) or oversized (>1,500 chars) Chinese /
    meta-instruction dumps are rescued into clean English Danbooru tags.
    """
    if not isinstance(prompt, str):
        return "", ""
    stripped = prompt.strip()
    if not stripped:
        return stripped, ""

    suffix_match = _INJECTED_HOST_SUFFIX_RE.search(stripped)
    stripped_suffix = False
    if suffix_match is not None and suffix_match.start() > 0:
        prefix = stripped[:suffix_match.start()].rstrip()
        if prefix:
            stripped = prefix
            stripped_suffix = True

    has_json_blob = _looks_like_raw_json_blob(stripped)
    oversized = len(stripped) > 1500
    cjk_ratio = (_cjk_count(stripped) / max(1, len(stripped))) if stripped else 0.0
    has_meta_dump = bool(_TAG_META_NOISE_RE.search(stripped)) and (oversized or has_json_blob)

    reason = ""
    if has_json_blob:
        reason = "raw_json_blob"
    elif oversized and (cjk_ratio >= 0.15 or has_meta_dump):
        reason = "oversized_cjk_or_meta_dump"
    elif stripped_suffix:
        return stripped, "injected_host_scene_context"
    else:
        return prompt, ""

    # Try parsing an embedded JSON object (e.g. daily_outfit material payload).
    parsed_material: dict[str, Any] | None = None
    first_brace = stripped.find("{")
    last_brace = stripped.rfind("}")
    if first_brace >= 0 and last_brace > first_brace:
        candidate_json = stripped[first_brace:last_brace + 1]
        try:
            loaded = json.loads(candidate_json)
            if isinstance(loaded, dict):
                parsed_material = loaded
        except (TypeError, ValueError):
            parsed_material = None

    if isinstance(parsed_material, dict) and any(
        key in parsed_material for key in ("character", "wardrobe", "outfit_prompt", "agenda", "weather")
    ):
        rescued = build_deterministic_daily_outfit_tags(
            parsed_material,
            max_chars=MAX_FALLBACK_TAG_PROMPT_CHARS,
        )
        return rescued, reason

    # Rescue visual tags from both raw text (e.g. <Appearance> blocks inside truncated JSON)
    # and JSON-stripped text, while never leaking raw JSON keys or boilerplate prose.
    extracted = extract_appearance_tags(stripped, max_tags=16)

    # Strip embedded or truncated JSON objects before scanning loose English tag parts.
    if first_brace >= 0 and last_brace > first_brace and has_json_blob:
        without_json = stripped[:first_brace] + " " + stripped[last_brace + 1:]
    elif first_brace >= 0 and has_json_blob:
        without_json = stripped[:first_brace]
    else:
        without_json = stripped
    without_json = re.sub(r'\{[^{}]{0,4000}\}', " ", without_json)
    without_json = re.sub(r'"[^"\r\n]{1,64}"\s*:', " ", without_json)

    english_parts = [
        part.replace("_", " ").strip()
        for part in _split_tag_candidates(without_json)
        if _is_valid_english_tag(part.replace("_", " "))
    ]

    tags: list[str] = []
    if extracted:
        tags.extend(("1girl", "solo"))
    tags.extend(extracted[:14])
    tags.extend(english_parts[:14])
    tags = _dedupe_tags(tags)
    if len(tags) < 3:
        tags = ["1girl", "solo", "upper body", "casual outfit", "natural lighting", "clean composition", "no text"]
    else:
        tags.extend(("clean composition", "no text"))

    return _join_tags_bounded(tags, max_chars=MAX_FALLBACK_TAG_PROMPT_CHARS), reason


__all__ = [
    "AuthoredPrompt",
    "ImageBackendProfile",
    "MAX_PREFERRED_ROUTE_CHARS",
    "NAI_WEIGHT_SYNTAX_RE",
    "PROMPT_AUTHORING_KIND",
    "TAG_BASED_BACKENDS",
    "adapt_prompt_for_single_reference_fallback",
    "author_daily_outfit_prompt",
    "author_scene_image_prompt",
    "build_deterministic_daily_outfit_tags",
    "build_deterministic_scene_tags",
    "compact_visual_persona",
    "detect_cross_backend_nai_weight_warnings",
    "detect_image_prompt_mode",
    "detect_multi_reference_prompt",
    "extract_appearance_tags",
    "find_nai_weight_expressions",
    "infer_scene_includes_character",
    "normalize_and_validate_natural_prompt",
    "normalize_and_validate_tag_prompt",
    "normalize_preferred_route",
    "sanitize_polluted_nai_prompt",
]
