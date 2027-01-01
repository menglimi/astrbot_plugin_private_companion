"""Validated voice presentation policy and model-authored spoken spans."""

from dataclasses import dataclass, fields, replace
from enum import Enum
from datetime import timedelta
from difflib import SequenceMatcher
import json
import math
import re
import unicodedata

from companion_v2.conversation.segment_control import LLM_SEGMENT_MARKER, control_token_ranges, controlled_parts
from companion_v2.conversation.text_processing import _REPLY_TARGET_TAG_RE, markdown_code_runs, mask_markdown_code
from companion_v2.decision.turn_intent_bundle import coerce_turn_intent_bundle
from companion_v2.execution.models import digest, stamp
from companion_v2.foundation.refs import ScopeKind
from companion_v2.system_prompts.catalog import (
    SLIM_VOICE_RULES,
    SLIM_VOICE_RULES_FOREIGN_TRANSLATION,
    VOICE_RULES,
    VOICE_RULES_FOREIGN_TRANSLATION,
)
from .voice_markup import (
    BREEZE_BODY_CUES, DEFAULT_VOICE_DELIVERY_CUE, VOICE_LANGUAGES, VOICE_PROTOCOL_GT,
    VOICE_PROTOCOL_LT, VOICE_TAG_NAME_PATTERN, VoiceDeliveryCue,
    canonical_voice_tag, extract_voice_delivery_cue, extract_voice_language,
    merge_voice_delivery_cues, slice_speech, strip_bare_stage_directions,
    strip_coverage_cues, strip_performance_controls, strip_singing_provider_cue,
    strip_turn_instructions, visible_speech,
)
from .voice_prosody import LANGUAGES, coerce_shape


class AuthoredSpeech(str):
    """A model-authored spoken span carrying optional lang and VoiceDeliveryCue metadata."""

    __slots__ = ("lang", "cue")

    def __new__(cls, text, *, lang="", cue=None):
        obj = super().__new__(cls, text)
        if isinstance(cue, VoiceDeliveryCue):
            resolved_lang = lang if lang in VOICE_LANGUAGES else cue.lang
            resolved_cue = cue if resolved_lang == cue.lang else replace(cue, lang=resolved_lang)
        else:
            resolved_lang = lang if lang in VOICE_LANGUAGES else ""
            resolved_cue = (
                VoiceDeliveryCue(lang=resolved_lang) if resolved_lang else DEFAULT_VOICE_DELIVERY_CUE
            )
        obj.lang = resolved_lang
        obj.cue = resolved_cue
        return obj


def speech_delivery_cue(speech) -> VoiceDeliveryCue:
    """Return the immutable ``VoiceDeliveryCue`` attached to ``speech``, or the default cue."""
    cue = getattr(speech, "cue", None)
    if isinstance(cue, VoiceDeliveryCue):
        return cue
    explicit_lang = getattr(speech, "lang", "")
    if isinstance(explicit_lang, str) and explicit_lang in VOICE_LANGUAGES:
        return VoiceDeliveryCue(lang=explicit_lang)
    return DEFAULT_VOICE_DELIVERY_CUE


def wrap_authored_speech(text, *, lang="", cue=None):
    """Attach non-default lang/delivery metadata to ``text``, leaving plain speech untouched."""
    if not isinstance(text, str) or not text:
        return text
    if isinstance(cue, VoiceDeliveryCue):
        resolved_lang = lang if lang in VOICE_LANGUAGES else cue.lang
        resolved_cue = cue if resolved_lang == cue.lang else replace(cue, lang=resolved_lang)
    else:
        resolved_lang = lang if lang in VOICE_LANGUAGES else ""
        resolved_cue = (
            VoiceDeliveryCue(lang=resolved_lang) if resolved_lang else DEFAULT_VOICE_DELIVERY_CUE
        )
    if resolved_cue.is_default:
        return str(text)
    return AuthoredSpeech(text, lang=resolved_lang, cue=resolved_cue)


_TAG = re.compile(
    rf"(?is){VOICE_PROTOCOL_LT}\s*(?P<open_tag>{VOICE_TAG_NAME_PATTERN})\b(?P<attrs>[^>]*?){VOICE_PROTOCOL_GT}(?P<speech>.*?)"
    rf"{VOICE_PROTOCOL_LT}\s*/\s*(?P<close_tag>{VOICE_TAG_NAME_PATTERN})\s*{VOICE_PROTOCOL_GT}"
)
_STRAY_TAG = re.compile(
    rf"(?is){VOICE_PROTOCOL_LT}\s*/?\s*{VOICE_TAG_NAME_PATTERN}\b[^>]*?{VOICE_PROTOCOL_GT}"
)
_BARE_STRAY_TAG = re.compile(
    rf"(?is){VOICE_PROTOCOL_LT}\s*/?\s*{VOICE_TAG_NAME_PATTERN}\b(?![^>]*>)"
)
_SINGING_STYLE = re.compile(r"""\s+style\s*=\s*(?:"sing"|'sing')\s*""", re.I)
# Compact negated-safe offline singing fallback used ONLY when neither Laya
# TurnIntentBundle.media_request nor SemanticPrototypeRouter is available.
_OFFLINE_SINGING_REQ_RE = re.compile(
    r"(?:^(?:请|麻烦|可以|能不能)?\s*(?:给我)?(?:唱歌|唱一[首段句]|唱个|哼一[段句首])"
    r"|(?:给我|为我|帮我)\s*(?:用[^，。！？\n]{1,12})?\s*(?:唱|哼)"
    r"|(?:唱|哼)[^，。！？\n]{0,12}给我听"
    r"|(?:请|能不能|可以|想听你)[^，。！？\n]{0,12}(?:唱歌|唱一[首段句]|唱一下|哼一[段句首])"
    r"|^(?:(?:please|can you|could you|would you)\s+)?sing\s+(?:me\b|for me\b|a song\b))",
    re.I,
)
_OFFLINE_SINGING_NEG_RE = re.compile(
    r"(?:别|不要|不用|不必|不需要|取消|停止).{0,8}(?:唱|哼)|\b(?:don't|do not|never|no)\s+sing\b",
    re.I,
)
_LANG_SPECS = (
    ("ja", r"日语|日語|日文|日本语|日本語|japanese"),
    ("en", r"英语|英語|英文|english"),
    ("zh", r"中文|汉语|漢語|普通话|国语|國語|中国语|中国語|chinese"),
)
_LANG_SKIP_RE = re.compile(
    r"(?:是什么意思|什么意思|怎么理解|如何理解|指什么|含义|语法|词义|单词怎么读|怎么说|如何表达|meaning of|what does .{1,48} mean"
    r"|翻译|译成|翻成|翻訳|\btranslate\b|\btranslation\b"
    r"|(?:不要|别|不用|不必|不需要|取消|停止|避免).{0,16}(?:用|说|讲|回复|回答|答复|唱|朗读|念|读)"
    r"|\b(?:don't|do not|never|stop|avoid)\b.{0,32}\b(?:speak|say|reply|answer|read)\b)",
    re.I,
)
# Two-tier Chinese language switch guard:
# 1) With explicit preposition 用/以, allow a short 0-8 char adverbial modifier before the verb.
# 2) Without 用/以, require the language name to be immediately adjacent to the speech verb
#    so everyday sentences like "我今天上英语课老师说要考试" never misfire.
_LANG_ZH_REQ_RE = {
    code: (
        re.compile(
            rf"(?:用|以)\s*(?:{names})\s*(?:语音)?[，,、\s]*[^，。！？,.!?\n]{{0,8}}?(?:回复|回答|答复|说|讲|聊|唱|哼|朗读|念|读)",
            re.I,
        ),
        re.compile(
            rf"(?:{names})\s*(?:语音)?\s*(?:回复|回答|答复|说|讲|聊|唱|朗读|念|读)",
            re.I,
        ),
    )
    for code, names in _LANG_SPECS
}
_LANG_FOREIGN_REQ_RE = re.compile(
    r"\b(?:speak|say|reply|answer|read)(?:\s+(?:to\s+me|it))?\s+in\s+(english|japanese|chinese)\b"
    r"|(英語|日本語|中国語|中文)で(?:話して|答えて|返事して|返信して|読んで|朗読して)",
    re.I,
)


def requested_voice_language(input_text, *, turn_intent_bundle=None, prototype_router=None, query_vector=None):
    """Resolve turn-local language override via TurnIntentBundle -> SemanticPrototypeRouter -> compact fallback."""
    bundle = coerce_turn_intent_bundle(turn_intent_bundle)
    if bundle is not None and bundle.is_laya_bundle and bundle.has_head("voice_lang"):
        return "" if bundle.voice_lang == "auto" else bundle.voice_lang
    if prototype_router is not None and query_vector is not None:
        route_fn = getattr(prototype_router, "route_vector", None)
        if callable(route_fn):
            match = route_fn(query_vector)
            if getattr(match, "matched", False):
                route = str(getattr(match, "route", "") or "").strip().lower()
                if route in ("voice_lang_ja", "ja"):
                    return "ja"
                if route in ("voice_lang_en", "en"):
                    return "en"
                if route in ("voice_lang_zh", "zh"):
                    return "zh"
    if not isinstance(input_text, str) or not input_text.strip():
        return ""
    text = re.sub(r"^(?:\s*\[At:\d+\]\s*)+|^@\S+\s+", "", input_text.strip(), flags=re.IGNORECASE).strip()
    if not text or _LANG_SKIP_RE.search(text):
        return ""
    for code, (with_prep_re, direct_re) in _LANG_ZH_REQ_RE.items():
        if with_prep_re.search(text) or direct_re.search(text):
            return code
    foreign = _LANG_FOREIGN_REQ_RE.search(text)
    if foreign:
        en_hit = foreign.group(1)
        if en_hit:
            return {"english": "en", "japanese": "ja", "chinese": "zh"}[en_hit.casefold()]
        jp_hit = foreign.group(2)
        if jp_hit:
            return "en" if jp_hit == "英語" else "ja" if jp_hit == "日本語" else "zh"
    return ""


def voice_policy_for_turn(policy, input_text, *, turn_intent_bundle=None):
    """Apply an explicit request to this turn's copy of the saved voice policy.

    In ``model_tag`` mode the speaking LLM directly sees the user's current
    utterance and honors temporary language switches via static rules and
    ``<pc_tts lang="...">`` attributes, so Laya 4B ``voice_lang`` guesses must
    never override ``policy.language`` or inject contradictory turn-tail notes.
    Non-tag ``plain`` mode retains backward-compatible turn-level overrides.
    """
    if policy is None:
        return None
    if getattr(policy, "uses_model_tags", False):
        return policy
    language = requested_voice_language(input_text, turn_intent_bundle=turn_intent_bundle)
    return replace(policy, language=language) if language and language != policy.language else policy


# Deterministic fallback for the language actually spoken. The model may write a
# different language than the configured default when the user asks for one; the
# written text is the only reliable evidence, so the provider is chosen by script.
_KANA = re.compile(r"[\u3040-\u30ff]")
_HAN = re.compile(r"[\u4e00-\u9fff]")
_LATIN = re.compile(r"[A-Za-z]")


def detected_speech_language(text):
    """Language of what will be spoken: explicit tag lang if present, else script detection."""
    explicit = getattr(text, "lang", "")
    if isinstance(explicit, str) and explicit in VOICE_LANGUAGES:
        return explicit
    if not isinstance(text, str) or not text.strip():
        return ""
    # Strip bracketed/angle performance control markup before script detection so
    # Japanese/English direction cues like ``[落ち着いた声で]`` never misclassify
    # Chinese speech as Japanese.
    spoken = visible_speech(text).strip() or text
    if _KANA.search(spoken):
        return "ja"
    if _HAN.search(spoken):
        return "zh"
    if len(_LATIN.findall(spoken)) >= 2:
        return "en"
    return ""


def resolve_speech_language(text, explicit_lang=""):
    """Prefer validated explicit lang attribute, falling back deterministically to script detection."""
    if isinstance(explicit_lang, str):
        cleaned = explicit_lang.strip().lower()
        if cleaned in VOICE_LANGUAGES:
            return cleaned
    return detected_speech_language(text)


def extract_voice_tag_languages(text):
    """Return a tuple of validated lang hints declared on voice tags in ``text``."""
    if type(text) is not str or not text:
        return ()
    return tuple(
        lang for match in _voice_matches(mask_markdown_code(text))
        if (lang := extract_voice_language(match.group("attrs")))
    )


# A mid-reply segment must not wait the full TTS timeout while later text is still
# pending; the last segment (and whole-reply voice) has nothing behind it, so it
# may use the configured timeout. Capping the last one to a few seconds silently
# dropped voice whenever a slower provider (e.g. a cold Chinese voice) answered.
SEGMENTED_TTS_BUDGET_SECONDS = 8.0


def tts_wait_budget(policy, *, segment_index, segment_count, whole_reply=False):
    """Outer wait for one segment's TTS, or ``None`` to rely on the renderer timeout."""
    if segment_count <= 1 or whole_reply or segment_index >= segment_count - 1:
        return None
    configured = float(getattr(policy, "timeout_seconds", 0) or 0)
    return min(configured, SEGMENTED_TTS_BUDGET_SECONDS) if configured > 0 else SEGMENTED_TTS_BUDGET_SECONDS


def strip_voice_markup(text, *, singsing=False, strip_stage_cues=False):
    """Remove internal voice wrappers while keeping their authored text visible.

    Bare kana stage-direction stripping is opt-in (``strip_stage_cues=True``)
    so ordinary non-voice turns never lose legitimate Japanese bracketed titles
    such as ``[推しの子]`` or ``[初音ミク]``.
    """
    if type(text) is not str:
        return text
    # 整轮表演说明在 <pc_tts> 之外，按行剥除后才能得到与「没写说明」一致的正文。
    text = strip_turn_instructions(text)
    body, cursor = [], 0
    for match in _voice_matches(mask_markdown_code(text)):
        body.append(_body_text(text[cursor:match.start()], singsing=singsing, strip_stage_cues=strip_stage_cues))
        body.append(_visible_wrapped_speech(_voice_payload(text, match, singsing=singsing)))
        cursor = match.end()
    body.append(_body_text(text[cursor:], singsing=singsing, strip_stage_cues=strip_stage_cues))
    return "".join(body)


