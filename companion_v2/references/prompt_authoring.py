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
from collections.abc import Callable, Mapping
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
from companion_v2.execution.models import TaskError, encode_prompt
from companion_v2.model_gateway.models import ModelEnvelope

from .outfit_season import allows_daily_outfit, has_halloween_marker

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
)
_COMFY_NATURAL_NODE_CLASSES = frozenset({
    "EmptyFlux2LatentImage", "FluxGuidance", "ModelSamplingFlux",
    "CLIPTextEncodeFlux", "CLIPTextEncodeQwenImage",
})
_COMFY_TAG_NODE_CLASSES = frozenset({
    "AnimaPromptPlusClipEncode",
})
NAI_WEIGHT_SYNTAX_RE = re.compile(r"(?<!\w)-?\d+(?:\.\d+)?::(?:(?!::)[^\r\n])+::")
_NON_CHARACTER_SCENE_RE = re.compile(
    r"\bno[\s_-]*humans?\b|\bno[\s_-]*people\b|\bno[\s_-]*person\b"
    r"|\b(?:scenery|landscape|still[\s_-]*life|object|background)[\s_-]*only\b"
    r"|无人物|没有人物|没有人|不含人物|不含角色|纯风景|纯景物|纯静物|纯物件|纯背景"
    r"|不要人物|不要角色|别画人|别画角色|不要画人|不要画角色",
    re.IGNORECASE,
)
_SELFIE_SCENE_RE = re.compile(r"自拍|selfie|self[\s._-]*portrait|合照|同框", re.IGNORECASE)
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
    r"(?:发|瞳|眼|眸|肤|身高|体型|身材|脸|眉|唇|耳|尾|角|翼|翼|穿|衣|裙|裤|鞋|帽|袜|"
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

# Deterministic Chinese -> English Danbooru visual lexicons for zero-token fallback.
_APPEARANCE_LEXICON: tuple[tuple[str, str], ...] = (
    # Hair length & style (more specific first)
    ("齐肩", "shoulder-length hair"),
    ("齐腰", "waist-length hair"),
    ("及腰", "waist-length hair"),
    ("超长发", "very long hair"),
    ("长直发", "long straight hair"),
    ("长卷发", "long wavy hair"),
    ("大波浪", "wavy hair"),
    ("低双马尾", "low twintails"),
    ("双马尾", "twintails"),
    ("高马尾", "high ponytail"),
    ("侧马尾", "side ponytail"),
    ("马尾", "ponytail"),
    ("双丸子头", "double bun"),
    ("丸子头", "hair bun"),
    ("双麻花辫", "twin braids"),
    ("麻花辫", "braid"),
    ("公主切", "hime cut"),
    ("波波头", "bob cut"),
    ("狼尾", "wolf cut"),
    ("短发", "short hair"),
    ("中长发", "medium hair"),
    ("长发", "long hair"),
    ("卷发", "wavy hair"),
    ("直发", "straight hair"),
    ("呆毛", "ahoge"),
    ("齐刘海", "blunt bangs"),
    ("空气刘海", "wispy bangs"),
    ("斜刘海", "swept bangs"),
    ("刘海", "bangs"),
    # Hair colors
    ("乌黑", "black hair"),
    ("黑发", "black hair"),
    ("黑色头发", "black hair"),
    ("银白发", "silver hair"),
    ("银发", "silver hair"),
    ("白发", "white hair"),
    ("金发", "blonde hair"),
    ("浅金发", "light blonde hair"),
    ("棕发", "brown hair"),
    ("茶色头发", "light brown hair"),
    ("栗色头发", "chestnut hair"),
    ("红发", "red hair"),
    ("酒红发", "burgundy hair"),
    ("粉发", "pink hair"),
    ("蓝发", "blue hair"),
    ("紫发", "purple hair"),
    ("绿发", "green hair"),
    ("灰发", "grey hair"),
    # Eye colors
    ("异瞳", "heterochromia"),
    ("黑瞳", "black eyes"),
    ("黑眼", "black eyes"),
    ("棕瞳", "brown eyes"),
    ("茶瞳", "light brown eyes"),
    ("琥珀瞳", "amber eyes"),
    ("琥珀眼", "amber eyes"),
    ("金瞳", "golden eyes"),
    ("蓝瞳", "blue eyes"),
    ("碧眼", "blue eyes"),
    ("天蓝瞳", "light blue eyes"),
    ("红瞳", "red eyes"),
    ("赤瞳", "crimson eyes"),
    ("绿瞳", "green eyes"),
    ("翠瞳", "emerald eyes"),
    ("紫瞳", "purple eyes"),
    ("粉瞳", "pink eyes"),
    ("灰瞳", "grey eyes"),
    ("银瞳", "silver eyes"),
    # Distinct facial & species traits
    ("泪痣", "mole under eye"),
    ("雀斑", "freckles"),
    ("虎牙", "fang"),
    ("猫耳", "cat ears"),
    ("猫尾", "cat tail"),
    ("狐耳", "fox ears"),
    ("狐尾", "fox tail"),
    ("兔耳", "rabbit ears"),
    ("狼耳", "wolf ears"),
    ("犬耳", "dog ears"),
    ("精灵耳", "pointy ears"),
    ("尖耳", "pointy ears"),
    ("龙角", "dragon horns"),
    ("恶魔角", "demon horns"),
    ("光环", "halo"),
    ("眼镜", "glasses"),
    ("圆框眼镜", "round eyewear"),
    ("金丝眼镜", "thin-rimmed glasses"),
    ("发卡", "hairclip"),
    ("发夹", "hairpin"),
    ("蝴蝶结", "hair ribbon"),
    ("发带", "hairband"),
    ("耳环", "earrings"),
    ("白皙", "fair skin"),
    ("娇小", "petite"),
    ("高挑", "tall slender"),
)

