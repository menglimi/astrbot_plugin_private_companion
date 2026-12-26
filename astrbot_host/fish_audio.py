"""Voice model capabilities and the shared direction dispatcher at the native Provider boundary."""

import asyncio
from random import uniform
import re

from companion_v2.conversation.asmr_adapters import classify_fish_model_family
from companion_v2.conversation.voice_markup import VOICE_LANGUAGES
from companion_v2.conversation.voice_reply import parse_tts_provider_chain
from companion_v2.sources.privacy import redact_secret_text
from companion_v2.system_prompts.catalog import DRAMA_DIRECTION, INDEXTTS_DIRECTION, S3_PRO_DIRECTION

from .breeze_audio import breeze_direction, is_breeze
from .live_provider_catalog import resolve_live_tts_provider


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
    return classify_fish_model_family(str(model or ""))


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


def provider_model_name(provider) -> str:
    """Best-effort live model identifier for any TTS provider without mutating state."""
    config = getattr(provider, "provider_config", None)
    config = config if isinstance(config, dict) else {}
    return str(_provider_model(provider, config) or "").strip()


def fish_provider_model(provider):
    config = getattr(provider, "provider_config", None)
    if not isinstance(config, dict) or config.get("type") != _FISH_PROVIDER_TYPE:
        return ""
    return str(_provider_model(provider, config) or "").strip()


def s3_pro_model(provider):
    model = fish_provider_model(provider).casefold()
    return model if model in _S3_PRO_MODELS else ""


_MAX_ERROR_BODY_BYTES = 512
_AUTH_ERROR_FIELD_RE = re.compile(r"\b(?:authorization|x-api-key|api[_-]?key|access[_-]?token)\b", re.IGNORECASE)


def _sanitize_error_body_snippet(raw: bytes | str, *, max_bytes: int = _MAX_ERROR_BODY_BYTES) -> str:
    """Decode and secret-redact an upstream TTS error body bounded to ``<= max_bytes`` bytes."""
    if isinstance(raw, (bytes, bytearray, memoryview)):
        raw_bytes = bytes(raw)[:max_bytes]
        text = raw_bytes.decode("utf-8", errors="replace")
    elif isinstance(raw, str):
        text = raw.encode("utf-8", errors="replace")[:max_bytes].decode("utf-8", errors="replace")
    else:
        return ""
    collapsed = " ".join(text.split())
    if not collapsed:
        return ""
    redacted = redact_secret_text(
        _AUTH_ERROR_FIELD_RE.sub("authorization", collapsed),
        placeholder="<REDACTED>",
        redact_urls=True,
    ).replace("[URL]", "<REDACTED_URL>")
    encoded = redacted.encode("utf-8", errors="replace")
    if len(encoded) > max_bytes:
        redacted = encoded[: max(0, max_bytes - 3)].decode("utf-8", errors="ignore").rstrip() + "..."
    return redacted


async def _read_redacted_error_snippet(
    response,
    *,
    max_bytes: int = _MAX_ERROR_BODY_BYTES,
    read_timeout: float = 2.0,
) -> str:
    """Read at most ``max_bytes`` bytes from a non-200 or non-audio response and redact secrets."""
    if response is None:
        return ""
    try:
        aiter_bytes = getattr(response, "aiter_bytes", None)
        if callable(aiter_bytes):
            buf = bytearray()
            aiter = aiter_bytes().__aiter__()
            while len(buf) < max_bytes:
                try:
                    chunk = await asyncio.wait_for(aiter.__anext__(), timeout=read_timeout)
                except StopAsyncIteration:
                    break
                if not chunk:
                    continue
                if isinstance(chunk, str):
                    chunk = chunk.encode("utf-8", errors="replace")
                buf.extend(chunk[: max_bytes - len(buf)])
            return _sanitize_error_body_snippet(bytes(buf), max_bytes=max_bytes)
        aread = getattr(response, "aread", None)
        if callable(aread):
            raw = await asyncio.wait_for(aread(), timeout=read_timeout)
            return _sanitize_error_body_snippet(raw, max_bytes=max_bytes)
        for attr in ("content", "text"):
            val = getattr(response, attr, None)
            if isinstance(val, (bytes, bytearray, str)) and val:
                return _sanitize_error_body_snippet(val, max_bytes=max_bytes)
    except Exception:
        return ""
    return ""


class FishAudioHTTPError(RuntimeError):
    """Non-200 HTTP response from Fish Audio streaming TTS."""

    def __init__(self, status_code: int, message: str = "", *, body_snippet: str = ""):
        self.status_code = int(status_code)
        self.body_snippet = str(body_snippet or "").strip()
        if not message:
            base = f"Fish Audio HTTP {self.status_code}, audio unavailable"
            message = f"{base}: {self.body_snippet}" if self.body_snippet else base
        super().__init__(message)