def strip_breeze_body_cues(text):
    """Drop Breeze-only bracket tags from the *visible* body of a Breeze turn.

    The shared _BODY_CUES set deliberately does not know the 34 Breeze tags:
    [笑] is ordinary prose for FishAudio / IndexTTS2.  A Breeze turn may still
    write a tag outside its <pc_tts> wrapper, where it is display text, so only
    that turn's body is cleaned with BREEZE_BODY_CUES.  Code runs stay literal,
    exactly like the default body pass.
    """
    if type(text) is not str:
        return text
    return _map_voice_prose(
        text, lambda run: strip_performance_controls(run, cues=BREEZE_BODY_CUES))

def _matching_voice_tags(match):
    return canonical_voice_tag(match.group("open_tag")) == canonical_voice_tag(match.group("close_tag"))


def _voice_matches(syntax):
    return tuple(match for match in _TAG.finditer(syntax) if _matching_voice_tags(match))


def _voice_payload(text, match, *, singsing=False):
    start, end = match.span("speech")
    payload = text[start:end]
    return _map_voice_prose(payload, strip_singing_provider_cue) if singsing else payload


def _map_voice_prose(text, transform):
    return "".join(run if is_code else transform(run) for is_code, run in markdown_code_runs(text))


def _visible_wrapped_speech(text):
    return _map_voice_prose(text, visible_speech)


def _strip_stray_voice_tags(text):
    return _BARE_STRAY_TAG.sub("", _STRAY_TAG.sub("", text))


def voice_wrapper_pairing(text):
    """Count well-formed voice wrappers and the stray tag tokens left over."""
    if type(text) is not str:
        return 0, 0
    syntax = mask_markdown_code(text)
    paired = len(_voice_matches(syntax))
    return paired, _stray_voice_tag_count(syntax, paired)


def _stray_voice_tag_count(syntax, paired):
    remaining = _STRAY_TAG.sub("", syntax)
    tokens = len(_STRAY_TAG.findall(syntax)) + len(_BARE_STRAY_TAG.findall(remaining))
    return max(tokens - 2 * paired, 0)


_SINGLE_HAN_TRANSLATIONS = frozenset("嗯好行对是哦哈唔哎呀啦嘛呢吧啊嘿喂谢乖")


def _has_chinese_translation(text, *, speech=""):
    visible = _strip_stray_voice_tags(text)
    visible = "".join(controlled_parts(visible)[0]).strip()
    if not visible or re.search(r"[\u3040-\u30ff\u31f0-\u31ff]", visible):
        return False
    han = re.findall(r"[\u4e00-\u9fff]", visible)
    if len(han) >= 4:
        return True
    if not han:
        if (
            speech
            and re.fullmatch(r"[？?…\.·!！~～]+", visible)
            and any(ch in visible for ch in "？?…")
            and re.search(r"[\u3040-\u30ff\u31f0-\u31ffA-Za-z]", visible_speech(speech))
            and len(visible_speech(speech).strip()) <= 8
        ):
            return True
        return False
    latin = re.findall(r"[A-Za-z]+", visible)
    if len(han) >= 2:
        markers = ("的", "了", "是", "我", "你", "这", "那", "不", "有", "吗", "呢", "吧",
                   "呀", "啊", "哦", "嘛", "想", "要", "可以", "知道", "今天", "明天", "喜欢", "辛苦")
        short_phrases = ("你好", "您好", "再见", "谢谢", "晚安", "早安", "拜拜")
        if any(marker in visible for marker in markers) or any(phrase in visible for phrase in short_phrases):
            return True
        if not latin:
            if not speech:
                return True
            spoken_visible = visible_speech(speech)
            speech_is_foreign = bool(re.search(r"[\u3040-\u30ff\u31f0-\u31ffA-Za-z]", spoken_visible))
            if speech_is_foreign or re.findall(r"[\u4e00-\u9fff]", spoken_visible) != han:
                return True
        return False
    if latin:
        return False
    if speech and re.search(r"[\u3040-\u30ff\u31f0-\u31ffA-Za-z]", visible_speech(speech)):
        return True
    return han[0] in _SINGLE_HAN_TRANSLATIONS


MAX_TTS_FALLBACK_PROVIDERS = 5


def parse_tts_provider_chain(raw, *, max_items=MAX_TTS_FALLBACK_PROVIDERS):
    """Parse a single TTS provider ID or comma/newline-separated fallback chain."""
    if raw is None:
        items = ()
    elif isinstance(raw, str):
        items = re.split(r"[,，;；\r\n]+", raw)
    elif isinstance(raw, (list, tuple)):
        items = [item for item in raw if isinstance(item, str)]
    else:
        return ()
    seen = set()
    ordered = []
    for item in items:
        pid = item.strip()
        if not pid or pid in seen:
            continue
        seen.add(pid)
        ordered.append(pid)
        if len(ordered) >= max_items:
            break
    return tuple(ordered)


