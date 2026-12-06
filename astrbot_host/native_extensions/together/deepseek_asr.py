"""Direct DeepSeek Speech-to-Text (ASR) adapter for Together voice rooms.

Supports the official DeepSeek ASR Tool API (``POST {api_base}/tools/asr``,
``multipart/form-data`` with field ``file``) so voice calls can use DeepSeek
ASR even on AstrBot hosts that predate the built-in ``deepseek_stt_api``
provider adapter, automatically reusing AstrBot's configured DeepSeek API key
and ``api_base`` when available.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
import hashlib
from io import BytesIO
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
import wave

DEEPSEEK_ASR_PROVIDER_ID = "deepseek_asr"
DEFAULT_DEEPSEEK_API_BASE = "https://api.deepseek.com/v1"
DEEPSEEK_ASR_MAX_BYTES = 8 * 1024 * 1024
DEEPSEEK_ASR_MAX_DURATION_SECONDS = 120.0
DEEPSEEK_ASR_WAV_SAMPLE_RATES = frozenset({8000, 16000, 22050, 24000, 32000, 44100, 48000})


def _first_non_empty_secret(raw: Any) -> str:
    if isinstance(raw, str):
        return raw.strip()
    if isinstance(raw, (list, tuple)):
        for item in raw:
            if isinstance(item, str) and item.strip():
                return item.strip()
    return ""


def _normalize_deepseek_api_base(raw: Any) -> str:
    text = str(raw or "").strip().rstrip("/")
    return text or DEFAULT_DEEPSEEK_API_BASE


def _deepseek_asr_endpoint(api_base: str) -> str:
    base = _normalize_deepseek_api_base(api_base)
    return base if base.endswith("/tools/asr") else f"{base}/tools/asr"


def _api_origin(api_base: str) -> tuple[str, str, int] | None:
    try:
        url = urlsplit(api_base)
        if (url.scheme in {"https", "http"} and url.hostname and url.username is None
                and url.password is None and not url.query and not url.fragment):
            return url.scheme, url.hostname, url.port or (443 if url.scheme == "https" else 80)
    except ValueError:
        pass
    return None


def resolve_deepseek_asr_credentials(
    context: Any,
    *,
    explicit_api_key: str = "",
    explicit_api_base: str = "",
    explicit_proxy: str = "",
) -> tuple[str, str, str] | None:
    """Return ``(api_key, api_base, proxy)`` for DeepSeek ASR or ``None``."""
    requested_base = _normalize_deepseek_api_base(explicit_api_base)
    requested_origin = _api_origin(requested_base)
    if requested_origin is None:
        return None
    direct_key = _first_non_empty_secret(explicit_api_key)
    if direct_key:
        return direct_key, requested_base, str(explicit_proxy or "").strip()

    getter = getattr(context, "get_config", None)
    if not callable(getter):
        return None
    try:
        config = getter()
    except Exception:
        return None
    if not isinstance(config, Mapping):
        return None

    providers = config.get("provider") or ()
    sources = config.get("provider_sources") or ()
    def enabled_entries(items):
        if isinstance(items, (list, tuple)):
            return [item for item in items if isinstance(item, Mapping) and item.get("enable") is not False]
        return []

    providers = enabled_entries(providers)
    asr_entries = [entry for entry in providers if entry.get("type") == "deepseek_stt_api"]
    official_origin = _api_origin(DEFAULT_DEEPSEEK_API_BASE)
    for entry in (*asr_entries, *enabled_entries(sources), *providers):
        base_value = entry.get("api_base") or entry.get("openai_api_base")
        asr_provider = entry.get("type") == "deepseek_stt_api"
        if not base_value and not asr_provider:
            continue
        base = _normalize_deepseek_api_base(base_value)
        origin = _api_origin(base)
        if (origin is None or (not asr_provider and origin != official_origin)
                or (explicit_api_base.strip() and origin != requested_origin)):
            continue
        key = _first_non_empty_secret(entry.get("api_key") or entry.get("key"))
        if key:
            effective_base = requested_base if explicit_api_base.strip() else base
            return key, effective_base, str(explicit_proxy or entry.get("proxy") or "").strip()
    return None


def validate_deepseek_asr_audio(audio_path: Path) -> tuple[bytes, str, str]:
    """Validate audio against DeepSeek ASR limits and return ``(bytes, filename, mime)``."""
    if not audio_path.is_file():
        raise FileNotFoundError("DeepSeek ASR 输入音频文件不存在")
    with audio_path.open("rb") as stream:
        raw = stream.read(DEEPSEEK_ASR_MAX_BYTES + 1)
    if not raw:
        raise ValueError("DeepSeek ASR 输入音频为空")
    if len(raw) > DEEPSEEK_ASR_MAX_BYTES:
        raise ValueError("DeepSeek ASR 音频超过 8 MiB 大小限制")

    suffix = audio_path.suffix.lower()
    if suffix == ".ogg":
        return raw, "audio.ogg", "audio/ogg"

    try:
        with wave.open(BytesIO(raw), "rb") as wav_file:
            comptype = wav_file.getcomptype()
            sampwidth = wav_file.getsampwidth()
            channels = wav_file.getnchannels()
            framerate = wav_file.getframerate()
            frames = wav_file.getnframes()
    except (wave.Error, EOFError) as exc:
        raise ValueError("DeepSeek ASR 需要有效的 16-bit PCM WAV 或 OGG 音频") from exc

    if (
        comptype != "NONE"
        or sampwidth != 2
        or channels not in {1, 2}
        or framerate not in DEEPSEEK_ASR_WAV_SAMPLE_RATES
    ):
        raise ValueError("DeepSeek ASR 仅支持 16-bit PCM WAV（8k–48kHz 单声道或双声道）")
    duration = frames / float(framerate) if framerate > 0 else 0.0
    if duration > DEEPSEEK_ASR_MAX_DURATION_SECONDS:
        raise ValueError("DeepSeek ASR 音频超过 120 秒时长限制")
    return raw, "audio.wav", "audio/wav"


class DeepSeekASRProvider:
    """Duck-typed STT provider calling DeepSeek's official ``/v1/tools/asr`` API."""

    def __init__(
        self,
        *,
        api_key: str,
        api_base: str = DEFAULT_DEEPSEEK_API_BASE,
        proxy: str = "",
        timeout: float = 60.0,
        provider_id: str = DEEPSEEK_ASR_PROVIDER_ID,
    ) -> None:
        self.api_key = str(api_key or "").strip()
        self.api_base = _normalize_deepseek_api_base(api_base)
        self.proxy = str(proxy or "").strip()
        self.timeout = max(5.0, min(float(timeout or 60.0), 180.0))
        self.provider_id = provider_id
        self.provider_config = {
            "id": provider_id,
            "model": "deepseek-asr",
            "type": "deepseek_asr",
            "api_base": self.api_base,
        }

    def meta(self) -> dict[str, str]:
        return {
            "id": self.provider_id,
            "model": "deepseek-asr",
            "type": "deepseek_asr",
        }

    def credential_fingerprint(self) -> str:
        raw = f"{self.api_key}\0{self.api_base}\0{self.proxy}".encode("utf-8")
        return hashlib.sha256(raw).hexdigest()[:16]

    async def get_text(self, audio_url: str) -> str:
        if not self.api_key:
            raise RuntimeError("DeepSeek ASR 缺少可用的 API Key")
        audio_path = Path(str(audio_url or ""))
        audio_bytes, filename, mime = await asyncio.to_thread(validate_deepseek_asr_audio, audio_path)
        endpoint = _deepseek_asr_endpoint(self.api_base)
        headers = {"Authorization": f"Bearer {self.api_key}"}

        try:
            import httpx
        except ImportError:
            httpx = None

        if httpx is not None:
            async with httpx.AsyncClient(
                timeout=self.timeout,
                proxy=self.proxy or None,
                follow_redirects=False,
            ) as client:
                try:
                    response = await client.post(
                        endpoint,
                        headers=headers,
                        files={"file": (filename, audio_bytes, mime)},
                    )
                except httpx.HTTPError as exc:
                    raise RuntimeError(f"DeepSeek ASR 网络请求失败: {type(exc).__name__}") from exc
                if response.status_code != 200:
                    raise RuntimeError(f"DeepSeek ASR 请求失败（HTTP {response.status_code}）")
                try:
                    data = response.json()
                except ValueError as exc:
                    raise RuntimeError("DeepSeek ASR 返回了非 JSON 响应") from exc
        else:
            import aiohttp
            form = aiohttp.FormData()
            form.add_field("file", audio_bytes, filename=filename, content_type=mime)
            timeout = aiohttp.ClientTimeout(total=self.timeout)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                try:
                    async with session.post(
                        endpoint,
                        headers=headers,
                        data=form,
                        proxy=self.proxy or None,
                        allow_redirects=False,
                    ) as resp:
                        if resp.status != 200:
                            raise RuntimeError(f"DeepSeek ASR 请求失败（HTTP {resp.status}）")
                        data = await resp.json(content_type=None)
                except aiohttp.ClientError as exc:
                    raise RuntimeError(f"DeepSeek ASR 网络请求失败: {type(exc).__name__}") from exc

        if not isinstance(data, Mapping) or not isinstance(data.get("text"), str):
            raise RuntimeError("DeepSeek ASR 响应缺少有效的 text 字段")
        return data["text"].strip()


__all__ = [
    "DEEPSEEK_ASR_MAX_BYTES",
    "DEEPSEEK_ASR_MAX_DURATION_SECONDS",
    "DEEPSEEK_ASR_PROVIDER_ID",
    "DEEPSEEK_ASR_WAV_SAMPLE_RATES",
    "DEFAULT_DEEPSEEK_API_BASE",
    "DeepSeekASRProvider",
    "resolve_deepseek_asr_credentials",
    "validate_deepseek_asr_audio",
]