_HOMEWEAR = (("家居服", "cozy loungewear"), ("居家服", "cozy loungewear"))

_GARMENT_LEXICON: tuple[tuple[str, str], ...] = (
    # Colors / tones
    ("米白", "cream white"),
    ("奶白", "ivory white"),
    ("纯白", "white"),
    ("白色", "white"),
    ("深蓝", "navy blue"),
    ("藏青", "navy blue"),
    ("浅蓝", "light blue"),
    ("天蓝", "sky blue"),
    ("蓝色", "blue"),
    ("浅绿", "pastel green"),
    ("薄荷绿", "mint green"),
    ("墨绿", "dark green"),
    ("橄榄绿", "olive green"),
    ("浅粉", "pastel pink"),
    ("樱花粉", "soft pink"),
    ("粉色", "pink"),
    ("酒红", "burgundy"),
    ("砖红", "rust red"),
    ("红色", "red"),
    ("浅黄", "pastel yellow"),
    ("鹅黄", "butter yellow"),
    ("卡其", "khaki"),
    ("驼色", "camel beige"),
    ("燕麦色", "oatmeal beige"),
    ("米色", "beige"),
    ("棕色", "brown"),
    ("焦糖色", "caramel brown"),
    ("浅灰", "light grey"),
    ("深灰", "charcoal grey"),
    ("灰色", "grey"),
    ("黑色", "black"),
    ("淡紫", "lavender"),
    ("紫色", "purple"),
    # Garments & layers
    ("针织开衫", "knit cardigan"),
    ("开衫", "cardigan"),
    ("针织衫", "knit sweater"),
    ("高领毛衣", "turtleneck sweater"),
    ("毛衣", "sweater"),
    ("风衣", "trench coat"),
    ("大衣", "long coat"),
    ("羽绒服", "puffer jacket"),
    ("棉服", "quilted winter jacket"),
    ("牛仔外套", "denim jacket"),
    ("皮夹克", "leather jacket"),
    ("夹克", "jacket"),
    ("西装外套", "blazer"),
    ("小西装", "tailored blazer"),
    ("外套", "casual jacket"),
    ("连帽卫衣", "hoodie"),
    ("卫衣", "sweatshirt"),
    ("白衬衫", "white collared shirt"),
    ("衬衫", "collared shirt"),
    ("衬衣", "blouse"),
    ("雪纺衫", "chiffon blouse"),
    ("打底衫", "fitted long-sleeve top"),
    ("短袖", "short-sleeve top"),
    ("T恤", "t-shirt"),
    ("t恤", "t-shirt"),
    ("吊带裙", "sundress"),
    ("碎花裙", "floral dress"),
    ("连衣裙", "dress"),
    ("百褶裙", "pleated skirt"),
    ("格纹裙", "plaid skirt"),
    ("半身长裙", "long skirt"),
    ("长裙", "long skirt"),
    ("短裙", "mini skirt"),
    ("半身裙", "skirt"),
    ("阔腿裤", "wide-leg pants"),
    ("牛仔裤", "jeans"),
    ("休闲裤", "casual pants"),
    ("西装裤", "tailored trousers"),
    ("长裤", "long pants"),
    ("短裤", "shorts"),
    ("背带裤", "overalls"),
    *_HOMEWEAR,
    ("睡衣", "pajamas"),
    ("运动服", "sportswear"),
    ("制服", "uniform"),
    ("水手服", "sailor uniform"),
    ("汉服", "hanfu"),
    ("旗袍", "cheongsam"),
    ("和服", "kimono"),
    ("洛丽塔", "lolita fashion"),
    # Footwear & accessories
    ("短靴", "ankle boots"),
    ("长靴", "knee boots"),
    ("靴子", "boots"),
    ("乐福鞋", "loafers"),
    ("帆布鞋", "canvas sneakers"),
    ("运动鞋", "sneakers"),
    ("小皮鞋", "mary janes"),
    ("单鞋", "flat shoes"),
    ("凉鞋", "sandals"),
    ("围巾", "scarf"),
    ("贝雷帽", "beret"),
    ("渔夫帽", "bucket hat"),
    ("鸭舌帽", "baseball cap"),
    ("帽子", "hat"),
    ("帆布包", "tote bag"),
    ("斜挎包", "crossbody bag"),
    ("单肩包", "shoulder bag"),
    ("手提包", "handbag"),
    ("双肩包", "backpack"),
    ("雨伞", "umbrella"),
    ("透明伞", "clear umbrella"),
    ("项链", "delicate necklace"),
    ("丝袜", "tights"),
    ("长袜", "knee-high socks"),
    # Fit / style descriptors
    ("宽松", "relaxed fit"),
    ("修身", "fitted silhouette"),
    ("叠穿", "layered outfit"),
    ("轻便", "lightweight casual"),
    ("休闲", "casual outfit"),
    ("便装", "everyday casual outfit"),
    ("通勤", "smart casual"),
    ("学院风", "preppy style"),
    ("复古", "vintage style"),
    ("日系", "japanese casual fashion"),
    ("极简", "minimalist fashion"),
    ("森系", "mori girl style"),
    ("温柔", "soft feminine style"),
)