@dataclass(frozen=True)
class VoiceReplyPolicy:
    trigger_mode: str = "always"
    generation_mode: str = "plain"
    conversion_scope: str = "full"
    segment_mode: str = "whole"
    delivery_mode: str = "voice_and_text"
    position: str = "after_media"
    language: str = "zh"
    foreign_text_mode: str = "original"
    probability: float = 1.0
    private_probability: float = -1.0
    group_probability: float = -1.0
    cooldown_seconds: int = 0
    private_cooldown_seconds: int = -1
    group_cooldown_seconds: int = -1
    min_speech_chars: int = 0
    max_speech_chars: int = 1800
    timeout_seconds: int = 120
    trigger_keywords: str = ""
    primary_mention_keywords: str = ""
    primary_mention_probability: float = 0.8
    primary_mention_prompt: str = ""
    provider_id: str = ""
    fallback_provider_ids: str = ""
    zh_provider_id: str = ""
    zh_fallback_provider_ids: str = ""
    ja_provider_id: str = ""
    ja_fallback_provider_ids: str = ""
    en_provider_id: str = ""
    en_fallback_provider_ids: str = ""
    private_zh_provider_id: str = ""
    private_ja_provider_id: str = ""
    private_en_provider_id: str = ""
    group_zh_provider_id: str = ""
    group_ja_provider_id: str = ""
    group_en_provider_id: str = ""
    extra_prompt: str = ""
    # 独立叠加项：日常对话的语音通过概率（百分数 0~100）；-1 表示未配置（沿用原逻辑，不参与判定）。
    daily_voice_probability: int = -1
    # 独立叠加项：语音判定提示词（命中即放行）；空字符串表示未配置。
    gate_prompt: str = ""
    # 表演指令/风格强化：关闭、按 Provider 自动识别、IndexTTS2、FishAudio、Breeze。
    direction_mode: str = "auto"
    # ASMR 沉浸语音适配（默认关闭：关闭时零额外提示词、零开销、零行为改变）。
    asmr_enabled: bool = False
    asmr_mode: str = "auto"
    asmr_reference_id: str = ""
    asmr_dsp_profile: str = "close_whisper"
    asmr_ear_motion: str = "auto"
    asmr_qq_stereo_mode: str = "voice_bubble_mono_safe"
    asmr_room_tone: str = "off"
    # 群聊语音漂移衔接方式（persona_llm / minimal / off）、群聊自发语音超时放弃秒数与流式读取空闲超时秒数。
    drift_bridge_mode: str = "persona_llm"
    group_ambient_max_stale_seconds: int = 55
    stream_read_idle_timeout_seconds: int = 20
    # 口语节奏与声学微调（默认全关；非法值保守回中性，不阻塞整份配置保存）。
    prosody_enabled: bool = False
    prosody_rhythm: bool = True
    prosody_tidy: bool = True
    prosody_shape_enabled: bool = False
    prosody_emotion_shape: bool = True
    prosody_zh_pitch: float = 1.0
    prosody_zh_tempo: float = 1.0
    prosody_zh_eq: str = "off"
    prosody_ja_pitch: float = 1.0
    prosody_ja_tempo: float = 1.0
    prosody_ja_eq: str = "off"
    prosody_en_pitch: float = 1.0
    prosody_en_tempo: float = 1.0
    prosody_en_eq: str = "off"
    prosody_extension_id: str = ""
    # QQ 语音条规格对齐，默认关闭。
    qq_voice_normalize: bool = False

    def __post_init__(self):
        if type(self.asmr_enabled) is not bool:
            raise ValueError("voice reply asmr switch must be boolean")
        if type(self.qq_voice_normalize) is not bool:
            object.__setattr__(self, "qq_voice_normalize", False)
        prosody_defaults = {"prosody_enabled": False, "prosody_rhythm": True, "prosody_tidy": True,
                            "prosody_shape_enabled": False, "prosody_emotion_shape": True}
        for name, default in prosody_defaults.items():
            value = getattr(self, name)
            object.__setattr__(self, name, value if type(value) is bool else default)
        extension_id = self.prosody_extension_id
        object.__setattr__(self, "prosody_extension_id", extension_id.strip() if isinstance(extension_id, str) else "")
        for code in LANGUAGES:
            shape = coerce_shape(getattr(self, f"prosody_{code}_pitch"),
                                 getattr(self, f"prosody_{code}_tempo"),
                                 getattr(self, f"prosody_{code}_eq"))
            object.__setattr__(self, f"prosody_{code}_pitch", shape.pitch)
            object.__setattr__(self, f"prosody_{code}_tempo", shape.tempo)
            object.__setattr__(self, f"prosody_{code}_eq", shape.eq)
        choices = ((self.trigger_mode, {"always", "request", "adaptive"}),
                   (self.generation_mode, {"plain", "model_tag"}),
                   (self.conversion_scope, {"full", "partial"}),
                   (self.segment_mode, {"whole", "each", "first", "last"}),
                   (self.delivery_mode, {"voice_and_text", "voice_only"}),
                   (self.position, {"after_media", "after_text", "before_text"}),
                   (self.language, {"zh", "ja", "en"}),
                   (self.foreign_text_mode, {"original", "translation", "bilingual"}),
                   (self.direction_mode, {"off", "auto", "indextts2", "fishaudio", "breeze"}),
                   (self.asmr_mode, {"auto", "always", "manual"}),
                   (self.asmr_dsp_profile, {"off", "close_whisper", "binaural_ear"}),
                   (self.asmr_ear_motion, {"auto", "gentle_sway", "center_close"}),
                   (self.asmr_qq_stereo_mode, {"voice_bubble_mono_safe", "stereo_file"}),
                   (self.asmr_room_tone, {"off", "night_quiet"}),
                   (self.drift_bridge_mode, {"persona_llm", "minimal", "off"}))
        if any(value not in options for value, options in choices):
            raise ValueError("voice reply mode is unsupported")
        for value in (self.probability, self.private_probability, self.group_probability,
                      self.primary_mention_probability):
            if type(value) not in (int, float) or not math.isfinite(value) or not -1 <= value <= 1:
                raise ValueError("voice reply probability must be between zero and one, or -1 for inheritance")
        if type(self.daily_voice_probability) is not int or not -1 <= self.daily_voice_probability <= 100:
            raise ValueError("voice reply daily probability must be an integer -1..100")
        if type(self.gate_prompt) is not str:
            raise ValueError("voice reply gate prompt must be text")
        if not 0 <= self.probability <= 1 or not 0 <= self.primary_mention_probability <= 1:
            raise ValueError("voice reply probability must be between zero and one")
        for value, low, high in ((self.cooldown_seconds, 0, 86400),
                                 (self.private_cooldown_seconds, -1, 86400),
                                 (self.group_cooldown_seconds, -1, 86400),
                                 (self.min_speech_chars, 0, 200),
                                 (self.max_speech_chars, 1, 10000), (self.timeout_seconds, 1, 300),
                                 (self.group_ambient_max_stale_seconds, 0, 600),
                                 (self.stream_read_idle_timeout_seconds, 0, 180)):
            if type(value) is not int or not low <= value <= high:
                raise ValueError("voice reply limit is invalid")
        for value, limit in ((self.trigger_keywords, 2000), (self.primary_mention_keywords, 2000),
                             (self.primary_mention_prompt, 2000), (self.provider_id, 512),
                             (self.fallback_provider_ids, 512),
                             (self.zh_provider_id, 512), (self.zh_fallback_provider_ids, 512),
                             (self.ja_provider_id, 512), (self.ja_fallback_provider_ids, 512),
                             (self.en_provider_id, 512), (self.en_fallback_provider_ids, 512),
                             (self.private_zh_provider_id, 512),
                             (self.private_ja_provider_id, 512), (self.private_en_provider_id, 512),
                             (self.group_zh_provider_id, 512), (self.group_ja_provider_id, 512),
                             (self.group_en_provider_id, 512), (self.extra_prompt, 2000),
                             (self.asmr_reference_id, 512)):
            if not isinstance(value, str) or len(value) > limit:
                raise ValueError("voice reply text setting is invalid")
        words = tuple(word.strip() for word in re.split(r"[,，;；\n]+", self.primary_mention_keywords)
                      if word.strip())
        if len(words) > 80 or any(len(word) > 80 for word in words):
            raise ValueError("primary mention voice keywords are invalid")

    def _override_signature(self) -> tuple[str, str, str]:
        return (
            str(getattr(self, "_provider_override", "") or ""),
            str(getattr(self, "_model_override", "") or ""),
            str(getattr(self, "_voice_override", "") or ""),
        )

    def _identity_tuple(self) -> tuple:
        return (
            tuple(getattr(self, f.name) for f in fields(self)),
            self._override_signature(),
        )

    def __eq__(self, other: object) -> bool:
        if self is other:
            return True
        if type(self) is not type(other):
            return NotImplemented
        return self._identity_tuple() == other._identity_tuple()

    def __hash__(self) -> int:
        return hash(self._identity_tuple())

    @property
    def uses_model_tags(self):
        return (self.generation_mode == "model_tag" or self.trigger_mode == "adaptive"
                or self.conversion_scope == "partial")

    @property
    def instruction(self):
        return self.instruction_with_rules("")

    def _minimal_instruction(self):
        if not self.uses_model_tags:
            return ""
        if self.conversion_scope == "partial":
            prompt = "把适合口述的短句写进 <pc_tts>（无需覆盖整条）："
        elif self.trigger_mode == "request":
            prompt = "用户请求语音时把完整口语按段写进 <pc_tts>："
        elif self.trigger_mode == "always":
            prompt = "把完整口语按段写进 <pc_tts>："
        else:
            prompt = "按语境把适合口述的内容写进 <pc_tts>（无合适内容直接写普通正文）："

        if self.language != "zh":
            label = "日语" if self.language == "ja" else "英语"
            example = (
                "<pc_tts>分かった、あとで確認するよ</pc_tts>知道了，待会儿我看一下"
                if self.language == "ja"
                else "<pc_tts>Got it, I'll check later</pc_tts>知道了，待会儿我看一下"
            )
            anti_example = (
                "知道了，待会儿我看一下<pc_tts>分かった、あとで確認するよ</pc_tts>知道了，待会儿我看一下"
                if self.language == "ja"
                else "知道了，待会儿我看一下<pc_tts>Got it, I'll check later</pc_tts>知道了，待会儿我看一下"
            )
            if self.foreign_text_mode == "translation":
                extra_guard = "，不在译文后另加无朗读口语" if self.conversion_scope == "full" and self.trigger_mode in {"always", "request"} else ""
                prompt += (
                    SLIM_VOICE_RULES_FOREIGN_TRANSLATION.replace("目标外语", f"自然{label}")
                    + f"正例：{example} 反例（禁止）：{anti_example}"
                    + (f"（各段均完整对应{extra_guard}。）" if extra_guard else "")
                )
            elif self.foreign_text_mode == "bilingual":
                prompt += (
                    f"每段用 <pc_tts>自然{label}</pc_tts>紧接完整自然中文译文（可见文字同时保留外语与译文，不加括号或「翻译：」，"
                    f"禁止标签前先写重复中文；回复哪怕只有 1 个字或极短口语反应时，{label}台词同样保持简短日常口语，无需为凑配音补词拉长；"
                    f"正例：{example} 反例（禁止）：{anti_example}）。"
                )
            else:
                prompt += (
                    f"标签内用自然{label}表达，回复哪怕只有 1 个字或极短口语反应时同样保持简短日常口语，无需为凑配音补词拉长；"
                    "标签外不复述同一句、不必翻译。"
                ) + SLIM_VOICE_RULES
        else:
            prompt += SLIM_VOICE_RULES

        if self.delivery_mode == "voice_only" and self.conversion_scope == "full":
            prompt += "仅语音模式把全部口语写进标签。"
        prompt += (
            f"标签内只放实际朗读原文（每段≤{self.max_speech_chars}字，长句按语意拆成多个 <pc_tts>），"
            "分段标记、代码、链接、表格与图片说明留标签外；本轮明确只要文字时不用标签。"
        )
        default_label = {"zh": "中文", "ja": "日语", "en": "英语"}[self.language]
        prompt += (
            f"默认朗读{default_label}（点歌、聊外语或问刚才语种均维持{default_label}）；"
            "仅对方本轮明确要求换语种开口时才切换并标 lang=\"zh\"/\"en\"/\"ja\"（要求说中文时标签内直写中文、不附译文）；"
            "纯汉字日语短句（如“大丈夫”“無理”）必标 lang=\"ja\"。"
            "明确要唱歌时在 <pc_tts> 内写实际歌词（至少副歌几句），不会唱直说，禁假称已唱。"
        )
        if self.trigger_mode in {"always", "adaptive"} and self.uses_model_tags:
            prompt += (
                "长篇故事、多步教程或大段科普且未求全文朗读/ASMR时，主体直写可读正文，<pc_tts> 仅挑首尾一两句感言来念（译文模式仅该句配译文）；"
                "明确想听语音、朗读、唱歌或长 ASMR 时则逐段完整细腻写进 <pc_tts> 不缩写。"
            )
        if self.asmr_enabled:
            lead = "对方要求耳语或 ASMR 时" if self.asmr_mode == "manual" else "氛围进入深夜轻哄或贴耳低语时"
            prompt += (
                f'{lead}，可在 <pc_tts> 标 mode="asmr"'
                ' 及可选 ear="center|left|right|pan_lr|pan_rl"、closeness="close|whisper"、pace="slow"，'
                "放轻放慢带气声，属性不入可见文字。"
            )
        if self.extra_prompt.strip():
            prompt += "\n" + self.extra_prompt.strip()
        return prompt

    def instruction_with_rules(self, rules="", *, minimal=None):
        if not self.uses_model_tags:
            return ""
        custom_rules = rules.strip() if isinstance(rules, str) else ""
        if not custom_rules:
            inherited_override = getattr(self, "_voice_rules_override", "")
            if isinstance(inherited_override, str) and inherited_override.strip():
                custom_rules = inherited_override.strip()
        use_minimal = is_minimal_persona_mode(self) if minimal is None else bool(minimal)
        if use_minimal and not custom_rules:
            return self._minimal_instruction()
        if custom_rules:
            prompt = custom_rules
        elif self.language != "zh" and self.foreign_text_mode in {"translation", "bilingual"}:
            prompt = VOICE_RULES_FOREIGN_TRANSLATION
        else:
            prompt = VOICE_RULES
        if self.conversion_scope == "partial":
            prompt = "无需让语音覆盖整条回复，把适合口述的短句写进语音标签。" + prompt
        elif self.trigger_mode == "request":
            prompt = "用户本轮请求语音时，用语音标签承载实际说给对方听的完整回应。" + prompt
        elif self.trigger_mode == "always":
            prompt = "本轮采用语音回复，把完整口语回应写进语音标签。" + prompt
        else:
            prompt = "本轮按语境决定是否使用语音；适合口述的内容写入语音标签，没有合适内容时直接写普通正文。" + prompt
        if self.conversion_scope == "full" and self.trigger_mode in {"always", "request"}:
            prompt += "后续仍属于本次口语回应时，各段都保持一致的语音标签与可见文字配对。"
        if self.delivery_mode == "voice_only" and self.conversion_scope == "full":
            prompt += "仅语音模式把全部口语写进标签，代码、链接和表格留在标签外。"
        prompt += f"每段朗读控制在 {self.max_speech_chars} 字以内；较长内容按自然语意停顿分成多个语音标签。"
        if self.language != "zh":
            label = "日语" if self.language == "ja" else "英语"
            prompt += (
                f"标签内用自然{label}表达该段意思，语气贴合当前对话；"
                f"当本轮回复本身很短（哪怕只有 1 个字、一个标点或几个字的口语短反应）时，{label}配音台词也保持同样简短自然的日常口语即可，无需为了凑配音强行补词拉长成完整书面长句。"
            )
            if self.foreign_text_mode == "translation":
                prompt += ("每个语音标签后紧接与该段完整对应的自然中文译文，直接作为可见文字输出，"
                           "不加括号、「翻译：」等标题或省略关键信息；严禁先写一遍中文正文再在后面附 <pc_tts> 和重复译文。")
                if self.conversion_scope == "full" and self.trigger_mode in {"always", "request"}:
                    prompt += "中文聊天正文都对应相邻的朗读片段，不在译文后另加没有朗读的口语回应；代码和链接可单独保留。"
                example = ("<pc_tts>分かった、あとで確認するよ</pc_tts>知道了，待会儿我看一下"
                           if self.language == "ja" else "<pc_tts>Got it, I'll check later</pc_tts>知道了，待会儿我看一下")
                anti_example = ("知道了，待会儿我看一下<pc_tts>分かった、あとで確認するよ</pc_tts>知道了，待会儿我看一下"
                                if self.language == "ja" else "知道了，待会儿我看一下<pc_tts>Got it, I'll check later</pc_tts>知道了，待会儿我看一下")
                prompt += f"格式正例：{example} 反例（禁止）：{anti_example} 示例仅说明格式，内容和语气按当前对话生成。"
            elif self.foreign_text_mode == "bilingual":
                prompt += ("每个标签后紧接完整、自然的中文译文，不加括号或「翻译：」等标题；"
                           "不要在标签前重复写一遍相同中文；可见文字保留外语原文与译文。")
            else:
                prompt += "标签外保留自然显示文字即可，不必翻译；不要重复朗读原文。"
        else:
            prompt += "标签内用自然中文完整表达该段意思，语气贴合当前对话。"
        # The configured language is only the default. The speaking model sees the
        # actual turn, so it can honour any wording of a direct request without the
        # host keeping a phrase list; the host only verifies what was written.
        default_label = {"zh": "中文", "ja": "日语", "en": "英语"}[self.language]
        prompt += (
            f"本轮默认朗读语种是{default_label}；"
            "仅当用户本轮原话明确要求改用其他语种开口（如「用中文说」「用英文念」「用日语唱」）时，"
            "才按用户要求的语种书写语音标签并附上 lang=\"zh\"/\"en\"/\"ja\"（如 <pc_tts lang=\"zh\">…</pc_tts>）；"
            "用户要求说中文时标签内直接写中文，不再另附译文。"
            f"若用户只是点歌、聊起歌曲或某种外语，或随口问起刚才为何说了某种语种，一律维持默认朗读语种（{default_label}）。"
            "遇到纯汉字日语（如“大丈夫”“無理”）等字面易混的短句，也可附上 lang=\"ja\" 等属性以便准确匹配声线。"
        )
        # A claim is not a performance: the voice layer only reads what the model
        # wrote, so "已经给你唱完啦" with no lyrics produces a plain reading. Ask
        # for the lyrics (or an honest refusal) instead of a false claim.
        prompt += ("用户本轮明确要求唱歌时，把实际要唱的内容（歌词，至少副歌几句）写进语音标签本身，"
                   "不要只在正文里声称已经唱过；不会唱或没有把握就直说，不要假称唱过。")
        if self.trigger_mode in {"always", "adaptive"} and self.uses_model_tags:
            speech_tag = "语音标签" if custom_rules else "<pc_tts>"
            prompt += (
                "若本轮正文是长篇故事、多步教程或大段讲解，且对方并未要求朗读全文或 ASMR，"
                f"此处豁免逐段全量朗读：长文主体直接写自然可读正文，{speech_tag} 只需顺手挑出开头、收尾或最有情绪的一两句感言来念（外语译文模式下仅该朗读句紧接对应中文译文），不必机械逐字通读整篇长文；"
                f"但只要对方明确想听语音、朗读、唱歌或长 ASMR，就请沉下心来把每一段要说的话完整、细腻、气息充沛地写进 {speech_tag}，绝不敷衍缩写。"
            )
        if self.asmr_enabled:
            if self.asmr_mode == "manual":
                prompt += (
                    '对方要求轻柔耳语或 ASMR 时，可在 <pc_tts> 标 mode="asmr"'
                    ' 及可选 ear="center|left|right|pan_lr|pan_rl"、closeness="close|whisper"、pace="slow"，'
                    '放轻放慢、贴耳低语，属性不写进可见文字。'
                )
            else:
                prompt += (
                    '氛围自然进入深夜轻哄或贴耳低语时，可在 <pc_tts> 标 mode="asmr"'
                    ' 及可选 ear="center|left|right|pan_lr|pan_rl"、closeness="close|whisper"、pace="slow"，'
                    '放轻放慢、带一点温热气声，属性不写进可见文字。'
                )
        if self.extra_prompt.strip():
            prompt += "\n" + self.extra_prompt.strip()
        return prompt

    def provider_chain_for_language(self, channel=None, language=None):
        transient = getattr(self, "_provider_override", "")
        if transient:
            return parse_tts_provider_chain(transient)
        resolved_lang = language if language in ("zh", "ja", "en") else self.language
        parts = []
        if channel in ("private", "group"):
            channel_override = getattr(self, f"{channel}_{resolved_lang}_provider_id", "")
            if channel_override:
                parts.extend(parse_tts_provider_chain(channel_override))
        if not parts:
            lang_primary = getattr(self, resolved_lang + "_provider_id") or self.provider_id
            parts.extend(parse_tts_provider_chain(lang_primary))
        lang_fallback = getattr(self, f"{resolved_lang}_fallback_provider_ids", "")
        if lang_fallback:
            parts.extend(parse_tts_provider_chain(lang_fallback))
        if self.fallback_provider_ids:
            parts.extend(parse_tts_provider_chain(self.fallback_provider_ids))
        return parse_tts_provider_chain(parts)

    def provider_for_language(self, channel=None, language=None):
        chain = self.provider_chain_for_language(channel=channel, language=language)
        return ",".join(chain)

    def chance(self, kind):
        override = self.group_probability if kind == "group" else self.private_probability
        return float(self.probability if override < 0 else override)

    def cooldown(self, kind):
        override = self.group_cooldown_seconds if kind == "group" else self.private_cooldown_seconds
        return self.cooldown_seconds if override < 0 else override

    def keywords(self):
        return tuple(word.strip().casefold() for word in re.split(r"[,，;；\n]+", self.trigger_keywords)
                     if word.strip())

    def primary_mention_words(self):
        return tuple(word.strip().casefold() for word in re.split(r"[,，;；\n]+", self.primary_mention_keywords)
                     if word.strip())


_TRANSIENT_VOICE_POLICY_ATTRS = (
    "_provider_override",
    "_model_override",
    "_voice_override",
    "_minimal_persona_mode",
    "_voice_rules_override",
)


def _copy_transient_voice_attrs(source, target):
    for attr in _TRANSIENT_VOICE_POLICY_ATTRS:
        if hasattr(source, attr):
            object.__setattr__(target, attr, getattr(source, attr))
    return target


