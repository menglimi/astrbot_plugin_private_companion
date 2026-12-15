"""Voice model capabilities and the shared direction dispatcher at the native Provider boundary."""

import asyncio
from random import uniform
import re
import weakref

from companion_v2.conversation.voice_markup import VOICE_LANGUAGES
from companion_v2.system_prompts.catalog import DRAMA_DIRECTION, INDEXTTS_DIRECTION, S3_PRO_DIRECTION

from .breeze_audio import breeze_direction, is_breeze


_FISH_PROVIDER_TYPE = "fishaudio_tts_api"
S3_PRO_MODEL = "s3-pro"
S3_PRO_FREE_MODEL = "s3-pro-free"
_S3_PRO_MODELS = frozenset({S3_PRO_MODEL, S3_PRO_FREE_MODEL})
_S2_MODELS = frozenset({"s2-pro", "s2.1-pro", "s2.1-pro-free"})
_S1_MODELS = frozenset({"s1", "speech-1.5", "speech-1.6"})
MODEL_OPTIONS = [
    {"value": S3_PRO_MODEL, "label": "S3 Pro（官方推荐）"},
    {"value": S3_PRO_FREE_MODEL, "label": "S3 Pro Free"},
    {"value": "drama-3", "label": "Drama 3 Preview"},
    {"value": "s2.1-pro-free", "label": "S2.1 Pro Free"},
    {"value": "s2.1-pro", "label": "S2.1 Pro"},
    {"value": "s2-pro", "label": "S2 Pro"},
    {"value": "s1", "label": "S1 旧版"},
]

S1_DIRECTION = (
    "本轮朗读引擎为 Fish Audio S1。只在 <pc_tts> 内根据角色此刻的情绪与停顿，"
    "自然添加少量英文半角圆括号情感标记，例如 (happy)、(sad)、(excited)、(calm)、"
    "(soft tone)、(whispering)、(laughing)、(chuckling)、(sighing)、(break)；"
    "S1 仅使用 (cue) 圆括号语法，不要写成 [cue] 方括号或 <soft> 尖括号标签，也不要堆砌动作旁白。"
    "这些情绪标记仅交给语音合成，中文译文和标签外的正文不写这些控制标记。"
    "保持本轮指定的朗读语种、角色声线和原意，不自行添加其他说话人。"
)

S2_DIRECTION = (
    "本轮朗读引擎为 Fish Audio S2 / S2.1。只在 <pc_tts> 内根据角色此刻的情绪和语气变化，"
    "自然添加少量方括号表演指令，例如 [laugh]、[chuckle]、[sigh]、[whisper]、[soft]、[gentle]、"
    "[pause]、[轻笑]、[温柔地]；S2 系列使用 [cue] 方括号语法，不要写成 (cue) 圆括号或 <soft> 尖括号标签，"
    "也不必每句话都加，不要把动作描写当成要念的台词。"
    "这些表演指令仅交给语音合成，中文译文和标签外的正文不写这些控制标记。"
    "保持本轮指定的朗读语种、角色声线和原意，不自行添加其他说话人。"
)

# Canonical emotion cue bridges between FishAudio S1 `(cue)` and S2+ `[cue]`.
_BRACKET_TO_S1_CUE = {
    "happy": "happy",
    "joy": "happy",
    "sad": "sad",
    "angry": "angry",
    "excited": "excited",
    "calm": "calm",
    "nervous": "nervous",
    "shy": "shy",
    "surprised": "surprised",
    "serious": "serious",
    "sarcastic": "sarcastic",
    "whisper": "whispering",
    "whispering": "whispering",
    "soft": "soft tone",
    "softly": "soft tone",
    "gentle": "soft tone",
    "gently": "soft tone",
    "quiet": "soft tone",
    "laugh": "laughing",
    "laughs": "laughing",
    "laughing": "laughing",
    "chuckle": "chuckling",
    "chuckles": "chuckling",
    "chuckling": "chuckling",
    "giggle": "giggling",
    "giggling": "giggling",
    "sigh": "sighing",
    "sighs": "sighing",
    "sighing": "sighing",
    "cry": "crying",
    "crying": "crying",
    "sob": "sobbing",
    "sobbing": "sobbing",
    "breath": "breath",
    "inhale": "inhale",
    "exhale": "exhale",
    "pause": "break",
    "break": "break",
    "long pause": "long-break",
    "long-break": "long-break",
    "轻笑": "chuckling",
    "笑": "laughing",
    "叹气": "sighing",
    "叹息": "sighing",
    "耳语": "whispering",
    "低语": "whispering",
    "小声": "whispering",
    "小声地": "whispering",
    "轻声": "soft tone",
    "温柔地": "soft tone",
    "轻柔地": "soft tone",
    "停顿": "break",
    "稍作停顿": "break",
    "停顿一下": "break",
    "换气": "breath",
    "吸气": "inhale",
    "呼气": "exhale",
}

