"""Best-effort native TTS for an already sealed conversation part."""

import asyncio
import base64
from collections.abc import Mapping
from dataclasses import dataclass, replace
import hashlib
import inspect
import io
import os
import re
import logging
from pathlib import Path
import shutil
import struct
import subprocess
import threading
from time import monotonic, perf_counter
from typing import Any
import wave

from astrbot.core.utils.astrbot_path import get_astrbot_data_path, get_astrbot_temp_path

from companion_v2.conversation.asmr_adapters import (
    DEFAULT_ASMR_ADAPTER_REGISTRY,
    AsmrRuntimeConfig,
    AsmrSynthesisContext,
    resolve_effective_voice_cue,
)
from companion_v2.conversation.voice_markup import (
    MAX_PC_INSTRUCTION_CHARS, SINGING_PROVIDER_CUE, contains_pc_instruction, extract_pc_instructions,
    prepare_s3_pro_speech, strip_singing_provider_cue, strip_turn_instructions,
)
from companion_v2.conversation.voice_reply import (
    AuthoredSpeech, VoiceReplyPolicy, detected_speech_language, parse_tts_provider_chain,
    requested_voice_language, with_voice_override, wrap_authored_speech,
)
from companion_v2.foundation.refs import ScopeKind
from companion_v2.runtime.windows_job_object import attach_process_to_host_job
from companion_v2.sources.privacy import redact_secret_text

from .breeze_audio import is_breeze
from .fish_audio import (
    DEFAULT_STREAM_READ_IDLE_TIMEOUT_SECONDS,
    S3ProHTTPError,
    StreamReadIdleTimeoutError,
    TTSUnexpectedContentError,
    fish_model_family,
    fish_provider_model,
    normalize_fish_emotion_cues,
    provider_model_name,
    s3_pro_model,
    supports_singsing,
    synthesize_fishaudio_stream,
    synthesize_s3_pro,
)
from .live_provider_catalog import get_live_provider, list_live_tts_providers, provider_id_of


logger = logging.getLogger(__name__)
MAX_RAW_AUDIO_BYTES = 64_000_000
MAX_VOICE_BYTES = 10_000_000
WAV_COMPRESS_THRESHOLD_BYTES = 2_000_000
MP3_ADAPTIVE_BITRATES = (128_000, 96_000, 64_000)
_MP3_SAMPLE_RATES = (8000, 11025, 12000, 16000, 22050, 24000, 32000, 44100, 48000)
DEFAULT_MIMO_TOOL_NAME = "mimo_tts_speak"


class VoiceAudioTooLargeError(ValueError):
    """Raised when synthesized audio exceeds the safe payload limit after compression."""

    def __init__(self, actual_bytes, max_bytes, *, duration_seconds=None, audio_format="", detail=""):
        self.actual_bytes = int(actual_bytes)
        self.max_bytes = int(max_bytes)
        self.duration_seconds = duration_seconds
        self.audio_format = str(audio_format or "")
        self.detail = str(detail or "")
        parts = [f"{self.actual_bytes} > {self.max_bytes} bytes"]
        if self.audio_format:
            parts.append(f"format={self.audio_format}")
        if self.duration_seconds is not None:
            parts.append(f"duration={self.duration_seconds:.1f}s")
        if self.detail:
            parts.append(self.detail)
        super().__init__("voice audio exceeds safe limit (" + ", ".join(parts) + ")")


def _mimo_plugin_from_handler(handler):
    """Find the plugin object behind a registered tool handler."""
    pending, visited = [handler], set()
    while pending:
        current = pending.pop(0)
        if current is None or id(current) in visited:
            continue
        visited.add(id(current))
        owner = getattr(current, "__self__", None)
        if owner is not None:
            pending.append(owner)
        pending.extend(list(getattr(current, "args", ()) or ()))
        wrapped = getattr(current, "func", None)
        if wrapped is not None and wrapped is not current:
            pending.append(wrapped)
        if (callable(getattr(current, "synthesize_text", None))
                or callable(getattr(current, "text_to_speech", None))):
            return current
    return None


@dataclass(frozen=True)
class MimoVoiceConfig:
    """Optional configuration for the MiMo Voice Clone tool bridge."""

    tool_name: str = DEFAULT_MIMO_TOOL_NAME
    voice_name: str = ""
    style_prompt: str = ""

    @classmethod
    def from_mapping(cls, values: Mapping | None) -> "MimoVoiceConfig":
        if not isinstance(values, Mapping):
            return cls()
        nested = values.get("mimo") if isinstance(values.get("mimo"), Mapping) else {}
        tool = str(
            values.get("tts_mimo_tool_name")
            or nested.get("tool_name")
            or values.get("mimo_tool_name")
            or DEFAULT_MIMO_TOOL_NAME
        ).strip() or DEFAULT_MIMO_TOOL_NAME
        voice = str(
            values.get("tts_mimo_voice_name")
            or nested.get("voice_name")
            or values.get("mimo_voice_name")
            or ""
        ).strip()[:160]
        style = str(
            values.get("tts_mimo_style_prompt")
            or nested.get("style_prompt")
            or values.get("mimo_style_prompt")
            or ""
        ).strip()[:500]
        return cls(tool_name=tool, voice_name=voice, style_prompt=style)

    @classmethod
    def from_context(cls, context, umo: str = "") -> "MimoVoiceConfig":
        getter = getattr(context, "get_config", None)
        if not callable(getter):
            return cls()
        try:
            cfg = getter(umo) if umo else getter()
        except Exception:
            try:
                cfg = getter()
            except Exception:
                return cls()
        if not isinstance(cfg, Mapping):
            return cls()
        tts_section = cfg.get("provider_tts_settings")
        merged = dict(cfg)
        if isinstance(tts_section, Mapping):
            merged.update(tts_section)
        return cls.from_mapping(merged)


def _find_mimo_voice_clone(context, scope, *, tool_name=None, voice_name=None, style_prompt=None):
    """Resolve the V1-style MiMo Voice Clone tool bridge without importing it."""
    getter = getattr(context, "get_llm_tool_manager", None)
    if not callable(getter):
        return None
    try:
        manager = getter()
    except Exception:
        return None
    if manager is None:
        return None
    target_tool = str(tool_name or DEFAULT_MIMO_TOOL_NAME).strip() or DEFAULT_MIMO_TOOL_NAME
    tool = None
    for name in ("get_tool", "get_func"):
        method = getattr(manager, name, None)
        if not callable(method):
            continue
        try:
            tool = method(target_tool)
        except Exception:
            tool = None
        if tool is not None:
            break
    if tool is None:
        return None
    plugin = _mimo_plugin_from_handler(getattr(tool, "handler", None))
    if plugin is None:
        return None
    return _MimoVoiceCloneAdapter(
        plugin,
        scope,
        voice_name=voice_name,
        style_prompt=style_prompt,
    )


class _MimoVoiceCloneAdapter:
    """Expose MiMo Voice Clone's public service as a TTS-provider-shaped object."""

    name = "MiMo TTS Voice Clone plugin"
    provider_type = "tts"
    model_name = "mimo-v2.5-tts-voiceclone"

    def __init__(self, plugin, scope, *, voice_name=None, style_prompt=None):
        self.plugin = plugin
        self.scope = scope
        cleaned_voice = str(voice_name or "").strip() if voice_name is not None else ""
        self.voice_name = cleaned_voice or None
        self.style_prompt = str(style_prompt or "").strip()

    def get_model(self):
        return self.model_name

    def _event_user_id(self):
        scope = self.scope
        return str(getattr(scope, "session_id", "") or "").strip()

    def _event_session_id(self):
        scope = self.scope
        kind = "GroupMessage" if getattr(getattr(scope, "kind", None), "value", "") == "group" else "FriendMessage"
        return f"{getattr(scope, 'platform', '')}:{kind}:{getattr(scope, 'session_id', '')}"

    @staticmethod
    def _supported_kwargs(method, values):
        try:
            signature = inspect.signature(method)
        except (TypeError, ValueError):
            return values
        if any(parameter.kind == inspect.Parameter.VAR_KEYWORD
               for parameter in signature.parameters.values()):
            return values
        return {key: value for key, value in values.items() if key in signature.parameters}

    @staticmethod
    async def _await_result(result):
        return await result if inspect.isawaitable(result) else result

    @staticmethod
    def _audio_path_from_result(result):
        if isinstance(result, (list, tuple)):
            result = result[0] if result else ""
        if isinstance(result, os.PathLike):
            return os.fspath(result)
        if isinstance(result, str):
            return result.strip()
        for attribute in ("audio_path", "output_path", "path", "file", "url"):
            value = getattr(result, attribute, "")
            if isinstance(value, os.PathLike):
                return os.fspath(value)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return ""

    async def get_audio(self, text):
        synthesize = getattr(self.plugin, "synthesize_text", None)
        if callable(synthesize):
            payload_kwargs = {
                "voice_name": self.voice_name,
                "context": self.style_prompt,
                "user_id": self._event_user_id(),
                "group_id": self._event_session_id(),
                "split": False,
            }
            if self.style_prompt:
                payload_kwargs["style_prompt"] = self.style_prompt
            kwargs = self._supported_kwargs(synthesize, payload_kwargs)
            result = await self._await_result(synthesize(str(text or ""), **kwargs))
            return self._audio_path_from_result(result)
        compatibility = getattr(self.plugin, "text_to_speech", None)
        if callable(compatibility):
            payload_kwargs = {
                "voice_name": self.voice_name or "",
                "context": self.style_prompt,
                "target_umo": self._event_session_id(),
                "session_id": self._event_session_id(),
            }
            if self.style_prompt:
                payload_kwargs["style_prompt"] = self.style_prompt
            kwargs = self._supported_kwargs(compatibility, payload_kwargs)
            result = await self._await_result(compatibility(str(text or ""), **kwargs))
            return self._audio_path_from_result(result)
        return ""