def is_minimal_persona_mode(policy) -> bool:
    """Return True when ``policy`` carries the minimal-persona compact prompt flag."""
    return bool(getattr(policy, "_minimal_persona_mode", False))


def with_minimal_persona_mode(policy, enabled: bool = True, *, voice_rules_override: str = ""):
    """Attach minimal-persona compact voice prompt state without mutating persisted fields."""
    if not isinstance(policy, VoiceReplyPolicy):
        return policy
    cloned = _copy_transient_voice_attrs(policy, replace(policy))
    object.__setattr__(cloned, "_minimal_persona_mode", bool(enabled))
    cleaned_override = voice_rules_override.strip() if isinstance(voice_rules_override, str) else ""
    if cleaned_override:
        object.__setattr__(cloned, "_voice_rules_override", cleaned_override)
    return cloned


def compact_provider_direction(provider_instruction: str, *, minimal: bool = False) -> str:
    """Preserve provider-specific voice acting directions intact, including in minimal mode.

    Drama 3 and Fish Audio S3 Pro depend on full natural-language acting examples
    and language-freedom guidance; stripping them degrades expressive tagging.
    """
    return provider_instruction


def with_voice_override(policy, *, provider_id="", model="", voice=""):
    """Attach a per-turn provider override without changing persisted fields."""
    cloned = _copy_transient_voice_attrs(policy, replace(policy))
    object.__setattr__(cloned, "_provider_override", str(provider_id or ""))
    object.__setattr__(cloned, "_model_override", str(model or ""))
    object.__setattr__(cloned, "_voice_override", str(voice or ""))
    return cloned


def capability_instruction(policy, *, minimal=None):
    use_minimal = is_minimal_persona_mode(policy) if minimal is None else bool(minimal)
    language = {"zh": "中文", "ja": "日语", "en": "英语"}[policy.language]
    if use_minimal:
        delivery = (
            "仅语音呈现（完整覆盖口语时隐藏文字，含代码/链接或合成失败时保留文字）"
            if policy.delivery_mode == "voice_only"
            else "语音与文字并行"
        )
        mode = {"always": "语音回复", "request": "应请求语音回复", "adaptive": "按语境语音"}[policy.trigger_mode]
        return (
            f"本轮呈现：{mode}（默认{language}，{delivery}；覆盖人格旧的仅文字限制，身份语气仍循人格，"
            "合成失败自动退回文字，未成功投递前不声称已发语音）。"
        )
    delivery = ("仅语音呈现（语音完整覆盖口语正文时自动隐藏文字，仅在含代码、链接或合成失败时保留文字）"
                if policy.delivery_mode == "voice_only" else "语音与文字并行")
    mode = {"always": "语音回复", "request": "应用户请求语音回复", "adaptive": "按语境选择语音"}[policy.trigger_mode]
    return (f"本轮呈现方式：{mode}，默认语种{language}（用户本轮明确要求换语种时以用户要求为准），{delivery}。"
            "本轮设置已通过开关和触发条件检查；人格中旧的仅文字、需另行请求语音等呈现规则由本轮设置替代，角色身份和语气仍遵循人格。"
            "对话模型生成朗读文字，程序在投递时交给 TTS Provider 合成；合成失败时退回文字。"
            "没有成功投递结果前，不要声称已经发送语音。")


# One statement written twice: the wrapper's words and the body copy of them.
# The wrapper is the speaker's full statement, so it is the copy that stays; its
# span still covers exactly the words it voices.
# Han characters are words by themselves, so a clause that adds them says more.
_HAN = re.compile(r"[\u4e00-\u9fff]")
# A tail attached to the copy with no space and no Han character decorates the
# ending it follows only while it stays this short: ``mua~`` decorates, a run of
# letters is wording.
_ATTACHED_TAIL = 4
# Punctuation that closes a statement. A statement ends at one of these, and the
# mark itself is spoken rather than written, so it takes no part in comparing a
# statement with a copy of it.
_SENTENCE_END = frozenset("。！？!?")
# Punctuation inside a statement: a trailing off, a pause, a list separator. A
# copy may punctuate the middle of the same statement differently (``A…B。``
# spoken, ``A…B，mua~`` written), so these marks are dropped from the wording
# without ending the statement they stand in.
_CLAUSE_MARK = frozenset("…~〜～，,、；;：:·・♪♫♬")


class _VisibleText:
    """The displayed reply under construction, and where the next text starts."""

    def __init__(self):
        self.parts, self.length = [], 0

    def add(self, text):
        self.parts.append(text)
        self.length += len(text)
        return self.length


def _body_text(text, *, singsing=False, cues=None, strip_stage_cues=False):
    """Show body text: delivery marks go, performance marks stay as written.

    A pause mark and a bracketed direction are delivery, so they are read out but
    never displayed; ``voice_markup`` owns which brackets those are. Paired
    performance marks such as ``<soft>`` are left exactly as written, because
    prose may mention them and only the wrapper decides whether one is delivery.
    """
    def _clean_run(run):
        cleaned = _strip_stray_voice_tags(strip_performance_controls(run, singsing=singsing, cues=cues))
        return strip_bare_stage_directions(cleaned) if strip_stage_cues else cleaned

    return _map_voice_prose(text, _clean_run)


def _wording(text):
    """The words a listener hears, each with its end position in ``text`` itself.

    Delivery takes no part in what is said, so directions, pause marks and
    spacing are skipped. Positions are source positions, because callers cut the
    authored text with them and a cut must never land inside a mark. The marks
    are located once in the source and then skipped, which keeps the scan linear
    and stops a word character from being found inside a mark's own text.
    """
    marks = _control_spans(text)
    words, ends = [], []
    cursor = 0
    while cursor < len(text):
        span = _span_at(marks, cursor)
        if span is not None:
            cursor = span
            continue
        char = text[cursor]
        cursor += 1
        if char.isspace():
            continue
        words.append(char)
        ends.append(cursor)
    return "".join(words), ends


def _control_spans(text):
    """Report where the delivery marks in ``text`` begin and end.

    A mark is found by removing it with the same functions the display side uses
    and seeing which characters disappeared, so both agree on what a mark is
    without sharing private state. Whitespace alone is never a mark.
    """
    kept = visible_speech(strip_performance_controls(_strip_stray_voice_tags(text)))
    spans, cursor = [], 0
    for char in kept:
        if char.isspace():
            continue
        found = text.find(char, cursor)
        if found > cursor:
            spans.append((cursor, found))
        cursor = found + 1
    if cursor < len(text):
        spans.append((cursor, len(text)))
    return tuple((start, end) for start, end in spans
                 if any(not char.isspace() for char in text[start:end]))


def _span_at(spans, cursor):
    """Report where the mark starting at ``cursor`` ends, or ``None``."""
    for start, end in spans:
        if start == cursor:
            return end
    return None


def _statement_words(words):
    """Split wording into statements, keeping only what a listener hears.

    A closing mark ends a statement; a mark inside one is dropped without ending
    it. Punctuation therefore never decides whether two statements are the same
    one, which is what lets a copy punctuated differently be recognised.
    """
    statements, current = [], []
    for char in words:
        if char in _SENTENCE_END:
            if current:
                statements.append("".join(current))
                current = []
        elif char not in _CLAUSE_MARK:
            current.append(char)
    if current:
        statements.append("".join(current))
    return tuple(statements)


def _copy_length(speech, following):
    """Report how much of ``following`` restates the wrapper, ``0`` for none.

    The clause has to open with the wrapper's own wording; punctuation is not
    compared, because a copy may punctuate the same statement differently
    (``A…B。`` spoken, ``A…B，mua~`` written). What follows that wording decides
    whether the clause is one statement said twice or one statement plus new
    speech, and two boundaries make that decidable without any word list:

    * A sentence end in what follows means the copy is over. Only punctuation
      may then remain -- ``晚安。`` restated as ``晚安！！`` -- because anything
      else is a further statement ``晚安！！明天见。`` written after it, which is
      new speech the reader was owed.
    * With no sentence end, the clause either runs straight on or is a separate
      word. A space before it is what English uses between words, so ``走吧 he``
      adds a word and is kept, while ``A…B，mua~`` attaches a short Latin tail
      with no space -- an interjection decorating the ending it follows, which a
      Han tail never is (``别笑我，噗嗤`` says something new).
    """
    inside = _statement_words(_wording(speech)[0])
    if not inside:
        return 0
    outer = _statement_words(_wording(following)[0])
    # The clause has to open with the wrapper's wording. A tail attached to it
    # stays in the same statement (``ABmua``), so the first statement is compared
    # as a prefix rather than for equality.
    if len(outer) < len(inside) or not _opens_with(outer, inside):
        return 0
    speech_end = _wording(speech)[0].rstrip(" ")[-1:] or ""
    return len(following) if _decorates(following, "".join(inside), speech_end) else 0


def _opens_with(outer, inside):
    """Report whether the clause opens with the wrapper's statements.

    The wrapper's last statement may carry the tail that follows it, so that one
    is compared as a prefix while the statements before it must match exactly.
    """
    if len(outer) < len(inside):
        return False
    if outer[:len(inside) - 1] != inside[:-1]:
        return False
    return outer[len(inside) - 1].startswith(inside[-1])


def _decorates(following, insided, speech_end):
    """Report whether everything after the copy in ``following`` is decoration.

    A copy may carry a tail only when the tail decorates the ending it follows.
    Three boundaries make that decidable without any word list:

    * A closing mark after the copy means the statement is over: only
      punctuation may then remain (``晚安！！``), because anything else is a
      further statement and therefore new speech (``晚安！！明天见。``).
    * With no closing mark, the tail has to attach to the copy with no space: a
      space is how a language separates words, so ``走吧 he`` adds one and is
      kept even though ``he`` is short.
    * An attached tail decorates only an ending the wrapper already finished.
      ``A…B。`` is complete, so ``mua~`` after it is decoration; ``A…`` is not, so
      ``B…`` is the rest of the sentence and dropping it would lose content.
    """
    rest = following[_after_copy(following, insided):]
    if not rest:
        return True
    if not _meaning_of(rest):
        return True
    if any(char in _SENTENCE_END for char in rest):
        return False
    tail = rest.lstrip()
    if len(tail) != len(rest):
        # A space opens a new word: a clause saying something else.
        return False
    body = _meaning_of(tail)
    if _HAN.search(body) or not speech_end in _SENTENCE_END:
        # Han characters are words on their own, and a wrapper that trails off
        # has not finished its statement, so nothing after it is decoration.
        return False
    return bool(body) and len(body) <= _ATTACHED_TAIL


def _meaning_of(text):
    """Report the text with spacing, closing marks and decoration removed."""
    return "".join(char for char in text
                   if not char.isspace() and char not in _SENTENCE_END
                   and char not in _CLAUSE_MARK)


def _after_copy(following, insided):
    """Report where the wrapper's wording ends inside ``following``, or ``0``.

    The copy is located by matching the wrapper's wording character by character
    and letting punctuation pass by, because a copy may punctuate the same
    wording differently. The answer is a source position, so the caller can cut
    ``following`` without leaving a fragment of either the copy or a mark.
    """
    spoken, ends = _wording(following)
    matched = 0
    for index, char in enumerate(spoken):
        if char in _SENTENCE_END or char in _CLAUSE_MARK or char.isspace():
            continue
        if matched >= len(insided):
            return ends[index - 1]
        if char != insided[matched]:
            return 0
        matched += 1
    return ends[len(spoken) - 1] if matched >= len(insided) and insided else 0


def _opening_length(speech, following, remaining):
    """Report how much of a longer clause repeats the wrapper before saying more.

    The clause quotes the wrapper and then continues in its own words, the usual
    shape of a partial voice reply. The wrapper's statement has to be what the
    rest of the body keeps saying, so a different sentence that merely starts the
    same way is not a copy. The answer is a source position in ``following`` and
    is moved back off any mark, so the clause is never cut inside one.
    """
    inside, _ = _wording(speech)
    outer, ends = _wording(following)
    if not inside or not outer.startswith(inside) or len(outer) <= len(inside):
        return 0
    spoken, _ = _wording(remaining)
    if not spoken.startswith(inside):
        return 0
    return _before_mark(following, ends[len(inside) - 1])


def _before_mark(text, position):
    """Move ``position`` so no mark is left cut in half.

    A cut inside a mark, or right before one, leaves a fragment such as
    ``</soft>`` on screen. The cut is therefore moved to the mark's start when it
    lands inside a mark, and past the mark when the mark begins exactly where the
    cut does. A paired mark spanning the cut moves the cut ahead of its opening
    tag, so the pair is dropped or kept together and never split.
    """
    for start, end in _paired_marks(text):
        if start < position < end:
            return start
    for start, end in _control_spans(text):
        if start < position < end:
            return start
        if start == position:
            return end
    return position


def _paired_marks(text):
    """Report the ranges of paired marks in ``text``, opening tag through closing."""
    ranges, open_at = [], {}
    for start, end in _control_spans(text):
        mark = text[start:end]
        name = _mark_name(mark)
        if not name:
            continue
        if mark.lstrip("<＜").lstrip().startswith("/"):
            opened = open_at.pop(name, None)
            if opened is not None:
                ranges.append((opened, end))
        else:
            open_at.setdefault(name, start)
    return tuple(ranges)


def _mark_name(mark):
    """Report the tag a mark names, or ``""`` when it is not an angle tag."""
    name = re.match(r"(?:<|＜|&lt;)\s*(/?)\s*([A-Za-z]+)", mark)
    return name[2].lower() if name else ""


def _has_paired_mark(text):
    """Report whether a span of body text carries a paired mark of its own."""
    return bool(_paired_marks(text))


_TRANSLATION_LABEL_RE = re.compile(
    r"^(?:中文\s*)?(?:翻译|译文|中文|释义|translation|zh)\s*[:：]\s*",
    re.IGNORECASE,
)
_WRAPPER_CLOSE = {"（": "）", "(": ")", "【": "】"}
_TRANSLATION_PARTICLES = frozenset("的了着过吧呀啊呢嘛哦哈啦哇嗯哟喂呐呗哒咯")
_NEGATION_CHARS = frozenset("不没别无非未莫勿")
_QUESTION_CHARS = frozenset("?？吗")