_SCENE_LEXICON: tuple[tuple[str, str], ...] = (
    # Time of day & lighting
    ("清晨", "early morning, soft dawn light"),
    ("早上", "morning sunlight"),
    ("早晨", "morning sunlight"),
    ("上午", "bright morning daylight"),
    ("中午", "midday natural light"),
    ("午后", "warm afternoon sunlight"),
    ("下午", "afternoon natural light"),
    ("傍晚", "evening, golden hour"),
    ("黄昏", "sunset, warm golden light"),
    ("日落", "sunset glow"),
    ("夜里", "night, warm ambient light"),
    ("夜晚", "nighttime, cozy ambient light"),
    ("深夜", "late night, soft warm lamp light"),
    ("晚上", "evening, warm indoor lighting"),
    ("路灯", "warm streetlamp light"),
    ("阳光", "warm sunlight"),
    ("自然光", "soft natural light"),
    # Weather / surface cues
    ("雨停", "after rain, wet stone pavement, reflections"),
    ("雨后", "after rain, damp street reflections"),
    ("小雨", "light rain, overcast soft light"),
    ("下雨", "rainy weather, soft diffused light"),
    ("大雪", "snowfall, cool winter light"),
    ("下雪", "snowy scene, soft winter light"),
    ("起风", "gentle breeze"),
    ("晴朗", "clear sky, natural daylight"),
    # Locations & occasions
    ("展馆", "modern exhibition hall, contemporary architecture"),
    ("美术馆", "art gallery interior, soft architectural lighting"),
    ("博物馆", "museum hall, natural skylight"),
    ("广场", "open city plaza, outdoor walkway"),
    ("老街", "quiet old town street"),
    ("街角", "cozy street corner"),
    ("街道", "city street"),
    ("河边", "peaceful riverside walkway"),
    ("江边", "waterfront promenade"),
    ("海边", "seaside boardwalk"),
    ("公园", "green park pathway, dappled tree shade"),
    ("校园", "university campus walkway"),
    ("图书馆", "quiet sunlit library"),
    ("书店", "cozy bookstore interior"),
    ("咖啡厅", "cozy cafe interior, window light"),
    ("咖啡馆", "cozy cafe interior, window light"),
    ("咖啡店", "cozy cafe interior, window light"),
    ("奶茶店", "bright tea shop"),
    ("餐厅", "warm casual restaurant"),
    ("花店", "flower shop, fresh blooms"),
    ("商场", "bright modern shopping gallery"),
    ("车站", "train station platform"),
    ("地铁", "modern subway station"),
    ("办公室", "clean modern studio office"),
    ("窗边", "by the window, soft window light"),
    ("阳台", "sunlit balcony"),
    ("卧室", "cozy bedroom interior"),
    ("客厅", "warm living room interior"),
    ("小房间", "cozy small room interior"),
    ("房间", "cozy room interior"),
    ("厨房", "warm home kitchen interior"),
    ("书桌", "wooden desk"),
    ("木桌", "wooden table"),
    ("桌上", "on wooden desk"),
    ("桌子", "wooden desk"),
    ("画板", "drawing board, sketchbook"),
    ("画架", "wooden easel"),
    ("铅笔", "pencils"),
    ("台灯", "warm desk lamp"),
    ("暖光", "warm ambient glow"),
    ("窗外", "night view outside window"),
    ("窗户", "window"),
    ("笔记本", "open notebook"),
    ("书架", "wooden bookshelf"),
    ("居家", "cozy indoor room"),
    # Still-life objects & actions
    ("热茶", "cup of hot tea, gentle steam"),
    ("热牛奶", "mug of warm milk"),
    ("咖啡", "cup of coffee"),
    ("摊开的书", "open book"),
    ("打开的书", "open book"),
    ("看书", "reading a book"),
    ("读书", "reading a book"),
    ("买花", "holding a small bouquet of fresh flowers"),
    ("鲜花", "fresh flowers"),
    ("散步", "casual stroll outdoors"),
    ("自拍", "candid selfie"),
    ("插画", "soft illustration style"),
    ("静物", "still life"),
    ("风景", "scenery, atmospheric landscape"),
    ("石板路", "wet stone pavement"),
)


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