def tts_provider_catalog(context):
    """Describe loaded TTS providers without exposing credentials."""
    try:
        providers = tuple(context.get_all_tts_providers())
    except Exception:
        return {"state": "unavailable", "providers": []}
    entries = {}
    for provider in providers:
        try:
            metadata = provider.meta()
            identifier = metadata.id
        except Exception:
            continue
        if type(identifier) is not str or not identifier.strip() or len(identifier) > 128:
            continue
        config = getattr(provider, "provider_config", None)
        config = config if isinstance(config, dict) else {}
        item = {"id": identifier.strip()}
        model = config.get("model")
        if not (type(model) is str and model.strip()):
            model = getattr(metadata, "model", None)
        if type(model) is str and model.strip() and len(model.strip()) <= 160:
            item["model"] = model.strip()
        for key in ("fishaudio-tts-character", "character", "voice", "voice_name", "azure_tts_voice",
                    "dashscope_tts_voice", "gemini_tts_voice_name", "elevenlabs-tts-voice-id",
                    "breezeblue-tts-voice-id"):
            value = config.get(key)
            if type(value) is str and value.strip() and len(value) <= 160:
                item["voice"] = value.strip()
                break
        entries[identifier.strip()] = item
    return {"state": "ready", "providers": [entries[key] for key in sorted(entries)]}


def _clone_cache(provider):
    """取（或挂载）原型上的逐轮覆盖克隆缓存，terminate 时据此关闭克隆体会话。"""
    cache = getattr(provider, "_tts_override_clones", None)
    if isinstance(cache, dict):
        return cache
    cache = {}
    setattr(provider, "_tts_override_clones", cache)
    return cache


_MAX_TTS_OVERRIDE_CLONES = 4


def _close_override_clone(clone):
    """关闭一个逐轮覆盖克隆体私有的 HTTP 会话（共享原型会话与在途请求绝不误杀）。"""
    if getattr(clone, "_tts_override_inflight", 0) > 0:
        try:
            setattr(clone, "_tts_override_evicted", True)
        except Exception:
            pass
        return
    owner = getattr(clone, "_shared_client_owner", None)
    client = getattr(clone, "client", None)
    if client is not None and owner is not None and client is getattr(owner, "client", None):
        return
    try:
        setattr(clone, "client", None)
    except Exception:
        pass
    close = getattr(client, "close", None)
    if not callable(close):
        return
    try:
        pending = close()
    except Exception:
        return
    if inspect.isawaitable(pending):
        try:
            asyncio.get_running_loop().create_task(pending)
        except RuntimeError:
            pass


class _OverrideCloneGuard:
    """Reference-count an override clone while an async synthesis call is in flight."""

    def __init__(self, clone, prototype):
        self._clone = clone
        self._active = clone is not None and clone is not prototype

    def __enter__(self):
        if self._active:
            count = int(getattr(self._clone, "_tts_override_inflight", 0) or 0)
            try:
                setattr(self._clone, "_tts_override_inflight", count + 1)
            except Exception:
                self._active = False
        return self._clone

    def __exit__(self, exc_type, exc, tb):
        if not self._active:
            return
        remaining = max(0, int(getattr(self._clone, "_tts_override_inflight", 1) or 1) - 1)
        try:
            setattr(self._clone, "_tts_override_inflight", remaining)
        except Exception:
            return
        if remaining == 0 and getattr(self._clone, "_tts_override_evicted", False):
            try:
                setattr(self._clone, "_tts_override_evicted", False)
            except Exception:
                pass
            _close_override_clone(self._clone)


_DYNAMIC_MODEL_TTS_TYPES = frozenset({
    "openai_tts_api",
    "fishaudio_tts_api",
    "dashscope_tts_api",
    "gemini_tts_api",
    "minimax_tts_api",
})
_FIXED_MODEL_TTS_TYPES = frozenset({
    "edge_tts",
    "azure_tts",
    "gptsovits_tts",
    "volcengine_tts",
    "genshinvoice_top",
    "vits_tts",
    "vits_fast_finetune",
})
_MODEL_HINT_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$")
_FISHAUDIO_REF_ID_RE = re.compile(r"^[a-fA-F0-9]{32}$")
_FENCED_CODE_BLOCK_RE = re.compile(r"```[\s\S]*?```|~~~[\s\S]*?~~~")
_DIRECTIVE_BOUNDARY = r"(?:^|[\s,，。；;（(\[【])"
_EXPLICIT_VOICE_DIRECTIVE_RE = re.compile(
    _DIRECTIVE_BOUNDARY + r"(?:音色|voice|reference_id)\s*[:：=]\s*([^\s，,。；;！？!?）)\]】\"'`]{1,80})",
    re.I,
)
_EXPLICIT_MODEL_DIRECTIVE_RE = re.compile(
    _DIRECTIVE_BOUNDARY + r"(?:模型|model)\s*[:：=]\s*([A-Za-z0-9][A-Za-z0-9._:/-]{0,127})",
    re.I,
)
_EXPLICIT_PROVIDER_DIRECTIVE_RE = re.compile(
    _DIRECTIVE_BOUNDARY + r"(?:tts|provider)\s*[:：=]\s*([A-Za-z0-9][A-Za-z0-9._:/-]{0,127})",
    re.I,
)
_EXPLICIT_SWITCH_CMD_RE = re.compile(
    r"(?:用|使用|换成|切换(?:到|成)?|指定|\buse\b|\bswitch\b)",
    re.I,
)
_EXPLICIT_TTS_CONTEXT_RE = re.compile(r"(?:语音回复|朗读|\btts\b)", re.I)
_ADJACENT_MODEL_DIRECTIVE_RE = re.compile(
    r"(?:^|[\s,，。；;用使用换成切换指定])([A-Za-z0-9][A-Za-z0-9._:/-]{0,63})\s*(?:模型|model\b)",
    re.I,
)
_VOICE_TOKEN_DISALLOWED_RE = re.compile(r"[\s，,。；;！？!?：:\"'`{}\[\]()（）<>]")
_AUTH_FIELD_RE = re.compile(r"""\bauth(?=["']?\s*[:=])""", re.I)
_TRANSIENT_HTTP_STATUS_RE = re.compile(r"(?:状态码|status(?:\s*code)?|http)\s*[:：=]?\s*(429|500|502|503|504)\b", re.I)
_TRANSIENT_TRANSPORT_NAMES = frozenset({
    "TimeoutError",
    "ReadTimeout",
    "ConnectTimeout",
    "WriteTimeout",
    "PoolTimeout",
    "ConnectError",
    "RemoteProtocolError",
    "ReadError",
    "WriteError",
    "NetworkError",
    "ClientConnectorError",
    "ServerDisconnectedError",
    "ClientPayloadError",
    "ConnectionResetError",
    "ConnectionAbortedError",
    "BrokenPipeError",
})
_PRE_SUBMIT_ERRORS = frozenset({
    "ConnectTimeout", "ConnectError", "ClientConnectorError", "ConnectionTimeoutError",
    "ConnectionRefusedError", "PoolTimeout",
})
_FAILOVER_HTTP_STATUSES = frozenset({
    401, 402, 403, 404, 408, 429, 500, 502, 503, 504, 520, 522, 524,
})
_FAILOVER_TRANSPORT_ERRORS = frozenset({
    "ReadTimeout", "WriteTimeout", "RemoteProtocolError", "ReadError",
    "StreamReadIdleTimeoutError", "ServerDisconnectedError", "ClientPayloadError",
})
DEFAULT_CHUNK_RETRY_BACKOFF_SECONDS = 0.5
DEFAULT_TTS_QUOTA_COOLDOWN_SECONDS = 1800.0
TTS_QUOTA_COOLDOWN_BACKOFF_STEPS = (1800.0, 3600.0, 7200.0)
_TTS_QUOTA_EXHAUSTION_RE = re.compile(
    r"(?:insufficient[_\s-]?(?:quota|balance|credit|funds?)|payment\s+required|"
    r"quota[_\s-]?(?:exceeded|exhausted|depleted)|out\s+of\s+credits?|credit\s+balance|"
    r"余额不足|额度不足|额度已用完|欠费)",
    re.IGNORECASE,
)


@dataclass
class _TtsCooldownEntry:
    provider_id: str
    http_status: int | None
    detail: str
    strikes: int
    cooldown_until: float
    cooldown_seconds: float


_TTS_COOLDOWN_LOCK = threading.Lock()
_TTS_PROVIDER_COOLDOWNS: dict[tuple[str, str], _TtsCooldownEntry] = {}


def _tts_provider_cooldown_fingerprint(provider: Any) -> str:
    """Identify one loaded TTS provider instance + credential/endpoint binding."""
    cfg = getattr(provider, "provider_config", None)
    if isinstance(cfg, Mapping):
        endpoint = str(
            cfg.get("api_base")
            or cfg.get("base_url")
            or cfg.get("url")
            or cfg.get("endpoint")
            or ""
        ).strip()
        secret = str(cfg.get("api_key") or cfg.get("key") or cfg.get("token") or "").strip()
        secret_hash = hashlib.sha256(secret.encode("utf-8")).hexdigest()[:12] if secret else ""
        return f"obj:{id(provider)}:{type(provider).__name__}:{endpoint}:{secret_hash}"
    return f"obj:{id(provider)}:{type(provider).__name__}"


def _tts_provider_cooldown_key(provider_id: str, provider: Any) -> tuple[str, str]:
    return (str(provider_id or "default").strip() or "default", _tts_provider_cooldown_fingerprint(provider))


def _is_tts_quota_exhaustion(error: BaseException, *, http_status: int | None = None) -> bool:
    """Detect billing / HTTP 402 quota exhaustion that warrants instant failover cooldown."""
    status = _http_status_code(error) if http_status is None else http_status
    if status == 402:
        return True
    parts = [str(error or "")]
    snippet = getattr(error, "body_snippet", "")
    if isinstance(snippet, str) and snippet and snippet not in parts[0]:
        parts.append(snippet)
    detail = " ".join(p for p in parts if p).strip()
    if not detail:
        return False
    if isinstance(error, TTSUnexpectedContentError) or status in (None, 401, 403, 429):
        return bool(_TTS_QUOTA_EXHAUSTION_RE.search(detail))
    return False