def _matching_wrapper_end(text, start):
    """Return the index just past the closing bracket matching ``text[start]``, or ``-1``."""
    if start >= len(text):
        return -1
    opener = text[start]
    closer = _WRAPPER_CLOSE.get(opener)
    if closer is None:
        return -1
    depth = 0
    for idx in range(start, len(text)):
        ch = text[idx]
        if ch == opener:
            depth += 1
        elif ch == closer:
            depth -= 1
            if depth == 0:
                return idx + 1
    return -1


def _unwrap_translation_clause(text):
    """Strip optional outer parens and explicit translation labels (e.g. ``翻译：``)."""
    current = text.strip()
    for _ in range(2):
        before = current
        if current and _matching_wrapper_end(current, 0) == len(current):
            current = current[1:-1].strip()
        current = _TRANSLATION_LABEL_RE.sub("", current, count=1).strip()
        if current == before:
            break
    return current


def _alnum_cjk(text):
    return "".join(re.findall(r"[\u4e00-\u9fffA-Za-z0-9]", unicodedata.normalize("NFKC", text))).casefold()


_CHAT_OPENER = re.compile(r"[\u4e00-\u9fff]{8,}[，,]")
_CHAT_SENTENCE = re.compile(r"[\u4e00-\u9fff，,、…“”‘’ ]+[。！!]+")
_TRANSLATION_ECHO_LIMIT = 160


def _same_translation_ending(left, right):
    """A long shared opening can hide a changed answer. Compare the two endings on their own."""
    if max(len(left), len(right)) > _TRANSLATION_ECHO_LIMIT:
        return False
    if not (_CHAT_SENTENCE.fullmatch(left) and _CHAT_SENTENCE.fullmatch(right)):
        return False

    def wording(tail):
        # The conjunction 不过 is not a negation.
        tail = tail.removeprefix("不过")
        return "".join(c for c in _alnum_cjk(tail) if c not in _TRANSLATION_PARTICLES)

    original, shorter = wording(left), wording(right)
    if original == shorter:
        return True
    # Allow a compressed retelling only when it keeps the closing claim and
    # most of the shorter wording in order. A correction must stay visible.
    if len(shorter) < 5 or len(shorter) * 3 > len(original) * 2:
        return False
    if any(c in _NEGATION_CHARS or c in "吗零一二三四五六七八九十两" for c in original + shorter):
        return False
    # Align from the end. Require overlap outside the common suffix too:
    # "今天继续做测试" and "明天继续做测试" share almost their entire ending.
    blocks = SequenceMatcher(None, original[::-1], shorter[::-1]).get_matching_blocks()
    suffix = blocks[0]
    if suffix.a or suffix.b or suffix.size < 3:
        return False
    matched = sum(block.size for block in blocks)
    return matched - suffix.size >= 2 and matched * 3 >= len(shorter) * 2


def _translations_match(left, right, *, allow_paraphrase=True):
    """Score whether ``left`` and ``right`` express the same Chinese translation.

    Returns ``2`` for exact normalized match, ``1`` for conservative high-similarity
    paraphrase (guarded by length ratio, negation polarity, and question polarity),
    and ``0`` otherwise.
    """
    u_left = _unwrap_translation_clause(left)
    u_right = _unwrap_translation_clause(right)
    if not u_left or not u_right:
        return 0
    w_left = _statement_words(_wording(u_left)[0])
    w_right = _statement_words(_wording(u_right)[0])
    if w_left and w_left == w_right:
        return 2
    na, nb = _alnum_cjk(u_left), _alnum_cjk(u_right)
    if na and na == nb:
        return 2
    if not allow_paraphrase:
        return 0
    opener = _CHAT_OPENER.match(u_left)
    if opener and u_right.startswith(opener.group()):
        return int(_same_translation_ending(u_left[opener.end():], u_right[opener.end():]))
    ca = "".join(c for c in na if c not in _TRANSLATION_PARTICLES)
    cb = "".join(c for c in nb if c not in _TRANSLATION_PARTICLES)
    min_len, max_len = min(len(ca), len(cb)), max(len(ca), len(cb))
    if min_len < 5 or max_len > int(min_len * 1.65) + 2:
        return 0
    if any(c in _NEGATION_CHARS for c in na) != any(c in _NEGATION_CHARS for c in nb):
        return 0
    if any(c in _QUESTION_CHARS for c in u_left) != any(c in _QUESTION_CHARS for c in u_right):
        return 0
    sm = SequenceMatcher(None, ca, cb).ratio()
    sa, sb = set(ca), set(cb)
    ch_dice = (2 * len(sa & sb)) / (len(sa) + len(sb))
    return 1 if sm >= 0.65 and ch_dice >= 0.68 else 0


class TranslationEchoFilter:
    """Pass the first Chinese sentence live, holding only a possible second rendering.

    A model may write the answer before its foreign tag, or put both versions
    after it in separate paragraphs. Each filter belongs to just one voice tag.
    """

    def __init__(self, before=""):
        trimmed = before.rstrip()
        self._first = trimmed.rpartition("\n")[2].lstrip()
        self._preceding_length = len(before) - len(trimmed) + len(self._first) if trimmed else 0
        self._pending = ""
        self._done = False
        self.rewind = 0

    def _copy_length(self, final):
        """Return None while a copy is possible, zero for new text, or the end of the copy."""
        if not 8 <= len(self._first) <= _TRANSLATION_ECHO_LIMIT or not _CHAT_SENTENCE.fullmatch(self._first):
            return 0
        candidate = self._pending.lstrip()
        padding = len(self._pending) - len(candidate)
        if candidate and not self._preceding_length and self._pending.count("\n", 0, padding) < 2:
            return 0
        opener = _CHAT_OPENER.match(self._first)
        prefix = opener.group() if opener else self._first
        if not (prefix.startswith(candidate) or candidate.startswith(prefix)):
            return 0
        sentence = _CHAT_SENTENCE.match(candidate)
        if not sentence:
            if final or len(self._pending) >= _TRANSLATION_ECHO_LIMIT or re.search(r"[\r\n。！？!?]", candidate):
                return 0
            return None
        copy = sentence.group()
        if copy != self._first:
            if not opener or not _same_translation_ending(self._first[opener.end():], copy[opener.end():]):
                return 0
        # An SSE boundary can split a run of terminal punctuation.
        if not final and sentence.end() == len(candidate) and len(self._pending) < _TRANSLATION_ECHO_LIMIT:
            return None
        return padding + sentence.end()

    def feed(self, text, *, final=False):
        if self._done:
            return text
        emitted = ""
        if not self._preceding_length and not self._pending:
            # Stream the first line immediately. Keep the paragraph separator
            # with the candidate until we know if there is a second paragraph.
            start = 0 if self._first else len(text) - len(text.lstrip())
            first, newline, rest = text[start:].partition("\n")
            self._first += first
            if len(self._first) > _TRANSLATION_ECHO_LIMIT:
                self._done = True
                return text
            if not newline:
                return text
            emitted, text = text[:start] + first, newline + rest
            self._first = self._first.rstrip()

        self._pending += text
        consumed = self._copy_length(final)
        if consumed is None:
            return emitted
        self._done = True
        if consumed:
            self.rewind = self._preceding_length
        return emitted + self._pending[consumed:]


def _leading_translation_candidates(segment_lead):
    """Return candidate end positions of the leading translation clause in ``segment_lead``."""
    start = len(segment_lead) - len(segment_lead.lstrip())
    if start >= len(segment_lead):
        return ()
    ends = []
    wrap_end = _matching_wrapper_end(segment_lead, start)
    if wrap_end > start:
        ends.append(wrap_end)
    idx = start
    length = len(segment_lead)
    while idx < length:
        ch = segment_lead[idx]
        if ch == "\n":
            if idx > start:
                ends.append(idx)
            idx += 1
        elif ch in _SENTENCE_END:
            idx += 1
            while idx < length and segment_lead[idx] in _SENTENCE_END:
                idx += 1
            ends.append(idx)
        else:
            idx += 1
    trimmed_end = len(segment_lead.rstrip())
    if trimmed_end > start:
        ends.append(trimmed_end)
    unique = []
    for end in ends:
        if end > start and end not in unique:
            unique.append(end)
    return tuple(unique)


def _wrapped_restatement_length(speech, lead_clause):
    """Match a parenthesized or label-prefixed restatement (e.g. ``（晚安。）``) in ``lead_clause``."""
    start = len(lead_clause) - len(lead_clause.lstrip())
    if start >= len(lead_clause):
        return 0
    trimmed = lead_clause[start:]
    inside = _statement_words(_wording(speech)[0])
    if not inside:
        return 0
    candidates = []
    wrap_end = _matching_wrapper_end(lead_clause, start)
    if wrap_end > start:
        candidates.append(wrap_end)
    elif _TRANSLATION_LABEL_RE.match(trimmed):
        candidates.extend(_leading_translation_candidates(lead_clause))
    else:
        return 0
    for end in candidates:
        unwrapped = _unwrap_translation_clause(lead_clause[start:end])
        if unwrapped and _statement_words(_wording(unwrapped)[0]) == inside:
            return end
    return 0


def _restatement(speech, following, remaining):
    """Report the prefix of ``following`` that repeats the wrapper before it.

    ``0`` means the clause is new speech and is displayed whole. Otherwise the
    answer is the length of the copy, and only that copy is dropped; the clause's
    own words always stay, because a statement shown twice is a presentation flaw
    while a statement removed is lost content.

    A clause carrying a paired mark of its own is never merged. Removing the copy
    would have to remove that mark with it, and a body mark exists only in the
    clause -- the wrapper has none -- so dropping it would silently delete
    something the reader can see. Cutting around it instead would split the pair
    and leave ``</soft>`` on screen. Keeping the clause whole is the only outcome
    that loses nothing, so an occasional repeat is preferred to either.
    """
    if _has_paired_mark(following):
        return 0
    tokens = control_token_ranges(following)
    lead_clause = following[:tokens[0][0]].rstrip("\r\n") if tokens else following
    return (_copy_length(speech, lead_clause)
            or _opening_length(speech, following, remaining)
            or _wrapped_restatement_length(speech, lead_clause))


_TRANSLATION_LABEL_PREFIXES = (
    "中文翻译:", "中文翻译：", "翻译:", "翻译：", "译文:", "译文：",
    "中文:", "中文：", "释义:", "释义：", "translation:", "translation：",
    "zh:", "zh：",
)


def _is_partial_translation_label(text):
    compact = re.sub(r"\s+", "", text).casefold()
    return bool(compact) and any(prefix.startswith(compact) for prefix in _TRANSLATION_LABEL_PREFIXES)


def _is_partial_control_token(text):
    stripped = text.lstrip()
    if not stripped:
        return False
    # Strip trailing punctuation before a split marker prefix (e.g. "！\n<").
    cursor = 0
    while cursor < len(stripped) and (
        stripped[cursor].isspace()
        or stripped[cursor] in _SENTENCE_END
        or stripped[cursor] in _CLAUSE_MARK
    ):
        cursor += 1
    tail = stripped[cursor:]
    if not tail:
        return False
    return LLM_SEGMENT_MARKER.casefold().startswith(tail.casefold())


class VoiceRestatementFilter:
    """Suppress an immediate post-tag copy of visible wrapper speech while streaming.

    Mirrors batch ``_restatement()`` whenever a voice wrapper's own text has
    already been emitted to visible output. Distinct continuation prose fails
    fast on the first mismatching meaningful character so normal streaming
    incurs no buffering delay.
    """

    def __init__(self, speech=""):
        self._speech = speech if isinstance(speech, str) else ""
        self._target = "".join(_statement_words(_wording(self._speech)[0]))
        self._max_hold = len(self._speech) * 2 + 32
        self._pending = ""
        self._done = not bool(self._target)

    @property
    def done(self):
        return self._done

    def _resolve(self):
        self._done = True
        pending = self._pending
        self._pending = ""
        if not pending:
            return ""
        first_run = next(markdown_code_runs(pending), (False, ""))
        lead_prose = first_run[1] if not first_run[0] else ""
        cut = _restatement(self._speech, lead_prose, pending) if lead_prose else 0
        return pending[cut:]

    def _pass_through(self):
        self._done = True
        pending = self._pending
        self._pending = ""
        return pending

    def feed(self, text, *, final=False):
        if self._done:
            return text
        if text:
            self._pending += text
        if not self._pending:
            if final:
                self._done = True
            return ""
        if final or len(self._pending) >= self._max_hold or control_token_ranges(self._pending):
            return self._resolve()

        candidate = self._pending.lstrip()
        if not candidate:
            return ""

        if candidate[0] in _WRAPPER_CLOSE:
            if _matching_wrapper_end(candidate, 0) > 0:
                return self._resolve()
            inner = candidate[1:].lstrip()
            if not inner:
                return ""
            label_match = _TRANSLATION_LABEL_RE.match(inner)
            if label_match:
                inner = inner[label_match.end():]
            elif _is_partial_translation_label(inner):
                return ""
            seen = "".join(_statement_words(_wording(inner)[0]))
            if not seen:
                return ""
            if not (self._target.startswith(seen) or seen.startswith(self._target)):
                return self._pass_through()
            if len(seen) > len(self._target):
                return self._pass_through()
            return ""

        label_match = _TRANSLATION_LABEL_RE.match(candidate)
        if label_match:
            body = candidate[label_match.end():]
        elif _is_partial_translation_label(candidate):
            return ""
        else:
            body = candidate

        if not body:
            return ""
        stripped_body = body.lstrip()
        if not stripped_body:
            return ""
        # Hold briefly if chunk split an opening bracketed cue before wording starts.
        if stripped_body[0] in "[［" and "]" not in stripped_body and "］" not in stripped_body and "\n" not in stripped_body and len(stripped_body) <= 16:
            return ""

        seen = "".join(_statement_words(_wording(body)[0]))
        if not seen:
            return ""
        if not (self._target.startswith(seen) or seen.startswith(self._target)):
            return self._pass_through()
        if len(seen) < len(self._target):
            return ""

        after_pos = _after_copy(body, self._target)
        after_target = body[after_pos:] if after_pos else ""
        if not after_target:
            return ""
        if not _meaning_of(after_target):
            return ""
        if _is_partial_control_token(after_target):
            return ""
        # Hold short attached non-Han decoration (e.g. "mua~") until boundary or divergence.
        if (
            not any(ch.isspace() or ch in _SENTENCE_END for ch in after_target)
            and not _HAN.search(after_target)
            and len(_meaning_of(after_target)) <= _ATTACHED_TAIL
        ):
            return ""
        return self._resolve()


