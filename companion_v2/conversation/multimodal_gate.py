"""Hybrid multimodal trigger gating for voice, reaction stickers, and proactive images.

Two-tier architecture:
- Tier 1 (0ms deterministic rules):
  * Always preserves explicit user requests (voice, singing, stickers, images)
    and respects explicit text-only requests.
  * Detects code blocks, stack traces, technical troubleshooting, serious
    conflict / grief / crisis, and lengthy structured explanations to suppress
    inappropriate random stickers and random voice flips.
  * Evaluates visual-scene salience for proactive T2I thoughts/prompts so
    purely abstract or logistical thoughts skip wasted image rolls and quota.
- Tier 2 (3-mode semantic gate: ``multimodal_gate_engine``):
  * ``auto_jev`` (default): wires Laya's ``reply_form`` / ``reply_style`` and
    runs lightweight single-head Laya/JEV micro-checks (``sticker_appropriate``
    before sticker Embedding + VLM review; ``visual_scene_worthy`` before
    proactive T2I quota reservation), silently falling back to Tier 1 when
    Laya/JEV is unconfigured or unavailable.
  * ``llm``: reuses the existing Task Model Router for compact JSON micro-checks
    with tight timeouts and fail-open fallback to Tier 1.
  * ``rules_only``: 0ms Tier 1 suppressors only (zero model calls).
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass
import json
import logging
import re
from time import perf_counter
from types import SimpleNamespace
from typing import Any

from companion_v2.conversation.text_processing import mask_markdown_code
from companion_v2.decision.turn_intent_bundle import (
    coerce_turn_intent_bundle,
    has_hard_crisis_signal,
)


logger = logging.getLogger(__name__)

MULTIMODAL_GATE_ENGINES = frozenset({"auto_jev", "llm", "rules_only"})
DEFAULT_MULTIMODAL_GATE_ENGINE = "auto_jev"
MULTIMODAL_GATE_DEFAULTS = {
    "multimodal_gate_engine": DEFAULT_MULTIMODAL_GATE_ENGINE,
    "voice_gate_engine": DEFAULT_MULTIMODAL_GATE_ENGINE,
    "sticker_gate_engine": DEFAULT_MULTIMODAL_GATE_ENGINE,
    "visual_gate_engine": DEFAULT_MULTIMODAL_GATE_ENGINE,
}
MULTIMODAL_GATE_LABELS = {
    "auto_jev": "自动优先 Laya JEV",
    "llm": "轻量 LLM 辅助",
    "rules_only": "仅本地规则",
}

DEFAULT_JEV_TIMEOUT_SECONDS = 1.5
DEFAULT_LLM_TIMEOUT_SECONDS = 3.5
LLM_MICRO_CHECK_MAX_TOKENS = 64

NON_VISUAL_PROACTIVE_PURPOSES = frozenset({"reminder", "appointment", "balance"})

# ---------------------------------------------------------------------------
# Explicit user request & text-only detectors
# ---------------------------------------------------------------------------

_TEXT_ONLY_RE = re.compile(
    r"(?:^|[。！？!?，,；;\n])\s*(?:请|麻烦|这次|这回|本轮|现在|接下来)?\s*(?:"
    r"(?:只(?:用|要|发|回)?|仅(?:用|要)?|纯)\s*(?:文字|文本)"
    r"|(?:不要|别|不用|不必|不需要|取消|停止).{0,8}(?:语音|音频|朗读|tts|表情包|发表情|配图|画图|生图)"
    r"|(?:text\s*only|no\s+(?:voice|audio|sticker|meme|image)|(?:don't|do not)\s+(?:speak|read aloud|send\s+(?:voice|sticker|meme|image)))\b)",
    re.IGNORECASE,
)

_NEGATED_VOICE_RE = re.compile(
    r"(?:不要|别|不用|不必|不需要|取消|停止).{0,10}(?:用|发|回|说|念|读|唱|哼|来)?\s*(?:语音|音频|朗读|tts|唱|哼)"
    r"|\b(?:don't|do not|no|never|stop)\s+(?:use\s+|send\s+|reply\s+with\s+)?(?:voice|audio|tts|sing|speak|read aloud)\b",
    re.IGNORECASE,
)

_EXPLICIT_VOICE_REQUEST_RE = re.compile(
    r"(?:(?:发|来|给|回|说|念|读|讲)(?:我)?(?:一?(?:条|段|句|个|声))?语音"
    r"|(?:用|以)?语音(?:回|回复|回答|说|讲|念|读|聊|告诉我|发|播报)"
    r"|(?:说|念|读|讲)给我听"
    r"|(?:想听|听听|听一下|给我听).{0,6}(?:你的)?声音"
    r"|(?:给我|为我|帮我|请|麻烦|能不能|可以|想听你).{0,8}(?:唱歌|唱一[首段句]|唱个|唱一下|哼一[段句首]|唱给我听)"
    r"|^(?:请|麻烦|可以|能不能)?\s*(?:给我)?(?:唱歌|唱一[首段句]|唱个|哼一[段句首])"
    r"|(?:唱|哼)[^，。！？\n]{0,12}给我听"
    r"|\b(?:please\s+|can you\s+|could you\s+|would you\s+)?(?:send|reply\s+with|use|give\s+me)\s+(?:a\s+)?(?:voice(?:\s+(?:message|note|reply))?|audio\s+reply)\b"
    r"|\b(?:read|say|speak)\s+(?:it|this|that)?\s*(?:aloud|out\s+loud|to\s+me)\b"
    r"|\b(?:please\s+|can you\s+|could you\s+|would you\s+)?sing\s+(?:me\b|for me\b|a song\b)"
    r"|(?:音声で|声で)(?:返事|返信|話して|読んで|言って))",
    re.IGNORECASE,
)

_NEGATED_STICKER_RE = re.compile(
    r"(?:不要|别|不用|不必|不需要).{0,8}(?:表情包|表情|梗图|斗图|贴纸|sticker|meme)"
    r"|\b(?:no|don't|do not)\s+(?:send\s+)?(?:stickers?|memes?|emojis?)\b",
    re.IGNORECASE,
)

_EXPLICIT_STICKER_REQUEST_RE = re.compile(
    r"(?:(?:发|来|给|配|回)(?:我)?(?:一?(?:张|个|套|波))?(?:表情包|梗图|斗图|贴纸)"
    r"|来斗图|斗个图|斗图吗"
    r"|\b(?:send|give\s+me|drop|reply\s+with)\s+(?:a\s+)?(?:sticker|meme|reaction\s+image)\b)",
    re.IGNORECASE,
)

_NEGATED_IMAGE_RE = re.compile(
    r"(?:不要|别|不用|不必|不需要).{0,8}(?:画图|生图|配图|画画|生成图|发图|画一张)"
    r"|\b(?:no|don't|do not)\s+(?:draw|generate|paint|send)\s+(?:an?\s+)?(?:image|picture|photo)\b",
    re.IGNORECASE,
)

# ---------------------------------------------------------------------------
# Tier 1 (0ms) Hard Suppressors
# ---------------------------------------------------------------------------

_FENCED_CODE_RE = re.compile(r"```[\s\S]*?```|~~~[\s\S]*?~~~")
_CODE_LINE_RE = re.compile(
    r"^\s*(?:"
    r"(?:async\s+)?def\s+\w+\s*\("
    r"|class\s+\w+[\s:(]"
    r"|(?:from\s+[\w.]+\s+)?import\s+[\w.*]+"
    r"|(?:export\s+)?(?:async\s+)?function\s+\w+\s*\("
    r"|(?:const|let|var)\s+\w+\s*=\s*"
    r"|SELECT\s+.+\s+FROM\s+"
    r"|#!/\S+"
    r"|(?:git|docker|kubectl|curl|pytest|npm|pnpm|yarn|pip|uv|cargo|go)\s+\S+"
    r"|return\s+.+[;:]?$"
    r")",
    re.MULTILINE,
)
_JSON_OR_CONFIG_LINE_RE = re.compile(r'^\s*(?:"[^"]+"\s*:|\{|\}|\[|\])\s*,?\s*$', re.MULTILINE)

_STACK_TRACE_RE = re.compile(
    r"(?:Traceback\s*\(most recent call last\):"
    r'|File\s+"[^"]+",\s+line\s+\d+'
    r"|\b(?:Type|Value|Key|Attribute|Import|ModuleNotFound|Runtime|Syntax|Index|Name|Assertion|"
    r"Timeout|ConnectionRefused|ConnectionReset|Permission|FileNotFound|ZeroDivision|OS|"
    r"NullPointer|Reference|Range|Memory|Recursion)Error\b"
    r"|\b[A-Z]\w*Exception\s*:"
    r"|\bat\s+[\w.$<>]+\([^)\n]+:\d+(?::\d+)?\)"
    r"|Segmentation fault|core dumped|CUDA out of memory"
    r"|\bERR_[A-Z0-9_]{3,}\b"
    r"|\bexit(?:ed)?\s+(?:with\s+)?code\s+[1-9]\d*\b"
    r"|\bHTTP\s+[45]\d{2}\b"
    r"|^\s*panic:\s+)",
    re.IGNORECASE | re.MULTILINE,
)

_TECH_STRONG_RE = re.compile(
    r"(?:排查一下|帮我排查|怎么排查|报错了|报错信息|错误日志|崩溃日志|日志如下|看下日志|看看日志"
    r"|修复\s*bug|修个\s*bug|修bug|定位问题|定位一下|依赖冲突|编译失败|构建失败|部署失败"
    r"|内存泄漏|死锁|端口冲突|端口被占用|接口报错|接口返回\s*[45]\d{2}|服务挂了|服务崩了"
    r"|堆栈信息|调用栈|\bstack\s*trace\b|\bsegfault\b|\bmerge\s*conflict\b|\bdocker\s*compose\b"
    r"|\bnginx\s*配置|\bsql\s*报错|数据库报错|连接超时\s*error|\boom\b)",
    re.IGNORECASE,
)

_TECH_TOKEN_RE = re.compile(
    r"\b(?:python|javascript|typescript|golang|rust|java|cpp|docker|dockerfile|kubernetes|k8s|"
    r"nginx|redis|postgres|postgresql|sqlite|mysql|mongodb|webpack|vite|pytest|unittest|"
    r"git|rebase|systemd|uvicorn|gunicorn|fastapi|flask|django|asyncio|coroutine|yaml|json|"
    r"regex|api|sdk|cli|ssh|ssl|tls|cors|jwt|oauth|http|tcp|udp|dns|proxy|oom|cpu|gpu|cuda|"
    r"venv|conda|pip|npm|node|linux|ubuntu|powershell|bash|shell|webhook|websocket|grpc)\b",
    re.IGNORECASE,
)

_TECH_PROBLEM_RE = re.compile(
    r"(?:报错|失败|异常|崩溃|卡死|连不上|不通|拒绝连接|权限不足|超时|怎么解决|怎么修|如何修复|"
    r"怎么配置|为什么会|不生效|冲突|泄漏|迁移|排查|调试"
    r"|\b(?:debug|debugging|bug|bugs|error|errors|fail|failed|failure|crash|crashed|issue|fix|fixed)\b)",
    re.IGNORECASE,
)

_SERIOUS_CONFLICT_RE = re.compile(
    r"(?:我们谈谈|好好谈谈|严肃点|严肃一点|别开玩笑|认真说|认真一点|正经点"
    r"|我很生气|气死我了|你太过分了|别敷衍我|不要敷衍|别拿表情包敷衍|别发狗头"
    r"|吵架|冷战|分手|拉黑|删好友|失望透顶|彻底失望|受够了|不想再吵|郑重道歉|对不起我错了"
    r"|去世|过世|葬礼|丧事|守灵|逝世|离世|住院了|住进医院|抢救|进\s*icu|重症监护|确诊(?:癌症|肿瘤|重病)|做手术|出车祸"
    r"|抑郁症|重度抑郁|不想活|想死|自杀|割腕|轻生|绝望了|彻底崩溃|崩溃大哭"
    r"|\b(?:we need to talk|be serious|stop joking|i(?:'m| am)\s+furious|passed away|funeral|"
    r"hospitalized|in the icu|break up|severely depressed|suicide|kill myself)\b)",
    re.IGNORECASE,
)

_DISCLAIMER_CLAUSE_RE = re.compile(
    r"(?:不适合|避免|不要用于|勿用于|切勿用于)[^。！？!?\n；;]{0,60}",
    re.IGNORECASE,
)

_LIST_ITEM_RE = re.compile(r"^\s*(?:\d+[.、)）]|[-*•])\s+\S", re.MULTILINE)
_MD_HEADING_RE = re.compile(r"^\s*#{1,4}\s+\S", re.MULTILINE)
_MD_TABLE_SEP_RE = re.compile(r"^\s*\|?(?:\s*:?-+:?\s*\|)+\s*:?-+:?\s*\|?\s*$", re.MULTILINE)
_DISCOURSE_STRUCTURE_RE = re.compile(
    r"(?:首先|其次|第三|最后|第一步|第二步|第三步|步骤如下|原因如下|解决方案|注意事项|总结如下|对比如下|综上|要点如下)",
)

# ---------------------------------------------------------------------------
# Tier 1 Visual-Scene Salience (Proactive T2I)
# ---------------------------------------------------------------------------

_VISUAL_SCENE_ZH_RE = re.compile(
    r"(?:窗边|窗台|窗口|阳光|夕阳|晚霞|晨光|日出|日落|月光|月亮|星空|夜景|霓虹|街灯|路灯|"
    r"雨滴|雨天|下雨|雪景|下雪|云朵|天空|海边|沙滩|森林|山顶|公园|花园|樱花|落叶|花瓣|花束|"
    r"咖啡|奶茶|热茶|茶杯|杯子|早餐|午餐|晚饭|晚餐|蛋糕|甜点|面包|拉面|火锅|水果|餐桌|厨房|"
    r"书桌|木桌|桌面|卧室|客厅|阳台|书房|咖啡馆|书店|电影院|街景|巷子|地铁|车站|校园|操场|"
    r"小猫|猫咪|小狗|狗狗|宠物|植物|绿植|盆栽|水彩|插画|手绘|静物|风景|画面|光影|暖光|柔光|"
    r"镜头|特写|自拍|合照|穿搭|裙子|外套|毛衣|围巾|帽子|雨伞|风铃|台灯|蜡烛|壁炉|画布|相机|"
    r"书本|打开的书|笔记本|耳机|吉他|钢琴|涂鸦|照片|拍下|拍了一张|画下来|风景照)",
)

_VISUAL_SCENE_EN_RE = re.compile(
    r"\b(?:sunlight|sunset|sunrise|golden\s+hour|twilight|moonlight|starry|sky|clouds|window|"
    r"desk|table|wooden|coffee|tea|latte|cup|mug|cake|dessert|breakfast|dinner|book|bedroom|"
    r"balcony|cafe|bookstore|street|alley|park|garden|beach|ocean|forest|mountain|rain|rainy|"
    r"snow|snowy|cherry\s+blossom|flower|flowers|petal|cat|kitten|dog|puppy|lighting|warm\s+light|"
    r"soft\s+light|neon|bokeh|cinematic|illustration|watercolor|still\s+life|scenery|landscape|"
    r"portrait|selfie|outfit|dress|coat|sweater|scarf|umbrella|lamp|candle|camera|aesthetic|"
    r"cozy\s+room|wearing|holding|sitting\s+by|walking\s+along|looking\s+out)\b",
    re.IGNORECASE,
)

_ABSTRACT_NON_VISUAL_ZH_RE = re.compile(
    r"(?:提醒(?:对方|一下|他|她|你)?|吃药|喝水|早点睡|按时|待办|日程|安排|开会|会议|打卡|"
    r"核对|确认一下|问一下|打个招呼|在不在|睡了吗|起床了吗|干嘛呢|忙吗|忙不忙|怎么样了|"
    r"思路|方案|架构|边界|沟通方式|关系维护|情绪调节|心理建设|复盘|反思|总结一下|规划一下|"
    r"计划一下|整理一下|预算|余额|账单|账号|设置|配置|权限|效率|习惯养成|抽象|哲理|逻辑)",
)

_ABSTRACT_NON_VISUAL_EN_RE = re.compile(
    r"\b(?:remind(?:er)?|todo|to-do|schedule|appointment|meeting|check[\s-]?in|follow[\s-]?up|"
    r"confirm|verify|abstract|reflection|planning|summary|summarize|budget|balance|account|"
    r"settings?|configuration|boundary|boundaries|architecture|workflow|productivity|ping)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class GateDecision:
    allow: bool
    reason: str
    tier: str
    engine: str
    suppressor_tags: tuple[str, ...] = ()
    reply_form: str = ""
    elapsed_ms: int = 0

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "allow": self.allow,
            "reason": self.reason,
            "tier": self.tier,
            "engine": self.engine,
            "elapsed_ms": self.elapsed_ms,
        }
        if self.suppressor_tags:
            payload["suppressor_tags"] = list(self.suppressor_tags)
        if self.reply_form:
            payload["reply_form"] = self.reply_form
        return payload


def normalize_gate_engine(value: Any) -> str:
    if type(value) is str:
        cleaned = value.strip().lower()
        if cleaned in MULTIMODAL_GATE_ENGINES:
            return cleaned
    return DEFAULT_MULTIMODAL_GATE_ENGINE


def resolve_gate_engine(runtime=None, context=None, *, prepared=None, override=None,
                        field: str | None = None) -> str:
    """Resolve ``multimodal_gate_engine`` safely with silent fallback to ``auto_jev``."""
    if type(override) is str and override.strip().lower() in MULTIMODAL_GATE_ENGINES:
        return override.strip().lower()
    names = tuple(name for name in (field, "multimodal_gate_engine") if name)
    if isinstance(prepared, Mapping):
        for source in (prepared, prepared.get("presentation_settings")):
            if not isinstance(source, Mapping):
                continue
            for name in names:
                direct = source.get(name)
                if type(direct) is str and direct.strip().lower() in MULTIMODAL_GATE_ENGINES:
                    return direct.strip().lower()
    if runtime is not None and context is not None:
        try:
            from companion_v2.configuration.registry import FieldDefinition, ValueKind
            from companion_v2.conversation.reply_settings import (
                CONFIGURATION_LAYERS,
                GROUP,
                OWNER,
                ReplyConfigurationOwner,
                target_for,
            )

            fields = tuple(
                FieldDefinition(
                    GROUP + "." + name,
                    GROUP,
                    GROUP,
                    ValueKind.TEXT,
                    DEFAULT_MULTIMODAL_GATE_ENGINE,
                    layers=CONFIGURATION_LAYERS,
                    owner_id=OWNER,
                )
                for name in names
            )
            snapshot = ReplyConfigurationOwner(runtime).read(target_for(context), fields)
            for name in names:
                effective = snapshot.fields.get(GROUP + "." + name)
                if effective is not None:
                    if type(effective.value) is str and effective.value.strip().lower() in MULTIMODAL_GATE_ENGINES:
                        return effective.value.strip().lower()
        except Exception:
            pass
    return DEFAULT_MULTIMODAL_GATE_ENGINE


def _strip_code_for_intent(text: str) -> str:
    if not isinstance(text, str) or not text:
        return ""
    return _FENCED_CODE_RE.sub(" ", text)


def is_text_only_request(text: Any, *, turn_intent_bundle: Any = None) -> bool:
    bundle = coerce_turn_intent_bundle(turn_intent_bundle)
    if bundle is not None and bundle.is_laya_bundle and bundle.has_head("media_request"):
        return bundle.media_request == "text_only"
    if not isinstance(text, str) or not text.strip():
        return False
    prose = _strip_code_for_intent(text)
    return bool(_TEXT_ONLY_RE.search(prose))


def is_explicit_voice_request(text: Any, *, policy=None, primary_mention: bool = False) -> bool:
    """Return True when the user explicitly asks for voice or singing.

    Explicit user voice requests MUST NEVER be blocked by heuristic or semantic gates.
    """
    if not isinstance(text, str) or not text.strip():
        return bool(primary_mention)
    prose = _strip_code_for_intent(text).strip()
    if not prose:
        return False
    if is_text_only_request(prose) or _NEGATED_VOICE_RE.search(prose):
        return False
    if primary_mention:
        return True
    if _EXPLICIT_VOICE_REQUEST_RE.search(prose):
        return True
    try:
        from companion_v2.conversation.voice_reply import requested_voice_language

        if requested_voice_language(prose):
            return True
    except Exception:
        pass
    if policy is not None and callable(getattr(policy, "keywords", None)):
        custom_keywords = policy.keywords()
        lowered = prose.casefold()
        if custom_keywords and any(word in lowered for word in custom_keywords):
            return True
    return False


def is_explicit_sticker_request(text: Any) -> bool:
    if not isinstance(text, str) or not text.strip():
        return False
    prose = _strip_code_for_intent(text).strip()
    if not prose or _NEGATED_STICKER_RE.search(prose) or is_text_only_request(prose):
        return False
    return bool(_EXPLICIT_STICKER_REQUEST_RE.search(prose))


def is_explicit_image_request(
    text: Any,
    *,
    has_images: bool = False,
    turn_intent_bundle: Any = None,
) -> bool:
    bundle = coerce_turn_intent_bundle(turn_intent_bundle)
    if isinstance(text, str) and text.strip():
        prose = _strip_code_for_intent(text).strip()
    else:
        prose = ""
    if prose and (_NEGATED_IMAGE_RE.search(prose) or is_text_only_request(prose, turn_intent_bundle=bundle)):
        return False
    if bundle is not None and bundle.is_laya_bundle and bundle.has_head("media_request"):
        return bundle.media_request in {"image_gen", "image_edit"}
    if not prose:
        return False
    try:
        from companion_v2.conversation.media.output_settings import is_rule_image_request

        return bool(is_rule_image_request(
            prose,
            has_images=has_images,
            turn_intent_bundle=bundle,
            explicit_only=True,
        ))
    except Exception:
        return False


def _has_code_block(text: str) -> bool:
    if not text:
        return False
    if _FENCED_CODE_RE.search(text):
        return True
    if len(_CODE_LINE_RE.findall(text)) >= 2:
        return True
    if len(_JSON_OR_CONFIG_LINE_RE.findall(text)) >= 4 and ("{" in text and "}" in text):
        return True
    return False


def _has_technical_troubleshooting(text: str) -> bool:
    if not text:
        return False
    if _TECH_STRONG_RE.search(text):
        return True
    tech_tokens = {match.group(0).casefold() for match in _TECH_TOKEN_RE.finditer(text)}
    if len(tech_tokens) >= 2 and _TECH_PROBLEM_RE.search(text):
        return True
    return False


def _has_lengthy_structured_explanation(reply_text: str) -> bool:
    if not reply_text:
        return False
    stripped = reply_text.strip()
    length = len(stripped)
    if length < 120:
        return False
    list_count = len(_LIST_ITEM_RE.findall(stripped))
    has_heading = bool(_MD_HEADING_RE.search(stripped))
    has_table = bool(_MD_TABLE_SEP_RE.search(stripped))
    if length >= 120 and (list_count >= 3 or has_heading or has_table):
        return True
    if length >= 360:
        if stripped.count("\n") >= 4 or len(_DISCOURSE_STRUCTURE_RE.findall(stripped)) >= 2:
            return True
    return False


def detect_suppressor_signals(
    *,
    user_text: str = "",
    reply_text: str = "",
    intent_text: str = "",
    turn_intent_bundle: Any = None,
) -> tuple[str, ...]:
    """Tier 1 (0ms) hard suppressor detector for inappropriate stickers / random voice flips.

    Structural guards (fenced code blocks, stack traces, markdown tables, lengthy
    structured replies) and the extreme self-harm safety floor always run
    deterministically. When Laya ``turn_posture`` is available in
    ``turn_intent_bundle``, it takes precedence over ``_SERIOUS_CONFLICT_RE`` so
    playful banter is not misclassified as a serious conflict.
    """
    user = str(user_text or "").strip()
    reply = str(reply_text or "").strip()
    # Strip negative disclaimer clauses inside sticker intents (e.g. "不适合严肃、悲伤、冲突语境")
    # so policy descriptions do not trigger false positives.
    intent_clean = _DISCLAIMER_CLAUSE_RE.sub(" ", str(intent_text or "").strip())
    combined_primary = "\n".join(part for part in (user, reply) if part)
    combined_all = "\n".join(part for part in (user, reply, intent_clean) if part)
    if not combined_all:
        return ()

    tags: list[str] = []
    if _has_code_block(combined_all):
        tags.append("code_block")
    if _STACK_TRACE_RE.search(combined_all):
        tags.append("stack_trace")
    if _has_technical_troubleshooting(combined_all):
        tags.append("technical_troubleshooting")

    bundle = coerce_turn_intent_bundle(turn_intent_bundle)
    if has_hard_crisis_signal(combined_primary or intent_clean):
        tags.append("serious_conflict")
    elif bundle is not None and bundle.is_laya_bundle and bundle.has_head("turn_posture"):
        if bundle.turn_posture in {"serious", "distressed", "hostile"}:
            tags.append("serious_conflict")
    elif _SERIOUS_CONFLICT_RE.search(combined_primary or intent_clean):
        tags.append("serious_conflict")

    if _has_lengthy_structured_explanation(reply):
        tags.append("lengthy_structured_explanation")
    elif not reply and _has_lengthy_structured_explanation(user):
        tags.append("lengthy_structured_explanation")
    return tuple(tags)


def extract_laya_signals(source: Any) -> dict[str, str]:
    """Extract enabled Laya ``reply_form`` / ``reply_style`` / ``reply_intent`` from prepared or decision."""
    if not isinstance(source, Mapping):
        return {}
    decision_obj = source.get("laya_decision") if "laya_decision" in source else source
    if not isinstance(decision_obj, Mapping):
        return {}
    applied = decision_obj.get("applied_decision")
    raw = decision_obj.get("decision")
    enabled_fields = decision_obj.get("enabled_fields")
    active: dict[str, Any] = {}
    if isinstance(applied, Mapping) and applied:
        active.update(applied)
    elif decision_obj.get("status") == "ok" and isinstance(raw, Mapping):
        if isinstance(enabled_fields, Mapping):
            active.update({k: v for k, v in raw.items() if enabled_fields.get(k, True)})
        else:
            active.update(raw)
    result: dict[str, str] = {}
    for key in ("reply_form", "reply_style", "reply_intent", "tool_need", "action"):
        val = active.get(key)
        if type(val) is str and val.strip():
            result[key] = val.strip()
    return result


# ---------------------------------------------------------------------------
# Voice Gate (Turn-level & Delivery-level)
# ---------------------------------------------------------------------------

def _voice_policy_allows_laya_promotion(policy, channel: str | None = None) -> bool:
    """Whether Laya reply_form may promote voice under the configured policy."""
    if policy is None:
        return True
    if getattr(policy, "trigger_mode", "") == "request":
        return False
    chance_fn = getattr(policy, "chance", None)
    if callable(chance_fn):
        resolved_channel = channel if channel in {"private", "group"} else "private"
        try:
            if float(chance_fn(resolved_channel)) <= 0.0:
                return False
        except Exception:
            pass
    return True


def evaluate_voice_turn_gate(
    *,
    user_text: str = "",
    policy=None,
    primary_mention: bool = False,
    laya_decision: Mapping[str, Any] | None = None,
    turn_intent_bundle: Any = None,
    engine: str = DEFAULT_MULTIMODAL_GATE_ENGINE,
    random_flip: bool = False,
    channel: str | None = None,
) -> GateDecision:
    """Evaluate whether voice should be enabled for this turn before reply generation."""
    started = perf_counter()
    resolved_engine = normalize_gate_engine(engine)
    elapsed = lambda: round((perf_counter() - started) * 1000)
    active_bundle = turn_intent_bundle if resolved_engine != "rules_only" else None

    if is_text_only_request(user_text, turn_intent_bundle=active_bundle):
        return GateDecision(False, "user_text_only_request", "tier1_rule", resolved_engine, elapsed_ms=elapsed())

    if is_explicit_voice_request(user_text, policy=policy, primary_mention=primary_mention):
        return GateDecision(True, "explicit_voice_request", "explicit_override", resolved_engine, elapsed_ms=elapsed())

    signals = extract_laya_signals(laya_decision) if resolved_engine != "rules_only" else {}
    reply_form = signals.get("reply_form", "")
    reply_style = signals.get("reply_style", "")

    if reply_form in {"voice", "text_voice"} and _voice_policy_allows_laya_promotion(policy, channel):
        return GateDecision(
            True,
            f"laya_reply_form_{reply_form}",
            "laya_reply_form",
            resolved_engine,
            reply_form=reply_form,
            elapsed_ms=elapsed(),
        )

    tags = detect_suppressor_signals(user_text=user_text, turn_intent_bundle=active_bundle)
    if tags:
        return GateDecision(
            False,
            tags[0],
            "tier1_rule",
            resolved_engine,
            suppressor_tags=tags,
            reply_form=reply_form,
            elapsed_ms=elapsed(),
        )

    if reply_form == "image":
        return GateDecision(
            False,
            "laya_reply_form_image",
            "laya_reply_form",
            resolved_engine,
            reply_form=reply_form,
            elapsed_ms=elapsed(),
        )
    if reply_style == "serious":
        return GateDecision(
            False,
            "laya_reply_style_serious",
            "laya_reply_form",
            resolved_engine,
            reply_form=reply_form,
            elapsed_ms=elapsed(),
        )
    trigger_mode = getattr(policy, "trigger_mode", "") if policy is not None else ""
    if reply_form == "text" and (random_flip or trigger_mode == "adaptive"):
        return GateDecision(
            False,
            "laya_reply_form_text",
            "laya_reply_form",
            resolved_engine,
            reply_form=reply_form,
            elapsed_ms=elapsed(),
        )
    return GateDecision(True, "tier1_pass", "default_allow", resolved_engine, reply_form=reply_form, elapsed_ms=elapsed())


def evaluate_voice_delivery_gate(
    *,
    user_text: str = "",
    reply_text: str = "",
    policy=None,
    primary_mention: bool = False,
    singing: bool = False,
    laya_decision: Mapping[str, Any] | None = None,
    turn_intent_bundle: Any = None,
    engine: str = DEFAULT_MULTIMODAL_GATE_ENGINE,
    authored_spans: bool = False,
) -> GateDecision:
    """Delivery-time 0ms voice guard before TTS synthesis."""
    started = perf_counter()
    resolved_engine = normalize_gate_engine(engine)
    elapsed = lambda: round((perf_counter() - started) * 1000)
    active_bundle = turn_intent_bundle if resolved_engine != "rules_only" else None

    if singing:
        return GateDecision(True, "singing_override", "explicit_override", resolved_engine, elapsed_ms=elapsed())
    if is_text_only_request(user_text, turn_intent_bundle=active_bundle):
        return GateDecision(False, "user_text_only_request", "tier1_rule", resolved_engine, elapsed_ms=elapsed())
    if is_explicit_voice_request(user_text, policy=policy, primary_mention=primary_mention):
        return GateDecision(True, "explicit_voice_request", "explicit_override", resolved_engine, elapsed_ms=elapsed())

    signals = extract_laya_signals(laya_decision) if resolved_engine != "rules_only" else {}
    reply_form = signals.get("reply_form", "")
    reply_style = signals.get("reply_style", "")
    if reply_form in {"voice", "text_voice"}:
        return GateDecision(
            True,
            f"laya_reply_form_{reply_form}",
            "laya_reply_form",
            resolved_engine,
            reply_form=reply_form,
            elapsed_ms=elapsed(),
        )

    tags = detect_suppressor_signals(
        user_text=user_text, reply_text=reply_text, turn_intent_bundle=active_bundle,
    )
    if tags:
        # Preserve explicitly authored spoken spans outside fenced code ONLY when the
        # sole signal is a code block in a model-tagged reply (e.g. prose + short example),
        # while still suppressing stack traces, technical troubleshooting, serious conflict,
        # and lengthy structured explanations or plain-mode code reading.
        if authored_spans and tags == ("code_block",):
            masked_prose = mask_markdown_code(reply_text).strip()
            if masked_prose and not _has_lengthy_structured_explanation(reply_text):
                return GateDecision(True, "authored_prose_with_code_example", "tier1_rule", resolved_engine, elapsed_ms=elapsed())
        return GateDecision(
            False,
            tags[0],
            "tier1_rule",
            resolved_engine,
            suppressor_tags=tags,
            reply_form=reply_form,
            elapsed_ms=elapsed(),
        )

    if reply_form == "image":
        return GateDecision(
            False,
            "laya_reply_form_image",
            "laya_reply_form",
            resolved_engine,
            reply_form=reply_form,
            elapsed_ms=elapsed(),
        )
    if reply_style == "serious":
        return GateDecision(
            False,
            "laya_reply_style_serious",
            "laya_reply_form",
            resolved_engine,
            reply_form=reply_form,
            elapsed_ms=elapsed(),
        )
    return GateDecision(True, "tier1_pass", "default_allow", resolved_engine, reply_form=reply_form, elapsed_ms=elapsed())


# ---------------------------------------------------------------------------
# Sticker / Reaction Gate (Pre-turn + Pre-Embedding/Pre-VLM)
# ---------------------------------------------------------------------------

def evaluate_sticker_turn_gate(
    *,
    user_text: str = "",
    laya_decision: Mapping[str, Any] | None = None,
    turn_intent_bundle: Any = None,
    engine: str = DEFAULT_MULTIMODAL_GATE_ENGINE,
    explicit_request: bool = False,
) -> GateDecision:
    """Fast 0ms turn-level reaction gate used when injecting per-turn reaction notes."""
    started = perf_counter()
    resolved_engine = normalize_gate_engine(engine)
    elapsed = lambda: round((perf_counter() - started) * 1000)
    active_bundle = turn_intent_bundle if resolved_engine != "rules_only" else None

    if explicit_request or is_explicit_sticker_request(user_text):
        return GateDecision(True, "explicit_sticker_request", "explicit_override", resolved_engine, elapsed_ms=elapsed())
    if is_text_only_request(user_text, turn_intent_bundle=active_bundle):
        return GateDecision(False, "user_text_only_request", "tier1_rule", resolved_engine, elapsed_ms=elapsed())

    tags = detect_suppressor_signals(user_text=user_text, turn_intent_bundle=active_bundle)
    if tags:
        return GateDecision(False, tags[0], "tier1_rule", resolved_engine, suppressor_tags=tags, elapsed_ms=elapsed())

    signals = extract_laya_signals(laya_decision) if resolved_engine != "rules_only" else {}
    reply_form = signals.get("reply_form", "")
    reply_style = signals.get("reply_style", "")
    if reply_style == "serious":
        return GateDecision(
            False, "laya_reply_style_serious", "laya_reply_form", resolved_engine,
            reply_form=reply_form, elapsed_ms=elapsed(),
        )
    if reply_form == "voice":
        return GateDecision(
            False, "laya_reply_form_voice", "laya_reply_form", resolved_engine,
            reply_form=reply_form, elapsed_ms=elapsed(),
        )
    if reply_form == "image":
        return GateDecision(
            True, "laya_reply_form_image", "laya_reply_form", resolved_engine,
            reply_form=reply_form, elapsed_ms=elapsed(),
        )
    return GateDecision(True, "tier1_pass", "default_allow", resolved_engine, reply_form=reply_form, elapsed_ms=elapsed())


# ---------------------------------------------------------------------------
# Proactive T2I Visual-Scene Salience (Tier 1)
# ---------------------------------------------------------------------------

def evaluate_visual_scene_tier1(
    *,
    thought_text: str = "",
    prompt_text: str = "",
    body_text: str = "",
    purpose: str = "",
    visual_worthy: bool | None = None,
    diagnostic: bool = False,
    engine: str = DEFAULT_MULTIMODAL_GATE_ENGINE,
) -> GateDecision:
    """0ms visual-scene salience check for proactive generated images."""
    started = perf_counter()
    resolved_engine = normalize_gate_engine(engine)
    elapsed = lambda: round((perf_counter() - started) * 1000)

    if diagnostic:
        return GateDecision(True, "diagnostic_bypass", "explicit_override", resolved_engine, elapsed_ms=elapsed())

    thought = str(thought_text or "").strip()
    prompt = str(prompt_text or "").strip()
    body = str(body_text or "").strip()
    purpose_clean = str(purpose or "").strip().lower()

    if not thought and not prompt and not body and not purpose_clean and type(visual_worthy) is not bool:
        return GateDecision(True, "no_text_context", "default_allow", resolved_engine, elapsed_ms=elapsed())

    combined = "\n".join(part for part in (thought, body, prompt) if part)
    tags = detect_suppressor_signals(user_text=thought, reply_text=body or prompt)
    if any(tag in {"code_block", "stack_trace", "technical_troubleshooting", "serious_conflict"} for tag in tags):
        return GateDecision(
            False,
            "non_visual_serious_or_technical",
            "tier1_rule",
            resolved_engine,
            suppressor_tags=tags,
            elapsed_ms=elapsed(),
        )

    if type(visual_worthy) is bool:
        if visual_worthy:
            return GateDecision(True, "compose_visual_worthy_true", "compose_schema", resolved_engine, elapsed_ms=elapsed())
        return GateDecision(False, "compose_visual_worthy_false", "compose_schema", resolved_engine, elapsed_ms=elapsed())

    def _has_visual(text: str) -> bool:
        return bool(text and (_VISUAL_SCENE_ZH_RE.search(text) or _VISUAL_SCENE_EN_RE.search(text)))

    def _has_abstract(text: str) -> bool:
        return bool(text and (_ABSTRACT_NON_VISUAL_ZH_RE.search(text) or _ABSTRACT_NON_VISUAL_EN_RE.search(text)))

    if prompt:
        if _has_visual(prompt) or _has_visual(body) or _has_visual(thought):
            return GateDecision(True, "visual_scene_salient", "tier1_rule", resolved_engine, elapsed_ms=elapsed())
        if _has_abstract(combined) or purpose_clean in NON_VISUAL_PROACTIVE_PURPOSES or len(prompt) < 8:
            return GateDecision(False, "non_visual_abstract_prompt", "tier1_rule", resolved_engine, elapsed_ms=elapsed())
        return GateDecision(True, "tier1_visual_pass", "default_allow", resolved_engine, elapsed_ms=elapsed())

    # Preflight stage (before model composes an image_prompt): suppress only clearly
    # non-visual logistical/abstract thoughts without concrete scene cues.
    if purpose_clean in NON_VISUAL_PROACTIVE_PURPOSES and not _has_visual(thought):
        return GateDecision(False, "non_visual_purpose", "tier1_rule", resolved_engine, elapsed_ms=elapsed())
    if _has_abstract(thought) and not _has_visual(thought):
        return GateDecision(False, "non_visual_abstract_thought", "tier1_rule", resolved_engine, elapsed_ms=elapsed())
    return GateDecision(True, "tier1_visual_pass", "default_allow", resolved_engine, elapsed_ms=elapsed())


# ---------------------------------------------------------------------------
# Tier 2 Backends: Laya/JEV ("auto_jev") & Routed Light-LLM ("llm")
# ---------------------------------------------------------------------------

def _resolve_laya_service(application=None, context=None, laya_service=None):
    if laya_service is not None:
        return laya_service
    if application is None or context is None:
        return None
    resolver = getattr(application, "laya_decision_resolver", None)
    if callable(resolver):
        try:
            return resolver(context)
        except Exception:
            return None
    return None


def _laya_service_enabled(service) -> bool:
    store = getattr(service, "store", None)
    if store is None or not callable(getattr(store, "raw", None)):
        # Custom test stub without a store is treated as explicitly provided & enabled.
        return callable(getattr(service, "classify_multimodal_gate", None))
    try:
        values = store.raw()
    except Exception:
        return False
    if not values.get("enabled"):
        return False
    if values.get("mode") not in {"local", "astrbot", "gemini_decision"} and not str(values.get("endpoint") or "").strip():
        return False
    return True


def _resolve_routed_llm_providers(
    application,
    context,
    *,
    preferred_kinds: tuple[str, ...],
) -> tuple[str, str]:
    """Query the existing Task Model Router for (primary_provider_id, fallback_provider_id)."""
    gateway = getattr(application, "gateway", None) if application is not None else None
    router = getattr(gateway, "router", None) if gateway is not None else None
    if router is None:
        router = getattr(application, "router", None) if application is not None else None
    if router is None or context is None:
        return "", ""
    profiles = getattr(router, "profiles", None) or {}
    now_fn = getattr(application, "now", None)
    now = now_fn() if callable(now_fn) else None
    request = SimpleNamespace(event=SimpleNamespace(), context=SimpleNamespace(materials=()))
    for kind in preferred_kinds:
        if kind not in profiles:
            continue
        try:
            primary_id, _model, providers = router.selected_route(context, kind, request, at=now)
            fallback_id = ""
            if providers and len(providers) > 1:
                cand = getattr(getattr(providers[1], "binding", None), "provider", "")
                if isinstance(cand, str) and cand and cand != primary_id:
                    fallback_id = cand
            if isinstance(primary_id, str) and primary_id:
                return primary_id, fallback_id
        except Exception:
            continue
    return "", ""


def _resolve_semantic_port(application=None):
    if application is None:
        return None
    semantic = getattr(application, "semantics", None)
    if semantic is None:
        semantic = getattr(getattr(application, "tools", None), "semantic", None)
    gateway = getattr(semantic, "gateway", None) if semantic is not None else None
    port = getattr(gateway, "port", None) if gateway is not None else None
    if port is not None and callable(getattr(port, "analyze", None)):
        return port
    return None


def _parse_bool_verdict(raw: Any, key: str) -> bool | None:
    data = raw
    if isinstance(raw, str):
        text = raw.strip()
        if text.startswith("```") and text.endswith("```"):
            inner = text.split("\n", 1)[1] if "\n" in text else text[3:]
            text = inner.rsplit("```", 1)[0].strip()
        try:
            data = json.loads(text)
        except (TypeError, ValueError):
            return None
    if not isinstance(data, Mapping):
        return None
    value = data.get(key)
    if type(value) is bool:
        return value
    return None


async def _run_jev_micro_check(
    question_key: str,
    facts: dict[str, Any],
    *,
    application=None,
    context=None,
    laya_service=None,
    timeout_seconds: float | None = None,
) -> str | None:
    service = _resolve_laya_service(application, context, laya_service)
    if service is None or not callable(getattr(service, "classify_multimodal_gate", None)):
        return None
    if not _laya_service_enabled(service):
        return None
    budget = DEFAULT_JEV_TIMEOUT_SECONDS
    if timeout_seconds is not None and timeout_seconds > 0:
        budget = min(budget, float(timeout_seconds))
    set_trace = getattr(service, "set_trace", None)
    if callable(set_trace):
        try:
            set_trace(source="multimodal_gate")
        except Exception:
            pass
    try:
        result = await asyncio.wait_for(
            service.classify_multimodal_gate(facts, question_key=question_key, timeout_seconds=budget),
            timeout=budget + 0.2,
        )
    except asyncio.CancelledError:
        raise
    except Exception as error:
        logger.debug("[CompanionV2][multimodal-gate] JEV micro-check degraded question=%s error=%s",
                     question_key, getattr(error, "code", type(error).__name__))
        return None
    if isinstance(result, Mapping) and result.get("status") == "ok":
        choice = result.get(question_key)
        if type(choice) is str and choice.strip():
            return choice.strip()
    return None


async def _run_llm_micro_check(
    *,
    prompt: str,
    verdict_key: str,
    preferred_kinds: tuple[str, ...],
    application=None,
    context=None,
    llm_caller=None,
    timeout_seconds: float | None = None,
) -> bool | None:
    budget = float(timeout_seconds) if (timeout_seconds is not None and timeout_seconds > 0) else DEFAULT_LLM_TIMEOUT_SECONDS
    primary_id, fallback_id = _resolve_routed_llm_providers(
        application, context, preferred_kinds=preferred_kinds,
    )
    if callable(llm_caller):
        try:
            raw = await asyncio.wait_for(
                llm_caller(
                    prompt=prompt,
                    provider_id=primary_id,
                    fallback_provider_id=fallback_id,
                    max_tokens=LLM_MICRO_CHECK_MAX_TOKENS,
                    timeout_seconds=budget,
                ),
                timeout=budget + 0.25,
            )
            return _parse_bool_verdict(raw, verdict_key)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.debug("[CompanionV2][multimodal-gate] custom LLM micro-check degraded key=%s error=%s",
                         verdict_key, type(error).__name__)
            return None

    port = _resolve_semantic_port(application)
    if port is None:
        return None
    try:
        raw = await asyncio.wait_for(
            port.analyze(
                primary_id,
                prompt,
                (),
                max_tokens=LLM_MICRO_CHECK_MAX_TOKENS,
                fallback_identifier=fallback_id,
                timeout_seconds=budget,
            ),
            timeout=budget + 0.25,
        )
        return _parse_bool_verdict(raw, verdict_key)
    except asyncio.CancelledError:
        raise
    except Exception as error:
        logger.debug("[CompanionV2][multimodal-gate] routed LLM micro-check degraded key=%s provider=%s error=%s",
                     verdict_key, primary_id or "<default>", getattr(error, "code", type(error).__name__))
        return None


async def evaluate_sticker_gate(
    *,
    user_text: str = "",
    reply_text: str = "",
    intent_text: str = "",
    laya_decision: Mapping[str, Any] | None = None,
    turn_intent_bundle: Any = None,
    engine: str = DEFAULT_MULTIMODAL_GATE_ENGINE,
    application=None,
    context=None,
    laya_service=None,
    llm_caller=None,
    explicit_request: bool = False,
    diagnostic: bool = False,
    timeout_seconds: float | None = None,
) -> GateDecision:
    """Two-tier gate run BEFORE sticker Embedding + Vision LLM ``_review``."""
    started = perf_counter()
    resolved_engine = normalize_gate_engine(engine)
    elapsed = lambda: round((perf_counter() - started) * 1000)
    active_bundle = turn_intent_bundle if resolved_engine != "rules_only" else None

    if diagnostic:
        return GateDecision(True, "diagnostic_bypass", "explicit_override", resolved_engine, elapsed_ms=elapsed())
    if explicit_request or is_explicit_sticker_request(user_text):
        return GateDecision(True, "explicit_sticker_request", "explicit_override", resolved_engine, elapsed_ms=elapsed())
    if is_text_only_request(user_text, turn_intent_bundle=active_bundle):
        return GateDecision(False, "user_text_only_request", "tier1_rule", resolved_engine, elapsed_ms=elapsed())

    tags = detect_suppressor_signals(
        user_text=user_text,
        reply_text=reply_text,
        intent_text=intent_text,
        turn_intent_bundle=active_bundle,
    )
    if tags:
        return GateDecision(
            False, tags[0], "tier1_rule", resolved_engine,
            suppressor_tags=tags, elapsed_ms=elapsed(),
        )

    signals = extract_laya_signals(laya_decision) if resolved_engine != "rules_only" else {}
    reply_form = signals.get("reply_form", "")
    reply_style = signals.get("reply_style", "")
    if reply_style == "serious":
        return GateDecision(
            False, "laya_reply_style_serious", "laya_reply_form", resolved_engine,
            reply_form=reply_form, elapsed_ms=elapsed(),
        )
    if reply_form == "voice":
        return GateDecision(
            False, "laya_reply_form_voice", "laya_reply_form", resolved_engine,
            reply_form=reply_form, elapsed_ms=elapsed(),
        )
    if reply_form == "image":
        return GateDecision(
            True, "laya_reply_form_image", "laya_reply_form", resolved_engine,
            reply_form=reply_form, elapsed_ms=elapsed(),
        )

    if resolved_engine == "rules_only":
        return GateDecision(True, "rules_only_pass", "tier1_rule", resolved_engine, elapsed_ms=elapsed())

    facts = {
        "user_text": str(user_text or "")[:1200],
        "reply_text": str(reply_text or "")[:1200],
        "intent_text": str(intent_text or "")[:600],
    }

    if resolved_engine == "auto_jev":
        choice = await _run_jev_micro_check(
            "sticker_appropriate",
            facts,
            application=application,
            context=context,
            laya_service=laya_service,
            timeout_seconds=timeout_seconds,
        )
        if choice == "inappropriate":
            return GateDecision(False, "jev_sticker_inappropriate", "tier2_jev", resolved_engine, elapsed_ms=elapsed())
        if choice == "appropriate":
            return GateDecision(True, "jev_sticker_appropriate", "tier2_jev", resolved_engine, elapsed_ms=elapsed())
        return GateDecision(True, "jev_unavailable_tier1_fallback", "tier1_rule", resolved_engine, elapsed_ms=elapsed())

    # resolved_engine == "llm"
    prompt = (
        "判断当前对话回复是否适合附带一张日常表情包。"
        "严肃冲突、悲伤倾诉、代码/报错排查、长篇说理讲解或纯信息通知时不适合附图；"
        "轻松日常、互动接梗、安慰陪伴、问候庆祝时适合附图。"
        '只输出 JSON：{"appropriate":true或false,"reason":"简短理由"}。\n'
        f"用户消息：{facts['user_text'] or '（无）'}\n"
        f"角色回复：{facts['reply_text'] or '（无）'}\n"
        f"表情意图：{facts['intent_text'] or '（无）'}"
    )
    verdict = await _run_llm_micro_check(
        prompt=prompt,
        verdict_key="appropriate",
        preferred_kinds=("role.expression.review", "conversation.reply"),
        application=application,
        context=context,
        llm_caller=llm_caller,
        timeout_seconds=timeout_seconds,
    )
    if verdict is False:
        return GateDecision(False, "llm_sticker_inappropriate", "tier2_llm", resolved_engine, elapsed_ms=elapsed())
    if verdict is True:
        return GateDecision(True, "llm_sticker_appropriate", "tier2_llm", resolved_engine, elapsed_ms=elapsed())
    return GateDecision(True, "llm_unavailable_tier1_fallback", "tier1_rule", resolved_engine, elapsed_ms=elapsed())


async def evaluate_visual_scene_gate(
    *,
    thought_text: str = "",
    prompt_text: str = "",
    body_text: str = "",
    purpose: str = "",
    visual_worthy: bool | None = None,
    engine: str = DEFAULT_MULTIMODAL_GATE_ENGINE,
    application=None,
    context=None,
    laya_service=None,
    llm_caller=None,
    explicit_request: bool = False,
    diagnostic: bool = False,
    timeout_seconds: float | None = None,
) -> GateDecision:
    """Two-tier gate run BEFORE proactive T2I quota reservation and generation."""
    started = perf_counter()
    resolved_engine = normalize_gate_engine(engine)
    elapsed = lambda: round((perf_counter() - started) * 1000)

    if diagnostic or explicit_request:
        return GateDecision(
            True,
            "diagnostic_bypass" if diagnostic else "explicit_image_request",
            "explicit_override",
            resolved_engine,
            elapsed_ms=elapsed(),
        )

    tier1 = evaluate_visual_scene_tier1(
        thought_text=thought_text,
        prompt_text=prompt_text,
        body_text=body_text,
        purpose=purpose,
        visual_worthy=visual_worthy,
        diagnostic=False,
        engine=resolved_engine,
    )
    if not tier1.allow or tier1.tier == "compose_schema":
        return tier1

    if resolved_engine == "rules_only":
        return GateDecision(True, "rules_only_visual_pass", "tier1_rule", resolved_engine, elapsed_ms=elapsed())

    facts = {
        "purpose": str(purpose or "")[:64],
        "thought_text": str(thought_text or "")[:1000],
        "body_text": str(body_text or "")[:1000],
        "prompt_text": str(prompt_text or "")[:1200],
    }

    if resolved_engine == "auto_jev":
        choice = await _run_jev_micro_check(
            "visual_scene_worthy",
            facts,
            application=application,
            context=context,
            laya_service=laya_service,
            timeout_seconds=timeout_seconds,
        )
        if choice == "skip":
            return GateDecision(False, "jev_visual_scene_skip", "tier2_jev", resolved_engine, elapsed_ms=elapsed())
        if choice == "worthy":
            return GateDecision(True, "jev_visual_scene_worthy", "tier2_jev", resolved_engine, elapsed_ms=elapsed())
        return GateDecision(True, "jev_unavailable_tier1_fallback", "tier1_rule", resolved_engine, elapsed_ms=elapsed())

    # resolved_engine == "llm"
    prompt = (
        "判断这条主动消息是否具有具体视觉画面感、值得消耗一次文生图配图额度。"
        "具体场景/静物/光影/美食/穿搭/风景值得配图（worthy=true）；"
        "纯抽象念头、事务提醒、干聊问候或毫无画面的文字应跳过（worthy=false）。"
        '只输出 JSON：{"worthy":true或false,"reason":"简短理由"}。\n'
        f"契机类型：{facts['purpose'] or '（无）'}\n"
        f"念头摘要：{facts['thought_text'] or '（无）'}\n"
        f"消息正文：{facts['body_text'] or '（无）'}\n"
        f"画面描述：{facts['prompt_text'] or '（无）'}"
    )
    verdict = await _run_llm_micro_check(
        prompt=prompt,
        verdict_key="worthy",
        preferred_kinds=("proactive.judge", "proactive.plan", "conversation.reply"),
        application=application,
        context=context,
        llm_caller=llm_caller,
        timeout_seconds=timeout_seconds,
    )
    if verdict is False:
        return GateDecision(False, "llm_visual_scene_skip", "tier2_llm", resolved_engine, elapsed_ms=elapsed())
    if verdict is True:
        return GateDecision(True, "llm_visual_scene_worthy", "tier2_llm", resolved_engine, elapsed_ms=elapsed())
    return GateDecision(True, "llm_unavailable_tier1_fallback", "tier1_rule", resolved_engine, elapsed_ms=elapsed())