def _mark_tts_provider_cooldown(
    provider_id: str,
    provider: Any,
    *,
    http_status: int | None = None,
    detail: str = "",
    now: float | None = None,
    backoff_steps: tuple[float, ...] = TTS_QUOTA_COOLDOWN_BACKOFF_STEPS,
) -> _TtsCooldownEntry:
    ts = monotonic() if now is None else float(now)
    key = _tts_provider_cooldown_key(provider_id, provider)
    steps = tuple(float(s) for s in backoff_steps if float(s) > 0) or (DEFAULT_TTS_QUOTA_COOLDOWN_SECONDS,)
    with _TTS_COOLDOWN_LOCK:
        prev = _TTS_PROVIDER_COOLDOWNS.get(key)
        strikes = (prev.strikes + 1) if prev is not None else 1
        duration = steps[min(strikes - 1, len(steps) - 1)]
        entry = _TtsCooldownEntry(
            provider_id=key[0],
            http_status=http_status,
            detail=detail,
            strikes=strikes,
            cooldown_until=ts + duration,
            cooldown_seconds=duration,
        )
        _TTS_PROVIDER_COOLDOWNS[key] = entry
        return entry


def _active_tts_provider_cooldown(
    provider_id: str,
    provider: Any,
    *,
    now: float | None = None,
) -> tuple[float, _TtsCooldownEntry] | None:
    ts = monotonic() if now is None else float(now)
    key = _tts_provider_cooldown_key(provider_id, provider)
    with _TTS_COOLDOWN_LOCK:
        entry = _TTS_PROVIDER_COOLDOWNS.get(key)
        if entry is None:
            return None
        remaining = entry.cooldown_until - ts
        if remaining <= 0:
            _TTS_PROVIDER_COOLDOWNS.pop(key, None)
            return None
        return remaining, entry


def _clear_tts_provider_cooldown(provider_id: str, provider: Any) -> None:
    key = _tts_provider_cooldown_key(provider_id, provider)
    with _TTS_COOLDOWN_LOCK:
        _TTS_PROVIDER_COOLDOWNS.pop(key, None)


def reset_tts_provider_cooldowns(provider_id: str | None = None) -> int:
    """Clear active TTS provider quota cooldowns (all or for one provider_id)."""
    with _TTS_COOLDOWN_LOCK:
        if provider_id is None:
            count = len(_TTS_PROVIDER_COOLDOWNS)
            _TTS_PROVIDER_COOLDOWNS.clear()
            return count
        target = str(provider_id or "").strip()
        keys = [k for k in _TTS_PROVIDER_COOLDOWNS if k[0] == target]
        for k in keys:
            _TTS_PROVIDER_COOLDOWNS.pop(k, None)
        return len(keys)


def get_tts_provider_cooldown_status(
    provider_id: str | None = None,
    *,
    now: float | None = None,
) -> dict[str, dict[str, Any]]:
    """Return active secret-free TTS provider cooldown snapshots."""
    ts = monotonic() if now is None else float(now)
    result: dict[str, dict[str, Any]] = {}
    with _TTS_COOLDOWN_LOCK:
        expired = [k for k, v in _TTS_PROVIDER_COOLDOWNS.items() if v.cooldown_until <= ts]
        for k in expired:
            _TTS_PROVIDER_COOLDOWNS.pop(k, None)
        for key, entry in _TTS_PROVIDER_COOLDOWNS.items():
            if provider_id is not None and key[0] != str(provider_id).strip():
                continue
            remaining = max(0.0, entry.cooldown_until - ts)
            result[key[0]] = {
                "provider_id": key[0],
                "http_status": entry.http_status,
                "strikes": entry.strikes,
                "cooldown_remaining_seconds": round(remaining, 1),
                "cooldown_seconds": entry.cooldown_seconds,
                "detail": entry.detail,
            }
    return result


def _is_valid_voice_override_token(voice: Any) -> bool:
    """Validate that a voice/character override is a clean token, never casual prose."""
    if not isinstance(voice, str):
        return False
    cleaned = voice.strip()
    if not cleaned or _VOICE_TOKEN_DISALLOWED_RE.search(cleaned):
        return False
    if _FISHAUDIO_REF_ID_RE.fullmatch(cleaned):
        return True
    if cleaned.isascii():
        return len(cleaned) <= 64
    return len(cleaned) <= 32


def _sanitize_tts_error_detail(error: BaseException | str, *, max_len: int = 160) -> str:
    """Produce a compact single-line redacted error description for TTS telemetry."""
    raw = " ".join(str(error or "").split())
    if not raw:
        return ""
    redacted = redact_secret_text(
        _AUTH_FIELD_RE.sub("authorization", raw), placeholder="<REDACTED>", redact_urls=True,
    ).replace("[URL]", "<REDACTED_URL>")
    if len(redacted) > max_len:
        return redacted[: max_len - 3] + "..."
    return redacted


def _http_status_code(error: BaseException) -> int | None:
    """Extract an integer HTTP status code from typed SDK/HTTP errors when present."""
    raw = getattr(error, "status_code", None)
    if raw is None:
        raw = getattr(error, "status", None)
    if raw is None:
        response = getattr(error, "response", None)
        if response is not None:
            raw = getattr(response, "status_code", None)
            if raw is None:
                raw = getattr(response, "status", None)
    try:
        return int(raw) if raw is not None and not isinstance(raw, bool) else None
    except (TypeError, ValueError):
        return None


def _can_retry_connection(error):
    """A timeout while reading, a broken stream or HTTP error is not a safe same-provider retry."""
    submitted = getattr(error, "submitted", None)
    if (submitted is True or getattr(error, "may_be_billed", False)
            or getattr(error, "retry_count", 0) or getattr(error, "response", None) is not None):
        return False
    if _http_status_code(error) is not None:
        return False
    return (type(error).__name__ in _PRE_SUBMIT_ERRORS
            or (submitted is False and isinstance(error, (TimeoutError, ConnectionError))))


def _can_failover_provider(error: BaseException, *, http_status: int | None = None) -> bool:
    """Whether a failed provider may cleanly fail over to the NEXT different backup provider.

    Decoupled from same-provider retry: explicit non-2xx upstream HTTP rejections
    (e.g. 401/402/403/404/408/429/5xx/520/522/524), HTTP 200 relay non-audio JSON errors,
    and transport/timeout failures should move to a different configured backup provider
    rather than starving the entire failover chain, while local/business errors
    (e.g. ValueError, JSONDecodeError, disk I/O) must not blindly fail over.
    """
    if _can_retry_connection(error):
        return True
    if isinstance(error, TTSUnexpectedContentError):
        return True
    status = _http_status_code(error) if http_status is None else http_status
    if status in _FAILOVER_HTTP_STATUSES:
        return True
    if getattr(error, "may_be_billed", False):
        return False
    return isinstance(error, (TimeoutError, ConnectionError)) or type(error).__name__ in _FAILOVER_TRANSPORT_ERRORS


def _is_transient_tts_error(error: BaseException) -> bool:
    """Classify transient network/5xx/429 TTS errors eligible for 1x same-provider retry."""
    if isinstance(error, (VoiceAudioTooLargeError, asyncio.CancelledError)):
        return False
    if isinstance(error, S3ProHTTPError):
        return error.status_code in {429, 500, 502, 503, 504}
    if isinstance(error, (TimeoutError, asyncio.TimeoutError, ConnectionError)):
        return True
    if type(error).__name__ in _TRANSIENT_TRANSPORT_NAMES:
        return True
    detail = str(error or "")
    if _TRANSIENT_HTTP_STATUS_RE.search(detail):
        return True
    lowered = detail.casefold()
    if any(tok in lowered for tok in ("timed out", "timeout", "connection reset", "temporarily unavailable", "bad gateway", "service unavailable", "rate limit")):
        return True
    return False


def _tts_provider_allows_model_override(config, model):
    """Only allow dynamic model_hint overrides on TTS providers that declare/support them."""
    if not isinstance(config, dict) or not isinstance(model, str):
        return False
    cleaned = model.strip()
    if not cleaned or _MODEL_HINT_PATTERN.fullmatch(cleaned) is None:
        return False
    if config.get("allow_model_override") is False:
        return False
    supported = config.get("supported_models")
    if isinstance(supported, (list, tuple)) and supported:
        allowed = {str(item).strip() for item in supported if isinstance(item, str) and item.strip()}
        if allowed and cleaned not in allowed:
            return False
    provider_type = str(config.get("type") or config.get("provider_type") or "").strip().casefold()
    if provider_type in _FIXED_MODEL_TTS_TYPES and config.get("allow_model_override") is not True:
        return False
    if provider_type in _DYNAMIC_MODEL_TTS_TYPES or config.get("allow_model_override") is True:
        return True
    return "model" in config