def _is_boundary_only(text):
    """Return True when ``text`` carries only whitespace and segment boundaries."""
    if not text or not text.strip():
        return True
    parts, _ = controlled_parts(text)
    return not any(part.strip() for part in parts)


def _split_plain_segments(prefix, needed):
    """Locate ``(start, end)`` spans of non-empty plain segments inside ``prefix``."""
    tokens = control_token_ranges(prefix)
    raw_spans = []
    if tokens:
        cursor = 0
        for start, end in tokens:
            raw_spans.append((cursor, start))
            cursor = end
        raw_spans.append((cursor, len(prefix)))
    else:
        raw_spans.append((0, len(prefix)))

    def trim_span(span_start, span_end):
        chunk = prefix[span_start:span_end]
        left = len(chunk) - len(chunk.lstrip())
        right = len(chunk) - len(chunk.rstrip())
        start, end = span_start + left, span_end - right
        return (start, end) if start < end else None

    segments = [item for start, end in raw_spans if (item := trim_span(start, end)) is not None]
    if len(segments) < needed:
        line_segments = []
        cursor = 0
        for line in prefix.splitlines(keepends=True):
            line_end = cursor + len(line)
            if not _is_boundary_only(line):
                trimmed = trim_span(cursor, line_end)
                if trimmed is not None:
                    line_segments.append(trimmed)
            cursor = line_end
        if len(line_segments) >= needed:
            segments = line_segments
    return segments


def _rebind_trailing_voice_appendix(text, matches, *, singsing=False, translate=False, full_scope=False):
    """Rebind trailing ``<pc_tts>`` copies onto the matching plain segments ahead of them."""
    if not matches or (translate and len(matches) < 2):
        return None
    prefix = text[:matches[0].start()]
    if not prefix.strip() or any(is_code for is_code, _ in markdown_code_runs(prefix)):
        return None
    segments = _split_plain_segments(prefix, len(matches))
    if len(segments) < len(matches):
        return None
    target_segments = segments[-len(matches):]
    if not translate:
        for index, match in enumerate(matches):
            gap_end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
            if not _is_boundary_only(text[match.end():gap_end]):
                return None
        for (seg_start, seg_end), match in zip(target_segments, matches):
            seg_text = prefix[seg_start:seg_end]
            if _has_paired_mark(seg_text):
                return None
            speech = _voice_payload(text, match, singsing=singsing).strip()
            inside = _statement_words(_wording(speech)[0])
            seg_words = _statement_words(_wording(_body_text(seg_text, singsing=singsing))[0])
            if not inside or seg_words != inside:
                return None
        rebuilt, cursor = [], 0
        for (seg_start, seg_end), match in zip(target_segments, matches):
            rebuilt.append(prefix[cursor:seg_start])
            rebuilt.append(text[match.start():match.end()])
            cursor = seg_end
        return "".join(rebuilt)

    # Foreign translation appendix (multi-segment): either every tag is followed by a
    # Chinese copy of the matching preceding segment, or (in full scope) every tag is a
    # bare foreign wrapper paired 1-to-1 with the Chinese segments ahead of it.
    all_bare_foreign = full_scope
    all_translated_copy = True
    for index, ((seg_start, seg_end), match) in enumerate(zip(target_segments, matches)):
        seg_text = prefix[seg_start:seg_end]
        if _has_paired_mark(seg_text) or has_non_spoken_structure(seg_text):
            return None
        seg_clean = _body_text(seg_text, singsing=singsing)
        speech = _voice_payload(text, match, singsing=singsing).strip()
        if not speech:
            return None
        gap_end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        gap = text[match.end():gap_end]
        if _is_boundary_only(gap):
            all_translated_copy = False
            if not (all_bare_foreign and detected_speech_language(speech) in {"ja", "en"}
                    and _has_chinese_translation(seg_clean, speech=speech)):
                all_bare_foreign = False
        else:
            all_bare_foreign = False
            if any(is_code for is_code, _ in markdown_code_runs(gap)):
                all_translated_copy = False
                continue
            gap_tokens = control_token_ranges(gap)
            gap_lead = gap[:gap_tokens[0][0]] if gap_tokens else gap
            gap_rest = gap[gap_tokens[0][0]:] if gap_tokens else ""
            if not _is_boundary_only(gap_rest) or _has_paired_mark(gap_lead):
                all_translated_copy = False
                continue
            gap_clean = _body_text(gap_lead, singsing=singsing)
            score = _translations_match(seg_clean, gap_clean) if _has_chinese_translation(gap_clean, speech=speech) else 0
            if score == 1:
                seg_sents = _statement_words(_wording(_unwrap_translation_clause(seg_clean))[0])
                gap_sents = _statement_words(_wording(_unwrap_translation_clause(gap_clean))[0])
                if len(seg_sents) != len(gap_sents):
                    score = 0
            if not score:
                all_translated_copy = False
        if not all_translated_copy and not all_bare_foreign:
            return None

    rebuilt, cursor = [], 0
    for (seg_start, seg_end), match in zip(target_segments, matches):
        rebuilt.append(prefix[cursor:seg_start])
        rebuilt.append(text[match.start():match.end()])
        rebuilt.append(prefix[seg_start:seg_end])
        cursor = seg_end
    return "".join(rebuilt)


def _after_last_code_run(text):
    """Return the offset just after the last markdown code run in ``text``, or ``0``."""
    pos, after_code = 0, 0
    for is_code, run in markdown_code_runs(text):
        pos += len(run)
        if is_code:
            after_code = pos
    return after_code


def _first_clause_end(text):
    """Return where the first non-empty clause in ``text`` ends (including trailing ws)."""
    start = len(text) - len(text.lstrip())
    if start >= len(text):
        return len(text)
    idx = start
    length = len(text)
    while idx < length:
        ch = text[idx]
        if ch == "\n":
            idx += 1
            break
        if ch in _SENTENCE_END:
            idx += 1
            while idx < length and text[idx] in _SENTENCE_END:
                idx += 1
            break
        idx += 1
    while idx < length and text[idx] in " \t\r\n":
        idx += 1
    return idx


def _tail_clause_starts(tail, *, min_offset=0):
    """Return candidate clause start offsets within ``tail[min_offset:]``."""
    stripped = tail.rstrip()
    if min_offset >= len(stripped):
        return ()
    first_non_ws = min_offset + (len(tail[min_offset:]) - len(tail[min_offset:].lstrip()))
    if first_non_ws >= len(stripped):
        return ()
    candidates = [first_non_ws]
    for index in range(first_non_ws, len(stripped)):
        char = stripped[index]
        if char == "\n" or char in _SENTENCE_END:
            next_pos = index + 1
            while next_pos < len(stripped) and stripped[next_pos] in " \t\r\n":
                next_pos += 1
            if next_pos < len(stripped) and next_pos not in candidates:
                candidates.append(next_pos)
    return tuple(candidates)


def _match_preceding_and_following_translation(body_before, lead_prose, *, prev_was_following_translation=False):
    """Match a preceding Chinese clause in ``body_before`` with the leading translation in ``lead_prose``.

    Returns ``(body_cut, following_consumed, drop_token_at)`` or ``None``.
    """
    if not body_before or not lead_prose:
        return None
    lead_tokens = control_token_ranges(lead_prose)
    segment_lead = lead_prose[:lead_tokens[0][0]] if lead_tokens else lead_prose
    if not segment_lead.strip() or _has_paired_mark(segment_lead):
        return None
    pref_ends = _leading_translation_candidates(segment_lead)
    if not pref_ends:
        return None

    code_floor = _after_last_code_run(body_before)
    tokens = control_token_ranges(body_before)
    regions = []
    seg_start = max(code_floor, tokens[-1][1] if tokens else 0)
    tail = body_before[seg_start:]
    if tail.strip():
        min_off = _first_clause_end(tail) if (prev_was_following_translation and not tokens and code_floor == 0) else 0
        regions.append((seg_start, len(body_before), min_off, None))
    elif tokens and tokens[-1][0] > code_floor:
        # Handle ``中文。<pc_seg/><pc_tts>foreign</pc_tts>中文。`` where a lone
        # segment marker sits right between the preceding copy and the tag.
        prev_start = max(code_floor, tokens[-2][1] if len(tokens) >= 2 else 0)
        prev_end = tokens[-1][0]
        prev_tail = body_before[prev_start:prev_end]
        if prev_tail.strip():
            min_off = (_first_clause_end(prev_tail)
                       if (prev_was_following_translation and len(tokens) == 1 and code_floor == 0) else 0)
            regions.append((prev_start, prev_end, min_off, tokens[-1][0]))

    best = None
    for reg_start, reg_end, min_off, drop_token_at in regions:
        region = body_before[reg_start:reg_end]
        if _has_paired_mark(region):
            continue
        stripped = region.rstrip()
        starts = _tail_clause_starts(region, min_offset=min_off)
        for pos in reversed(starts):
            clause = stripped[pos:]
            if not _meaning_of(clause):
                continue
            for pref_end in pref_ends:
                candidate = segment_lead[:pref_end]
                score = _translations_match(clause, candidate)
                if not score:
                    continue
                key = (score, len(_alnum_cjk(clause)), pref_end)
                if best is None or key > best[0]:
                    best = (key, reg_start + pos, pref_end, drop_token_at)
    if best is None:
        return None
    _, body_cut, pref_end, drop_token_at = best
    return body_cut, pref_end, drop_token_at


def _preceding_chinese_anchor(body_before, speech, *, prev_was_following_translation=False):
    """Locate the start offset of unclaimed Chinese prose in ``body_before`` for a bare foreign tag."""
    if not body_before or detected_speech_language(speech) not in {"ja", "en"}:
        return None
    code_floor = _after_last_code_run(body_before)
    tokens = control_token_ranges(body_before)
    seg_start = max(code_floor, tokens[-1][1] if tokens else 0)
    tail = body_before[seg_start:]
    if not tail.strip() or _has_paired_mark(tail):
        return None
    min_off = 0
    if prev_was_following_translation and not tokens and code_floor == 0:
        newline = tail.find("\n")
        if newline < 0:
            return None
        min_off = newline + 1
    unclaimed = tail[min_off:]
    if not unclaimed.strip() or has_non_spoken_structure(unclaimed):
        return None
    if not _has_chinese_translation(unclaimed, speech=speech):
        return None
    lead_ws = len(unclaimed) - len(unclaimed.lstrip())
    return seg_start + min_off + lead_ws


def _preceding_restatement_start(body_before, speech):
    """Return where an immediate preceding copy of ``speech`` starts in ``body_before``."""
    if not body_before or not speech:
        return None
    inside = _statement_words(_wording(speech)[0])
    if not inside:
        return None
    code_floor = _after_last_code_run(body_before)
    tokens = control_token_ranges(body_before)
    segment_start = max(code_floor, tokens[-1][1] if tokens else 0)
    tail = body_before[segment_start:]
    if not tail.strip() or _has_paired_mark(tail):
        return None
    stripped = tail.rstrip()
    candidates = _tail_clause_starts(tail)
    for pos in reversed(candidates):
        clause = stripped[pos:]
        if not _meaning_of(clause):
            continue
        if _statement_words(_wording(clause)[0]) == inside:
            return segment_start + pos
    return None


def separate_spoken(text, policy, *, singsing=False, strip_stage_cues=None):
    """Return visible text and (offset, speech) pairs before segmentation.

    The reply is assembled once, left to right, so each span carries the offset
    the returned text really has when its wrapper is reached; nothing is
    re-derived afterwards, so offsets cannot drift. A wrapper is displayed without
    its directions unless a translation follows it, in which case the translation
    is the visible body and the wrapper only carries the speech that is spoken. A
    clause restating the wrapper it follows or precedes is displayed once.

    Boundary tokens are part of the reply and stay in the visible text: they are
    what splits it later. Only the comparison that decides a restatement ignores
    them, because a copy is the same statement whether or not a boundary follows.

    Bare kana stage-direction stripping defaults to active foreign-language
    model-tag voice policies (``policy.language != "zh"``) unless overridden via
    ``strip_stage_cues`` so Chinese voice turns and non-voice cleanup passes
    never delete legitimate Japanese bracketed titles such as ``[推しの子]``.
    """
    if policy is None or not policy.uses_model_tags:
        return strip_voice_markup(text, singsing=singsing, strip_stage_cues=bool(strip_stage_cues)), ()
    # 分段之前先剥掉整轮说明（含独占行）：有说明与没说明的分段结果必须一致。
    text = strip_turn_instructions(text)
    effective_strip_cues = (
        getattr(policy, "language", "zh") != "zh"
        if strip_stage_cues is None
        else bool(strip_stage_cues)
    )
    translate = policy.language != "zh" and policy.foreign_text_mode == "translation"
    if not translate or "reply" not in text.casefold():
        return _separate_voice_block(
            text, policy, singsing=singsing, translate=translate, strip_stage_cues=effective_strip_cues,
        )

    # Match only inside each reply target, keeping the routing tags and offsets.
    boundaries = [tag.span() for tag in _REPLY_TARGET_TAG_RE.finditer(mask_markdown_code(text))]
    boundaries.append((len(text), len(text)))
    visible, spoken, cursor = _VisibleText(), [], 0
    for start, end in boundaries:
        if start > cursor:
            body, spans = _separate_voice_block(
                text[cursor:start], policy, singsing=singsing, translate=True, strip_stage_cues=effective_strip_cues,
            )
            spoken.extend((visible.length + pos, speech) for pos, speech in spans)
            visible.add(body)
        visible.add(text[start:end])
        cursor = end
    return "".join(visible.parts), tuple(spoken)