def _translate_lexicon(text: str, lexicon: tuple[tuple[str, str], ...], *, limit: int = 16) -> list[str]:
    if not isinstance(text, str) or not text:
        return []
    matched: list[str] = []
    seen_spans: list[tuple[int, int]] = []
    for needle, replacement in lexicon:
        start = text.find(needle)
        if start < 0:
            continue
        end = start + len(needle)
        # Prefer longer specific Chinese compounds (e.g. "齐肩黑发" -> "shoulder-length hair" + "black hair",
        # while avoiding matching "短裙" inside a longer already-consumed compound when exact overlap occurs).
        if any(s <= start and end <= e for s, e in seen_spans):
            continue
        seen_spans.append((start, end))
        for tag in replacement.split(","):
            cleaned = tag.strip()
            if cleaned:
                matched.append(cleaned)
        if len(matched) >= limit:
            break
    return _dedupe_tags(matched)


def extract_appearance_tags(
    persona: str = "",
    role_profile: Mapping[str, Any] | None = None,
    *,
    max_tags: int = 24,
) -> list[str]:
    """Extract clean English Danbooru appearance tags from persona and role profile.

    Safely parses ``<Appearance>`` / ``[appearance]`` blocks, labeled visual lines,
    explicit English Danbooru tag lines, and structured ``role.profile`` fields
    without ever emitting raw JSON, URLs, secrets, or Chinese sentences.
    """
    extracted: list[str] = []
    bounded_persona = _clean_text(persona, max_chars=4000)

    def _consume_visual_text(raw: str, *, allow_cjk_lexicon: bool = True) -> None:
        if not raw:
            return
        for part in _split_tag_candidates(raw):
            normalized = part.replace("_", " ").strip()
            if _is_valid_english_tag(normalized):
                extracted.append(normalized)
            elif allow_cjk_lexicon and _has_cjk(part):
                extracted.extend(_translate_lexicon(part, _APPEARANCE_LEXICON, limit=12))

    # 1. Explicit XML-like visual blocks: <Appearance>...</Appearance>, <Visual>...</Visual>, etc.
    for match in _APPEARANCE_XML_RE.finditer(bounded_persona):
        _consume_visual_text(match.group(2), allow_cjk_lexicon=True)

    # 2. Explicit bracket sections: [appearance] ... / [外貌标签] ...
    for match in _APPEARANCE_BRACKET_RE.finditer(bounded_persona):
        _consume_visual_text(match.group(1), allow_cjk_lexicon=True)

    # 3. Labeled single lines: Appearance: ... / 外貌标签：... / 发型：... / 瞳色：...
    for match in _APPEARANCE_LINE_RE.finditer(bounded_persona):
        _consume_visual_text(match.group(1), allow_cjk_lexicon=True)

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
        for field_name in ("appearance_points", "hair", "eyes", "appearance", "species"):
            raw_val = role_profile.get(field_name)
            if isinstance(raw_val, str) and raw_val.strip():
                _consume_visual_text(raw_val[:600], allow_cjk_lexicon=True)

    # 6. If nothing was found from explicit sections/fields, scan short visual cues in persona text
    if not extracted and bounded_persona:
        extracted.extend(_translate_lexicon(bounded_persona[:2000], _APPEARANCE_LEXICON, limit=12))

    return _dedupe_tags(extracted)[:max_tags]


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


def _classify_comfyui_workflow_mode(workflows: Any, *, operation: str = "generate") -> str:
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
            for key, value in workflows.items():
                if key != op_key and isinstance(value, Mapping):
                    entries.append(value)
    elif isinstance(workflows, (list, tuple)):
        for item in workflows:
            if isinstance(item, Mapping):
                entries.append(item)
    if not entries:
        return "tag"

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
    return "tag"


def infer_scene_includes_character(scene_prompt: str) -> bool:
    """Return whether a background/proactive scene description implies the character appears."""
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