_PAREN_TO_S2_CUE = {
    "happy": "happy",
    "sad": "sad",
    "angry": "angry",
    "excited": "excited",
    "calm": "calm",
    "nervous": "nervous",
    "shy": "shy",
    "surprised": "surprised",
    "serious": "serious",
    "sarcastic": "sarcastic",
    "whisper": "whisper",
    "whispering": "whisper",
    "soft": "soft",
    "softly": "soft",
    "soft tone": "soft",
    "soft voice": "soft",
    "gentle": "gentle",
    "gently": "gentle",
    "quiet": "soft",
    "quietly": "soft",
    "low voice": "soft",
    "laugh": "laugh",
    "laughs": "laugh",
    "laughing": "laugh",
    "chuckle": "chuckle",
    "chuckles": "chuckle",
    "chuckling": "chuckle",
    "giggle": "giggle",
    "giggling": "giggle",
    "snicker": "chuckle",
    "snickering": "chuckle",
    "sigh": "sigh",
    "sighs": "sigh",
    "sighing": "sigh",
    "cry": "cry",
    "crying": "cry",
    "sob": "sob",
    "sobbing": "sob",
    "breath": "breath",
    "breathe": "breath",
    "breathing": "breath",
    "inhale": "inhale",
    "inhaling": "inhale",
    "exhale": "exhale",
    "exhaling": "exhale",
    "gasp": "gasp",
    "gasping": "gasp",
    "yawn": "yawn",
    "yawning": "yawn",
    "pause": "pause",
    "break": "pause",
    "long-break": "long pause",
}

_BRACKET_CUE_RE = re.compile(r"(?<!\[)(?:\[([^\[\]\r\n]{1,32})\]|［([^［］\r\n]{1,32})］)(?!\]|\s*\()")
_PAREN_CUE_RE = re.compile(r"\(\s*([A-Za-z][A-Za-z -]{1,24})\s*\)")


def fish_model_family(model) -> str:
    """Classify a Fish Audio model identifier into its emotion-tag family."""
    folded = str(model or "").strip().casefold()
    if not folded:
        return ""
    if folded in _S3_PRO_MODELS or folded.startswith(("s3-", "s3.")):
        return "s3_pro"
    if folded == "drama-3" or folded.startswith("drama-3-"):
        return "drama_3"
    if folded in _S2_MODELS or folded.startswith(("s2-", "s2.")):
        return "s2"
    if folded in _S1_MODELS or folded.startswith(("s1-", "s1.", "speech-1.")):
        return "s1"
    return ""


def normalize_fish_emotion_cues(text: str, model: str) -> str:
    """Align known emotion cues with the selected Fish Audio model family.

    S1 expects parenthetical ``(cue)`` markers while S2 / S2.1 / Drama 3 / S3
    expect square-bracket ``[cue]`` markers. Unknown bracketed or parenthetical
    prose is always left untouched.
    """
    if not isinstance(text, str) or not text:
        return text
    family = fish_model_family(model)
    if family == "s1":
        def _to_s1(match):
            raw = (match.group(1) if match.group(1) is not None else match.group(2) or "").strip()
            mapped = _BRACKET_TO_S1_CUE.get(raw.casefold()) or _BRACKET_TO_S1_CUE.get(raw)
            return f"({mapped})" if mapped else match.group(0)
        return _BRACKET_CUE_RE.sub(_to_s1, text)
    if family in {"s2", "drama_3", "s3_pro"}:
        def _to_s2(match):
            key = " ".join(match.group(1).strip().casefold().split())
            mapped = _PAREN_TO_S2_CUE.get(key)
            return f"[{mapped}]" if mapped else match.group(0)
        normalized = _PAREN_CUE_RE.sub(_to_s2, text)
        return _BRACKET_CUE_RE.sub(
            lambda m: f"[{m.group(2).strip()}]" if m.group(2) is not None else m.group(0),
            normalized,
        )
    return text


def _is_fish_model(provider_type, model, expected):
    return provider_type == _FISH_PROVIDER_TYPE and str(model).strip().casefold() == expected


def _provider_model(provider, config):
    getter = getattr(provider, "get_model", None)
    return getter() if callable(getter) else config.get("model", "")


def fish_provider_model(provider):
    config = getattr(provider, "provider_config", None)
    if not isinstance(config, dict) or config.get("type") != _FISH_PROVIDER_TYPE:
        return ""
    return str(_provider_model(provider, config) or "").strip()


def s3_pro_model(provider):
    model = fish_provider_model(provider).casefold()
    return model if model in _S3_PRO_MODELS else ""


class S3ProHTTPError(RuntimeError):
    def __init__(self, status_code):
        self.status_code = status_code
        super().__init__(f"Fish Audio S3 Pro HTTP {status_code}")