def _provider_with_overrides(
    provider,
    model="",
    voice="",
    instructions="",
    extra_config=None,
    *,
    explicit_voice: bool = False,
):
    """Clone one loaded provider with per-turn model/voice/instruction/extra fields when supported.

    ``instructions`` is Breeze-only: the provider reads that field once at
    construction and again on every request, so a per-turn note rides the cloned
    provider's config instead of editing the shared instance. The static
    「表演指令」field is gone from the UI, so the per-turn note is the only writer
    of that key (stripped, capped at 1000 chars).

    长连接与单次覆盖参数彻底解耦：Breeze 克隆体共享原型 ``ClientSession`` 与本地
    能力探测缓存，不随每轮 ``<pc_instr>`` 反复新建/销毁会话；其他私有会话克隆体由
    ``_OverrideCloneGuard`` 引用计数保护，淘汰时若有在途合成则延迟至调用结束后关闭，
    杜绝并发请求触发 ``Session is closed``。
    """
    note = str(instructions or "").strip()[:MAX_PC_INSTRUCTION_CHARS]
    cleaned_extra = tuple(
        (str(k).strip(), str(v).strip())
        for k, v in (extra_config.items() if isinstance(extra_config, Mapping) else ())
        if str(k).strip() and str(v).strip()
    )
    if not model and not voice and not note and not cleaned_extra:
        return provider
    config = getattr(provider, "provider_config", None)
    settings = getattr(provider, "provider_settings", None)
    if not isinstance(config, dict):
        return provider
    candidate = dict(config)
    breeze = bool(note) and is_breeze(candidate.get("type"))
    applied = False
    applied_model = ""
    applied_voice = ""
    if model:
        if _tts_provider_allows_model_override(candidate, model):
            applied_model = model.strip()
            candidate["model"] = applied_model
            applied = True
        else:
            logger.warning(
                "[CompanionV2] 当前 TTS Provider 不支持动态切换模型，已忽略模型覆写 "
                "type=%s provider_type=%s model_hint=%s",
                type(provider).__name__,
                str(candidate.get("type") or candidate.get("provider_type") or "unknown"),
                str(model).strip()[:64],
            )
    if voice:
        cleaned_voice = str(voice).strip()
        if not _is_valid_voice_override_token(cleaned_voice):
            logger.warning(
                "[CompanionV2] 忽略非法语音音色覆写 token type=%s voice_override=%s",
                type(provider).__name__,
                cleaned_voice[:40],
            )
        else:
            keys = [key for key in candidate if key.endswith("-voice") or key.endswith("_voice")
                    or key in ("voice", "voice_name", "character")]
            fish_key = "fishaudio-tts-character"
            if fish_key in candidate or any("fishaudio" in key.lower() for key in candidate):
                existing_ref = str(candidate.get("fishaudio-tts-reference-id") or "").strip()
                has_valid_ref = bool(_FISHAUDIO_REF_ID_RE.fullmatch(existing_ref))
                if _FISHAUDIO_REF_ID_RE.fullmatch(cleaned_voice):
                    candidate["fishaudio-tts-reference-id"] = cleaned_voice
                    if fish_key in candidate:
                        candidate[fish_key] = ""
                    applied_voice = cleaned_voice
                    applied = True
                elif has_valid_ref and not explicit_voice:
                    logger.warning(
                        "[CompanionV2] 保护已配置的 Fish Audio reference_id，忽略非显式音色覆写 "
                        "type=%s voice_override=%s",
                        type(provider).__name__,
                        cleaned_voice[:40],
                    )
                else:
                    candidate[fish_key] = cleaned_voice
                    if "fishaudio-tts-reference-id" in candidate:
                        candidate["fishaudio-tts-reference-id"] = ""
                    applied_voice = cleaned_voice
                    applied = True
            elif "reference_id" in candidate:
                candidate["reference_id"] = cleaned_voice
                applied_voice = cleaned_voice
                applied = True
            elif keys:
                candidate[keys[0]] = cleaned_voice
                applied_voice = cleaned_voice
                applied = True
            elif not breeze and not applied and not cleaned_extra:
                return provider
    if breeze:
        # The field is one string per request: this turn's <pc_instr> note is its
        # whole content (any legacy static value in the config is ignored).
        candidate["breezeblue-tts-instructions"] = note
        applied = True
    if cleaned_extra:
        for extra_key, extra_val in cleaned_extra:
            candidate[extra_key] = extra_val
        applied = True
    if not applied:
        return provider
    if candidate == config:
        # 覆盖值与原配置一致，无需克隆（克隆体只会白白占一个 HTTP 会话）。
        return provider
    clones = _clone_cache(provider)
    key = (applied_model, applied_voice, note if breeze else "", cleaned_extra)
    cached = clones.get(key)
    if cached is not None:
        # Refresh LRU order on cache hit.
        clones.pop(key, None)
        clones[key] = cached
        return cached
    try:
        clone = type(provider)(candidate, dict(settings) if isinstance(settings, dict) else {})
    except Exception:
        logger.warning("[CompanionV2] TTS per-turn provider override unavailable type=%s",
                       type(provider).__name__)
        return provider
    if breeze or is_breeze(candidate.get("type")):
        try:
            setattr(clone, "_shared_client_owner", provider)
        except Exception:
            pass
    clones[key] = clone
    while len(clones) > _MAX_TTS_OVERRIDE_CLONES:
        _close_override_clone(clones.pop(next(iter(clones))))
    return clone


def _replay_note_for_payload(text, instructions=""):
    """Return an (instructions, spoken_text) pair for one replay.

    One turn can be synthesized segment by segment while its pc_instr note
    lives in a single segment.  When the caller already lifted the whole
    turn's note, that note wins and is broadcast to every segment; otherwise
    this segment's own note is used.  Either way the tags are never spoken and
    the note is capped by the one shared limit.
    """
    if isinstance(instructions, str) and instructions.strip():
        note = instructions.strip()[:MAX_PC_INSTRUCTION_CHARS]
    else:
        note = "\n".join(extract_pc_instructions(text))[:MAX_PC_INSTRUCTION_CHARS]
    if contains_pc_instruction(text):
        # 说明独占的那一行一起消失：送引擎的文本与「没写说明」逐字节一致。
        text = strip_turn_instructions(text)
    return note, text


def _voice_alias_compact(value):
    return re.sub(r"[^a-z0-9.]+", "", str(value or "").casefold())


def _voice_aliases(value):
    compact = _voice_alias_compact(value)
    if not compact:
        return set()
    aliases = {compact}
    no_pro = compact.replace("pro", "")
    aliases.add(no_pro)
    if no_pro.startswith("s") and len(no_pro) > 1:
        aliases.add(no_pro[1:])
    if compact.startswith("s") and len(compact) > 1:
        aliases.add(compact[1:])
    return {alias for alias in aliases if len(alias) >= 3}


def admin_voice_override(policy, text, catalog):
    """Apply an explicit core-admin TTS directive to one turn without matching casual prose."""
    if not isinstance(text, str) or not isinstance(catalog, dict):
        return None
    prose = _FENCED_CODE_BLOCK_RE.sub(" ", text).strip()
    if not prose:
        return None
    if re.search(r"(?:不要|别|取消|停止|不用|avoid|don't|do not).{0,18}(?:语音|朗读|音色|声音|tts|voice|speak|read)", prose, re.I):
        return None

    explicit_voice_match = _EXPLICIT_VOICE_DIRECTIVE_RE.search(prose)
    explicit_model_match = _EXPLICIT_MODEL_DIRECTIVE_RE.search(prose)
    explicit_provider_match = _EXPLICIT_PROVIDER_DIRECTIVE_RE.search(prose)

    voice_hint = explicit_voice_match.group(1).strip() if explicit_voice_match else ""
    if voice_hint and not _is_valid_voice_override_token(voice_hint):
        voice_hint = ""
    model_hint = explicit_model_match.group(1).strip() if explicit_model_match else ""
    provider_hint = explicit_provider_match.group(1).strip() if explicit_provider_match else ""

    has_explicit_switch_tts = bool(
        _EXPLICIT_SWITCH_CMD_RE.search(prose) and _EXPLICIT_TTS_CONTEXT_RE.search(prose)
    )

    selected = None
    selected_length = 0
    if provider_hint or has_explicit_switch_tts:
        search_compact = _voice_alias_compact(provider_hint or prose)
        for item in catalog.get("providers") or []:
            if not isinstance(item, dict) or not isinstance(item.get("id"), str):
                continue
            aliases = set()
            for value in (item.get("id"), item.get("model"), item.get("voice"),
                          item.get("provider_type"), item.get("label")):
                aliases.update(_voice_aliases(value))
            for alias in aliases:
                if len(alias) > selected_length and alias in search_compact:
                    selected, selected_length = item, len(alias)
    if selected is None and not model_hint and has_explicit_switch_tts:
        adj_model_match = _ADJACENT_MODEL_DIRECTIVE_RE.search(prose)
        if adj_model_match:
            model_hint = adj_model_match.group(1).strip()

    if selected is None and not model_hint and not voice_hint:
        return None

    base = policy if isinstance(policy, VoiceReplyPolicy) else VoiceReplyPolicy()
    if selected is None and model_hint:
        if _MODEL_HINT_PATTERN.fullmatch(model_hint) is None:
            model_hint = ""
        else:
            saved_id = base.provider_chain_for_language()[0] if base.provider_chain_for_language() else ""
            saved_entry = next(
                (item for item in (catalog.get("providers") or [])
                 if isinstance(item, dict) and item.get("id") == saved_id),
                None,
            )
            if saved_entry is not None:
                entry_type = str(saved_entry.get("provider_type") or "").strip().casefold()
                if (saved_entry.get("allow_model_override") is False
                        or (entry_type in _FIXED_MODEL_TTS_TYPES
                            and saved_entry.get("allow_model_override") is not True)):
                    model_hint = ""
            if not model_hint and not voice_hint:
                return None
    language = requested_voice_language(prose)
    if not language:
        language_names = {
            "ja": r"(?:日语|日語|日文|日本语|日本語|japanese)",
            "en": r"(?:英语|英語|英文|english)",
            "zh": r"(?:中文|汉语|漢語|普通话|国语|國語|chinese)",
        }
        for code, names in language_names.items():
            if re.search(rf"(?:用|以|换成|切换(?:到|成)?)\s*(?:{names})", prose, re.I):
                language = code
                break
    forced = replace(base, language=language or base.language,
        trigger_mode="always", probability=1.0, private_probability=-1.0,
        group_probability=-1.0, cooldown_seconds=0,
        private_cooldown_seconds=-1, group_cooldown_seconds=-1)
    effective_voice = voice_hint if (selected is None or explicit_voice_match is not None) else ""
    result = with_voice_override(forced,
        provider_id=selected.get("id", "") if selected else "",
        model=model_hint if selected is None else "",
        voice=effective_voice)
    if effective_voice and explicit_voice_match is not None:
        object.__setattr__(result, "_voice_override_explicit", True)
    return result


def _finalize_streamed_wav(audio):
    """Replace a streaming WAV's placeholder lengths with received lengths."""
    if len(audio) < 12 or audio[:4] != b"RIFF" or audio[8:12] != b"WAVE":
        return audio
    riff_size = struct.unpack_from("<I", audio, 4)[0]
    cursor = 12
    while cursor + 8 <= len(audio):
        size = struct.unpack_from("<I", audio, cursor + 4)[0]
        if (audio[cursor:cursor + 4] == b"data" and size in {0xFFFFFF00, 0xFFFFFFFF}
                and riff_size > len(audio) - 8):
            finalized = bytearray(audio)
            struct.pack_into("<I", finalized, 4, len(audio) - 8)
            struct.pack_into("<I", finalized, cursor + 4, len(audio) - cursor - 8)
            return bytes(finalized)
        cursor += 8 + size + (size & 1)
    return audio