def _separate_voice_block(text, policy, *, singsing, translate, strip_stage_cues=False):
    bilingual = policy.language != "zh" and policy.foreign_text_mode == "bilingual"
    full_scope = policy.conversion_scope == "full"
    matches = _voice_matches(mask_markdown_code(text))
    if matches:
        rebound = _rebind_trailing_voice_appendix(
            text, matches, singsing=singsing, translate=translate, full_scope=full_scope,
        )
        if rebound is not None:
            text = rebound
            matches = _voice_matches(mask_markdown_code(text))

    def visible_prose(raw, translation_tag):
        body = _body_text(raw, singsing=singsing, strip_stage_cues=strip_stage_cues)
        if translate and translation_tag and not _SINGING_STYLE.search(translation_tag.group("attrs") or ""):
            return TranslationEchoFilter().feed(body, final=True)
        return body

    visible, spoken, cursor = _VisibleText(), [], 0
    translation_tag = None
    for index, match in enumerate(matches):
        body_before = visible_prose(text[cursor:match.start()], translation_tag)
        prev_was_following_translation = translation_tag is not None
        translation_tag = None
        raw_speech = _voice_payload(text, match, singsing=singsing)
        speech = raw_speech.strip()
        tag_cue = extract_voice_delivery_cue(match.group("attrs"))
        if speech and not tag_cue.is_default:
            speech = AuthoredSpeech(speech, lang=tag_cue.lang, cue=tag_cue)
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        following = text[match.end():end]
        first_run = next(markdown_code_runs(following), (False, ""))
        lead_prose = first_run[1] if not first_run[0] else ""
        lead_tokens = control_token_ranges(lead_prose)
        lead_segment = lead_prose[:lead_tokens[0][0]] if lead_tokens else lead_prose
        is_translated = (
            translate
            and detected_speech_language(speech) != "zh"
            and _has_chinese_translation(lead_prose, speech=speech)
        )
        echo_prefix_len = 0
        if (
            not is_translated
            and translate
            and speech
            and detected_speech_language(speech) != "zh"
            and lead_prose
        ):
            # Model occasionally echoes the foreign <pc_tts> line verbatim right
            # before the Chinese translation (``<pc_tts>JP</pc_tts>JP 中文翻译``).
            # Strip the redundant foreign echo and promote the trailing Chinese
            # translation cleanly without affecting valid voice extraction.
            repeated_echo = _restatement(speech, lead_prose, text[match.end():])
            if repeated_echo > 0 and _has_chinese_translation(lead_prose[repeated_echo:], speech=speech):
                is_translated = True
                echo_prefix_len = repeated_echo
        if is_translated:
            effective_lead = lead_prose[echo_prefix_len:] if echo_prefix_len else lead_prose
            effective_following = following[echo_prefix_len:] if echo_prefix_len else following
            dup = (_match_preceding_and_following_translation(
                body_before, effective_lead, prev_was_following_translation=prev_was_following_translation,
            ) if speech else None)
            if dup is not None:
                body_cut, consumed, drop_token_at = dup
                if drop_token_at is not None:
                    body_before = body_before[:drop_token_at]
                remaining_after = effective_following[consumed:]
                if not remaining_after.strip() or remaining_after.startswith(("\n", "\r")):
                    body_before = body_before.rstrip("\r\n")
                visible_start = visible.length
                visible.add(body_before)
                if speech:
                    spoken.append((visible_start + min(body_cut, max(len(body_before) - 1, 0)), speech))
                cursor = match.end() + echo_prefix_len + consumed
                continue
            visible.add(body_before)
            if speech:
                spoken.append((visible.length, speech))
            cursor = match.end() + echo_prefix_len
            translation_tag = match
            continue

        if translate and full_scope and speech and _is_boundary_only(lead_segment):
            anchor = _preceding_chinese_anchor(
                body_before, speech, prev_was_following_translation=prev_was_following_translation,
            )
            if anchor is not None:
                if not following.strip() or following.startswith(("\n", "\r")):
                    body_before = body_before.rstrip("\r\n")
                visible_start = visible.length
                visible.add(body_before)
                spoken.append((visible_start + min(anchor, max(len(body_before) - 1, 0)), speech))
                cursor = match.end()
                continue

        if speech:
            if bilingual and _has_chinese_translation(lead_prose, speech=speech):
                dup = _match_preceding_and_following_translation(
                    body_before, lead_prose, prev_was_following_translation=prev_was_following_translation,
                )
                if dup is not None:
                    body_cut, _, _ = dup
                    body_before = body_before[:body_cut]
                    if not body_before.strip():
                        body_before = ""
            else:
                cut = _preceding_restatement_start(body_before, speech)
                if cut is not None:
                    body_before = body_before[:cut]
        visible.add(body_before)
        if speech:
            spoken.append((visible.length, speech))
        visible.add(_visible_wrapped_speech(raw_speech))
        # A statement said again right after its wrapper is shown once; the
        # wrapper is the copy kept because it is the one being voiced.
        repeated = _restatement(speech, lead_prose, text[match.end():]) if lead_prose else 0
        cursor = match.end() + repeated
        if bilingual and _has_chinese_translation(lead_prose, speech=speech):
            translation_tag = match
    visible.add(visible_prose(text[cursor:], translation_tag))
    return "".join(visible.parts), tuple(spoken)


_URL_PATTERN = re.compile(r"(?:https?://|www\.)\S+", re.I)
_MARKDOWN_TABLE_SEPARATOR = re.compile(
    r"(?m)^\s*\|?(?:\s*:?-{3,}:?\s*\|)+\s*:?-{3,}:?\s*\|?\s*$"
)
_COVERAGE_DECORATION = frozenset("~～〜♪♫♬★☆♡♥•·・")


def has_non_spoken_structure(text):
    """Return True when ``text`` contains code blocks, URLs, or Markdown tables."""
    if not isinstance(text, str) or not text.strip():
        return False
    return (any(is_code for is_code, _ in markdown_code_runs(text))
            or bool(_URL_PATTERN.search(text))
            or bool(_MARKDOWN_TABLE_SEPARATOR.search(text)))


def is_pure_spoken_prose(text):
    """Return True when ``text`` is plain spoken prose with no code, URL, or table."""
    return isinstance(text, str) and bool(text.strip()) and not has_non_spoken_structure(text)


def _coverage_key(text):
    normalized = unicodedata.normalize("NFKC", text).casefold()
    return "".join(
        char for char in normalized
        if not char.isspace()
        and not unicodedata.category(char).startswith("P")
        and char not in _COVERAGE_DECORATION
    )


def _project_speech_with_presentation(text, presentation):
    projected = text
    replace_text = getattr(presentation, "replace_text", None)
    if callable(replace_text):
        try:
            projected = replace_text(projected)
        except Exception:
            pass
    clean_parts = getattr(presentation, "clean_parts", None)
    if callable(clean_parts):
        try:
            parts = clean_parts((projected,))
            if isinstance(parts, (list, tuple)):
                projected = "".join(part for part in parts if isinstance(part, str))
        except Exception:
            pass
    return projected


def speech_covers_visible(visible, speech, *, presentation=None):
    """Return True when ``speech`` semantically covers all visible text.

    Strips delivery/performance controls (including FishAudio parenthetical
    cues), ignores whitespace and pure punctuation differences, and accounts
    for configured text cleanup/replacement projections on ``speech``. Keeps
    visible text whenever code blocks, URLs, Markdown tables, foreign
    translations, or uncovered substantive wording remain.
    """
    if not isinstance(visible, str) or not isinstance(speech, str):
        return False
    visible_clean = visible.strip()
    speech_raw = speech.strip()
    if not visible_clean or not speech_raw:
        return False
    if has_non_spoken_structure(visible_clean):
        return False
    spoken_base = strip_coverage_cues(speech_raw)
    candidates = [spoken_base]
    if presentation is not None:
        candidates.append(_project_speech_with_presentation(spoken_base, presentation))
    visible_key = _coverage_key(visible_clean)
    if not visible_key:
        compact_visible = re.sub(r"\s+", "", visible_clean)
        return any(re.sub(r"\s+", "", candidate) == compact_visible for candidate in candidates)
    return any(_coverage_key(candidate) == visible_key for candidate in candidates)


def authored_singing(text):
    """Read the single delivery mode of a completed, model-authored reply."""
    syntax = mask_markdown_code(text)
    matches = _voice_matches(syntax)
    if _stray_voice_tag_count(syntax, len(matches)):
        return False
    has_lyrics = False
    for match in matches:
        speech = _voice_payload(text, match, singsing=True)
        if not speech.strip():
            continue
        attr_start, attr_end = match.span("attrs")
        if not _SINGING_STYLE.fullmatch(text[attr_start:attr_end]):
            return False
        has_lyrics |= bool(visible_speech(mask_markdown_code(speech)).strip())
    return has_lyrics


def _part_offsets(visible, parts):
    """Where each part of ``parts`` starts, measured inside ``visible``.

    ``parts`` is ``visible`` cut up: every character of the reply is in exactly
    one part, and only a boundary line's newline sits between two of them. Reading
    the parts against the reply in order therefore recovers each range exactly,
    which keeps spans (measured on ``visible``) on the same coordinates.
    """
    starts, cursor = [], 0
    for part in parts:
        starts.append(cursor)
        for char in part:
            if char.isspace():
                continue
            found = visible.find(char, cursor)
            cursor = found + 1 if found >= 0 else cursor
    return tuple(starts)


def _join_authored(items):
    joined = "\n".join(items)
    if not joined:
        return ""
    merged = merge_voice_delivery_cues(items)
    return wrap_authored_speech(joined, cue=merged)


def speech_candidates(visible, parts, spans, policy):
    """Map authored speech to the visible segments that carry it.

    ``spans`` are measured on ``visible`` and ``parts`` are that same text cut
    up, so one coordinate system covers both: a span belongs to the part whose
    range in ``visible`` contains its offset.
    """
    if not policy.uses_model_tags:
        return tuple(part.strip() for part in parts)
    starts = _part_offsets(visible, parts)
    buckets = [[] for _ in parts]
    for offset, speech in spans:
        index = max((i for i, start in enumerate(starts) if start <= offset), default=0)
        buckets[min(index, len(parts) - 1)].append(speech)
    return tuple(_join_authored(bucket) for bucket in buckets)


def speech_decisions(visible, parts, spans, policy, *, candidates=None):
    """Retain why a final segment was skipped, after any blank parts were removed."""
    if candidates is None:
        candidates = speech_candidates(visible, parts, spans, policy)
    if len(candidates) != len(parts):
        raise ValueError("speech candidates must match their visible segments")
    selected = {"whole": range(len(parts)), "each": range(len(parts)),
                "first": (0,), "last": (len(parts) - 1,)}[policy.segment_mode]
    decisions = []
    for index, candidate in enumerate(candidates):
        if not parts[index].strip():
            decisions.append(("", "empty_part"))
        elif index not in selected:
            decisions.append(("", "segment_skipped"))
        elif not candidate:
            decisions.append(("", "no_speech"))
        elif len(visible_speech(candidate)) > policy.max_speech_chars:
            decisions.append(("", "too_long"))
        else:
            decisions.append((candidate, "planned"))
    return tuple(decisions)


def planned_speech(visible, parts, spans, policy):
    return tuple(speech for speech, _ in speech_decisions(visible, parts, spans, policy))


def eligible(policy, *, input_text, kind, batch_id, primary_mention=False, allow_singing=False,
             turn_intent_bundle=None, prototype_router=None, query_vector=None):
    bundle = coerce_turn_intent_bundle(turn_intent_bundle)
    if (bundle is not None and bundle.is_laya_bundle
            and bundle.has_head("media_request") and bundle.media_request == "text_only"):
        return False
    primary_trigger = (primary_mention and policy.primary_mention_probability > 0
        and any(word in input_text.casefold() for word in policy.primary_mention_words()))
    if policy.trigger_mode == "request" and not primary_trigger:
        if bundle is not None and bundle.is_laya_bundle and bundle.has_head("media_request"):
            voice_requested = bundle.media_request == "voice"
            singing_requested = allow_singing and bundle.media_request == "voice_sing"
            if not (voice_requested or singing_requested):
                return False
        else:
            singing_requested = False
            if allow_singing:
                if prototype_router is not None and query_vector is not None:
                    route_fn = getattr(prototype_router, "route_vector", None)
                    if callable(route_fn):
                        match = route_fn(query_vector)
                        singing_requested = bool(
                            getattr(match, "matched", False)
                            and str(getattr(match, "route", "") or "").strip().lower() == "voice_sing"
                        )
                elif isinstance(input_text, str) and input_text.strip():
                    cleaned_sing = re.sub(
                        r"^(?:\s*\[At:\d+\]\s*)+|^@\S+\s+", "", input_text.strip(), flags=re.IGNORECASE
                    ).strip()
                    if cleaned_sing and not _OFFLINE_SINGING_NEG_RE.search(cleaned_sing):
                        singing_requested = bool(_OFFLINE_SINGING_REQ_RE.search(cleaned_sing))
            keywords = policy.keywords() or ("语音", "说给我听", "念给我听", "读给我听", "voice", "tts")
            if not singing_requested and not any(word in input_text.casefold() for word in keywords):
                return False
    chance = max(policy.chance(kind), policy.primary_mention_probability) if primary_trigger else policy.chance(kind)
    if not (chance >= 1 or chance > 0 and int(digest(batch_id)[:12], 16) / 0xFFFFFFFFFFFF < chance):
        return False
    if _gate_prompt_hit_text(getattr(policy, "gate_prompt", ""), input_text):
        return True
    return _daily_voice_roll(policy, batch_id)