_S3_PRO_RETRYABLE_STATUSES = frozenset({429, 502, 503, 504})


# Strong references for fire-and-forget closes, so a pending aclose() task is
# not garbage-collected before it runs.
_S3_PRO_CLOSE_TASKS: set = set()


def _take_s3_pro_entry(provider):
    entry = getattr(provider, "_s3_pro_client_entry", None)
    try:
        setattr(provider, "_s3_pro_client_entry", None)
    except Exception:
        pass
    if isinstance(entry, tuple) and len(entry) == 3:
        return entry
    return None


def _discard_s3_pro_entry(entry, current_loop=None):
    """Close a pooled client on the loop that owns it, or drop it safely.

    httpx clients are bound to the loop that opened their connections: a client
    whose loop is gone (or is not running) cannot be awaited anywhere, so it is
    only dropped.  On the current loop the close is scheduled as a task; on
    another live, running loop it is handed over thread-safely.
    """
    if entry is None:
        return
    _key, loop_ref, client = entry
    aclose = getattr(client, "aclose", None)
    if not callable(aclose) or getattr(client, "is_closed", False):
        return
    loop = loop_ref() if callable(loop_ref) else None
    if loop is None or loop.is_closed():
        return
    try:
        if loop is current_loop:
            task = loop.create_task(aclose())
            _S3_PRO_CLOSE_TASKS.add(task)
            task.add_done_callback(_S3_PRO_CLOSE_TASKS.discard)
        elif loop.is_running():
            asyncio.run_coroutine_threadsafe(aclose(), loop)
    except Exception:
        pass


def _running_loop():
    try:
        return asyncio.get_running_loop()
    except RuntimeError:
        return None


async def close_s3_pro_client(provider) -> None:
    """Close any pooled httpx.AsyncClient cached on ``provider``."""
    entry = _take_s3_pro_entry(provider)
    if entry is None:
        return
    loop = asyncio.get_running_loop()
    if entry[1]() is loop:
        client = entry[2]
        if not getattr(client, "is_closed", False):
            try:
                await client.aclose()
            except Exception:
                pass
        return
    _discard_s3_pro_entry(entry, loop)


def schedule_close_s3_pro_client(provider) -> None:
    """Synchronous variant for callers that cannot await (clone eviction)."""
    _discard_s3_pro_entry(_take_s3_pro_entry(provider), _running_loop())


def _get_or_create_s3_pro_client(provider, async_client_cls):
    loop = asyncio.get_running_loop()
    key = (
        str(getattr(provider, "api_base", "") or ""),
        str(getattr(provider, "proxy", "") or ""),
        getattr(provider, "timeout", None),
    )
    entry = getattr(provider, "_s3_pro_client_entry", None)
    if not (isinstance(entry, tuple) and len(entry) == 3):
        entry = None
    # The loop is held weakly and compared by identity: id(loop) can be reused
    # by a new loop after the old one is collected, which would hand back a
    # client bound to a dead loop.
    if (
        entry is not None
        and entry[0] == key
        and entry[1]() is loop
        and entry[2] is not None
        and not getattr(entry[2], "is_closed", False)
    ):
        return entry[2], False
    client = async_client_cls(
        base_url=provider.api_base,
        proxy=provider.proxy or None,
        timeout=provider.timeout,
    )
    try:
        setattr(provider, "_s3_pro_client_entry", (key, weakref.ref(loop), client))
    except Exception:
        return client, True
    _discard_s3_pro_entry(entry, loop)
    return client, False


async def synthesize_s3_pro(provider, text, *, model, language, max_bytes):
    """Send the S3 request with pooled connection reuse and 429/5xx/connect retries."""
    import httpx
    from httpx import AsyncClient, Headers
    import ormsgpack

    request = await provider._generate_request(text)
    payload = request.model_dump(include={"reference_id", "references", "normalize"},
                                 exclude_none=True, exclude_defaults=True)
    payload.update(text=text, format="wav", latency="balanced")
    if language in VOICE_LANGUAGES:
        payload["language"] = language
    headers = Headers(provider.headers)
    headers.update({"model": model, "content-type": "application/msgpack"})
    body = ormsgpack.packb(payload)
    retryable_errors = (
        httpx.ConnectError,
        httpx.ConnectTimeout,
        httpx.ReadTimeout,
        httpx.RemoteProtocolError,
    )
    client, ephemeral = _get_or_create_s3_pro_client(provider, AsyncClient)
    try:
        for retry_delay in (0.4, 0.8, None):
            try:
                async with client.stream("POST", "/tts", headers=headers, content=body) as response:
                    status = response.status_code
                    if status == 200:
                        if not response.headers.get("content-type", "").lower().startswith("audio/"):
                            raise ValueError("Fish Audio S3 Pro returned an unexpected content type")
                        audio = bytearray()
                        async for chunk in response.aiter_bytes():
                            audio.extend(chunk[:max_bytes + 1 - len(audio)])
                            if len(audio) > max_bytes:
                                break
                        return bytes(audio)
                    if status not in _S3_PRO_RETRYABLE_STATUSES or retry_delay is None:
                        raise S3ProHTTPError(status)
            except retryable_errors:
                if retry_delay is None:
                    raise
            await asyncio.sleep(retry_delay * uniform(0.8, 1.2))
    finally:
        if ephemeral:
            await client.aclose()