def _classify_route_name(
    route: str,
    *,
    settings: Mapping[str, Any],
    nai: Mapping[str, Any],
    operation: str = "generate",
) -> ImageBackendProfile | None:
    if not isinstance(route, str) or not route:
        return None
    normalized = route.strip().lower()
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
            mode = _classify_comfyui_workflow_mode(comfy_cfg.get("workflows"), operation=operation)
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


def _profile_from_output_configuration(config: Mapping[str, Any], *, operation: str = "generate") -> ImageBackendProfile | None:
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
    for route in routes:
        profile = _classify_route_name(route, settings=settings, nai=nai, operation=operation)
        if profile is not None:
            return profile
    return None


def _profile_from_backend_object(backend: Any, *, operation: str = "generate") -> ImageBackendProfile | None:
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
                for sub in routes_fn(operation):
                    sub_ops = getattr(sub, "operations", ())
                    if operation in sub_ops or not sub_ops:
                        sub_profile = _profile_from_backend_object(sub, operation=operation)
                        if sub_profile is not None:
                            return sub_profile
            except Exception:
                pass
        cfg = getattr(backend, "config", None)
        if isinstance(cfg, Mapping):
            return _profile_from_output_configuration(cfg, operation=operation)
    return None


def detect_image_prompt_mode(
    *,
    app: Any = None,
    port: Any = None,
    context: Any = None,
    operation: str = "generate",
) -> ImageBackendProfile:
    """Detect whether the active image route expects English Danbooru tags or natural language."""
    # 1. Explicit helper exposed on the host port (e.g. NativeExtensionRegistry.image_prompt_backend_info)
    info_fn = getattr(port, "image_prompt_backend_info", None)
    if callable(info_fn):
        try:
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
                profile = _profile_from_output_configuration(cfg_reader(), operation=operation)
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
            profile = _profile_from_backend_object(backend, operation=operation)
            if profile is not None:
                return profile

    # 4. Explicit role preference override (only explicit "nai" forces tag mode when backend is unknown)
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
    accept_text: Callable[[str], bool] | None = None,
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
    # Inspect the decoded prompt before the English-only filter discards individual tags.
    if accept_text is not None and not accept_text(text):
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
    accept_text: Callable[[str], bool] | None = None,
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
    if accept_text is not None and not accept_text(text):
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


def _garment_tags(suggested: Mapping[str, Any]) -> tuple[str, ...]:
    tags = suggested.get("tags")
    if isinstance(tags, str):
        return (tags,)
    if isinstance(tags, (list, tuple)):
        return tuple(tag for tag in tags if isinstance(tag, str))
    return ()


def _manual_garment_name(suggested: Any) -> str | None:
    if isinstance(suggested, Mapping) and suggested.get("selection_source") == "manual":
        return suggested.get("name")
    return None


def _daily_outfit_material(material: Mapping[str, Any]) -> tuple[dict[str, Any], bool]:
    """Keep ineligible clothing out of both the author request and its fallback."""
    day = material.get("date", "")
    role = dict(material["character"]) if isinstance(material.get("character"), Mapping) else {}
    wardrobe = dict(material["wardrobe"]) if isinstance(material.get("wardrobe"), Mapping) else {}
    result = {**material, "character": role, "wardrobe": wardrobe}
    # Keep identity cues from a mixed persona without forwarding its holiday outfit.
    for key, value in tuple(role.items()):
        if isinstance(value, str) and not allows_daily_outfit(day, value):
            role.pop(key)
            if key == "persona":
                tags = [tag for tag in extract_appearance_tags(value) if allows_daily_outfit(day, tag)]
                if tags:
                    role[key] = "<Appearance>" + ", ".join(tags) + "</Appearance>"
    if isinstance(material.get("agenda"), (list, tuple)):
        result["agenda"] = [
            item for item in material["agenda"] if isinstance(item, Mapping)
            and allows_daily_outfit(day, str(item.get("activity", "")), str(item.get("detail", "")))
        ]
    suggested = wardrobe.get("suggested_garment")
    if isinstance(suggested, Mapping):
        tags = _garment_tags(suggested)
        wardrobe["suggested_garment"] = {**suggested, "tags": tags}
        fields = (str(suggested.get("name") or ""), str(suggested.get("details") or ""), *tags)
        if _manual_garment_name(suggested):
            result.pop("outfit_prompt", None)
            role.pop("clothing", None)
            wardrobe.pop("preferences", None)
            return result, has_halloween_marker(*fields)
        if not allows_daily_outfit(day, *fields):
            wardrobe.pop("suggested_garment")
    for source, key in ((result, "outfit_prompt"), (wardrobe, "preferences")):
        if not allows_daily_outfit(day, str(source.get(key) or "")):
            source.pop(key)
    return result, False