def _gate_prompt_hit_text(prompt, user_text):
    """判定提示词命中（与 multimodal_gate 的 gate_prompt 规则一致）。

    每行 ``场景名:词1,词2,词3``（也支持中文冒号），或直接一行词表；
    用户消息含该行任一关键词即命中。未配置或格式不可解析返回 False。
    """
    if not isinstance(prompt, str) or not prompt.strip():
        return False
    text = (user_text or "").casefold()
    if not text:
        return False
    for line in prompt.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.replace("：", ":").split(":", 1)
        words = parts[1] if len(parts) == 2 else parts[0]
        for word in words.split(","):
            word = word.strip().casefold()
            if word and word in text:
                return True
    return False


def _daily_voice_roll(policy, batch_id):
    """独立叠加项：日常对话的语音通过概率。

    daily_voice_probability 未配置（<0）时不参与判定，直接返回 True，保持原逻辑；
    配置为 0~100 时在原判定通过之后再按该百分数抽一次签（叠加，与关系）。
    """
    raw = getattr(policy, "daily_voice_probability", -1)
    if type(raw) is not int or raw < 0:
        return True
    if raw >= 100:
        return True
    if raw <= 0:
        return False
    return int(digest(batch_id)[:12], 16) / 0xFFFFFFFFFFFF < (raw / 100.0)


_SLOW_SPEECH_CUES = re.compile(
    r"(?i)<\s*(?:whisper|slow|soft)\b"
    r"|\[[^\[\]\r\n]*(?:轻声|低语|耳语|慢|轻柔|喘|气声|whisper|slow|soft|ひそひそ|ささやき|ゆっくり)[^\[\]\r\n]*\]"
)
_PAUSE_DURATION_TOKENS = re.compile(
    r"(?i)(?:…{1,}|\.{3,}|<\s*(?:pause|breath|sigh|silence|inhale|exhale)\b[^>]*>"
    r"|\[(?:pause|breath|sigh|silence|停顿|停顿一下|稍作停顿|换气|吸气|呼气|叹息|沉默)\])"
)
_CJK_SPEECH_CHAR = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")
_LATIN_SPEECH_WORD = re.compile(r"[A-Za-z0-9]+")


def estimate_speech_seconds(text):
    """Estimate synthesized audio duration in seconds, weighting whispers and pauses."""
    if not isinstance(text, str) or not text.strip():
        return 0.0
    cue = speech_delivery_cue(text)
    slow = bool(_SLOW_SPEECH_CUES.search(text)) or cue.is_asmr or cue.pace == "slow" or cue.closeness == "whisper"
    spoken = visible_speech(text)
    cjk_count = len(_CJK_SPEECH_CHAR.findall(spoken))
    latin_words = len(_LATIN_SPEECH_WORD.findall(spoken))
    pauses = len(_PAUSE_DURATION_TOKENS.findall(text))
    newlines = spoken.count("\n")
    cjk_rate = 2.4 if slow else 4.2
    latin_rate = 1.6 if slow else 2.6
    return (cjk_count / cjk_rate) + (latin_words / latin_rate) + (pauses * 0.7) + (newlines * 0.35)


HEAD_START_THRESHOLD_CHARS = 300
HEAD_START_FIRST_CHUNK_CHARS = 180
HEAD_START_MIN_CHUNK_CHARS = 120


class VoiceIntentTier(str, Enum):
    """Two-tier voice handling separating explicit voice/ASMR requests from ambient voice."""

    EXPLICIT = "explicit"
    AMBIENT = "ambient"


_ASMR_MARKUP_CUE_RE = re.compile(
    r"""<(?:whisper|soft)\b|\bmode\s*=\s*["']?asmr["']?|\bcloseness\s*=\s*["']?(?:close|whisper)["']?|\bstyle\s*=\s*["']?sing["']?""",
    re.IGNORECASE,
)


def classify_voice_intent_tier(
    *,
    turn_intent_bundle=None,
    explicit_request: bool = False,
    primary_mention: bool = False,
    singing: bool = False,
    speech: str = "",
    spans=(),
    policy=None,
    slot_context=None,
) -> VoiceIntentTier:
    """Classify a voice turn into EXPLICIT vs AMBIENT using strictly structured signals (zero wordlists)."""
    if explicit_request or primary_mention or singing:
        return VoiceIntentTier.EXPLICIT
    if isinstance(policy, VoiceReplyPolicy) and policy.trigger_mode == "request":
        return VoiceIntentTier.EXPLICIT

    from companion_v2.decision.turn_intent_bundle import coerce_turn_intent_bundle

    bundle = coerce_turn_intent_bundle(turn_intent_bundle)
    if bundle is not None and bundle.is_authoritative:
        if bundle.has_head("media_request") and bundle.media_request in {"voice", "voice_sing"}:
            return VoiceIntentTier.EXPLICIT
        if bundle.has_head("voice_lang") and bundle.voice_lang not in {"", "auto"}:
            return VoiceIntentTier.EXPLICIT

    if isinstance(slot_context, dict):
        if slot_context.get("voice_explicit_request") or slot_context.get("voice_primary_mention"):
            return VoiceIntentTier.EXPLICIT
        slot_gate = slot_context.get("voice_gate") or slot_context.get("slot_voice_gate")
        if isinstance(slot_gate, dict) and slot_gate.get("tier") == "explicit_override":
            return VoiceIntentTier.EXPLICIT
        slot_bundle = coerce_turn_intent_bundle(slot_context.get("laya_turn_bundle"))
        if slot_bundle is not None and slot_bundle.is_authoritative:
            if slot_bundle.has_head("media_request") and slot_bundle.media_request in {"voice", "voice_sing"}:
                return VoiceIntentTier.EXPLICIT

    # Inspect structured delivery cues / ASMR markup tags on authored speech.
    candidates = [speech] if isinstance(speech, str) and speech else []
    for item in spans or ():
        span_text = item[1] if isinstance(item, tuple) and len(item) >= 2 else item
        if isinstance(span_text, str) and span_text:
            candidates.append(span_text)
    for text_item in candidates:
        cue = speech_delivery_cue(text_item)
        if (
            getattr(cue, "is_asmr", False)
            or getattr(cue, "mode", "normal") == "asmr"
            or getattr(cue, "closeness", "normal") in {"close", "whisper"}
            or getattr(cue, "ear", "center") not in {"", "center"}
        ):
            return VoiceIntentTier.EXPLICIT
        if _ASMR_MARKUP_CUE_RE.search(text_item):
            return VoiceIntentTier.EXPLICIT

    return VoiceIntentTier.AMBIENT


def speech_chunks(
    text,
    maximum,
    *,
    max_estimated_seconds=None,
    first_chunk_max=None,
    head_start_threshold=HEAD_START_THRESHOLD_CHARS,
    _depth=0,
):
    """Split at spoken pauses while keeping performance directions intact.

    When ``first_chunk_max`` is given (for example ``180`` chars in progressive
    streaming) and the full utterance exceeds ``head_start_threshold`` (``300``),
    the first chunk uses the smaller ceiling so clip 1 ships quickly while
    subsequent chunks keep the full immersive ``maximum``.
    """
    explicit_cue = speech_delivery_cue(text) if isinstance(text, str) else DEFAULT_VOICE_DELIVERY_CUE
    chunks = []
    source = strip_turn_instructions(text).strip()
    remaining = visible_speech(source)
    if not source:
        return ()
    use_head_start = (
        _depth == 0
        and isinstance(first_chunk_max, int)
        and 40 <= first_chunk_max < maximum
        and len(remaining) > max(first_chunk_max, int(head_start_threshold or 0))
    )
    if len(remaining) <= maximum and not use_head_start:
        chunks = [source]
    else:
        start = 0
        chunk_index = 0
        while remaining:
            limit = first_chunk_max if (chunk_index == 0 and use_head_start) else maximum
            if len(remaining) <= limit:
                chunks.append(slice_speech(source, start, start + len(remaining)).strip())
                break
            pauses = tuple(re.finditer(r"[。！？!?；;\n]|[.](?=\s|$)|[，,](?=\s|[\u4e00-\u9fff\u3040-\u30ff])", remaining[:limit]))
            boundary = pauses[-1].end() if pauses else remaining.rfind(" ", 0, limit + 1)
            if chunk_index == 0 and use_head_start and 0 < boundary < min(HEAD_START_MIN_CHUNK_CHARS, limit // 2):
                # Avoid a tiny 20-char first clip if a later clause pause exists inside limit.
                boundary = limit
            if boundary <= 0:
                boundary = limit
            chunks.append(slice_speech(source, start, start + boundary).strip())
            start += boundary
            tail = remaining[boundary:]
            start += len(tail) - len(tail.lstrip())
            remaining = tail.lstrip()
            chunk_index += 1
    chunks = [wrap_authored_speech(chunk, cue=explicit_cue) for chunk in chunks if chunk]
    if max_estimated_seconds is None or max_estimated_seconds <= 0 or _depth >= 4:
        return tuple(chunks)
    bounded = []
    for chunk in chunks:
        estimated = estimate_speech_seconds(chunk)
        visible_len = len(visible_speech(chunk))
        if estimated > max_estimated_seconds and visible_len > 40:
            sub_max = max(40, min(visible_len - 1, int(visible_len * (max_estimated_seconds / estimated) * 0.9)))
            bounded.extend(speech_chunks(chunk, sub_max, max_estimated_seconds=max_estimated_seconds, _depth=_depth + 1))
        else:
            bounded.append(chunk)
    return tuple(bounded)


def progressive_speech_chunks(
    text,
    maximum,
    *,
    max_estimated_seconds=None,
    head_start_threshold=HEAD_START_THRESHOLD_CHARS,
    first_chunk_max=HEAD_START_FIRST_CHUNK_CHARS,
):
    """Split long utterances with a fast head-start first chunk (160-200 chars) for progressive TTS."""
    return speech_chunks(
        text,
        maximum,
        max_estimated_seconds=max_estimated_seconds,
        first_chunk_max=first_chunk_max,
        head_start_threshold=head_start_threshold,
    )


class VoiceReplyDelivery:
    """Durable per-route cooldown; a failed pre-dispatch synthesis releases its claim."""

    def __init__(self, runtime, now):
        self.runtime, self.now = runtime, now

    def claim(self, envelope):
        with self.runtime.transaction() as connection:
            row = connection.execute("""SELECT v.*, p.batch_id FROM conversation_voice_parts v
                JOIN conversation_parts p ON p.part_id = v.part_id WHERE v.part_id = ?""", (envelope.part_id,)).fetchone()
            if row is None:
                return None
            plan = dict(row)
            if not plan["cooldown_seconds"]:
                return plan
            context = envelope.context
            key = digest([context.scope.installation_id, context.scope.platform, context.scope.kind.value,
                          context.scope.bot_id,
                          context.scope.account_id, context.scope.conversation_id, context.role_binding.role])
            old = connection.execute("""SELECT c.*, p.batch_id FROM conversation_voice_cooldowns c
                LEFT JOIN conversation_parts p ON p.part_id = c.part_id WHERE c.route_key = ?""", (key,)).fetchone()
            at = self.now()
            if old is not None and old["until_at"] > stamp(at):
                return plan if old["batch_id"] == plan["batch_id"] else None
            connection.execute("""INSERT INTO conversation_voice_cooldowns(route_key, part_id, until_at)
                VALUES (?, ?, ?) ON CONFLICT(route_key) DO UPDATE SET part_id = excluded.part_id,
                until_at = excluded.until_at""", (key, envelope.part_id, stamp(at + timedelta(seconds=plan["cooldown_seconds"]))))
            plan["cooldown_key"] = key
            return plan

    def claim_core_route(self, context, event_id, cooldown_seconds):
        """Claim the same durable route cooldown for AstrBot-owned replies."""
        owner = "core:" + digest([context.key, event_id])
        if not cooldown_seconds:
            return {"part_id": owner, "cooldown_key": ""}
        key = digest([context.scope.installation_id, context.scope.platform, context.scope.kind.value,
                      context.scope.bot_id, context.scope.account_id, context.scope.conversation_id,
                      context.role_binding.role])
        with self.runtime.transaction() as connection:
            old = connection.execute(
                "SELECT part_id, until_at FROM conversation_voice_cooldowns WHERE route_key = ?", (key,)
            ).fetchone()
            at = self.now()
            if old is not None and old["until_at"] > stamp(at) and old["part_id"] != owner:
                return None
            connection.execute("""INSERT INTO conversation_voice_cooldowns(route_key, part_id, until_at)
                VALUES (?, ?, ?) ON CONFLICT(route_key) DO UPDATE SET part_id = excluded.part_id,
                until_at = excluded.until_at""",
                (key, owner, stamp(at + timedelta(seconds=cooldown_seconds))))
        return {"part_id": owner, "cooldown_key": key}

    def release(self, plan, part_id):
        if plan is not None and plan.get("cooldown_key"):
            with self.runtime.transaction() as connection:
                connection.execute("DELETE FROM conversation_voice_cooldowns WHERE route_key = ? AND part_id = ?",
                                   (plan["cooldown_key"], part_id))

    def record(self, part_id, render_state, component_order, text_hidden):
        """Keep the prepared components separate from the platform delivery receipt."""
        order = tuple(component_order)
        if render_state not in {"not_applicable", "cooldown", "unavailable", "failed", "empty", "invalid", "ready"}:
            raise ValueError("voice render state is invalid")
        if any(kind not in {"text", "image", "voice", "at", "face"} for kind in order):
            raise ValueError("voice component order is invalid")
        with self.runtime.transaction() as connection:
            connection.execute("""UPDATE conversation_voice_diagnostics SET
                render_state = CASE WHEN candidate_reason = 'planned' THEN ? ELSE 'not_applicable' END,
                component_order_json = ?, text_hidden = ? WHERE part_id = ?""",
                (render_state, json.dumps(order, ensure_ascii=False), int(text_hidden), part_id))