def _is_wav(audio):
    return len(audio) >= 12 and audio[:4] == b"RIFF" and audio[8:12] == b"WAVE"


def _is_mp3(audio):
    return (len(audio) >= 3 and audio[:3] == b"ID3") or (
        len(audio) >= 2 and audio[0] == 0xFF and (audio[1] & 0xE0) == 0xE0
    )


def _shape_is_neutral(shape) -> bool:
    try:
        return bool(getattr(shape, "is_neutral", False))
    except Exception:
        return True


_EXT_CUES = {
    "soft_breath": "[soft breath]", "breathy": "[breathy]", "shaky_breath": "[shaky breath]",
    "breathing": "[breathing]", "gasp": "[gasp]", "panting": "[panting]", "pause": "[pause]",
}


def _apply_extension_cues(text, cues):
    """Place at most two Drama 3 cues at safe Chinese sentence boundaries."""
    if not cues:
        return text
    import re
    bounds = [m.end() for m in re.finditer("……|。|！|？", text)]
    out, pos, added = "", 0, 0
    for end in bounds:
        if added >= len(cues):
            break
        out += text[pos:end] + _EXT_CUES.get(cues[added], "")
        pos = end
        added += 1
    out += text[pos:]
    lead = _EXT_CUES.get(cues[added], "") if added < len(cues) else ""
    return lead + out


def _provider_type(provider):
    """Read a provider's type without assuming the kernel class layout."""
    config = getattr(provider, "provider_config", None)
    if isinstance(config, dict) and config.get("type"):
        return config.get("type")
    return getattr(provider, "provider_type", "")


def _prosody_family_for(provider_type, model):
    from .fish_audio import fish_model_family, _is_index_tts
    if is_breeze(provider_type) or provider_type == 'breezeblue_tts':
        return 'breeze'
    if provider_type == 'fishaudio_tts_api':
        return fish_model_family(model) or 'native'
    return 'native' if _is_index_tts(provider_type, model) else 'plain'


def _prosody_model_family(provider):
    return _prosody_family_for(_provider_type(provider), provider_model_name(provider))


def _plain_payload(text):
    return render_cues_for('plain', text)


def render_cues_for(family, text, model=''):
    from .fish_audio import (_BRACKET_TO_S1_CUE, _PAREN_TO_S2_CUE, _PAREN_CUE_RE)
    from companion_v2.conversation.voice_markup import BREEZE_BODY_CUES
    from companion_v2.conversation.voice_prosody import direction_emotion, _LITERAL
    if family in ('native', 'breeze'):
        return text
    if family in ('s3_pro', 'drama_3'):
        return normalize_fish_emotion_cues(text, model or family.replace('_', '-'))
    def bracket(m):
        key = m[1].strip().casefold()
        mood = direction_emotion(key)
        if family == 'plain':
            if mood or key in _BRACKET_TO_S1_CUE or key in _PAREN_TO_S2_CUE or key in BREEZE_BODY_CUES:
                return ''
        elif mood and key not in _BRACKET_TO_S1_CUE:
            return '[' + {'hurt':'sad', 'playful':'happy', 'gentle':'soft'}.get(mood, mood) + ']'
        return m[0]

    def clean(run):
        run = re.sub(r'<\s*/?\s*(?:soft|whisper|slow|fast|stress|emphasis|forceful|pause|breath)\s*/?>', '', run, flags=re.I)
        run = re.sub(r'(?<!\[)[\[［]([^\[\]［］\r\n]{1,64})[\]］](?!\]|\s*\()', bracket, run)
        if family == 'plain':
            return _PAREN_CUE_RE.sub(lambda m: '' if ' '.join(m[1].lower().split()) in _PAREN_TO_S2_CUE else m[0], run)
        return normalize_fish_emotion_cues(run, model or ('s2-pro' if family == 's2' else family))

    parts, start = [], 0
    for literal in _LITERAL.finditer(text):
        parts.extend((clean(text[start:literal.start()]), literal[0]))
        start = literal.end()
    return ''.join(parts) + clean(text[start:])


def _audio_format_label(audio):
    if _is_wav(audio):
        return "wav"
    if _is_mp3(audio):
        return "mp3"
    if audio[:4] == b"OggS":
        return "ogg"
    if audio[:4] == b"fLaC":
        return "flac"
    return "unknown"


def _wav_duration_seconds(audio):
    if not _is_wav(audio):
        return None
    try:
        with wave.open(io.BytesIO(audio), "rb") as wav:
            rate = wav.getframerate()
            return wav.getnframes() / rate if rate > 0 else None
    except Exception:
        return None


def _nearest_mp3_rate(rate):
    if rate in _MP3_SAMPLE_RATES:
        return rate
    return min(_MP3_SAMPLE_RATES, key=lambda candidate: abs(candidate - rate))


def _compress_wav_to_mp3_pyav(audio, bitrate):
    import av

    in_buffer = io.BytesIO(audio)
    out_buffer = io.BytesIO()
    in_container = av.open(in_buffer, mode="r")
    try:
        audio_streams = getattr(in_container.streams, "audio", ())
        if not audio_streams:
            return None
        in_stream = audio_streams[0]
        target_rate = _nearest_mp3_rate(int(getattr(in_stream, "rate", 44100) or 44100))
        channels = int(getattr(in_stream, "channels", 1) or 1)
        layout = "stereo" if channels >= 2 else "mono"
        out_container = av.open(out_buffer, mode="w", format="mp3")
        try:
            out_stream = out_container.add_stream("libmp3lame", rate=target_rate, layout=layout)
            out_stream.bit_rate = int(bitrate)
            resampler = av.AudioResampler(format=out_stream.format.name, layout=layout, rate=out_stream.rate)
            for frame in in_container.decode(audio=0):
                for resampled in resampler.resample(frame):
                    for packet in out_stream.encode(resampled):
                        out_container.mux(packet)
            for resampled in resampler.resample(None):
                for packet in out_stream.encode(resampled):
                    out_container.mux(packet)
            for packet in out_stream.encode(None):
                out_container.mux(packet)
        finally:
            out_container.close()
    finally:
        in_container.close()
    encoded = out_buffer.getvalue()
    return encoded if encoded else None


def _compress_wav_to_mp3_ffmpeg(audio, bitrate):
    from .subprocess_kit import resolve_media_binary, run_managed_subprocess_sync

    ffmpeg = resolve_media_binary("ffmpeg")
    if not ffmpeg:
        return None
    result = run_managed_subprocess_sync(
        [
            ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error",
            "-f", "wav", "-i", "pipe:0",
            "-codec:a", "libmp3lame", "-b:a", f"{int(bitrate) // 1000}k",
            "-f", "mp3", "pipe:1",
        ],
        timeout=60.0,
        input_bytes=audio,
        host_job_attacher=attach_process_to_host_job,
    )
    if result.returncode != 0:
        raise subprocess.CalledProcessError(result.returncode, [ffmpeg], output=result.stdout, stderr=result.stderr)
    return result.stdout if result.stdout else None


def _compress_wav_to_mp3(audio, bitrate=128_000):
    """Compress WAV bytes to MP3 (prefer PyAV libmp3lame, fallback to ffmpeg CLI)."""
    try:
        encoded = _compress_wav_to_mp3_pyav(audio, bitrate)
        if encoded:
            return encoded, "pyav"
    except Exception as error:
        logger.debug("[CompanionV2] PyAV WAV->MP3 压缩失败，准备回退 ffmpeg error_type=%s",
                     type(error).__name__)
    try:
        encoded = _compress_wav_to_mp3_ffmpeg(audio, bitrate)
        if encoded:
            return encoded, "ffmpeg"
    except Exception as error:
        logger.warning("[CompanionV2] ffmpeg WAV->MP3 压缩失败 error_type=%s", type(error).__name__)
    return None, ""


def _prepare_audio_bytes(audio, *, max_bytes=None, compress_threshold=None):
    """Finalize streamed WAV headers, auto-compress large WAVs to MP3, and enforce payload limits."""
    max_bytes = MAX_VOICE_BYTES if max_bytes is None else max_bytes
    compress_threshold = WAV_COMPRESS_THRESHOLD_BYTES if compress_threshold is None else compress_threshold
    audio = _finalize_streamed_wav(audio)
    fmt = _audio_format_label(audio)
    duration = _wav_duration_seconds(audio) if fmt == "wav" else None
    if fmt == "unknown":
        # 宿主只认 wav/mp3/ogg/flac；未知格式不查时长、不压缩，发出去可能不可播。
        logger.warning(
            "[CompanionV2] 语音输出格式无法识别，按未知格式原样发送 actual_bytes=%d",
            len(audio))
    if fmt == "wav" and len(audio) > compress_threshold:
        raw_bytes = len(audio)
        smallest = None
        for bitrate in MP3_ADAPTIVE_BITRATES:
            encoded, backend = _compress_wav_to_mp3(audio, bitrate=bitrate)
            if not encoded:
                break
            if smallest is None or len(encoded) < len(smallest):
                smallest = encoded
            if len(encoded) <= max_bytes:
                logger.info(
                    "[CompanionV2] 语音 WAV 已自动压缩为 MP3 backend=%s raw_bytes=%d encoded_bytes=%d "
                    "bitrate=%dkbps duration=%s",
                    backend, raw_bytes, len(encoded), bitrate // 1000,
                    f"{duration:.1f}s" if duration is not None else "unknown",
                )
                return encoded
        if smallest is not None and len(smallest) > max_bytes:
            logger.warning(
                "[CompanionV2] 语音压缩后仍超过安全体积上限 actual_bytes=%d raw_bytes=%d max_bytes=%d "
                "format=mp3 duration=%s",
                len(smallest), raw_bytes, max_bytes,
                f"{duration:.1f}s" if duration is not None else "unknown",
            )
            raise VoiceAudioTooLargeError(
                len(smallest), max_bytes, duration_seconds=duration,
                audio_format="mp3", detail=f"raw_wav_bytes={raw_bytes}",
            )
        if raw_bytes <= max_bytes:
            return audio
        logger.warning(
            "[CompanionV2] 语音 WAV 超过安全体积上限且无法压缩 actual_bytes=%d max_bytes=%d "
            "format=wav duration=%s",
            raw_bytes, max_bytes, f"{duration:.1f}s" if duration is not None else "unknown",
        )
        raise VoiceAudioTooLargeError(
            raw_bytes, max_bytes, duration_seconds=duration,
            audio_format="wav", detail="compression_unavailable",
        )
    if len(audio) > max_bytes:
        logger.warning(
            "[CompanionV2] 语音音频超过安全体积上限 actual_bytes=%d max_bytes=%d format=%s duration=%s",
            len(audio), max_bytes, fmt, f"{duration:.1f}s" if duration is not None else "unknown",
        )
        raise VoiceAudioTooLargeError(
            len(audio), max_bytes, duration_seconds=duration, audio_format=fmt,
        )
    return audio