def supports_singsing(provider):
    config = getattr(provider, "provider_config", None)
    if not isinstance(config, dict):
        return False
    model = _provider_model(provider, config)
    headers = getattr(provider, "headers", None)
    request_model = headers.get("model", model) if isinstance(headers, dict) else model
    return (_is_fish_model(config.get("type"), model, "drama-3")
            and _is_fish_model(config.get("type"), request_model, "drama-3"))


def _is_index_tts(provider_type, model):
    folded = str(provider_type or "").replace("_", "").replace("-", "").casefold()
    return "indextts" in folded or "indextts" in str(model or "").replace("-", "").casefold()


def _direction_for(policy, provider_type, model, overrides=None):
    """Pick the direction block for one resolved provider under the configured mode."""
    overrides = overrides if isinstance(overrides, dict) else {}
    drama = str(overrides.get("voice_drama") or "").strip() or DRAMA_DIRECTION
    s3_pro = str(overrides.get("voice_s3_pro") or "").strip() or S3_PRO_DIRECTION
    s2 = str(overrides.get("voice_s2") or "").strip() or S2_DIRECTION
    s1 = str(overrides.get("voice_s1") or "").strip() or S1_DIRECTION
    index = str(overrides.get("voice_indextts") or "").strip() or INDEXTTS_DIRECTION
    mode = getattr(policy, "direction_mode", "auto")
    if mode == "off":
        return ""
    family = fish_model_family(model) if provider_type == _FISH_PROVIDER_TYPE else ""
    family_directions = {
        "s3_pro": s3_pro,
        "drama_3": drama,
        "s2": s2,
        "s1": s1,
    }
    if mode == "fishaudio":
        if provider_type != _FISH_PROVIDER_TYPE:
            return ""
        return family_directions.get(family, drama)
    if mode == "indextts2":
        return index if _is_index_tts(provider_type, model) else ""
    if mode == "breeze":
        return breeze_direction(overrides) if is_breeze(provider_type) else ""
    # auto：按具体引擎与模型家族分发对应情感/表演指令，未知引擎保持沉默。
    if family in family_directions:
        return family_directions[family]
    if _is_index_tts(provider_type, model):
        return index
    if is_breeze(provider_type):
        return breeze_direction(overrides)
    return ""


async def provider_direction(context, policy, umo, channel="", overrides=None):
    """Describe only the selected live voice; never include endpoint or secrets."""
    if policy is None or context is None or not policy.uses_model_tags:
        return ""
    if getattr(policy, "direction_mode", "auto") == "off":
        return ""
    try:
        provider_id = policy.provider_for_language(channel)
        if provider_id:
            provider = context.get_provider_by_id(provider_id)
            if provider is None or provider not in context.get_all_tts_providers():
                return ""
        else:
            getter = getattr(context, "get_using_tts_provider_async", None)
            provider = await getter(umo) if callable(getter) else context.get_using_tts_provider(umo)
        config = getattr(provider, "provider_config", {})
        if not isinstance(config, dict):
            return ""
        model = getattr(policy, "_model_override", "") or _provider_model(provider, config)
        return _direction_for(policy, config.get("type", ""), model, overrides)
    except Exception:
        # Optional performance guidance must never interrupt a core reply.
        return ""


async def provider_is_breeze(context, policy, umo, channel=""):
    """Whether the live provider selected for this turn is Breeze (best-effort).

    Same resolution order as provider_direction: an explicitly configured
    provider wins, otherwise the session's current TTS provider.  Used to gate the
    visible-body cleanup (the 34 Chinese tags are Breeze-only syntax).
    """
    if policy is None or context is None:
        return False
    try:
        provider_id = policy.provider_for_language(channel)
        if provider_id:
            provider = context.get_provider_by_id(provider_id)
            if provider is None or provider not in context.get_all_tts_providers():
                return False
        else:
            getter = getattr(context, "get_using_tts_provider_async", None)
            if callable(getter):
                provider = await getter(umo)
            else:
                getter = getattr(context, "get_using_tts_provider", None)
                provider = getter(umo) if callable(getter) else None
        config = getattr(provider, "provider_config", {}) if provider is not None else {}
        return is_breeze(config.get("type", "")) if isinstance(config, dict) else False
    except Exception:
        return False
