"""Voice model capabilities and the shared direction dispatcher at the native Provider boundary."""

import asyncio
from random import uniform

from companion_v2.conversation.voice_markup import VOICE_LANGUAGES
from companion_v2.system_prompts.catalog import DRAMA_DIRECTION, INDEXTTS_DIRECTION, S3_PRO_DIRECTION

from .breeze_audio import breeze_direction, is_breeze


_FISH_PROVIDER_TYPE = "fishaudio_tts_api"
S3_PRO_MODEL = "s3-pro"
S3_PRO_FREE_MODEL = "s3-pro-free"
_S3_PRO_MODELS = {S3_PRO_MODEL, S3_PRO_FREE_MODEL}
MODEL_OPTIONS = [
    {"value": S3_PRO_MODEL, "label": "S3 Pro（官方推荐）"},
    {"value": S3_PRO_FREE_MODEL, "label": "S3 Pro Free"},
    {"value": "drama-3", "label": "Drama 3 Preview"},
    {"value": "s2.1-pro-free", "label": "S2.1 Pro Free"},
    {"value": "s2.1-pro", "label": "S2.1 Pro"},
    {"value": "s2-pro", "label": "S2 Pro"},
    {"value": "s1", "label": "S1 旧版"},
]


def _is_fish_model(provider_type, model, expected):
    return provider_type == _FISH_PROVIDER_TYPE and str(model).strip().casefold() == expected


def _provider_model(provider, config):
    getter = getattr(provider, "get_model", None)
    return getter() if callable(getter) else config.get("model", "")


def s3_pro_model(provider):
    config = getattr(provider, "provider_config", None)
    if not isinstance(config, dict) or config.get("type") != _FISH_PROVIDER_TYPE:
        return ""
    model = str(_provider_model(provider, config)).strip().casefold()
    return model if model in _S3_PRO_MODELS else ""


class S3ProHTTPError(RuntimeError):
    def __init__(self, status_code):
        self.status_code = status_code
        super().__init__(f"Fish Audio S3 Pro HTTP {status_code}")


async def synthesize_s3_pro(provider, text, *, model, language, max_bytes):
    """Send the S3 request with AstrBot's voice selection and transport settings."""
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
    async with AsyncClient(base_url=provider.api_base, proxy=provider.proxy or None,
                           timeout=provider.timeout) as client:
        for retry_delay in (0.4, 0.8, None):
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
                if status != 429 or retry_delay is None:
                    raise S3ProHTTPError(status)
            await asyncio.sleep(retry_delay * uniform(0.8, 1.2))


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
    index = str(overrides.get("voice_indextts") or "").strip() or INDEXTTS_DIRECTION
    mode = getattr(policy, "direction_mode", "auto")
    if mode == "off":
        return ""
    if (mode in {"auto", "fishaudio"} and provider_type == _FISH_PROVIDER_TYPE
            and str(model).strip().casefold() in _S3_PRO_MODELS):
        return str(overrides.get("voice_s3_pro") or "").strip() or S3_PRO_DIRECTION
    if mode == "fishaudio":
        return drama if provider_type == _FISH_PROVIDER_TYPE else ""
    if mode == "indextts2":
        return index if _is_index_tts(provider_type, model) else ""
    if mode == "breeze":
        return breeze_direction(overrides) if is_breeze(provider_type) else ""
    # auto：只对明确支持表演指令的引擎开口，其他保持沉默。
    if _is_fish_model(provider_type, model, "drama-3"):
        return drama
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