def _garment_tags_from_text(text: str) -> list[str]:
    tags = ["halloween"] if has_halloween_marker(text) else []
    for part in _split_tag_candidates(text):
        normalized = part.replace("_", " ").strip()
        if _is_valid_english_tag(normalized):
            tags.append(normalized)
    tags.extend(_translate_lexicon(text, _GARMENT_LEXICON, limit=14))
    return _dedupe_tags(tags)


def build_deterministic_daily_outfit_tags(
    material: Mapping[str, Any],
    *,
    has_identity_reference: bool = False,
    max_chars: int = MAX_FALLBACK_TAG_PROMPT_CHARS,
) -> str:
    """Zero-token deterministic Danbooru tag fallback for daily outfit generation.

    Strictly bounded (<= 600 chars), zero Chinese characters, zero raw JSON.
    """
    material, _ = _daily_outfit_material(material)
    role = material.get("character") if isinstance(material.get("character"), Mapping) else {}
    persona = str(role.get("persona") or "")
    weather = material.get("weather") if isinstance(material.get("weather"), Mapping) else None
    wardrobe = material.get("wardrobe") if isinstance(material.get("wardrobe"), Mapping) else {}
    agenda = material.get("agenda") if isinstance(material.get("agenda"), (list, tuple)) else ()
    outfit_prompt = str(material.get("outfit_prompt") or "").strip()

    appearance_tags = extract_appearance_tags(persona, role, max_tags=14 if has_identity_reference else 20)
    subject = _infer_subject_tag(role, appearance_tags)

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
        garment_sources.extend(suggested.get("tags", ()))
    prefs = wardrobe.get("preferences")
    if isinstance(prefs, str) and prefs.strip():
        garment_sources.append(prefs.strip())
    if isinstance(role.get("clothing"), str) and role["clothing"].strip():
        garment_sources.append(role["clothing"].strip())
    garment_text = " , ".join(garment_sources)

    garment_tags = _garment_tags_from_text(garment_text)
    if not garment_tags:
        garment_tags = _temperature_outfit_fallback(weather)

    # Extract scene / occasion tags from agenda
    agenda_text = " ".join(
        f"{item.get('activity', '')} {item.get('detail', '')}"
        for item in agenda[:6]
        if isinstance(item, Mapping)
    )
    scene_tags = _translate_lexicon(agenda_text, _SCENE_LEXICON, limit=6)
    weather_tags = _weather_tags(weather)

    tags: list[str] = [subject, "solo", "full body", "standing", "looking at viewer"]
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
) -> str:
    """Zero-token deterministic Danbooru tag fallback for scene/life/proactive images."""
    cleaned = _clean_text(scene_prompt, max_chars=1500)
    # Translate before English tag validation can discard the selected garment.
    # Keep explicit homewear ahead of the color cues in a crowded scene.
    garments = (_translate_lexicon(cleaned, _HOMEWEAR + _GARMENT_LEXICON, limit=6)
                if include_character and not _looks_like_raw_json_blob(cleaned) else [])

    def bounded(tags):
        # Keep ordinary tag order, but give explicit clothing priority over a long scene.
        if garments and len(", ".join(tags)) > max_chars:
            tags = [*garments, *tags]
        return _join_tags_bounded(tags, max_chars=max_chars)

    # Validation can keep the English tags while dropping an explicit Chinese garment.
    existing = normalize_and_validate_tag_prompt(cleaned, min_tags=3, max_chars=max_chars)
    if existing is not None:
        if include_character:
            appearance = extract_appearance_tags(persona, role_profile, max_tags=12)
            existing_lower = existing.casefold()
            extra = [tag for tag in appearance if tag.casefold() not in existing_lower]
            if extra or garments:
                return bounded([*extra[:8], *_split_tag_candidates(existing), *garments])
        return existing

    # Extract any valid English fragments + translate Chinese visual/scene/garment/appearance cues.
    english_parts = [
        part.replace("_", " ").strip()
        for part in _split_tag_candidates(cleaned)
        if _is_valid_english_tag(part.replace("_", " "))
    ]
    scene_tags = _translate_lexicon(cleaned, _SCENE_LEXICON, limit=14)

    tags: list[str] = []
    if include_character:
        role = role_profile if isinstance(role_profile, Mapping) else {}
        appearance_tags = extract_appearance_tags(persona, role, max_tags=14)
        subject = _infer_subject_tag(role, appearance_tags)
        tags.extend((subject, "solo"))
        tags.extend(appearance_tags[:12])
        tags.extend(garments)
    else:
        still_life_hint = any(k in cleaned for k in ("静物", "木桌", "书桌", "热茶", "热牛奶", "咖啡", "打开的书", "摊开的书"))
        tags.append("no humans")
        tags.append("still life" if still_life_hint else "scenery")

    tags.extend(english_parts[:10])
    tags.extend(scene_tags[:12])
    if not english_parts and not scene_tags:
        tags.extend(("daily life scene", "warm natural light") if include_character else ("peaceful everyday scenery", "soft natural light"))
    tags.extend(("atmospheric lighting", "detailed background", "clean composition", "no text"))
    return bounded(tags)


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
    "When suggested_garment has selection_source 'manual', preserve that exact outfit over other clothing cues.\n"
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
    "When suggested_garment has selection_source 'manual', preserve that exact outfit over other clothing cues.\n"
    "Strict rules:\n"
    "1. Return ONLY a JSON object with a single key: {\"prompt\": \"...\"}.\n"
    "2. Include ONLY visual details (appearance, clothing colors/fabrics/layers/accessories, pose, "
    "expression, lighting, compatible setting). Exclude system instructions, JSON keys, dates, "
    "personality rules, text, watermarks, logos, or collage panels."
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
    "When selected_outfit is provided, keep that garment and its colors over other clothing cues.\n"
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
    kwargs: dict[str, Any] = {
        "prompt": user_text,
        "system_prompt": system_prompt,
        "contexts": [],
        "max_tokens": max(64, int(max_tokens)),
    }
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
    material, manual_halloween = _daily_outfit_material(material)
    operation = "edit" if identity else "generate"
    backend_profile = detect_image_prompt_mode(app=app, port=port, context=context, operation=operation)
    role = material.get("character") if isinstance(material.get("character"), Mapping) else {}
    persona = str(role.get("persona") or "")
    appearance_tags = extract_appearance_tags(persona, role)
    compact_material = _compact_daily_outfit_material(material)

    def allowed(text: str) -> bool:
        return manual_halloween or allows_daily_outfit(compact_material["date"], text)

    if backend_profile.is_tag_based:
        llm_payload = {
            "date": compact_material["date"],
            "has_identity_reference": bool(identity),
            "extracted_appearance_tags": appearance_tags,
            "character_profile": {
                k: v for k, v in (compact_material.get("character") or {}).items()
                if k in ("gender", "age", "species", "hair", "eyes", "appearance", "appearance_points", "clothing", "persona")
            },
            "wardrobe": compact_material.get("wardrobe") or {},
            "weather": compact_material.get("weather"),
            "agenda": compact_material.get("agenda") or [],
        }
        if "outfit_prompt" in compact_material:
            llm_payload["outfit_prompt"] = compact_material["outfit_prompt"]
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
            validated = normalize_and_validate_tag_prompt(raw, accept_text=allowed)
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
        validated = normalize_and_validate_natural_prompt(raw, accept_text=allowed)
        if validated is not None:
            return AuthoredPrompt(
                prompt=validated,
                mode="natural",
                backend=backend_profile.backend,
                strategy="llm_natural",
            )

    # The Image fallback's plan slot names the chosen garment, never the displaced calendar plan.
    if selected := _manual_garment_name(compact_material["wardrobe"].get("suggested_garment")):
        compact_material = {**compact_material, "outfit_prompt": selected}
    compact_prompt = fallback_instruction + "\n" + encode_prompt(compact_material)
    return AuthoredPrompt(
        prompt=compact_prompt,
        mode="natural",
        backend=backend_profile.backend,
        strategy="compact_natural",
    )