_ONE_SHOT_TTS_TEMP_PREFIXES = ("fishaudio_tts_api_", "breeze_tts_")


def _is_one_shot_tts_temp_file(path: Path, temp_root: Path) -> bool:
    """Return True only for disposable per-call TTS outputs inside AstrBot's temp dir."""
    if path.parent != temp_root:
        return False
    name = path.name.lower()
    return any(name.startswith(prefix) for prefix in _ONE_SHOT_TTS_TEMP_PREFIXES)


def _read_audio(path_value, *, allow_data=False):
    if not isinstance(path_value, (str, Path)) or not str(path_value):
        return None
    path = Path(path_value).resolve(strict=True)
    temp_root = Path(get_astrbot_temp_path()).resolve()
    roots = [temp_root]
    if allow_data:
        roots.append(Path(get_astrbot_data_path()).resolve())
    if not any(path.is_relative_to(root) for root in roots) or not path.is_file():
        return None
    cleanup_temp = _is_one_shot_tts_temp_file(path, temp_root)
    try:
        with path.open("rb") as stream:
            audio = stream.read(MAX_RAW_AUDIO_BYTES + 1)
        if not audio:
            return None
        if len(audio) > MAX_RAW_AUDIO_BYTES:
            logger.warning(
                "[CompanionV2] 语音原始文件超过读取上限 actual_bytes=>%d max_raw_bytes=%d path=%s",
                MAX_RAW_AUDIO_BYTES, MAX_RAW_AUDIO_BYTES, path.name,
            )
            raise VoiceAudioTooLargeError(
                len(audio), MAX_RAW_AUDIO_BYTES, audio_format=_audio_format_label(audio),
                detail="raw_file_exceeds_read_limit",
            )
        return _prepare_audio_bytes(audio)
    finally:
        if cleanup_temp:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                logger.debug("[CompanionV2] 清理一次性 TTS 临时文件失败 path=%s", path.name, exc_info=True)


async def _s3_pro_audio(provider, text, *, model, read_idle_timeout=DEFAULT_STREAM_READ_IDLE_TIMEOUT_SECONDS):
    normalized = normalize_fish_emotion_cues(text.strip(), model)
    speech = prepare_s3_pro_speech(normalized)
    if not speech:
        return None
    audio = await synthesize_s3_pro(
        provider,
        speech,
        model=model,
        language=getattr(text, "lang", ""),
        max_bytes=MAX_RAW_AUDIO_BYTES,
        read_idle_timeout=read_idle_timeout,
    )
    if len(audio) > MAX_RAW_AUDIO_BYTES:
        raise VoiceAudioTooLargeError(len(audio), MAX_RAW_AUDIO_BYTES, audio_format="wav",
                                     detail="raw_audio_exceeds_read_limit")
    audio = _finalize_streamed_wav(audio)
    if not _wav_duration_seconds(audio):
        return None
    return await asyncio.to_thread(_prepare_audio_bytes, audio)


def _supports_direct_fishaudio_stream(provider) -> bool:
    """Return True when ``provider`` is a live streaming FishAudio API provider without a mocked get_audio."""
    if not fish_provider_model(provider):
        return False
    if not callable(getattr(provider, "_generate_request", None)):
        return False
    api_base = getattr(provider, "api_base", "")
    if not isinstance(api_base, str) or not api_base.startswith(("http://", "https://")):
        return False
    if not isinstance(getattr(provider, "headers", None), Mapping):
        return False
    if "get_audio" in getattr(provider, "__dict__", {}):
        return False
    if getattr(provider, "_companion_stream_direct", False):
        return True
    return type(provider).__name__ == "ProviderFishAudioTTSAPI"


async def _fishaudio_stream_audio(
    provider,
    text,
    *,
    read_idle_timeout=DEFAULT_STREAM_READ_IDLE_TIMEOUT_SECONDS,
    total_timeout=None,
):
    spoken = text.strip()
    if not spoken:
        return None
    audio = await synthesize_fishaudio_stream(
        provider,
        spoken,
        max_bytes=MAX_RAW_AUDIO_BYTES,
        read_idle_timeout=read_idle_timeout,
        total_timeout=total_timeout,
    )
    if not audio:
        return None
    if len(audio) > MAX_RAW_AUDIO_BYTES:
        raise VoiceAudioTooLargeError(
            len(audio),
            MAX_RAW_AUDIO_BYTES,
            audio_format=_audio_format_label(audio),
            detail="raw_audio_exceeds_read_limit",
        )
    return await asyncio.to_thread(_prepare_audio_bytes, audio)


def _configured_tts_provider(context, provider_id):
    candidate_ids = parse_tts_provider_chain(provider_id)
    if not candidate_ids:
        return None
    tts_providers = None
    allow_getter_fallback = None
    getter = getattr(context, "get_provider_by_id", None)
    for pid in candidate_ids:
        live = get_live_provider(context, pid, kind="tts")
        if live is not None:
            return live
        if tts_providers is None:
            tts_providers = list_live_tts_providers(context)
            # Only fall back to get_provider_by_id when an anonymous mock provider (without
            # meta/provider_config id) exists in the live TTS list, avoiding Core WARN spam.
            allow_getter_fallback = bool(tts_providers) and not all(
                provider_id_of(item) for item in tts_providers
            )
        if allow_getter_fallback and callable(getter):
            provider = getter(pid)
            if provider is not None and provider in tts_providers:
                return provider
    return None


async def _session_tts_provider(context, umo):
    getter = getattr(context, "get_using_tts_provider_async", None)
    if callable(getter):
        provider = await getter(umo)
    else:
        sync_getter = getattr(context, "get_using_tts_provider", None)
        provider = sync_getter(umo) if callable(sync_getter) else None
    if provider is None:
        return None
    if callable(getattr(context, "get_all_tts_providers", None)):
        tts_providers = list_live_tts_providers(context)
        if provider not in tts_providers:
            return None
    return provider


def singsing_config_origin(event):
    """AstrBot 4.29.4 selects the profile before applying session isolation."""
    umo = event.unified_msg_origin
    if not event.get_extra("_session_isolated", False):
        return umo
    original_id = getattr(getattr(event, "message_obj", None), "session_id", "")
    parts = umo.split(":", 2)
    if len(parts) != 3 or not isinstance(original_id, str) or not original_id:
        return ""
    return ":".join((*parts[:2], original_id))


async def _singsing_session_enabled(context, umo, config_umo):
    from .astrbot_compat import SessionOverridesCompat

    if not umo or not config_umo:
        return False
    settings = context.get_config(config_umo).get("provider_tts_settings", {})
    probability = settings.get("trigger_probability", 1)
    try:
        auto_tts_disabled = type(probability) is not bool and float(probability) == 0
    except (TypeError, ValueError, OverflowError):
        auto_tts_disabled = False
    return (settings.get("enable") is True and auto_tts_disabled
            and await SessionOverridesCompat.is_tts_enabled(umo, context=context) is True)


async def singsing_route_available(context, umo, provider_id, *, config_umo=None):
    async def check():
        if not await _singsing_session_enabled(context, umo, umo if config_umo is None else config_umo):
            return False
        candidate_ids = parse_tts_provider_chain(provider_id)
        if candidate_ids:
            for pid in candidate_ids:
                provider = _configured_tts_provider(context, pid)
                if provider is not None and supports_singsing(provider):
                    return True
            return False
        provider = await _session_tts_provider(context, umo)
        return supports_singsing(provider)

    try:
        return await asyncio.wait_for(check(), timeout=1)
    except Exception:
        return False