class S3ProHTTPError(RuntimeError):
    """Non-200 HTTP response from Fish Audio S3 Pro TTS."""

    def __init__(self, status_code: int, message: str = "", *, body_snippet: str = ""):
        self.status_code = int(status_code)
        self.body_snippet = str(body_snippet or "").strip()
        if not message:
            base = f"Fish Audio S3 Pro HTTP {self.status_code}"
            message = f"{base}: {self.body_snippet}" if self.body_snippet else base
        super().__init__(message)


class TTSUnexpectedContentError(RuntimeError):
    """HTTP 200 (or success) TTS response carrying non-audio content (e.g. relay JSON error)."""

    def __init__(
        self,
        status_code: int = 200,
        content_type: str = "",
        *,
        body_snippet: str = "",
        message: str = "",
    ):
        self.status_code = int(status_code)
        self.content_type = str(content_type or "").strip()
        self.body_snippet = str(body_snippet or "").strip()
        if not message:
            base = (
                f"TTS HTTP {self.status_code} unexpected content-type "
                f"{self.content_type or 'unknown'}"
            )
            message = f"{base}: {self.body_snippet}" if self.body_snippet else base
        super().__init__(message)


_S3_PRO_RETRYABLE_STATUSES = frozenset({429, 502, 503, 504})
DEFAULT_STREAM_READ_IDLE_TIMEOUT_SECONDS = 20.0


class StreamReadIdleTimeoutError(TimeoutError):
    """Raised when an upstream TTS audio stream stalls mid-body with zero bytes arriving."""


def _build_stream_httpx_timeout(total_timeout, read_idle_timeout):
    """Build an httpx.Timeout enforcing a bounded per-read idle timeout on streaming TTS."""
    import httpx

    try:
        total = float(total_timeout) if total_timeout is not None else 60.0
    except (TypeError, ValueError):
        total = 60.0
    if total <= 0:
        total = 60.0
    try:
        idle = float(read_idle_timeout) if read_idle_timeout is not None else 0.0
    except (TypeError, ValueError):
        idle = 0.0
    effective_read = min(total, idle) if idle > 0 else total
    connect_budget = min(10.0, total)
    return httpx.Timeout(connect=connect_budget, read=effective_read, write=connect_budget, pool=connect_budget)


async def iter_bytes_with_idle_timeout(response, *, read_idle_timeout: float | None = None):
    """Yield chunks from ``response.aiter_bytes()``, aborting if a chunk stalls past ``read_idle_timeout``."""
    try:
        idle = float(read_idle_timeout) if read_idle_timeout is not None else 0.0
    except (TypeError, ValueError):
        idle = 0.0
    aiter = response.aiter_bytes().__aiter__()
    while True:
        try:
            if idle > 0:
                chunk = await asyncio.wait_for(aiter.__anext__(), timeout=idle)
            else:
                chunk = await aiter.__anext__()
        except StopAsyncIteration:
            return
        except TimeoutError as error:
            raise StreamReadIdleTimeoutError(
                f"TTS stream read idle timeout after {idle:.1f}s"
            ) from error
        yield chunk


async def close_s3_pro_client(provider) -> None:
    """Close any pooled httpx.AsyncClient cached on ``provider``."""
    entry = getattr(provider, "_s3_pro_client_entry", None)
    try:
        setattr(provider, "_s3_pro_client_entry", None)
    except Exception:
        pass
    if isinstance(entry, tuple) and len(entry) >= 2:
        client = entry[1]
        aclose = getattr(client, "aclose", None)
        if callable(aclose) and not getattr(client, "is_closed", False):
            try:
                await aclose()
            except Exception:
                pass


def _get_or_create_s3_pro_client(provider, async_client_cls, *, read_idle_timeout: float | None = None):
    loop = asyncio.get_running_loop()
    effective_idle = (
        float(read_idle_timeout)
        if isinstance(read_idle_timeout, (int, float)) and read_idle_timeout > 0
        else 0.0
    )
    key = (
        str(getattr(provider, "api_base", "") or ""),
        str(getattr(provider, "proxy", "") or ""),
        getattr(provider, "timeout", None),
        effective_idle,
        id(loop),
    )
    entry = getattr(provider, "_s3_pro_client_entry", None)
    if (
        isinstance(entry, tuple)
        and len(entry) == 2
        and entry[0] == key
        and entry[1] is not None
        and not getattr(entry[1], "is_closed", False)
    ):
        return entry[1], False
    timeout_cfg = (
        _build_stream_httpx_timeout(getattr(provider, "timeout", None), effective_idle)
        if effective_idle > 0
        else getattr(provider, "timeout", None)
    )
    client = async_client_cls(
        base_url=provider.api_base,
        proxy=provider.proxy or None,
        timeout=timeout_cfg,
    )
    try:
        setattr(provider, "_s3_pro_client_entry", (key, client))
    except Exception:
        return client, True
    return client, False