async def author_scene_image_prompt(
    *,
    app: Any,
    port: Any,
    context: Any,
    scene_prompt: str,
    selected_outfit: Mapping[str, str] | None = None,
    include_character: bool | None = None,
    role_profile: Mapping[str, Any] | None = None,
    persona: str = "",
    identity: str | None = None,
    at: datetime | None = None,
    source: str = "background_scene",
    author_llm: Any = None,
) -> AuthoredPrompt:
    """Author a backend-appropriate prompt for sibling background scene generators.

    Covers ``qzone.life_image`` and proactive generated images. On natural-language
    backends, clean scene prompts pass through untouched; on tag-based backends
    (NAI / SD WebUI / ComfyUI), Chinese prose or JSON is converted into pure
    comma-separated English Danbooru tags via ``image.prompt_authoring`` with a
    zero-token deterministic fallback.
    """
    cleaned = " ".join(str(scene_prompt or "").split())[:1500]
    observed_at = at if isinstance(at, datetime) else datetime.now(timezone.utc)
    operation = "edit" if identity else "generate"
    backend_profile = detect_image_prompt_mode(app=app, port=port, context=context, operation=operation)

    if not backend_profile.is_tag_based:
        return AuthoredPrompt(
            prompt=cleaned,
            mode="natural",
            backend=backend_profile.backend,
            strategy="passthrough_natural",
        )

    effective_include_char = (
        include_character if type(include_character) is bool
        else infer_scene_includes_character(cleaned)
    )
    outfit = selected_outfit if effective_include_char else None
    scene = f"{outfit['prompt']}, {cleaned}"[:1500] if outfit else cleaned

    def allowed(text: str) -> bool:
        # Keep an explicitly chosen holiday outfit even outside October.
        return (not outfit or has_halloween_marker(outfit["prompt"])
                or allows_daily_outfit(outfit["local_date"], text))

    def seasonal_tags(tags: str) -> str:
        # Persona or scene tags can reintroduce holiday clothing after validation.
        if allowed(tags):
            return tags
        return ", ".join(tag for tag in _split_tag_candidates(tags) if allowed(tag)) or "solo, portrait"

    # If the prompt is already pure English Danbooru tags and does not need character injection, reuse directly.
    if not _has_cjk(scene) and not _looks_like_raw_json_blob(scene):
        already_tags = normalize_and_validate_tag_prompt(
            scene, min_tags=3, max_chars=MAX_LLM_TAG_PROMPT_CHARS, accept_text=allowed)
        if already_tags is not None:
            if effective_include_char:
                appearance = extract_appearance_tags(persona, role_profile, max_tags=10)
                if appearance:
                    lowered = already_tags.casefold()
                    missing = [tag for tag in appearance if tag.casefold() not in lowered]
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
                prompt=seasonal_tags(already_tags),
                mode="tag",
                backend=backend_profile.backend,
                strategy="passthrough_tag",
            )

    appearance_tags = extract_appearance_tags(persona, role_profile) if effective_include_char else []
    llm_payload = {
        "source": source,
        "include_character": effective_include_char,
        "has_identity_reference": bool(identity),
        "scene_description": cleaned[:800],
        "extracted_appearance_tags": appearance_tags,
    }
    if outfit:
        llm_payload["selected_outfit"] = outfit["prompt"]
    raw = await _invoke_prompt_authoring_llm(
        app=app,
        port=port,
        context=context,
        at=observed_at,
        system_prompt=_SCENE_TAG_SYSTEM_PROMPT,
        user_payload=llm_payload,
        max_output_tokens=DEFAULT_LLM_MAX_OUTPUT_TOKENS,
        author_llm=author_llm,
    )
    if raw:
        validated = normalize_and_validate_tag_prompt(raw, accept_text=allowed)
        if validated is not None:
            if outfit:
                # The optional author can return a well-formed scene but omit the clothes.
                lowered = validated.casefold()
                missing = [tag for tag in _garment_tags_from_text(outfit["prompt"]) if tag.casefold() not in lowered]
                if missing:
                    validated = _join_tags_bounded(
                        [*missing[:14], *_split_tag_candidates(validated)][:MAX_TAG_COUNT],
                        max_chars=MAX_LLM_TAG_PROMPT_CHARS,
                    )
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
                prompt=seasonal_tags(validated),
                mode="tag",
                backend=backend_profile.backend,
                strategy="llm_tag",
            )
        logger.warning(
            "[CompanionV2][image_prompt_authoring] %s tag output invalid; using deterministic fallback",
            source,
        )

    fallback = build_deterministic_scene_tags(
        scene,
        include_character=effective_include_char,
        persona=persona,
        role_profile=role_profile,
        max_chars=MAX_FALLBACK_TAG_PROMPT_CHARS,
    )
    return AuthoredPrompt(
        prompt=seasonal_tags(fallback),
        mode="tag",
        backend=backend_profile.backend,
        strategy="fallback_tag",
    )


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
    garment_tags = _translate_lexicon(stripped, _GARMENT_LEXICON, limit=10)
    scene_tags = _translate_lexicon(stripped, _SCENE_LEXICON, limit=8)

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
    if extracted or garment_tags:
        tags.extend(("1girl", "solo"))
    tags.extend(extracted[:14])
    tags.extend(garment_tags[:10])
    tags.extend(english_parts[:14])
    tags.extend(scene_tags[:8])
    tags = _dedupe_tags(tags)
    if len(tags) < 3:
        tags = ["1girl", "solo", "upper body", "casual outfit", "natural lighting", "clean composition", "no text"]
    else:
        tags.extend(("clean composition", "no text"))

    return _join_tags_bounded(tags, max_chars=MAX_FALLBACK_TAG_PROMPT_CHARS), reason


__all__ = [
    "AuthoredPrompt",
    "ImageBackendProfile",
    "NAI_WEIGHT_SYNTAX_RE",
    "PROMPT_AUTHORING_KIND",
    "TAG_BASED_BACKENDS",
    "author_daily_outfit_prompt",
    "author_scene_image_prompt",
    "build_deterministic_daily_outfit_tags",
    "build_deterministic_scene_tags",
    "compact_visual_persona",
    "detect_cross_backend_nai_weight_warnings",
    "detect_image_prompt_mode",
    "extract_appearance_tags",
    "find_nai_weight_expressions",
    "infer_scene_includes_character",
    "normalize_and_validate_natural_prompt",
    "normalize_and_validate_tag_prompt",
    "sanitize_polluted_nai_prompt",
]