class NativeVoiceReply:
    def __init__(self, context, *, mimo_config: MimoVoiceConfig | Mapping | None = None):
        self.context = context
        if isinstance(mimo_config, MimoVoiceConfig):
            self.mimo_config = mimo_config
        elif isinstance(mimo_config, Mapping):
            self.mimo_config = MimoVoiceConfig.from_mapping(mimo_config)
        else:
            self.mimo_config = None

    def _resolve_mimo_settings(self, umo: str, *, voice_override: str = "", instructions: str = "",
                               mimo_voice_name: str = "", mimo_style_prompt: str = "",
                               mimo_tool_name: str = "") -> MimoVoiceConfig:
        base = self.mimo_config if self.mimo_config is not None else MimoVoiceConfig.from_context(self.context, umo)
        tool = str(mimo_tool_name or base.tool_name or DEFAULT_MIMO_TOOL_NAME).strip() or DEFAULT_MIMO_TOOL_NAME
        voice = str(mimo_voice_name or voice_override or base.voice_name or "").strip()
        style = str(mimo_style_prompt or instructions or base.style_prompt or "").strip()
        return MimoVoiceConfig(tool_name=tool, voice_name=voice, style_prompt=style)

    async def _synthesize(self, provider, text, timeout_seconds, *, allow_data=False, extra_params=None):
        if provider is None:
            return None
        async def synthesize():
            method = getattr(provider, "get_audio", None) or getattr(provider, "synthesize_text", None)
            if not callable(method):
                return None
            call_kwargs = {}
            if isinstance(extra_params, Mapping) and extra_params:
                try:
                    sig = inspect.signature(method)
                    for key, value in extra_params.items():
                        if key in sig.parameters and value:
                            call_kwargs[key] = value
                except (TypeError, ValueError):
                    call_kwargs = {}
            if call_kwargs:
                result = method(text.strip(), **call_kwargs) if inspect.iscoroutinefunction(method) else await asyncio.to_thread(
                    method, text.strip(), **call_kwargs)
            else:
                result = method(text.strip()) if inspect.iscoroutinefunction(method) else await asyncio.to_thread(
                    method, text.strip())
            path = await result if inspect.isawaitable(result) else result
            if isinstance(path, (list, tuple)):
                path = path[0] if path else None
            return await asyncio.to_thread(_read_audio, path, allow_data=allow_data)
        return await asyncio.wait_for(synthesize(), timeout=timeout_seconds)

    async def render(self, task_context, text, *, provider_id="", fallback_provider_ids=(),
                     timeout_seconds=120, model_override="", voice_override="",
                     singing=False, singing_umo="", singing_config_umo=None,
                     instructions=None, mimo_voice_name="", mimo_style_prompt="", mimo_tool_name="",
                     asmr_config=None, chunk_index=None, chunk_count=1,
                     explicit_voice_override=False,
                     stream_read_idle_timeout_seconds=None,
                     retry_backoff_seconds=DEFAULT_CHUNK_RETRY_BACKOFF_SECONDS,
                     authorize_retry=None,
                     failure_report=None,
                     prosody_language="",
                     prosody_tidy=False,
                     prosody_shape=None, prosody_controls=False, extension_cues=None,
                     extension_level=0, extension_pitch=1.0):
        scope = task_context.scope
        kind = "GroupMessage" if scope.kind is ScopeKind.GROUP else "FriendMessage"
        umo = singing_umo if singing and singing_umo else f"{scope.platform}:{kind}:{scope.session_id}"
        try:
            if singing:
                config_umo = umo if singing_config_umo is None else singing_config_umo
                if not await asyncio.wait_for(_singsing_session_enabled(self.context, umo, config_umo),
                                              timeout=timeout_seconds):
                    return None
            explicit_ids = parse_tts_provider_chain(
                (*parse_tts_provider_chain(provider_id), *parse_tts_provider_chain(fallback_provider_ids))
            )
            candidates: list[tuple[str, object]] = []
            seen_providers: list[object] = []
            missing_ids: list[str] = []
            for pid in explicit_ids:
                resolved = _configured_tts_provider(self.context, pid)
                if resolved is None:
                    missing_ids.append(pid)
                    continue
                if resolved not in seen_providers:
                    seen_providers.append(resolved)
                    candidates.append((pid, resolved))
            if missing_ids:
                logger.warning(
                    "[CompanionV2] 指定 TTS Provider 未加载，尝试备选或回退默认语音服务 missing=%s",
                    ",".join(missing_ids),
                )
            if not candidates or not singing:
                session_provider = await _session_tts_provider(self.context, umo)
                if session_provider is not None and session_provider not in seen_providers:
                    session_id = provider_id_of(session_provider) or "default"
                    seen_providers.append(session_provider)
                    candidates.append((session_id, session_provider))
            if not candidates and missing_ids and isinstance(failure_report, dict):
                failure_report.setdefault("error_type", "ProviderNotFound")
                failure_report.setdefault("stage", "resolve")
                failure_report.setdefault("detail", f"missing_providers={','.join(missing_ids)}")

            cooled_skips: list[tuple[str, float, _TtsCooldownEntry]] = []
            if candidates and not singing:
                active_candidates: list[tuple[str, object]] = []
                for cand_id, raw_provider in candidates:
                    cooled = _active_tts_provider_cooldown(cand_id, raw_provider)
                    if cooled is not None:
                        cooled_skips.append((cand_id, cooled[0], cooled[1]))
                        continue
                    active_candidates.append((cand_id, raw_provider))
                if cooled_skips:
                    skipped_summary = ",".join(
                        f"{cid}(http={entry.http_status or 'quota'},rem={int(rem)}s)"
                        for cid, rem, entry in cooled_skips
                    )
                    logger.info(
                        "[CompanionV2] 跳过配额冷却中的 TTS Provider skipped=%s active_count=%d",
                        skipped_summary,
                        len(active_candidates),
                    )
                if not active_candidates and cooled_skips:
                    first_id, first_rem, first_entry = cooled_skips[0]
                    if isinstance(failure_report, dict):
                        failure_report.update(
                            error_type="TTSProviderCooldown",
                            stage="cooldown",
                            provider_id=first_id or "default",
                            cooldown_remaining_seconds=round(first_rem, 1),
                            **({"http_status": first_entry.http_status} if first_entry.http_status is not None else {}),
                            **({"detail": first_entry.detail} if first_entry.detail else {}),
                        )
                    return None
                candidates = active_candidates

            instructions, base_text = _replay_note_for_payload(text, instructions)
            if prosody_tidy and base_text and not singing:
                from companion_v2.conversation.voice_prosody import tidy_speech_node
                tidied = tidy_speech_node(str(base_text))
                if tidied != base_text:
                    base_text = AuthoredSpeech(
                        tidied,
                        lang=getattr(base_text, "lang", ""),
                        cue=getattr(base_text, "cue", None),
                    )
            resolved_asmr_cfg = None
            if not singing:
                if isinstance(asmr_config, AsmrRuntimeConfig):
                    resolved_asmr_cfg = asmr_config
                elif isinstance(asmr_config, Mapping) and asmr_config.get("enabled"):
                    resolved_asmr_cfg = AsmrRuntimeConfig(
                        enabled=True,
                        mode=str(asmr_config.get("mode", "auto") or "auto"),
                        reference_id=str(asmr_config.get("reference_id", "") or "").strip(),
                        dsp_profile=str(asmr_config.get("dsp_profile", "close_whisper") or "close_whisper"),
                        ear_motion=str(asmr_config.get("ear_motion", "auto") or "auto"),
                        qq_stereo_mode=str(asmr_config.get("qq_stereo_mode", "voice_bubble_mono_safe") or "voice_bubble_mono_safe"),
                        room_tone=str(asmr_config.get("room_tone", "off") or "off"),
                        platform=str(asmr_config.get("platform", getattr(scope, "platform", "")) or "").strip().lower(),
                        emo_audio=str(asmr_config.get("emo_audio", "") or "").strip(),
                        hrir_path=str(asmr_config.get("hrir_path", "") or "").strip(),
                    )
            effective_cue = (
                resolve_effective_voice_cue(text, resolved_asmr_cfg)
                if resolved_asmr_cfg is not None and resolved_asmr_cfg.enabled
                else None
            )
            asmr_active = bool(effective_cue is not None and effective_cue.is_asmr)
            speech_lang = detected_speech_language(text) if asmr_active else ""
            # Breeze 的 34 个中文方括号标签必须内联在送引擎的朗读文本里：官方语义下
            # 删掉标签就没有对应的非语言声音（docs/BREEZE_SUPPORT.md §1.3），所以
            # 朗读侧不剥。可见正文侧才按引擎清洗，见 core_reply_segmentation 的
            # Breeze 后处理（那里是本轮可见正文最终外发的唯一收敛点）。
            audio = None
            attempts = 0
            deadline = perf_counter() + max(0.1, float(timeout_seconds))
            switched_from_failure = bool(missing_ids)
            for attempt_index, (cand_id, raw_provider) in enumerate(candidates, start=1):
                provider = raw_provider
                if singing and not supports_singsing(provider):
                    continue
                attempt_voice_override = voice_override
                attempt_instructions = instructions
                attempt_extra_params = None
                render_text = base_text
                if asmr_active and provider is not None:
                    raw_cfg = getattr(raw_provider, "provider_config", None)
                    raw_cfg = raw_cfg if isinstance(raw_cfg, dict) else {}
                    emo_audio = (
                        resolved_asmr_cfg.emo_audio
                        or str(raw_cfg.get("voice_asmr_emo_audio") or raw_cfg.get("emo_audio_prompt") or "").strip()
                    )
                    adapted = DEFAULT_ASMR_ADAPTER_REGISTRY.adapt(
                        base_text,
                        AsmrSynthesisContext(
                            cue=effective_cue,
                            language=speech_lang,
                            provider_type=str(_provider_type(raw_provider) or ""),
                            model=model_override or provider_model_name(raw_provider),
                            asmr_reference_id=resolved_asmr_cfg.reference_id,
                            asmr_emo_audio=emo_audio,
                            existing_instructions=instructions,
                            existing_voice_override=voice_override,
                        ),
                    )
                    render_text = wrap_authored_speech(adapted.text, cue=effective_cue) if adapted.text else ""
                    attempt_voice_override = adapted.voice_override
                    attempt_instructions = adapted.instructions
                    attempt_extra_params = adapted.extra_params_dict() or None
                if provider is not None:
                    provider = _provider_with_overrides(
                        provider,
                        model_override,
                        attempt_voice_override,
                        instructions=attempt_instructions,
                        extra_config=attempt_extra_params,
                        explicit_voice=bool(explicit_voice_override),
                    )
                if singing:
                    render_text = strip_singing_provider_cue(base_text).strip()
                    if not render_text or not supports_singsing(provider):
                        continue
                    render_text = SINGING_PROVIDER_CUE + render_text
                elif not render_text.strip():
                    continue
                max_same_provider_attempts = 1 if singing or len(candidates) > 1 else 2
                max_total_attempts = max(2, len(candidates))
                chunk_label = "-" if chunk_index is None else f"{int(chunk_index) + 1}/{max(1, int(chunk_count or 1))}"
                audio = None
                for same_attempt in range(1, max_same_provider_attempts + 1):
                    if attempts >= max_total_attempts:
                        return None
                    if attempts and callable(authorize_retry):
                        await authorize_retry()
                    started = perf_counter()
                    remaining = deadline - started
                    if remaining <= 0:
                        return None
                    attempts += 1
                    try:
                        with _OverrideCloneGuard(provider, raw_provider):
                            effective_read_idle = (
                                DEFAULT_STREAM_READ_IDLE_TIMEOUT_SECONDS
                                if stream_read_idle_timeout_seconds is None
                                else float(stream_read_idle_timeout_seconds)
                            )
                            model = s3_pro_model(provider)
                            if model and callable(getattr(provider, "_generate_request", None)):
                                audio = await asyncio.wait_for(
                                    _s3_pro_audio(
                                        provider,
                                        render_text,
                                        model=model,
                                        read_idle_timeout=effective_read_idle,
                                    ),
                                    timeout=remaining,
                                )
                            else:
                                fish_model = fish_provider_model(provider) if not singing else ''
                                spoken = render_text
                                if prosody_controls and not singing and not asmr_active:
                                    family = _prosody_model_family(provider)
                                    spoken = render_cues_for(family, render_text, fish_model)
                                elif fish_model:
                                    spoken = normalize_fish_emotion_cues(render_text, fish_model)
                                if (extension_cues and fish_model
                                        and fish_model_family(fish_model) == "drama_3"):
                                    spoken = _apply_extension_cues(spoken, extension_cues)
                                if not spoken.strip():
                                    break
                                if (
                                    effective_read_idle > 0
                                    and not attempt_extra_params
                                    and _supports_direct_fishaudio_stream(provider)
                                ):
                                    audio = await asyncio.wait_for(
                                        _fishaudio_stream_audio(
                                            provider,
                                            spoken,
                                            read_idle_timeout=effective_read_idle,
                                            total_timeout=remaining,
                                        ),
                                        timeout=remaining,
                                    )
                                else:
                                    audio = await self._synthesize(
                                        provider, spoken, remaining, extra_params=attempt_extra_params
                                    )
                        break
                    except VoiceAudioTooLargeError as error:
                        logger.warning(
                            "[CompanionV2] 语音合成结果超过体积上限，已放弃发送 provider=%s actual_bytes=%d "
                            "max_bytes=%d format=%s duration=%s",
                            cand_id or "default", error.actual_bytes, error.max_bytes,
                            error.audio_format or "unknown",
                            f"{error.duration_seconds:.1f}s" if error.duration_seconds is not None else "unknown",
                        )
                        raise
                    except Exception as error:
                        elapsed_ms = int((perf_counter() - started) * 1000)
                        http_status = _http_status_code(error)
                        sanitized_detail = _sanitize_tts_error_detail(error)
                        quota_exhausted = not singing and _is_tts_quota_exhaustion(error, http_status=http_status)
                        cooldown_entry = (
                            _mark_tts_provider_cooldown(
                                cand_id,
                                raw_provider,
                                http_status=http_status,
                                detail=sanitized_detail,
                            )
                            if quota_exhausted
                            else None
                        )
                        safe_retry = not singing and not quota_exhausted and (
                            _can_retry_connection(error)
                            or (int(chunk_count or 1) > 1 and _is_transient_tts_error(error))
                        )
                        has_next_candidate = attempt_index < len(candidates)
                        backoff = 0.0 if quota_exhausted else max(0.0, float(retry_backoff_seconds))
                        within_budget = attempts < max_total_attempts and perf_counter() + backoff < deadline
                        can_retry_same = safe_retry and same_attempt < max_same_provider_attempts and within_budget
                        can_failover = (
                            not singing
                            and has_next_candidate
                            and within_budget
                            and (quota_exhausted or _can_failover_provider(error, http_status=http_status))
                        )
                        if isinstance(failure_report, dict):
                            failure_report.pop("http_status", None)
                            failure_report.pop("detail", None)
                            failure_report.update(
                                error_type=type(error).__name__,
                                attempts=attempts,
                                stage="connect" if safe_retry else "synthesis",
                                provider_id=cand_id or "default",
                                **({"http_status": http_status} if http_status is not None else {}),
                                **({"detail": sanitized_detail} if sanitized_detail else {}),
                                **(
                                    {"cooldown_seconds": cooldown_entry.cooldown_seconds}
                                    if cooldown_entry is not None
                                    else {}
                                ),
                            )
                        logger.warning(
                            "[CompanionV2] 语音合成失败 provider_id=%s error_type=%s elapsed_ms=%d "
                            "chars=%d chunk_index=%s voice_override=%s model_override=%s asmr=%s "
                            "http_status=%s retry=%s failover=%s cooldown_s=%s detail=%s",
                            cand_id or "default",
                            type(error).__name__,
                            elapsed_ms,
                            len(render_text),
                            chunk_label,
                            attempt_voice_override or "-",
                            model_override or "-",
                            asmr_active,
                            http_status,
                            can_retry_same,
                            can_failover,
                            int(cooldown_entry.cooldown_seconds) if cooldown_entry is not None else 0,
                            sanitized_detail,
                        )
                        if can_retry_same:
                            if backoff > 0:
                                await asyncio.sleep(backoff)
                            continue
                        if can_failover:
                            switched_from_failure = True
                            if backoff > 0:
                                await asyncio.sleep(backoff)
                            break
                        return None
                if audio is not None:
                    _clear_tts_provider_cooldown(cand_id, raw_provider)
                    if switched_from_failure or attempt_index > 1 or cooled_skips:
                        elapsed_ms = int((perf_counter() - started) * 1000)
                        logger.info(
                            "[CompanionV2] 语音合成已切换至备选 Provider provider_id=%s attempt=%d elapsed_ms=%d",
                            cand_id or "default",
                            attempt_index,
                            elapsed_ms,
                        )
                    break
                if isinstance(failure_report, dict) and not failure_report.get("error_type"):
                    failure_report.update(
                        error_type="EmptyAudioPayload",
                        attempts=attempts,
                        stage="synthesis",
                        provider_id=cand_id or "default",
                    )
                if not singing and attempt_index < len(candidates):
                    elapsed_ms = int((perf_counter() - started) * 1000)
                    logger.warning(
                        "[CompanionV2] 语音合成未返回有效音频，尝试下一个备选 provider_id=%s elapsed_ms=%d",
                        cand_id or "default",
                        elapsed_ms,
                    )
                    switched_from_failure = True

            if audio is None and not singing:
                # V2 normally uses AstrBot's TTS provider. The V1 MiMo
                # tool bridge remains a fallback for the native path.
                mimo_cfg = self._resolve_mimo_settings(
                    umo, voice_override=voice_override, instructions=instructions,
                    mimo_voice_name=mimo_voice_name, mimo_style_prompt=mimo_style_prompt,
                    mimo_tool_name=mimo_tool_name,
                )
                mimo = _find_mimo_voice_clone(
                    self.context, scope, tool_name=mimo_cfg.tool_name,
                    voice_name=mimo_cfg.voice_name or None, style_prompt=mimo_cfg.style_prompt,
                )
                if mimo is not None:
                    logger.info("[CompanionV2] AstrBot TTS 不可用，尝试 MiMo Voice Clone 工具桥")
                    payload = _plain_payload(base_text) if prosody_controls and not asmr_active else base_text
                    if payload.strip():
                        audio = await self._synthesize(mimo, payload, timeout_seconds, allow_data=True)
            if audio is not None:
                if (
                    not singing
                    and not asmr_active
                    and extension_pitch
                    and float(extension_pitch) > 1.0
                ):
                    from .audio.voice_shape import shape_or_original
                    from companion_v2.conversation.voice_prosody import Shape
                    remaining = deadline - perf_counter()
                    if remaining > 0:
                        ext_shape = Shape(min(1.16, max(1.0, float(extension_pitch))),
                                          prosody_shape.tempo if prosody_shape else 1.0,
                                          prosody_shape.eq if prosody_shape else "off")
                        shaped = await shape_or_original(
                            audio, ext_shape, timeout_s=remaining, max_pitch=1.16)
                        logger.info("[CompanionV2][ext] pitch %s factor=%s level=%s",
                                    "applied" if shaped is not audio else "fallback",
                                    ext_shape.pitch, extension_level)
                        audio = shaped
                if (
                    not singing
                    and not asmr_active
                    and prosody_shape is not None
                    and not _shape_is_neutral(prosody_shape)
                    and not (extension_pitch and float(extension_pitch) > 1.0)
                ):
                    from .audio.voice_shape import shape_or_original
                    remaining = deadline - perf_counter()
                    if remaining > 0:
                        audio = await shape_or_original(audio, prosody_shape, timeout_s=remaining)
                    else:
                        logger.info('[CompanionV2][prosody] skip=deadline')
                if (
                    asmr_active
                    and resolved_asmr_cfg is not None
                    and resolved_asmr_cfg.dsp_profile != "off"
                ):
                    from .audio.asmr_dsp import process_asmr_audio

                    dsp_result = await asyncio.to_thread(
                        process_asmr_audio,
                        audio,
                        cue=effective_cue,
                        config=resolved_asmr_cfg,
                    )
                    processed_audio = dsp_result.audio
                    if dsp_result.route.delivery_kind == "stereo_file":
                        ext = "mp3" if dsp_result.route.output_format == "mp3" else "wav"
                        return {
                            "type": "file",
                            "data": {
                                "file": "base64://" + base64.b64encode(processed_audio).decode("ascii"),
                                "name": f"asmr_binaural.{ext}",
                                "asmr_stereo": True,
                            },
                        }
                    if dsp_result.route.output_format == "wav":
                        processed_audio = await asyncio.to_thread(_prepare_audio_bytes, processed_audio)
                    audio = processed_audio
                return {"type": "record", "data": {"file": "base64://" + base64.b64encode(audio).decode("ascii")}}
        except VoiceAudioTooLargeError:
            raise
        except Exception as error:
            if isinstance(failure_report, dict):
                sanitized_detail = _sanitize_tts_error_detail(error)
                failure_report.update(
                    error_type=type(error).__name__,
                    stage="render",
                    **({"detail": sanitized_detail} if sanitized_detail else {}),
                )
            logger.warning(
                "[CompanionV2] 语音合成流程异常 provider_id=%s error_type=%s detail=%s",
                provider_id or "default",
                type(error).__name__,
                _sanitize_tts_error_detail(error),
            )
        return None