async def synthesize_s3_pro(
    provider,
    text,
    *,
    model,
    language,
    max_bytes,
    read_idle_timeout: float | None = DEFAULT_STREAM_READ_IDLE_TIMEOUT_SECONDS,
):
    """Send the S3 request with pooled connection reuse, per-chunk idle timeout, and retries."""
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
        StreamReadIdleTimeoutError,
    )
    client, ephemeral = _get_or_create_s3_pro_client(
        provider, AsyncClient, read_idle_timeout=read_idle_timeout
    )
    try:
        for retry_delay in (0.4, 0.8, None):
            try:
                async with client.stream("POST", "/tts", headers=headers, content=body) as response:
                    status = response.status_code
                    content_type = str(response.headers.get("content-type", "") or "").lower()
                    if status == 200:
                        if not content_type.startswith("audio/"):
                            snippet = await _read_redacted_error_snippet(response)
                            raise TTSUnexpectedContentError(
                                status, content_type, body_snippet=snippet
                            )
                        audio = bytearray()
                        async for chunk in iter_bytes_with_idle_timeout(
                            response, read_idle_timeout=read_idle_timeout
                        ):
                            audio.extend(chunk[:max_bytes + 1 - len(audio)])
                            if len(audio) > max_bytes:
                                break
                        return bytes(audio)
                    if status not in _S3_PRO_RETRYABLE_STATUSES or retry_delay is None:
                        snippet = await _read_redacted_error_snippet(response)
                        raise S3ProHTTPError(status, body_snippet=snippet)
            except retryable_errors:
                if retry_delay is None:
                    raise
            await asyncio.sleep(retry_delay * uniform(0.8, 1.2))
    finally:
        if ephemeral:
            await client.aclose()


async def synthesize_fishaudio_stream(
    provider,
    text,
    *,
    max_bytes,
    read_idle_timeout: float | None = DEFAULT_STREAM_READ_IDLE_TIMEOUT_SECONDS,
    total_timeout: float | None = None,
):
    """Stream a FishAudio TTS API request with a per-chunk read-idle timeout.

    Prevents wedged mid-stream relays (e.g. Drama 3 stalling after partial WAV bytes)
    from holding the per-session voice turn lock until the full request timeout expires.
    """
    import sys
    import httpx
    import ormsgpack

    request = await provider._generate_request(text)
    tts_headers = {**dict(getattr(provider, "headers", {}) or {}), "content-type": "application/msgpack"}
    effective_total = total_timeout if total_timeout is not None else getattr(provider, "timeout", 60)
    timeout_cfg = _build_stream_httpx_timeout(effective_total, read_idle_timeout)
    proxy = getattr(provider, "proxy", "") or None
    body = ormsgpack.packb(request, option=ormsgpack.OPT_SERIALIZE_PYDANTIC)
    provider_mod = sys.modules.get(getattr(type(provider), "__module__", ""))
    mod_client = getattr(provider_mod, "AsyncClient", None) if provider_mod is not None else None
    async_client_cls = (
        mod_client
        if mod_client is not None and mod_client is not httpx.AsyncClient
        else httpx.AsyncClient
    )
    async with (
        async_client_cls(base_url=provider.api_base, timeout=timeout_cfg, proxy=proxy) as client,
        client.stream("POST", "/tts", headers=tts_headers, content=body) as response,
    ):
        status = response.status_code
        content_type = str(response.headers.get("content-type", "") or "").lower()
        if status == 200 and content_type.startswith("audio/"):
            audio = bytearray()
            async for chunk in iter_bytes_with_idle_timeout(
                response, read_idle_timeout=read_idle_timeout
            ):
                audio.extend(chunk[:max_bytes + 1 - len(audio)])
                if len(audio) > max_bytes:
                    break
            return bytes(audio)
        snippet = await _read_redacted_error_snippet(response)
        if status == 200:
            raise TTSUnexpectedContentError(status, content_type, body_snippet=snippet)
        raise FishAudioHTTPError(status, body_snippet=snippet)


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


async def _resolve_tts_provider_for_policy(context, policy, umo, channel=""):
    chain_getter = getattr(policy, "provider_chain_for_language", None)
    if callable(chain_getter):
        chain = parse_tts_provider_chain(chain_getter(channel))
    else:
        provider_getter = getattr(policy, "provider_for_language", None)
        chain = parse_tts_provider_chain(provider_getter(channel)) if callable(provider_getter) else ()
    if chain:
        provider, _ = resolve_live_tts_provider(context, chain)
        return provider
    getter = getattr(context, "get_using_tts_provider_async", None)
    if callable(getter):
        return await getter(umo)
    getter = getattr(context, "get_using_tts_provider", None)
    return getter(umo) if callable(getter) else None


async def provider_direction(context, policy, umo, channel="", overrides=None):
    """Describe only the selected live voice; never include endpoint or secrets."""
    if policy is None or context is None or not policy.uses_model_tags:
        return ""
    if getattr(policy, "direction_mode", "auto") == "off":
        return ""
    try:
        provider = await _resolve_tts_provider_for_policy(context, policy, umo, channel)
        if provider is None:
            return ""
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
        provider = await _resolve_tts_provider_for_policy(context, policy, umo, channel)
        config = getattr(provider, "provider_config", {}) if provider is not None else {}
        return is_breeze(config.get("type", "")) if isinstance(config, dict) else False
    except Exception:
        return False
