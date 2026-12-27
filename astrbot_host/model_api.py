"""Authenticated model routing, TTS bindings and native image controls."""

import asyncio
import base64
import inspect
import json
import logging
import re
import sqlite3
import traceback
from copy import deepcopy
from pathlib import Path
from time import monotonic
from typing import Any
from uuid import uuid4

from astrbot.api.web import request
from companion_v2.configuration.models import ConfigLayer
from companion_v2.conversation.media.models import MAX_REFERENCE_IMAGES
from companion_v2.conversation.reply_management import ReplyManagement
from companion_v2.conversation.voice_reply import MAX_TTS_FALLBACK_PROVIDERS, parse_tts_provider_chain
from companion_v2.decision import LayaDecisionService, LayaSettingsStore
from companion_v2.decision.client import LayaClientError
from companion_v2.decision.service import safe_laya_client_error_reason
from companion_v2.decision.store import LayaSettingsError
from companion_v2.execution.models import TaskError, digest, require
from companion_v2.foundation.outcome import Outcome
from companion_v2.model_gateway.management import ModelManagement
from companion_v2.model_gateway.pricing import (
    PricingSettingsError,
    PricingSettingsStore,
    effective_usd_cny_rate,
)
from companion_v2.model_gateway.pricing_catalog import PriceCatalogStore
from companion_v2.model_gateway.pricing_expr import validate_tiered_expr_rule
from companion_v2.proactive.search_settings import SearchSettingsError, SearchSettingsStore
from companion_v2.secret_mask import mask_proxy_url, mask_secret
from companion_v2.storage.runtime import StorageOpenError

from .breeze_provider import (
    BREEZE_PROVIDER_TYPE,
    breeze_editor_template,
    breeze_field_keys,
    breeze_fields_for_config,
    breeze_label_for_config,
    clear_local_probe_cache,
    ensure_breeze_provider,
    merge_breeze_template,
)
from .management_identity import dashboard_operator
from .perception_summary_cache import (
    cache_get,
    cache_set,
    effective_auth_policy_epoch,
    invalidate_perception_cache,
    operator_cache_scope,
)
from .core_reply_configuration import CORE_MANAGED_FIELDS, project_core_reply_configuration
from .exchange_rate import ExchangeRateService, read_astrbot_http_proxy
from .pricing_inventory import (
    build_pricing_payload,
    build_provider_metadata_map,
    collect_provider_inventory,
    read_provider_stat_runtime_models,
)
from .pricing_sources import PricingCatalogService
from .memory_diagnostics import process_memory_snapshot
from .memory_linkage import read_external_memory_summary
from .maintenance_checks import read_host_checks
from .native_extensions.image_settings import read_image_settings, write_image_settings
from .settings import HostControlError
from .native_extensions.images import IMAGE_ACTIONS
from .reply_api import ReplyWebAPI
from .quota_api import QuotaWebEndpoints
from .service_balance import configured_balance_port, display_amount
from .token_sources import read_token_sources
from .host_token_usage import read_astrbot_token_usage
from .laya_client import astrbot_decision_catalog
from .laya_manifest import decorate_laya_payload
from .stale_model_service import replace_stale_provider, scan_stale_providers
from .voice import _read_audio
from .fish_audio import MODEL_OPTIONS as FISH_AUDIO_MODEL_OPTIONS

logger = logging.getLogger(__name__)
_BEARER_PREFIX_RE = re.compile(r"^(?:bearer\s+)+", re.IGNORECASE)


def _normalize_bearer_secret(value):
    cleaned = str(value).lstrip()
    if cleaned:
        cleaned = _BEARER_PREFIX_RE.sub("", cleaned).strip()
    return cleaned


def _redact_tts_config_secrets(text, config=None, placeholder="[REDACTED]"):
    if isinstance(config, dict):
        secrets = [
            str(val) for key, val in config.items()
            if _tts_secret_field(key) and isinstance(val, str) and val
        ]
        for secret in sorted(set(secrets), key=len, reverse=True):
            text = text.replace(secret, placeholder)
    return text


def _probe_error_summary(error):
    """Return a bounded, URL/credential-free probe failure summary for logs."""
    text = str(error)
    text = re.sub(r"https?://[^\s]+", "[URL]", text, flags=re.I)
    text = re.sub(r"(?i)\b(?:api[_-]?key|token|secret|password|authorization)\b\s*[:=]\s*\S+",
                  "[REDACTED]", text)
    text = re.sub(r"\bBearer\s+\S+", "Bearer [REDACTED]", text, flags=re.I)
    text = re.sub(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{12,}", "[REDACTED]", text)
    return (type(error).__name__ + ": " + text.replace("\n", " ").replace("\r", " "))[:320]

PREFIX = "/astrbot_plugin_private_companion/model"
MODEL_PROBE_TIMEOUT_SECONDS = 45.0
VOICE_DEFAULT_FIELD = "voice_provider_id"
VOICE_FIELDS = {"zh": "voice_zh_provider_id", "ja": "voice_ja_provider_id", "en": "voice_en_provider_id"}
VOICE_CHANNELS = {"private": "私聊", "group": "群聊"}
CHANNEL_VOICE_FIELDS = {
    channel: {lang: f"voice_{channel}_{lang}_provider_id" for lang in VOICE_FIELDS}
    for channel in VOICE_CHANNELS
}
VOICE_LANG_FALLBACK_FIELDS = {
    "zh": "voice_zh_fallback_provider_ids",
    "ja": "voice_ja_fallback_provider_ids",
    "en": "voice_en_fallback_provider_ids",
}
VOICE_FALLBACK_FIELDS = (
    "voice_fallback_provider_ids",
    VOICE_LANG_FALLBACK_FIELDS["zh"],
    VOICE_LANG_FALLBACK_FIELDS["ja"],
    VOICE_LANG_FALLBACK_FIELDS["en"],
)
VOICE_CHANGES = frozenset((
    VOICE_DEFAULT_FIELD,
    *VOICE_FIELDS.values(),
    *(field for fields in CHANNEL_VOICE_FIELDS.values() for field in fields.values()),
    *VOICE_FALLBACK_FIELDS,
    "voice_timeout_seconds",
))
VOICE_FALLBACK_FIELD_SET = frozenset(VOICE_FALLBACK_FIELDS)
LANGUAGES = {"zh": "中文", "ja": "日语", "en": "英语"}
IMAGE_SETTINGS = "model_image_routes.json"
TTS_PROVIDER_SYSTEM_KEYS = frozenset({"id", "provider", "type", "provider_type", "enable", "hint", "provider_source_id"})
TTS_PROVIDER_SECRET_KEYS = frozenset({"api_key", "azure_tts_subscription_key", "gemini_tts_api_key", "proxy"})
PROVIDER_ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,79}")
VOICE_AUDIO_MIME_TYPES = {
    ".aac": "audio/aac", ".flac": "audio/flac", ".m4a": "audio/mp4",
    ".mp3": "audio/mpeg", ".ogg": "audio/ogg", ".opus": "audio/ogg",
    ".wav": "audio/wav", ".webm": "audio/webm",
}
# 语音保存只写配置；宿主启停或切换时及时返回未写入，避免页面长时间等待。
VOICE_SAVE_LOCK_WAIT_SECONDS = 2.0
TTS_PROVIDER_LABELS = {
    "openai_tts_api": "OpenAI TTS(API)", "mimo_tts_api": "MiMo TTS(API)",
    "genie_tts": "Genie TTS", "edge_tts": "Edge TTS", "gsv_tts_selfhost": "GSV TTS(Local)",
    "gsvi_tts_api": "GSVI TTS(API)", "fishaudio_tts_api": "FishAudio TTS(API)",
    "dashscope_tts": "通义千问 TTS(API)", "azure_tts": "Azure TTS",
    "minimax_tts_api": "MiniMax TTS(API)", "volcengine_tts": "火山引擎 TTS(API)",
    "gemini_tts": "Gemini TTS", "elevenlabs_tts_api": "ElevenLabs TTS(API)",
}


def _is_tts_provider_config(config):
    return isinstance(config, dict) and str(config.get("provider_type") or "").strip().lower() in {"text_to_speech", "tts"}


def _is_secret_key(key):
    lowered = str(key).lower()
    return _tts_secret_field(lowered)


def _field_type(default, meta):
    declared = str(meta.get("type") or "").lower()
    if declared in {"bool", "int", "float", "string", "object", "list"}:
        return declared
    if isinstance(default, bool):
        return "bool"
    if isinstance(default, int) and not isinstance(default, bool):
        return "int"
    if isinstance(default, float):
        return "float"
    return "string"


def _single_line(value, limit=120):
    text = str(value or "").replace("\r", " ").replace("\n", " ").strip()
    return text[:limit]


def _multi_line(value, limit=600):
    return str(value or "").replace("\r\n", "\n").replace("\r", "\n").strip()[:limit]


def _metadata_unresolved(value):
    text = str(value or "").strip()
    lowered = text.lower()
    return (lowered.startswith("provider_group.") or lowered.startswith("config."
            ) or lowered.endswith(".description") or lowered.endswith(".hint") or "�" in text)


def _tts_field_group(key):
    lowered = str(key or "").lower()
    if lowered in {"api_base", "api_key", "proxy", "timeout", "appid", "minimax-group-id"}:
        return "connection"
    if any(marker in lowered for marker in (
        "model", "voice", "character", "reference", "emotion", "language", "text_lang",
        "prompt_text_lang", "style", "role", "format", "dialect", "speed", "pitch", "volume", "rate",
    )):
        return "voice"
    return "advanced"


def _tts_secret_field(key):
    lowered = str(key or "").strip().lower()
    return lowered in TTS_PROVIDER_SECRET_KEYS or any(marker in lowered for marker in (
        "api-key", "api_key", "api_token", "access_token", "access_key", "secret_key",
        "subscription_key", "password",
    )) or lowered in {"key", "token", "secret"}


def _tts_secret_hint(key, value):
    return mask_proxy_url(value) if key == "proxy" else mask_secret(value)


def _tts_bearer_secret_field(key):
    lowered = str(key or "").strip().lower()
    if "proxy" in lowered or "password" in lowered:
        return False
    return _tts_secret_field(lowered)


def _tts_strip_field(key):
    lowered = str(key or "").strip().lower()
    if _tts_secret_field(lowered):
        return True
    return (
        lowered in {"api_base", "base_url", "url", "endpoint", "proxy", "model"}
        or any(marker in lowered for marker in (
            "api_base", "api-base", "base_url", "base-url", "endpoint", "proxy", "model",
        ))
        or lowered.endswith(("_url", "-url", "_base", "-base"))
    )


def _tts_provider_identifier(provider):
    """Read a live TTS provider id without relying on the generic LLM lookup."""
    try:
        metadata = provider.meta() if callable(getattr(provider, "meta", None)) else None
    except Exception:
        metadata = None
    identifier = getattr(metadata, "id", "") or getattr(provider, "id", "")
    return str(identifier).strip() if isinstance(identifier, str) else ""


def _find_tts_provider(context, provider_id):
    """Return the live TTS instance matching *provider_id* (or failover chain).

    Delegates to ``resolve_live_tts_provider`` so comma-delimited failover chains
    resolve cleanly and offline single IDs never trigger AstrBot Core ``[WARN]``.
    """
    from .live_provider_catalog import resolve_live_tts_provider

    candidates = (provider_id,) if isinstance(provider_id, str) else tuple(provider_id or ())
    provider, _matched_id = resolve_live_tts_provider(context, candidates)
    return provider


def _voice_error_text(error, provider=None, limit=2000):
    """Expose useful provider diagnostics while removing configured secrets."""
    text = f"{type(error).__name__}: {error}" if error is not None else ""
    secrets = []
    for owner in (provider, getattr(provider, "provider_config", None),
                  getattr(provider, "provider_settings", None)):
        values = owner.items() if isinstance(owner, dict) else getattr(owner, "items", lambda: ())()
        for key, value in values:
            if _tts_secret_field(key) and value not in (None, "", [], {}):
                secrets.append(str(value))
    for secret in sorted(set(secrets), key=len, reverse=True):
        text = text.replace(secret, "<redacted>")
    text = re.sub(r"(https?://)[^/\s@]+:[^/\s@]+@", r"\1<redacted>@", text, flags=re.I)
    text = re.sub(r"(?i)(bearer\s+)[^\s,;]+", r"\1<redacted>", text)
    text = re.sub(r"(?i)((?:api[_-]?key|token|secret|password)\s*[:=]\s*)[^&\s,;]+", r"\1<redacted>", text)
    text = re.sub(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{12,}", "<redacted>", text)
    return " ".join(text.replace("\r", " ").replace("\n", " ").split())[:limit]


def _voice_suggestion(code, stage):
    return {
        "model_voice_provider_unavailable": "确认 AstrBot 中该 TTS Provider 已启用并完成加载，然后刷新页面。",
        "model_voice_probe_timeout": "检查网络、代理和上游服务状态；结果未知时不要重复发送，只在确认后重试。",
        "model_voice_probe_failed": "根据详细错误核对 API 地址、密钥、代理、模型和参考音色参数。",
        "model_voice_audio_invalid": "确认 Provider 返回的是有效音频文件，并检查 AstrBot 临时目录权限。",
        "model_voice_audio_read_failed": "确认音频文件在 AstrBot 临时目录内且仍可读取，然后重新测试。",
        "model_voice_provider_changed": "Provider 在测试期间发生变化，请刷新语音配置后重新测试。",
    }.get(code, {
        "provider_lookup": "刷新语音配置并确认目标 Provider 仍处于已加载状态。",
        "synthesis": "检查该 Provider 的连接、凭据和模型参数后再测试。",
        "audio_read": "确认 AstrBot 临时目录可读，并重新执行合成测试。",
    }.get(stage, "查看详细错误并核对当前语音 Provider 配置后重试。"))


def _tts_fallback_label(key):
    return {
        "api_key": "API Key", "api_base": "API 地址", "proxy": "代理地址", "timeout": "超时时间",
        "model": "模型", "appid": "App ID", "openai-tts-voice": "音色", "mimo-tts-voice": "音色",
        "mimo-tts-format": "输出格式", "mimo-tts-style-prompt": "风格提示词", "mimo-tts-dialect": "方言",
        "mimo-tts-seed-text": "种子文本", "edge-tts-voice": "音色", "rate": "语速", "volume": "音量",
        "pitch": "音调", "fishaudio-tts-character": "角色名称", "fishaudio-tts-reference-id": "参考模型 ID",
        "dashscope_tts_voice": "音色", "azure_tts_voice": "音色", "azure_tts_style": "语气风格",
        "azure_tts_role": "角色", "azure_tts_rate": "语速", "azure_tts_volume": "音量",
        "azure_tts_subscription_key": "订阅密钥", "azure_tts_region": "服务区域", "volcengine_cluster": "集群",
        "volcengine_voice_type": "音色 ID", "gemini_tts_api_key": "API Key", "gemini_tts_api_base": "API 地址",
        "gemini_tts_timeout": "超时时间", "gemini_tts_model": "模型", "gemini_tts_prefix": "朗读前缀",
        "gemini_tts_voice_name": "音色", "elevenlabs-tts-voice-id": "Voice ID",
        "elevenlabs-tts-output-format": "输出格式", "elevenlabs-tts-stability": "稳定度",
        "elevenlabs-tts-similarity-boost": "相似度增强", "elevenlabs-tts-style": "风格强度",
        "elevenlabs-tts-use-speaker-boost": "启用说话人增强",
    }.get(str(key), str(key or "").replace("_", " ").replace("-", " ").strip())


def _tts_fallback_hint(key):
    return {
        "proxy": "可选的代理地址；已配置的代理不会在页面回显。",
        "fishaudio-tts-character": "Fish Audio 的角色名称，可在官方音色库中查询。",
        "fishaudio-tts-reference-id": "可选的 Fish Audio 参考模型 ID。",
    }.get(str(key), "")


def _schema_fields(source, field_metadata, provider_type=""):
    fields = []
    for key, default in source.items():
        if key in TTS_PROVIDER_SYSTEM_KEYS:
            continue
        meta = field_metadata.get(key) if isinstance(field_metadata.get(key), dict) else {}
        if provider_type == "fishaudio_tts_api" and key == "model":
            meta = {**meta, "type": "string", "description": "Fish Audio 模型",
                    "hint": "Drama 3 支持方括号表演指令及 <whisper> 等成对局部语气标签；S2/S2.1 使用方括号，S1 使用圆括号。[singing]/[哼唱] 是社区实测偶发生效的实验性指令，官方标签表未列出。",
                    "options": deepcopy(FISH_AUDIO_MODEL_OPTIONS)}
        raw_options = meta.get("options") if isinstance(meta.get("options"), list) else []
        labels = meta.get("labels") if isinstance(meta.get("labels"), list) else []
        options = []
        for index, option in enumerate(raw_options):
            if isinstance(option, dict):
                value = str(option.get("value", "") or "")
                options.append({"value": value, "label": str(option.get("label") or value)})
            else:
                label = str(labels[index]) if index < len(labels) and labels[index] else str(option or "")
                options.append({"value": str(option or ""), "label": label})
        fallback_label = _tts_fallback_label(key)
        label = _single_line(meta.get("description"), 120)
        if (not label or _metadata_unresolved(label)
                or (any("\u4e00" <= char <= "\u9fff" for char in fallback_label)
                    and not any("\u4e00" <= char <= "\u9fff" for char in label))):
            label = fallback_label
        hint = _multi_line(meta.get("hint"), 600)
        if _metadata_unresolved(hint):
            hint = _tts_fallback_hint(key)
        slider = meta.get("slider") if isinstance(meta.get("slider"), dict) else {}
        fields.append({"key": key, "type": _field_type(default, meta), "label": label,
            "hint": hint, "options": options, "secret": _tts_secret_field(key),
            "default": deepcopy(default), "group": _tts_field_group(key),
            "min": meta.get("min", slider.get("min")), "max": meta.get("max", slider.get("max")),
            "step": meta.get("step", slider.get("step"))})
    return fields


def _select_tts_template(bundle, provider_type, variant=""):
    """按 Provider 类型 + 模板变体挑「新建连接」模板。

    同一类型可以有多个模板（例如 Breeze 云端 / 本地），靠 variant 区分；
    宿主自带类型没有 variant，按空串匹配。找不到时返回 None（创建接口据此拒绝）。
    """
    wanted = str(variant or "").strip()
    for item in (bundle or {}).get("templates", []) or []:
        if not isinstance(item, dict) or str(item.get("type") or "") != provider_type:
            continue
        if str(item.get("variant") or "") == wanted:
            return item
    return None


def _document(raw, keys, *, limit=32000):
    if len(raw) > limit:
        raise ValueError("model request is too large")

    def unique(pairs):
        data = {}
        for key, value in pairs:
            if key in data:
                raise ValueError("duplicate field")
            data[key] = value
        return data

    def finite(_value):
        raise ValueError("nonfinite value")

    data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=finite)
    if type(data) is not dict or set(data) != keys:
        raise ValueError("unexpected or missing model fields")
    return data


def _document_optional(raw, required, optional=(), *, limit=32000):
    """Decode a strict object while allowing explicitly versioned optional keys."""
    if len(raw) > limit:
        raise ValueError("model request is too large")

    def unique(pairs):
        data = {}
        for key, value in pairs:
            if key in data:
                raise ValueError("duplicate field")
            data[key] = value
        return data

    data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=lambda _value: (_ for _ in ()).throw(ValueError("nonfinite value")))
    required, optional = set(required), set(optional)
    if type(data) is not dict or not required.issubset(data) or set(data) - required - optional:
        raise ValueError("unexpected or missing model fields")
    return data


# 生图 provider 的字段声明。AstrBot 的 CONFIG_METADATA_2.provider_group 只覆盖
# TTS/ASR，生图没有对应元数据，所以这里自己声明一组，供页面按 provider 类型渲染，
# 不再让用户填自由文本。
# kind: text | integer | boolean | select | textarea
# 注意：超时不在这里声明——它由后端自己的配置（NativeClient.config）读取，
# 写进生图参数只会被服务端忽略，宁可不在页面上给假控件。
IMAGE_PROVIDER_GROUP = {
    "comfyui": {
        "label": "ComfyUI",
        "fields": {
            "endpoint": {"kind": "text", "group": "connection", "label": "服务地址",
                         "help": "ComfyUI 的 HTTP 地址，例如 http://127.0.0.1:8188"},
            "workflow": {"kind": "textarea", "group": "workflow", "label": "工作流 JSON",
                         "help": "拖放或粘贴 ComfyUI API 格式工作流 JSON，也可一键套用内置零依赖模板（SDXL / Flux / 图生图 / 局部重绘）"},
            "steps": {"kind": "integer", "group": "sampling", "label": "采样步数",
                      "default": 24, "min": 1, "max": 150},
            "idle_unload_seconds": {
                "kind": "integer",
                "group": "connection",
                "label": "ComfyUI 空闲自动释放显存等待秒数",
                "help": "默认 0（关闭）；开启时可填 60–3600 秒。出图后空闲满该时长且队列为空时调用官方 POST /free 安全释放显存。",
                "default": 0,
                "min": 0,
                "max": 3600,
            },
        },
    },
    "sd_webui": {
        "label": "SD WebUI",
        "fields": {
            # Connection fields are edited from the same saved connection object above;
            # only declare values that NativeTransportBackend accepts as request parameters.
            "sampler_name": {"kind": "text", "group": "sampling", "storage": "parameters", "label": "采样器"},
            "scheduler": {"kind": "text", "group": "sampling", "storage": "parameters", "label": "调度器"},
            "steps": {"kind": "integer", "group": "sampling", "storage": "parameters", "label": "采样步数",
                      "default": 28, "min": 1, "max": 150},
            "cfg_scale": {"kind": "number", "group": "sampling", "storage": "parameters", "label": "CFG",
                          "default": 7, "min": 1, "max": 30, "step": 0.1},
            "distilled_cfg_scale": {"kind": "number", "group": "sampling", "storage": "parameters",
                                    "label": "Distilled CFG（Flux / Forge）",
                                    "min": 0, "max": 30, "step": 0.1},
            "width": {"kind": "integer", "group": "sampling", "storage": "parameters", "label": "宽度",
                      "default": 768, "min": 64, "max": 8192, "step": 64},
            "height": {"kind": "integer", "group": "sampling", "storage": "parameters", "label": "高度",
                       "default": 768, "min": 64, "max": 8192, "step": 64},
            "batch_size": {"kind": "integer", "group": "sampling", "storage": "parameters", "label": "批量数量",
                           "default": 1, "min": 1, "max": 4},
            "seed": {"kind": "integer", "group": "sampling", "storage": "parameters", "label": "随机种子",
                     "default": -1, "min": -1, "max": 4294967295},
            "denoising_strength": {"kind": "number", "group": "sampling", "storage": "parameters", "label": "重绘幅度",
                                   "default": 0.75, "min": 0, "max": 1, "step": 0.01},
            "enable_hr": {"kind": "boolean", "group": "hires", "storage": "parameters", "label": "开启 Hires.fix 高清修复",
                          "default": False},
            "hr_scale": {"kind": "number", "group": "hires", "storage": "parameters", "label": "高清放大倍率",
                         "default": 1.5, "min": 1, "max": 4, "step": 0.1},
            "hr_upscaler": {"kind": "text", "group": "hires", "storage": "parameters", "label": "高清放大算法"},
            "hr_second_pass_steps": {"kind": "integer", "group": "hires", "storage": "parameters", "label": "高清重绘步数",
                                     "default": 0, "min": 0, "max": 150},
            "hr_denoising_strength": {"kind": "number", "group": "hires", "storage": "parameters", "label": "高清重绘幅度",
                                      "default": 0.45, "min": 0, "max": 1, "step": 0.01},
            "mask_blur": {"kind": "integer", "group": "inpaint", "storage": "parameters", "label": "蒙版羽化像素",
                          "default": 4, "min": 0, "max": 64},
            "inpaint_full_res": {"kind": "boolean", "group": "inpaint", "storage": "parameters", "label": "仅蒙版区域高分重绘",
                                 "default": True},
            "inpaint_full_res_padding": {"kind": "integer", "group": "inpaint", "storage": "parameters", "label": "蒙版周边留白像素",
                                         "default": 32, "min": 0, "max": 256},
            "adetailer_enabled": {"kind": "boolean", "group": "extensions", "storage": "parameters", "label": "启用 ADetailer 人脸精修",
                                  "default": False},
            "ip_adapter_enabled": {"kind": "boolean", "group": "extensions", "storage": "parameters", "label": "启用 IP-Adapter 参考一致性",
                                   "default": False},
        },
    },
    "openai_images": {
        "label": "OpenAI 兼容生图",
        "fields": {
            "api_base": {"kind": "text", "group": "connection", "label": "接口地址"},
            "api_key": {"kind": "text", "group": "connection", "label": "密钥引用",
                        "help": "填写环境变量名，不写明文密钥"},
            "model": {"kind": "text", "group": "sampling", "label": "模型"},
            "size": {"kind": "text", "group": "sampling", "label": "尺寸", "default": "1024x1024"},
            "quality": {"kind": "select", "group": "sampling", "label": "质量",
                        "choices": ["standard", "hd"], "default": "standard"},
            "max_reference_images": {"kind": "integer", "group": "sampling",
                                     "label": "最多参考图张数", "default": MAX_REFERENCE_IMAGES,
                                     "min": 0, "max": MAX_REFERENCE_IMAGES},
        },
    },
}



def text_provider_catalog(controller):
    """Return the live AstrBot text providers shared by model pages and drafts."""
    context = controller.context
    from .bootstrap_provider import supported_text_provider, text_provider_predicate
    expected_type = text_provider_predicate(getattr(controller, "native_types", None))
    if expected_type is None:
        raise TaskError("model_catalog_unavailable", "AstrBot text provider type is unavailable")
    providers = []
    for provider in list(context.get_all_providers() or []):
        if not supported_text_provider(provider, expected_type):
            continue
        meta = provider.meta() if callable(getattr(provider, "meta", None)) else None
        identifier = str(getattr(meta, "id", "") or getattr(provider, "id", "") or "").strip()
        if not identifier:
            continue
        name = str(getattr(meta, "name", "") or getattr(meta, "label", "") or identifier)
        providers.append({"id": identifier, "name": name[:120],
                          "capabilities": sorted({"text", "conversation.reply"}),
                          "loaded": True, "source": "astrbot"})
    configured = getattr(getattr(context, "provider_manager", None), "providers_config", None) or []
    configured_ids = {str(item.get("id")) for item in configured if isinstance(item, dict)}
    for item in providers:
        item["configured"] = item["id"] in configured_ids
    providers.sort(key=lambda item: (not item["configured"], item["name"].lower(), item["id"]))
    return providers


def _configured_temperature(model_cfg):
    """模型页保存的对话温度；None 表示留空、沿用 provider 默认。"""
    raw = model_cfg.get("conversation_temperature")
    if raw is None or raw == "" or raw == -1 or raw == "-1":
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    return value if 0.0 <= value <= 2.0 else None


def _configured_background_reasoning_policy(model_cfg):
    """插件级后台任务思考强度；默认 inherit，完全尊重 AstrBot 模型提供商页配置。"""
    from .model_settings import normalize_background_reasoning_policy

    return normalize_background_reasoning_policy(model_cfg.get("background_reasoning_policy"))


def _configured_background_thinking_max_output_tokens(model_cfg):
    """后台思考模型输出上限覆盖；None 表示留空/0，自动沿用模型提供商上限。"""
    from .model_settings import normalize_background_thinking_max_output_tokens

    return normalize_background_thinking_max_output_tokens(
        model_cfg.get("background_thinking_max_output_tokens"),
        strict=False,
    )


def _normalize_background_streaming_policy(value, *, strict: bool = False) -> str:
    """Delegate to ``model_settings.normalize_background_streaming_policy`` when present."""
    from . import model_settings as _ms

    normalizer = getattr(_ms, "normalize_background_streaming_policy", None)
    if callable(normalizer):
        return normalizer(value, strict=strict)
    if value is None:
        return "inherit"
    if type(value) is bool:
        return "on" if value else "off"
    if type(value) is not str:
        if strict:
            raise ValueError("background streaming policy must be inherit, on, or off")
        return "inherit"
    cleaned = value.strip().lower()
    if not cleaned:
        return "inherit"
    if cleaned in ("true", "1", "enabled"):
        return "on"
    if cleaned in ("false", "0", "disabled"):
        return "off"
    if cleaned in ("inherit", "on", "off"):
        return cleaned
    if strict:
        raise ValueError("background streaming policy must be inherit, on, or off")
    return "inherit"


def _configured_background_streaming_policy(model_cfg):
    """插件级后台任务流式传输策略；默认 inherit，完全尊重当前 Provider 与网关设置。"""
    return _normalize_background_streaming_policy(model_cfg.get("background_streaming_policy"))


def read_global_model_defaults(controller):
    """Read the plugin-wide primary and ordered backup providers."""
    from .model_settings import configured_fallback_ids

    base = getattr(controller, "controller", controller)
    config = getattr(base, "config", None)
    model_cfg = config.get("model", {}) if isinstance(config, dict) else {}
    if not isinstance(model_cfg, dict):
        model_cfg = {}
    configured_primary = str(model_cfg.get("provider_id") or "").strip()
    configured_backups = configured_fallback_ids(model_cfg)
    settings = getattr(base, "settings", None)
    common = getattr(settings, "common", settings)
    live_auto_primary = ""
    if not configured_primary:
        context = getattr(base, "context", None)
        if context is not None:
            try:
                from .bootstrap_provider import resolve_bootstrap_provider, text_provider_predicate
                expected_type = text_provider_predicate(getattr(base, "native_types", None))
                selection = resolve_bootstrap_provider(context, expected_type, "")
                if selection.source == "auto" and selection.provider_id:
                    live_auto_primary = selection.provider_id
            except Exception:
                live_auto_primary = ""
    effective_primary = configured_primary or live_auto_primary or str(getattr(common, "provider_id", "") or "").strip()
    from companion_v2.model_gateway.fallbacks import fallback_ids
    raw_backups = configured_backups or fallback_ids(getattr(common, "fallback_provider_id", ""))
    effective_backups = tuple(item for item in raw_backups if item != effective_primary)
    editable = isinstance(config, dict) and callable(getattr(base, "save_plugin_config", None))
    return {
        "provider_id": configured_primary,
        "fallback_provider_id": next(iter(configured_backups), ""),
        "fallback_provider_ids": list(configured_backups),
        "effective_provider_id": effective_primary,
        "effective_fallback_provider_id": next(iter(effective_backups), ""),
        "effective_fallback_provider_ids": list(effective_backups),
        "conversation_temperature": _configured_temperature(model_cfg),
        "background_temperature_locked": model_cfg.get("background_temperature_locked", False) is True,
        "background_reasoning_policy": _configured_background_reasoning_policy(model_cfg),
        "background_thinking_max_output_tokens": _configured_background_thinking_max_output_tokens(model_cfg),
        "background_streaming_policy": _configured_background_streaming_policy(model_cfg),
        "editable": editable,
    }


def _validate_global_text_provider(base, provider_id, allowed_provider_ids=None):
    from .bootstrap_provider import supported_text_provider, text_provider_predicate
    context = getattr(base, "context", None)
    expected_type = text_provider_predicate(getattr(base, "native_types", None))
    if context is not None and callable(getattr(context, "get_provider_by_id", None)) and expected_type is not None:
        provider = context.get_provider_by_id(provider_id)
        if provider is None or not supported_text_provider(provider, expected_type):
            raise TaskError("host_provider_unavailable", "choose a loaded AstrBot text provider supported by V2")
        return
    if allowed_provider_ids is not None and provider_id not in allowed_provider_ids:
        raise TaskError("host_provider_unavailable", "choose a loaded AstrBot text provider supported by V2")


def _invalidate_stale_caches(controller, *, session=None):
    """Invalidate model/semantic/extensions/native_perception caches and sync live router providers."""
    base = getattr(controller, "controller", controller)
    domains = ("model", "semantic", "extensions", "native_perception")
    for mod_name in (
        "astrbot_host.perception_summary_cache",
        "astrbot_host.perception_cache",
        "astrbot_host.perception_bff_cache",
    ):
        try:
            mod = __import__(
                mod_name,
                fromlist=(
                    "invalidate_perception_cache",
                    "invalidate_perception_summary_cache",
                    "clear_perception_cache",
                ),
            )
        except ImportError:
            continue
        except Exception:
            continue
        invalidator = (
            getattr(mod, "invalidate_perception_cache", None)
            or getattr(mod, "invalidate_perception_summary_cache", None)
            or getattr(mod, "clear_perception_cache", None)
        )
        if not callable(invalidator):
            continue
        called = False
        try:
            invalidator(controller, *domains)
            called = True
        except TypeError:
            for domain in domains:
                try:
                    invalidator(controller, domain)
                    called = True
                except TypeError:
                    try:
                        invalidator(controller)
                        called = True
                    except Exception:
                        pass
                    break
                except Exception:
                    continue
        except Exception:
            pass
        if called:
            break
    try:
        from companion_v2.decision.store import clear_laya_settings_cache

        clear_laya_settings_cache()
    except Exception:
        pass
    active_session = session or getattr(base, "session", None) or getattr(base, "last_session", None)
    router = getattr(getattr(active_session, "application", None), "router", None)
    if router is not None and callable(getattr(router, "sync_live_providers", None)):
        try:
            router.sync_live_providers(register_missing=True)
        except Exception:
            pass


async def save_global_model_defaults(controller, data, *, allowed_provider_ids=None):
    """Persist plugin-wide default primary and fallback providers shared with account/setup settings."""
    from .model_settings import configured_fallback_ids, requested_fallback_ids, write_fallback_ids

    base = getattr(controller, "controller", controller)
    raw_primary = data.get("provider_id")
    if type(raw_primary) is not str:
        raise TaskError("model_defaults_invalid", "global default primary provider must be a string")
    provider_id = raw_primary.strip()
    if len(provider_id) > 512:
        raise TaskError("model_defaults_invalid", "global default primary provider id is too long")
    if provider_id:
        _validate_global_text_provider(base, provider_id, allowed_provider_ids=allowed_provider_ids)
    # 温度：缺省即"不改动"；显式给空 / -1 表示留空、沿用 provider 默认。
    sentinel = object()
    raw_temperature = data.get("conversation_temperature", sentinel)
    temperature = sentinel
    if raw_temperature is not sentinel:
        if raw_temperature is None or raw_temperature == "" or raw_temperature in (-1, "-1"):
            temperature = None
        else:
            if type(raw_temperature) not in (int, float) or isinstance(raw_temperature, bool) \
                    or not 0.0 <= float(raw_temperature) <= 2.0:
                raise TaskError("model_defaults_invalid", "conversation temperature must stay within 0 and 2")
            temperature = float(raw_temperature)
    raw_locked = data.get("background_temperature_locked", sentinel)
    locked = sentinel
    if raw_locked is not sentinel:
        if type(raw_locked) is not bool:
            raise TaskError("model_defaults_invalid", "background temperature switch must be a boolean")
        locked = raw_locked
    raw_reasoning_policy = data.get("background_reasoning_policy", sentinel)
    reasoning_policy = sentinel
    if raw_reasoning_policy is not sentinel:
        from .model_settings import normalize_background_reasoning_policy

        try:
            reasoning_policy = normalize_background_reasoning_policy(raw_reasoning_policy, strict=True)
        except ValueError as error:
            raise TaskError("model_defaults_invalid", str(error)) from error
    raw_thinking_cap = data.get("background_thinking_max_output_tokens", sentinel)
    thinking_cap = sentinel
    if raw_thinking_cap is not sentinel:
        from .model_settings import normalize_background_thinking_max_output_tokens

        try:
            thinking_cap = normalize_background_thinking_max_output_tokens(raw_thinking_cap, strict=True)
        except ValueError as error:
            raise TaskError("model_defaults_invalid", str(error)) from error
    raw_streaming_policy = data.get("background_streaming_policy", sentinel)
    streaming_policy = sentinel
    if raw_streaming_policy is not sentinel:
        try:
            streaming_policy = _normalize_background_streaming_policy(raw_streaming_policy, strict=True)
        except ValueError as error:
            raise TaskError("model_defaults_invalid", str(error)) from error
    config = getattr(base, "config", None)
    save = getattr(base, "save_plugin_config", None)
    if not isinstance(config, dict) or not callable(save):
        raise TaskError("model_defaults_unavailable", "plugin configuration cannot be edited here")
    candidate = deepcopy(dict(config))
    model_settings = candidate.setdefault("model", {})
    if type(model_settings) is not dict:
        raise TaskError("model_defaults_invalid", "plugin model settings have an invalid shape")
    try:
        backups = requested_fallback_ids(data, model_settings)
    except ValueError as error:
        raise TaskError("model_defaults_invalid", "check the ordered global fallback providers") from error
    selected = tuple(item for item in backups if item != provider_id)
    saved = configured_fallback_ids(model_settings)
    for item in selected:
        if item not in saved:
            _validate_global_text_provider(base, item, allowed_provider_ids=allowed_provider_ids)
    model_settings["provider_id"] = provider_id
    write_fallback_ids(model_settings, selected)
    if temperature is not sentinel:
        model_settings["conversation_temperature"] = temperature
    if locked is not sentinel:
        model_settings["background_temperature_locked"] = locked
    if reasoning_policy is not sentinel:
        model_settings["background_reasoning_policy"] = reasoning_policy
    if thinking_cap is not sentinel:
        model_settings["background_thinking_max_output_tokens"] = 0 if thinking_cap is None else thinking_cap
    if streaming_policy is not sentinel:
        model_settings["background_streaming_policy"] = streaming_policy
    profiles = model_settings.get("additional_providers")
    if provider_id and type(profiles) is list:
        model_settings["additional_providers"] = [
            profile for profile in profiles
            if not isinstance(profile, dict) or profile.get("provider_id") != provider_id
        ]
    save(candidate)
    active_session = getattr(base, "session", None) or getattr(base, "last_session", None)
    will_rebind_here = (
        active_session is not None
        and callable(getattr(active_session, "rebind_global_model_defaults", None))
    )
    refresh = getattr(base, "refresh_settings", None)
    if callable(refresh):
        if will_rebind_here:
            try:
                refresh(rebind_models=False)
            except TypeError:
                refresh()
        else:
            refresh()
    runtime_rebound = False
    active_session = getattr(base, "session", None) or getattr(base, "last_session", None)
    if active_session is not None and callable(getattr(active_session, "rebind_global_model_defaults", None)):
        try:
            rebind_res = active_session.rebind_global_model_defaults(
                getattr(base, "settings", None),
                primary_id=provider_id or None,
                fallback_provider_id=selected,
                native_extensions=getattr(base, "native_extensions", None),
            )
            runtime_rebound = bool(isinstance(rebind_res, dict) and rebind_res.get("rebound"))
        except Exception:
            logger.debug("[CompanionV2] 保存全局默认模型后热重绑运行期会话跳过", exc_info=True)
    restart_required = False
    if getattr(base, "settings_error", None) is None:
        initializer = getattr(base, "initialize_profile", None)
        if callable(initializer):
            try:
                initialized = await initializer()
                failure = getattr(initialized, "failure", None)
                if failure is not None and getattr(failure, "code", "") == "host_must_stop":
                    restart_required = True
            except Exception:
                restart_required = getattr(base, "session", None) is not None
        else:
            restart_required = getattr(base, "session", None) is not None
    _invalidate_stale_caches(base, session=getattr(base, "session", None) or active_session)
    return {
        "saved": True,
        "global_defaults": read_global_model_defaults(base),
        "restart_required": restart_required,
        "runtime_rebound": runtime_rebound,
        "fallback_cleared_duplicate": selected != backups,
    }


def _compute_effective_by_language(settings, loaded_ids):
    """Resolve effective TTS provider, source, and deduplicated fallback chain per language."""
    default_pid = str(settings.get(VOICE_DEFAULT_FIELD) or "").strip()
    raw_fb = parse_tts_provider_chain(settings.get("voice_fallback_provider_ids") or "")
    raw_lang_fbs = {
        lang: parse_tts_provider_chain(settings.get(field) or "")
        for lang, field in VOICE_LANG_FALLBACK_FIELDS.items()
    }
    resolved = {}
    for lang in LANGUAGES:
        lang_pid = str(settings.get(VOICE_FIELDS[lang]) or "").strip()
        primary = lang_pid or default_pid
        source = "language" if lang_pid else ("default" if default_pid else "session")
        lang_fb = raw_lang_fbs[lang]
        raw_lang_fb = (*lang_fb, *raw_fb) if lang_fb else raw_fb
        fb_ordered = list(parse_tts_provider_chain(raw_lang_fb))
        duplicate_fallbacks = [pid for pid in fb_ordered if primary and pid == primary]
        fallbacks = [pid for pid in fb_ordered if not primary or pid != primary]
        chain = list(parse_tts_provider_chain(([primary] if primary else []) + list(raw_lang_fb)))
        by_channel = {}
        for channel in VOICE_CHANNELS:
            ch_pid = str(settings.get(CHANNEL_VOICE_FIELDS[channel][lang]) or "").strip()
            ch_primary = ch_pid or primary
            ch_source = "channel" if ch_pid else source
            ch_chain = list(parse_tts_provider_chain(([ch_primary] if ch_primary else []) + list(raw_lang_fb)))
            by_channel[channel] = {
                "provider_id": ch_primary,
                "source": ch_source,
                "chain": ch_chain,
                "loaded": bool(ch_primary and ch_primary in loaded_ids),
            }
        resolved[lang] = {
            "provider_id": primary,
            "source": source,
            "language_override": lang_pid,
            "default_provider_id": default_pid,
            "lang_fallbacks": list(lang_fb),
            "chain": chain,
            "fallbacks": fallbacks,
            "duplicate_fallbacks": duplicate_fallbacks,
            "loaded": bool(primary and primary in loaded_ids),
            "by_channel": by_channel,
        }
    return resolved


def _validate_voice_save_payload(data):
    """Validate `/model/voice/save` body and return `(layer, changes, resets)`."""
    layer = data.get("layer", "role")
    if type(layer) is not str or layer not in ("role", "window"):
        raise ValueError("invalid voice layer")
    changes = data["changes"]
    resets = data.get("reset_to_inherit", [])
    if type(changes) is not dict or type(resets) is not list:
        raise ValueError("invalid voice changes")
    if any(type(name) is not str for name in resets) or len(set(resets)) != len(resets):
        raise ValueError("invalid voice resets")
    if not changes and not resets:
        raise ValueError("empty voice changes")
    if set(changes) - VOICE_CHANGES or set(resets) - VOICE_CHANGES:
        raise ValueError("invalid voice changes")
    if set(changes).intersection(resets):
        raise ValueError("overlapping voice changes and resets")
    for name, value in changes.items():
        if name == "voice_timeout_seconds":
            if type(value) is not int or not 1 <= value <= 300:
                raise ValueError("invalid voice timeout")
        elif name in VOICE_FALLBACK_FIELD_SET:
            if type(value) is not str or len(value) > 512:
                raise ValueError("invalid voice fallback chain")
            tokens = [part.strip() for part in re.split(r"[,，;；\r\n]+", value) if part.strip()]
            if any(len(token) > 128 for token in tokens):
                raise ValueError("invalid voice fallback provider id")
            parsed = parse_tts_provider_chain(value, max_items=MAX_TTS_FALLBACK_PROVIDERS + 1)
            if len(parsed) > MAX_TTS_FALLBACK_PROVIDERS:
                raise ValueError("too many voice fallback providers")
        elif type(value) is not str or len(value) > 128:
            raise ValueError("invalid voice binding")
    return layer, changes, resets


def _voice_umo_for_scope(scope):
    if scope is None:
        return ""
    platform = str(getattr(scope, "platform", "") or "").strip()
    native_scope_id = str(getattr(scope, "native_scope_id", "") or "").strip()
    if not platform or not native_scope_id or native_scope_id == "*":
        return ""
    kind = getattr(getattr(scope, "kind", None), "value", getattr(scope, "kind", ""))
    message_type = "FriendMessage" if str(kind) == "private" else "GroupMessage"
    return f"{platform}:{message_type}:{native_scope_id}"


class ModelWebAPI:
    def __init__(self, controller, *, window_controller=None):
        self.controller = controller
        self._window_controller = window_controller or controller
        self._balance_lock = asyncio.Lock()
        self._laya_lock = asyncio.Lock()
        self._status_lock = asyncio.Lock()
        self._quota_api = QuotaWebEndpoints(self)

    def routes(self):
        return [
            (PREFIX + "/catalog", self.catalog, ["GET"], "Read AstrBot text provider catalog"),
            (PREFIX, self.status, ["GET"], "Read model task configuration"),
            (PREFIX + "/status", self.status, ["GET"], "Read model task configuration (alias)"),
            (PREFIX + "/stale-report", self.stale_report, ["GET"], "Scan stale provider references across all config layers"),
            (PREFIX + "/replace-stale", self.replace_stale, ["POST"], "Atomically replace a stale provider ID across config layers"),
            ("/astrbot_plugin_private_companion/models/replace-stale", self.replace_stale, ["POST"],
             "Alias for atomic stale provider replacement"),
            (PREFIX + "/maintenance", self.maintenance, ["GET"], "Read role-level token and cache diagnostics"),
            (PREFIX + "/memory", self.memory_diagnostic, ["GET"], "Read current AstrBot process memory"),
            (PREFIX + "/balance", self.balance, ["GET"], "Read the configured upstream account balance"),
            (PREFIX + "/test/storage", self.storage_test, ["POST"], "Run read-only SQLite integrity diagnostics"),
            (PREFIX + "/image-schema", self.image_schema, ["GET"],
             "Read the declared image provider field groups"),
            (PREFIX + "/configure", self.configure, ["POST"], "Save one model task configuration"),
            (PREFIX + "/defaults", self.save_defaults, ["POST"], "Save plugin global default primary and fallback providers"),
            (PREFIX + "/test", self.test, ["POST"], "Probe one registered text provider"),
            (PREFIX + "/laya", self.laya_status, ["GET"], "Read optional Laya decision model configuration"),
            (PREFIX + "/laya/save", self.laya_save, ["POST"], "Save optional Laya decision model configuration"),
            (PREFIX + "/search", self.search_status, ["GET"], "Read the DeepSeek search Provider binding"),
            (PREFIX + "/search/save", self.search_save, ["POST"], "Save the DeepSeek search Provider binding"),
            (PREFIX + "/pricing", self.pricing_status, ["GET"], "Read Pricing v2 rules, catalog sources, clusters, and FX"),
            (PREFIX + "/pricing", self.pricing_save, ["POST"], "Save Pricing v2 rules, schedules, multipliers, and FX"),
            (PREFIX + "/pricing/sync-rates", self.pricing_sync_rates, ["POST"], "Refresh live USD to CNY exchange rate"),
            (PREFIX + "/pricing/sync", self.pricing_sync_catalog, ["POST"], "Sync enabled online and New API price catalog sources"),
            (PREFIX + "/pricing/sources/toggle", self.pricing_source_toggle, ["POST"], "Toggle a price catalog source"),
            (PREFIX + "/pricing/sources/currency", self.pricing_source_currency, ["POST"], "Override New API price source currency and resync"),
            (PREFIX + "/pricing/sources/detect", self.pricing_source_detect, ["POST"], "Probe a provider for New API /api/pricing"),
            (PREFIX + "/pricing/select", self.pricing_select, ["POST"], "Persist a catalog candidate selection for a provider model"),
            (PREFIX + "/pricing/select/reset", self.pricing_select_reset, ["POST"], "Clear persisted catalog candidate selection"),
            (PREFIX + "/pricing/expr/validate", self.pricing_expr_validate, ["POST"], "Validate a tiered_expr formula with USD/CNY preview"),
            (PREFIX + "/pricing/reset", self.pricing_reset, ["POST"], "Reset custom pricing rules, schedules, multipliers, or selections"),
            (PREFIX + "/pricing/residue/clear", self.pricing_residue_clear, ["POST"], "Clear orphaned pricing overrides for deleted providers"),
            (PREFIX + "/laya/logs", self.laya_logs, ["GET"], "Read recent Laya decision events"),
            (PREFIX + "/laya/test", self.laya_test, ["POST"], "Test the Laya decision model connection"),
            (PREFIX + "/laya/decide", self.laya_decide, ["POST"], "Call Laya for one semantic decision"),
            (PREFIX + "/laya/dry-run", self.laya_dry_run, ["POST"], "Run zero-side-effect Laya decision sandbox"),
            (PREFIX + "/laya/breaker/reset", self.laya_breaker_reset, ["POST"], "Reset Laya circuit breakers"),
            (PREFIX + "/laya/multimodal/reset", self.laya_multimodal_reset, ["POST"], "Reset Laya multimodal negative cache"),
            (PREFIX + "/voice", self.voice, ["GET"], "Read live TTS bindings"),
            (PREFIX + "/voice/save", self.voice_save, ["POST"], "Save live TTS bindings"),
            (PREFIX + "/voice/test", self.voice_test, ["POST"], "Probe one loaded TTS provider"),
            (PREFIX + "/tts/providers", self.tts_providers, ["GET"], "Read manageable TTS provider configs"),
            (PREFIX + "/tts/providers/create", self.tts_provider_create, ["POST"], "Create one TTS provider from a template"),
            (PREFIX + "/tts/providers/update", self.tts_provider_update, ["POST"], "Update one TTS provider config"),
            (PREFIX + "/tts/providers/clone", self.tts_provider_clone, ["POST"], "Clone one TTS provider for a language"),
            (PREFIX + "/tts/providers/test", self.tts_provider_test, ["POST"], "Test one loaded TTS provider connection"),
            (PREFIX + "/image", self.image, ["GET"], "Read native image actions"),
            (PREFIX + "/image/save", self.image_save, ["POST"], "Save native image switches"),
            (PREFIX + "/image/test", self.image_test, ["POST"], "Check native image registration"),
            (PREFIX + "/image/prompts", self.image_prompt_captures, ["GET"], "Read current-role image prompt captures"),
            (PREFIX + "/image/prompts/settings", self.image_prompt_capture_settings, ["POST"], "Toggle current-role prompt capture"),
            (PREFIX + "/image/prompts/detail", self.image_prompt_capture_detail, ["POST"], "Read one current-role prompt capture"),
            (PREFIX + "/image/prompts/clear", self.image_prompt_capture_clear, ["POST"], "Clear current-role prompt captures"),
            (PREFIX + "/image/output", self.image_output, ["GET"], "Read the executing V2 image backend configuration"),
            (PREFIX + "/image/animation-studio/models", self.image_animation_studio_models, ["GET"],
             "List registered image routes that support animation-sheet editing"),
            (PREFIX + "/image/animation-studio/generate", self.image_animation_studio_generate, ["POST"],
             "Generate one reviewed animation-sheet edit through a registered image route"),
            (PREFIX + "/image/output/save", self.image_output_save, ["POST"], "Save the executing V2 image backend configuration"),
            (PREFIX + "/image/output/test", self.image_output_test, ["POST"], "Test one saved image API endpoint"),
            (PREFIX + "/image/output/reconnect", self.image_output_reconnect, ["POST"], "Reload the active V2 session's native providers"),
            (PREFIX + "/image/local/probe", self.image_local_probe, ["POST"], "Probe local ComfyUI or SD WebUI capabilities and diagnostics"),
            (PREFIX + "/image/local/free-vram", self.image_local_free_vram, ["POST"], "Release VRAM on a local ComfyUI or SD WebUI backend"),
            (PREFIX + "/image/comfyui/import-workflow", self.image_comfyui_import_workflow, ["POST"], "Parse raw ComfyUI API JSON and infer node mapping"),
            (PREFIX + "/image/comfyui/templates", self.image_comfyui_templates, ["GET"], "Read built-in ComfyUI templates and local model family presets"),
            (PREFIX + "/image/observability", self.image_observability, ["GET"], "Read image invocation outcomes and Content dashboard counts"),
            (PREFIX + "/image/review/providers", self.image_review_providers, ["GET"], "List loaded image-capable V2 providers"),
            *self._quota_api.routes(PREFIX),
        ]

    async def catalog(self):
        """Read the live AstrBot text provider list without requiring V2 runtime."""
        from .management_identity import authorize_dashboard_request
        from .web_api import outcome_response
        try:
            username = request.username
            await authorize_dashboard_request(
                self.controller,
                username=username,
                allow_api_key=False,
                require_runtime=False,
            )
            if request.query:
                raise TaskError("model_request_invalid", "model catalog does not accept query overrides")
            providers = await asyncio.to_thread(text_provider_catalog, self.controller)
            return {"status": "ok", "data": {"providers": providers, "source": "astrbot.provider_manager"}}
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except Exception:
            return outcome_response(Outcome.failed("model_catalog_unavailable", "AstrBot provider list is unavailable"))

    @staticmethod
    def _validate_auth_inputs(*, layer="role", allow_query_keys=(), username=None, query=None):
        if username is None:
            username = request.username
        if query is None:
            query = request.query
        if type(username) is not str or not username.strip() or username.startswith("api_key:"):
            raise TaskError("dashboard_identity_required", "sign in to the AstrBot Dashboard")
        if layer not in ("role", "window"):
            raise TaskError("model_request_invalid", "select role defaults or this conversation window")
        if query:
            if allow_query_keys:
                allowed = set(allow_query_keys)
                if (set(query.keys()) - allowed
                        or (callable(getattr(query, "getlist", None))
                            and any(len(query.getlist(key)) != 1 for key in query.keys()))):
                    raise TaskError("model_request_invalid", "model routes do not accept target overrides")
            elif (set(query.keys()) != {"layer"} or query.get("layer") != layer
                  or callable(getattr(query, "getlist", None)) and len(query.getlist("layer")) != 1):
                raise TaskError("model_request_invalid", "model routes do not accept target overrides")
        return username, query

    def _authorized(self, *, layer="role", include_status=False, authorize=True,
                    session=None, runtime=None, allow_query_keys=(),
                    username=None, query=None, observed_at=None):
        controller = self.controller
        username, _query = self._validate_auth_inputs(
            layer=layer, allow_query_keys=allow_query_keys, username=username, query=query)
        if controller._terminated:
            raise TaskError("staging_host_terminated", "plugin is stopped")
        session = session if session is not None else (controller.session or controller.last_session)
        runtime = runtime if runtime is not None else controller.runtime
        if session is None or runtime is None:
            raise TaskError("staging_not_initialized", "load the V2 profile first")
        at = observed_at if observed_at is not None else controller.now()
        operator = dashboard_operator(runtime, username, at=at)
        manager = ModelManagement(session.application, session.profile.target)
        status = require(manager.status(operator, layer=layer)) if include_status else None
        if authorize and not include_status:
            require(manager.authorize(operator))
        return session, operator, manager, status

    async def _run_authorized_read(self, work=None, *, layer="role", include_status=False,
                                   authorize=True, allow_query_keys=()):
        username, query = self._validate_auth_inputs(layer=layer, allow_query_keys=allow_query_keys)
        controller = self.controller
        async with controller._control_lock:
            if controller._terminated:
                raise TaskError("staging_host_terminated", "plugin is stopped")
            session = controller.session or controller.last_session
            runtime = controller.runtime
            if session is None or runtime is None:
                raise TaskError("staging_not_initialized", "load the V2 profile first")
            observed_at = controller.now()

        def execute():
            auth = self._authorized(
                layer=layer,
                include_status=include_status,
                authorize=authorize,
                session=session,
                runtime=runtime,
                allow_query_keys=allow_query_keys,
                username=username,
                query=query,
                observed_at=observed_at,
            )
            return work(*auth, observed_at) if work is not None else auth

        return await asyncio.to_thread(execute)

    @staticmethod
    def _response(result):
        from .web_api import outcome_response
        return outcome_response(result)

    def _host_route(self, session):
        """The exact AstrBot config and model the session's own UMO resolves to."""
        try:
            scope = session.profile.target.scope
            kind = getattr(scope.kind, "value", scope.kind)
            message_type = "FriendMessage" if str(kind) == "private" else "GroupMessage"
            umo = f"{scope.platform}:{message_type}:{scope.native_scope_id}"
            context = self.controller.context
            config = {}
            manager = getattr(context, "astrbot_config_mgr", None)
            getter = getattr(manager, "get_conf_info", None)
            if callable(getter):
                info = getter(umo) or {}
                name = str(info.get("name") or "")
                if str(info.get("id") or "") == "default" or not name:
                    name = "AstrBot 默认配置"
                config = {"id": str(info.get("id") or ""), "name": name}
            provider_id, model = "", ""
            using = getattr(context, "get_using_provider", None)
            if not callable(using):
                return {}
            if callable(using):
                provider = using(umo)
                meta = provider.meta() if callable(getattr(provider, "meta", None)) else None
                provider_id = str(getattr(meta, "id", "") or "")
                model = str(getattr(meta, "model", "") or "")
            return {"umo": umo, "config": config, "provider": provider_id, "model": model}
        except Exception:
            return {}

    OVERVIEW_MODEL_TASK_KINDS = (
        "conversation.reply",
        "vision.review",
        "screen.interpretation",
        "conversation.image_narration",
        "image.generate",
    )

    def read_overview_projection(self, session, operator, *, layer="role", bypass_cache=False):
        """Read compact model route + embedded voice/image projections for Perception overview."""
        manager = ModelManagement(session.application, session.profile.target)
        target_key = getattr(getattr(session, "profile", None), "target", None) and getattr(session.profile.target, "key", "")
        runtime = getattr(session.application, "runtime", None)
        op_scope = operator_cache_scope(operator)
        policy_epoch = effective_auth_policy_epoch(runtime, self.controller)
        cache_key = (target_key, layer, "overview", policy_epoch, op_scope) if op_scope is not None else None
        if not bypass_cache and cache_key is not None:
            hit, cached = cache_get(self.controller, "model", cache_key)
            if hit:
                auth_outcome = manager.authorize(operator)
                if not auth_outcome.is_success:
                    return auth_outcome
                return Outcome.success(cached)
        res = None
        voice_proj = None
        image_proj = None
        snap_ctx = runtime.read_snapshot() if callable(getattr(runtime, "read_snapshot", None)) else None
        if snap_ctx is not None:
            with snap_ctx:
                res = manager.overview_status(operator, layer=layer, task_kinds=self.OVERVIEW_MODEL_TASK_KINDS)
                if not res.is_success:
                    return res
                try:
                    voice_proj = self._voice_projection(session, operator)
                except Exception:
                    voice_proj = None
        else:
            res = manager.overview_status(operator, layer=layer, task_kinds=self.OVERVIEW_MODEL_TASK_KINDS)
            if not res.is_success:
                return res
            try:
                voice_proj = self._voice_projection(session, operator)
            except Exception:
                voice_proj = None
        try:
            image_proj = self._image_projection()
        except Exception:
            image_proj = None
        payload = dict(res.unwrap())
        payload["host_route"] = self._host_route(session)
        if isinstance(voice_proj, dict):
            payload["voice_projection"] = voice_proj
        if isinstance(image_proj, dict):
            payload["image_projection"] = image_proj
        if cache_key is not None and effective_auth_policy_epoch(runtime, self.controller) == policy_epoch:
            cache_set(self.controller, "model", cache_key, payload)
        return Outcome.success(payload)

    def read_status_projection(self, session, operator, *, layer="role", bypass_cache=False):
        """Read model task status + embedded voice/image projections with short-TTL caching."""
        manager = ModelManagement(session.application, session.profile.target)
        target_key = getattr(getattr(session, "profile", None), "target", None) and getattr(session.profile.target, "key", "")
        runtime = getattr(session.application, "runtime", None)
        op_scope = operator_cache_scope(operator)
        policy_epoch = effective_auth_policy_epoch(runtime, self.controller)
        cache_key = (target_key, layer, policy_epoch, op_scope) if op_scope is not None else None
        if not bypass_cache and cache_key is not None:
            hit, cached = cache_get(self.controller, "model", cache_key)
            if hit:
                auth_outcome = manager.authorize(operator)
                if not auth_outcome.is_success:
                    return auth_outcome
                return Outcome.success(cached)
        res = None
        voice_proj = None
        image_proj = None
        snap_ctx = runtime.read_snapshot() if callable(getattr(runtime, "read_snapshot", None)) else None
        if snap_ctx is not None:
            with snap_ctx:
                res = manager.status(operator, layer=layer)
                if not res.is_success:
                    return res
                try:
                    voice_proj = self._voice_projection(session, operator)
                except Exception:
                    voice_proj = None
        else:
            res = manager.status(operator, layer=layer)
            if not res.is_success:
                return res
            try:
                voice_proj = self._voice_projection(session, operator)
            except Exception:
                voice_proj = None
        try:
            image_proj = self._image_projection()
        except Exception:
            image_proj = None
        payload = dict(res.unwrap())
        payload["host_route"] = self._host_route(session)
        payload["global_defaults"] = read_global_model_defaults(self.controller)
        payload["tab_badges"] = self._tab_badges(session, operator)
        if isinstance(voice_proj, dict):
            payload["voice_projection"] = voice_proj
        if isinstance(image_proj, dict):
            payload["image_projection"] = image_proj
        projected = project_core_reply_configuration(payload)
        if cache_key is not None and effective_auth_policy_epoch(runtime, self.controller) == policy_epoch:
            cache_set(self.controller, "model", cache_key, projected)
        return Outcome.success(projected)

    async def read_balance_swr(self, session, *, force_refresh=False, allow_network=True):
        """Read configured service balance using cache-first SWR (zero network when allow_network=False)."""
        runtime = getattr(getattr(session, "application", None), "runtime", None) or getattr(self.controller, "runtime", None)
        runtime_root = getattr(runtime, "data_root", None)
        try:
            port = configured_balance_port(
                self.controller.config,
                context=getattr(self.controller, "context", None),
                runtime_root=runtime_root,
                controller=self.controller,
            )
        except (ValueError, TypeError, KeyError, UnicodeError, OverflowError):
            return {
                "configured": True, "available": False, "provider": "unknown",
                "provider_label": "余额查询", "currency_label": "额度",
                "observed_at": None, "amount": None, "state": "configuration_invalid",
            }
        if port is None:
            return {
                "configured": False, "available": False, "provider": "newapi",
                "provider_label": "NewAPI", "currency_label": "额度",
                "observed_at": None, "amount": None, "state": "not_configured",
            }
        read_cached = getattr(port, "read_cached", None)
        schedule_bg = getattr(port, "schedule_background_refresh", None)
        bg_scheduled = False
        if callable(read_cached) and not force_refresh:
            try:
                observation, _ = await asyncio.to_thread(read_cached, schedule_refresh=False, session=session)
            except Exception as error:
                if callable(schedule_bg):
                    try:
                        bg_scheduled = bool(schedule_bg(session=session))
                    except Exception:
                        bg_scheduled = False
                from .service_balance import balance_failure_data
                meta_fn = getattr(port, "balance_metadata", None)
                extra_meta = (await asyncio.to_thread(meta_fn, None)) if callable(meta_fn) else {"source_kind": "legacy_balance"}
                return {"configured": True, "available": False, "provider": port.provider,
                        "provider_label": port.provider_label, "currency_label": port.currency_label,
                        "observed_at": None, "amount": None,
                        "background_refresh_scheduled": bg_scheduled,
                        **extra_meta, **balance_failure_data(error)}
            if callable(schedule_bg):
                try:
                    bg_scheduled = bool(schedule_bg(session=session))
                except Exception:
                    bg_scheduled = False
            from .service_balance import balance_observation_data, legacy_balance_currency_context
            meta_fn = getattr(port, "balance_metadata", None)
            extra_meta = (await asyncio.to_thread(meta_fn, observation)) if callable(meta_fn) else {"source_kind": "legacy_balance"}
            if "currency_context" not in extra_meta:
                legacy_ctx = legacy_balance_currency_context(port, observation, runtime_root=runtime_root)
                if legacy_ctx is not None:
                    extra_meta = {**extra_meta, "currency_context": legacy_ctx}
            return {"configured": True, "available": True, "provider": port.provider,
                    "provider_label": port.provider_label, "state": "available",
                    "background_refresh_scheduled": bg_scheduled,
                    **extra_meta, **balance_observation_data(port, observation)}
        if not allow_network:
            return {
                "configured": True, "available": False, "provider": getattr(port, "provider", "newapi"),
                "provider_label": getattr(port, "provider_label", "NewAPI"),
                "currency_label": getattr(port, "currency_label", "额度"),
                "observed_at": None, "amount": None, "state": "unavailable", "deferred": True,
            }
        async with self._balance_lock:
            try:
                observation = await asyncio.wait_for(port.fetch(), timeout=12)
            except Exception as error:
                from .service_balance import balance_failure_data
                meta_fn = getattr(port, "balance_metadata", None)
                extra_meta = meta_fn(None) if callable(meta_fn) else {"source_kind": "legacy_balance"}
                return {"configured": True, "available": False, "provider": port.provider,
                        "provider_label": port.provider_label, "currency_label": port.currency_label,
                        "observed_at": None, "amount": None, **extra_meta, **balance_failure_data(error)}
            from .service_balance import balance_observation_data, legacy_balance_currency_context
            meta_fn = getattr(port, "balance_metadata", None)
            extra_meta = meta_fn(observation) if callable(meta_fn) else {"source_kind": "legacy_balance"}
            if "currency_context" not in extra_meta:
                legacy_ctx = legacy_balance_currency_context(port, observation, runtime_root=runtime_root)
                if legacy_ctx is not None:
                    extra_meta = {**extra_meta, "currency_context": legacy_ctx}
            return {"configured": True, "available": True, "provider": port.provider,
                    "provider_label": port.provider_label, "state": "available",
                    **extra_meta, **balance_observation_data(port, observation)}

    async def _run(self, action):
        try:
            data = None
            if action == "configure":
                data = _document_optional(await request.body(),
                    {"kind", "operation_key", "edit_token", "changes", "reset"},
                    optional=("section", "layer"))
                if (data.get("kind") == "conversation.reply" and not data.get("section")
                        and ((set(data.get("changes") or {}) | set(data.get("reset") or []))
                             & set(CORE_MANAGED_FIELDS))):
                    raise TaskError("model_configuration_host_managed",
                                    "普通回复模型由 AstrBot 当前会话管理；这里只保存对话附加提示和时段替换规则。")
            layer = data.get("layer", "role") if data is not None else request.query.get("layer", "role")
            # Capture the lifecycle-bound references under the control lock, but
            # never run synchronous SQLite/projection work on the event loop.
            # StorageRuntime already serialises its own read/write transactions.
            controller = self.controller
            async with controller._control_lock:
                session = controller.session or controller.last_session
                runtime = controller.runtime
                if controller._terminated:
                    raise TaskError("staging_host_terminated", "plugin is stopped")
                if session is None or runtime is None:
                    raise TaskError("staging_not_initialized", "load the V2 profile first")
            if action == "status":
                def _run_status_core():
                    sess, op, mgr, st = self._authorized(
                        layer=layer, authorize=False, session=session, runtime=runtime)
                    res = self.read_status_projection(sess, op, layer=layer)
                    return sess, op, mgr, st, res

                # Single-flight: concurrent WebUI tabs coalesce and hit the
                # short-TTL model projection cache instead of running parallel snapshots.
                async with self._status_lock:
                    _session, operator, manager, _status, result = (
                        await asyncio.to_thread(_run_status_core)
                    )
            elif action == "maintenance":
                def _run_maintenance_core():
                    sess, op, mgr, st = self._authorized(
                        layer=layer, authorize=False, session=session, runtime=runtime
                    )
                    settings = self._pricing_store(runtime).read_safe()
                    provider_metadata = build_provider_metadata_map(controller, sess, settings)
                    res = mgr.maintenance(op, provider_metadata=provider_metadata)
                    return sess, op, mgr, st, res

                _session, operator, manager, _status, result = await asyncio.to_thread(_run_maintenance_core)
            else:
                _session, operator, manager, _status = await asyncio.to_thread(
                    self._authorized, layer=layer, authorize=False, session=session, runtime=runtime)
                result = await asyncio.to_thread(manager.configure, operator, {**data, "layer": layer})
            if action in {"status", "configure"} and result.is_success:
                if action == "status":
                    payload = dict(result.unwrap())
                    payload["host_route"] = self._host_route(_session)
                    payload["global_defaults"] = read_global_model_defaults(self.controller)
                    payload["tab_badges"] = await asyncio.to_thread(self._tab_badges, _session, operator)
                    try:
                        payload["stale_report"] = await asyncio.to_thread(
                            scan_stale_providers,
                            self.controller,
                            runtime,
                            session=_session,
                        )
                    except Exception:
                        logger.debug("[CompanionV2] 状态接口内嵌失效模型巡检跳过", exc_info=True)
                    result = Outcome.success(payload)
                elif action == "configure":
                    invalidate_perception_cache(self.controller, "model")
                result = Outcome.success(project_core_reply_configuration(result.unwrap()))
            if action == "maintenance" and result.is_success:
                payload = dict(result.unwrap())
                try:
                    self._exchange_rate_service(runtime.data_root).maybe_schedule_background_refresh()
                except Exception:
                    logger.debug("[CompanionV2] 后台汇率刷新调度跳过", exc_info=True)
                try:
                    self._pricing_catalog_service(runtime.data_root, _session).maybe_schedule_daily_sync()
                except Exception:
                    logger.debug("[CompanionV2] 后台价格源自动同步调度跳过", exc_info=True)

                async def _safe_read_host_checks():
                    try:
                        return await asyncio.to_thread(read_host_checks, self.controller)
                    except Exception:
                        logger.exception("[CompanionV2] 排障主机检查读取失败")
                        return None

                ext_sources, main_usage, host_checks = await asyncio.gather(
                    asyncio.to_thread(read_token_sources, self.controller),
                    read_astrbot_token_usage(self.controller),
                    _safe_read_host_checks(),
                )
                payload["external_token_sources"] = ext_sources
                payload["external_token_sources"]["main"] = main_usage
                memory_source = payload["external_token_sources"].get("memory")
                if isinstance(memory_source, dict):
                    memory_source["linkage"] = await read_external_memory_summary(
                        self.controller, _session.profile.target)
                # Additive, read-only host facts.  They ride the existing
                # maintenance read (the page already refreshes it) so no new
                # polling path is introduced; a failure here must not hide the
                # role-level accounting that already succeeded.
                if host_checks is not None:
                    payload["host_checks"] = host_checks
                # External reads can take time; revalidate before returning the
                # diagnostics rather than trusting the earlier authorization.
                await asyncio.to_thread(manager.authorize, operator)
                result = Outcome.success(payload)
            return self._response(result)
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (StorageOpenError, sqlite3.Error) as error:
            logger.warning("[CompanionV2] 模型存储暂不可用 action=%s error_type=%s",
                           action, type(error).__name__)
            return self._response(Outcome.failed(
                "model_storage_unavailable", "model storage is temporarily unavailable"))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return self._response(Outcome.failed("model_request_invalid", "invalid UTF-8 model request"))

    @staticmethod
    def _badge(enabled: bool, healthy: bool, status: str, label: str, error_count: int = 0) -> dict[str, Any]:
        return {
            "enabled": bool(enabled),
            "healthy": bool(healthy),
            "status": status,
            "label": str(label),
            "error_count": max(0, int(error_count)),
        }

    def _tab_badges(self, session, operator) -> dict[str, dict[str, Any]]:
        """Build eager, lightweight (zero-network) health badges for Model Center tabs."""
        # 1. Laya / decision engine
        try:
            laya_status = self._laya_service().status()
            laya_settings = (
                laya_status.get("settings")
                if isinstance(laya_status, dict) and isinstance(laya_status.get("settings"), dict)
                else (laya_status if isinstance(laya_status, dict) else {})
            )
            laya_enabled = bool(laya_settings.get("enabled"))
            if not laya_enabled:
                laya_badge = self._badge(False, False, "off", "未启用", 0)
            else:
                mode = str(laya_settings.get("mode") or "local").strip().lower()
                if mode == "astrbot":
                    catalog = (
                        laya_status.get("astrbot_decision")
                        if isinstance(laya_status, dict) and isinstance(laya_status.get("astrbot_decision"), dict)
                        else astrbot_decision_catalog(getattr(self.controller, "context", None))
                    )
                    providers = catalog.get("providers") or []
                    chosen = str(laya_settings.get("astrbot_provider_id") or "").strip()
                    provider_ids = {str(item.get("id") or "") for item in providers if isinstance(item, dict)}
                    ready = bool(catalog.get("supported")) and bool(providers) and (
                        (not chosen and bool(catalog.get("default_provider_id") or providers))
                        or (chosen in provider_ids)
                    )
                    if ready:
                        laya_badge = self._badge(True, True, "ok", "AstrBot 原生", 0)
                    else:
                        laya_badge = self._badge(True, False, "degraded", "原生决策不可用", 1)
                elif mode == "local":
                    local_bad = (
                        laya_status.get("package_installed") is False
                        or laya_status.get("gpu_available") is False
                    )
                    if local_bad:
                        laya_badge = self._badge(True, False, "degraded", "本地运行不可用", 1)
                    else:
                        laya_badge = self._badge(True, True, "ok", "本地决策", 0)
                else:
                    endpoint = str(laya_settings.get("endpoint") or "").strip()
                    configured = bool(endpoint) and (
                        mode != "workers_ai"
                        or bool(laya_settings.get("api_key_set") or laya_settings.get("api_key_configured"))
                    )
                    if configured:
                        laya_badge = self._badge(True, True, "ok", "已启用", 0)
                    else:
                        laya_badge = self._badge(True, False, "degraded", "配置不完整", 1)
        except Exception:
            laya_badge = self._badge(False, False, "off", "未启用", 0)

        # 2. Voice / TTS
        try:
            voice_proj = self._voice_projection(session, operator)
            voice_enabled = bool(voice_proj.get("effective_voice_enabled") or voice_proj.get("voice_enabled"))
            if not voice_enabled:
                voice_badge = self._badge(False, False, "off", "未启用", 0)
            else:
                loaded_tts = {
                    str(item.get("id") or "")
                    for item in (voice_proj.get("providers") or [])
                    if isinstance(item, dict) and item.get("id")
                }
                bound_ids: list[str] = []
                active_pid = str(voice_proj.get("active_provider_id") or "").strip()
                if active_pid:
                    bound_ids.append(active_pid)
                default_pid = str(voice_proj.get("default_provider_id") or voice_proj.get("voice_provider_id") or "").strip()
                if default_pid and default_pid not in bound_ids:
                    bound_ids.append(default_pid)
                for row in voice_proj.get("languages") or ():
                    pid = str(row.get("bind") or "").strip() if isinstance(row, dict) else ""
                    if pid and pid not in bound_ids:
                        bound_ids.append(pid)
                for ch in voice_proj.get("channels") or ():
                    bindings = ch.get("bindings") if isinstance(ch, dict) else None
                    if isinstance(bindings, dict):
                        for pid in bindings.values():
                            cleaned = str(pid or "").strip()
                            if cleaned and cleaned not in bound_ids:
                                bound_ids.append(cleaned)
                missing_tts = [pid for pid in bound_ids if pid not in loaded_tts]
                catalog_state = str(voice_proj.get("catalog_state") or "").strip().lower()
                if missing_tts:
                    voice_badge = self._badge(True, False, "degraded", f"{len(missing_tts)} 项绑定失效", len(missing_tts))
                elif not loaded_tts:
                    voice_badge = self._badge(
                        True, False, "degraded",
                        "语音服务异常" if catalog_state not in ("", "ready", "ok") else "无可用语音",
                        1,
                    )
                else:
                    voice_badge = self._badge(True, True, "ok", "已启用", 0)
        except Exception:
            voice_badge = self._badge(False, False, "off", "未启用", 0)

        # 3. Image / Native drawing
        try:
            image_proj = self._image_projection()
            actions = image_proj.get("actions") or []
            enabled_rows = [row for row in actions if isinstance(row, dict) and row.get("enabled")]
            if not enabled_rows:
                image_badge = self._badge(False, False, "off", "未启用", 0)
            else:
                ready_rows = [row for row in enabled_rows if row.get("state") == "ready"]
                problem_rows = [row for row in enabled_rows if row.get("state") not in ("ready", "unsupported")]
                if ready_rows and not problem_rows:
                    image_badge = self._badge(True, True, "ok", f"{len(ready_rows)} 项就绪", 0)
                elif ready_rows:
                    image_badge = self._badge(True, False, "degraded", f"{len(problem_rows)} 项待排查", len(problem_rows))
                else:
                    image_badge = self._badge(True, False, "degraded", "执行器未就绪", max(1, len(problem_rows)))
        except Exception:
            image_badge = self._badge(False, False, "off", "未启用", 0)

        # 4. Search / DeepSeek search binding
        try:
            search_st = self._search_status()
            selected_search = str(search_st.get("deepseek_provider_id") or "").strip()
            if not selected_search:
                search_badge = self._badge(False, False, "off", "未配置", 0)
            elif search_st.get("provider_available", True):
                search_badge = self._badge(True, True, "ok", "已绑定", 0)
            else:
                search_badge = self._badge(True, False, "degraded", "Provider 不可用", 1)
        except Exception:
            search_badge = self._badge(False, False, "off", "未配置", 0)

        return {
            "laya": laya_badge,
            "voice": voice_badge,
            "image": image_badge,
            "search": search_badge,
        }

    async def status(self):
        return await self._run("status")

    async def stale_report(self):
        try:
            def _scan(session, _operator, _manager, _status, _at):
                runtime = getattr(getattr(session, "application", None), "runtime", None) or self.controller.runtime
                return scan_stale_providers(self.controller, runtime, session=session)

            report = await self._run_authorized_read(_scan)
            return self._response(Outcome.success(report))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (StorageOpenError, sqlite3.Error, OSError):
            return self._response(Outcome.failed(
                "model_stale_report_unavailable", "无法扫描失效模型引用"))

    async def replace_stale(self):
        try:
            data = _document_optional(
                await request.body(),
                {"from_provider_id", "to_provider_id"},
                optional=("scopes",),
                limit=16384,
            )
            async with self.controller._control_lock:
                session, _operator, _manager, _status = self._authorized()
                runtime = getattr(getattr(session, "application", None), "runtime", None) or self.controller.runtime
                observed_at = self.controller.now()
                result = await asyncio.to_thread(
                    replace_stale_provider,
                    self.controller,
                    runtime,
                    from_provider_id=data["from_provider_id"],
                    to_provider_id=data["to_provider_id"],
                    scopes=data.get("scopes"),
                    session=session,
                    now=observed_at,
                )
                _invalidate_stale_caches(self.controller, session=session)
            return self._response(Outcome.success(result))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (StorageOpenError, sqlite3.Error, OSError):
            return self._response(Outcome.failed(
                "model_stale_replace_failed", "替换失效模型引用时写入失败"))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return self._response(Outcome.failed("model_request_invalid", "失效模型替换请求格式无效"))

    async def maintenance(self):
        from .http_etag import conditional_response
        result = await self._run("maintenance")
        return conditional_response(result, req=request, ignore_keys=("generated_at", "observed_at", "sampled_at"))

    async def memory_diagnostic(self):
        try:
            payload = await self._run_authorized_read(lambda *_: process_memory_snapshot())
            return self._response(Outcome.success(payload))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (OSError, RuntimeError, ValueError, TypeError, KeyError, UnicodeError):
            return self._response(Outcome.failed(
                "model_memory_diagnostic_unavailable", "process memory could not be sampled"))

    async def balance(self):
        try:
            try:
                force_refresh = request.query.get("refresh") in ("1", "true")
            except RuntimeError:
                force_refresh = False
            session, _op, _mgr, _status = await self._run_authorized_read(allow_query_keys=("refresh",))
            data = await self.read_balance_swr(session, force_refresh=force_refresh, allow_network=True)
            return self._response(Outcome.success(data))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return self._response(Outcome.failed("model_request_invalid", "invalid balance query request"))

    async def storage_test(self):
        try:
            data = _document(await request.body(), {"check"}, limit=1024)
            if data["check"] != "sqlite":
                raise ValueError("unsupported storage check")
            started = monotonic()
            result = await self._run_authorized_read(
                lambda _session, operator, manager, _status, _at: manager.check_storage(operator)
            )
            if result.is_success:
                result = Outcome.success({**result.unwrap(),
                    "elapsed_ms": round((monotonic() - started) * 1000)})
            return self._response(result)
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (StorageOpenError, sqlite3.Error) as error:
            logger.warning("[CompanionV2] 模型存储检查暂不可用 error_type=%s", type(error).__name__)
            return self._response(Outcome.failed(
                "model_storage_unavailable", "model storage is temporarily unavailable"))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return self._response(Outcome.failed("model_request_invalid", "invalid storage check request"))

    async def configure(self):
        return await self._run("configure")

    async def save_defaults(self):
        try:
            data = _document_optional(await request.body(), {"provider_id"},
                optional=("fallback_provider_id", "fallback_provider_ids",
                          "conversation_temperature", "background_temperature_locked",
                          "background_reasoning_policy", "background_thinking_max_output_tokens",
                          "background_streaming_policy"), limit=32768)
            async with self.controller._control_lock:
                _session, _operator, _manager, status = self._authorized(include_status=True)
                allowed_ids = {item["id"] for item in status.get("providers", [])
                               if "text" in (item.get("capabilities") or ())}
            saved = await save_global_model_defaults(self.controller, data, allowed_provider_ids=allowed_ids)
            invalidate_perception_cache(self.controller, "model")
            return self._response(Outcome.success(saved))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except HostControlError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return self._response(Outcome.failed("model_defaults_invalid", "invalid global model defaults request"))
        except OSError:
            return self._response(Outcome.failed("account_config_save_failed", "global model defaults could not be saved"))

    async def test(self):
        try:
            data = _document(await request.body(), {"provider_id"}, limit=1024)
            provider_id = data["provider_id"]
            if type(provider_id) is not str or not provider_id or len(provider_id) > 128:
                raise ValueError("invalid provider id")
            async with self.controller._control_lock:
                _session, _operator, _manager, status = self._authorized(include_status=True)
                if provider_id not in {item["id"] for item in status["providers"]}:
                    raise TaskError("model_provider_unavailable", "provider has no V2 adapter")
                base = getattr(self.controller, "controller", self.controller)
                model = next((item for item in (base.session or base.last_session).models
                              if item.provider_id == provider_id), None)
                if model is None:
                    raise TaskError("model_provider_unavailable", "provider has no live V2 adapter")
            started = monotonic()
            try:
                await asyncio.wait_for(model.probe(), timeout=MODEL_PROBE_TIMEOUT_SECONDS)
                result, code = "ok", ""
            except asyncio.TimeoutError:
                result, code = "unknown", "model_probe_timeout"
            except Exception as error:
                logger.warning("[CompanionV2] 模型探测失败 provider=%s error=%s",
                               provider_id, _probe_error_summary(error))
                result, code = "unknown", "model_probe_failed"
            async with self.controller._control_lock:
                self._authorized()
                base = getattr(self.controller, "controller", self.controller)
                if model not in (base.session or base.last_session).models:
                    raise TaskError("model_provider_changed", "provider changed during probe")
            return self._response(Outcome.success({"provider_id": provider_id, "status": result,
                "latency_ms": round((monotonic() - started) * 1000), "code": code}))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return self._response(Outcome.failed("model_request_invalid", "invalid probe request"))

    def _laya_service(self):
        """Use the same global configuration as every live conversation."""
        from .laya_client import LayaDecisionClient, build_laya_decision_service
        root = Path(getattr(self.controller, "data_root", Path.cwd())).resolve()
        session = getattr(self.controller, "session", None) or getattr(self.controller, "last_session", None)
        application = getattr(session, "application", None)
        target = getattr(getattr(session, "profile", None), "target", None)
        runtime = getattr(application, "runtime", None) or getattr(self.controller, "runtime", None)
        return build_laya_decision_service(
            root,
            runtime=runtime,
            context=target,
            client_factory=LayaDecisionClient,
            astrbot_context=getattr(self.controller, "context", None),
            config=lambda: getattr(self.controller, "config", None),
        )

    def _search_settings_store(self):
        return SearchSettingsStore(Path(getattr(self.controller, "data_root", Path.cwd())))

    def _search_status(self):
        from .news import deepseek_provider_catalog
        values = self._search_settings_store().read()
        providers = deepseek_provider_catalog(self.controller.context)
        selected = values["deepseek_provider_id"]
        return {**values, "providers": providers,
                "provider_available": not selected or any(item["id"] == selected for item in providers),
                "configuration_scope": "global"}

    async def search_status(self):
        try:
            status = await self._run_authorized_read(lambda *_: self._search_status())
            return self._response(Outcome.success(status))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except SearchSettingsError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (StorageOpenError, OSError, ValueError):
            return self._response(Outcome.failed("search_config_unavailable", "无法读取搜索服务配置"))

    async def search_save(self):
        try:
            data = _document(await request.body(), {"revision", "changes"}, limit=8192)
            if type(data["changes"]) is not dict:
                raise ValueError("invalid search changes")
            async with self.controller._control_lock:
                self._authorized()
                self._search_settings_store().update(data["revision"], data["changes"])
                status = self._search_status()
            invalidate_perception_cache(self.controller, "model")
            return self._response(Outcome.success(status))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except SearchSettingsError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return self._response(Outcome.failed("search_config_invalid", "搜索服务配置字段无效"))

    def _pricing_store(self, runtime) -> PricingSettingsStore:
        return PricingSettingsStore(Path(runtime.data_root))

    def _pricing_catalog_store(self, runtime) -> PriceCatalogStore:
        return PriceCatalogStore(Path(runtime.data_root))

    def _exchange_rate_service(self, runtime_root) -> ExchangeRateService:
        base = getattr(self.controller, "controller", self.controller)
        services = getattr(base, "_exchange_rate_services", None)
        if not isinstance(services, dict):
            services = {}
            try:
                setattr(base, "_exchange_rate_services", services)
            except Exception:
                pass
        key = str(Path(runtime_root).resolve())
        service = services.get(key)
        if service is None:
            service = ExchangeRateService(
                PricingSettingsStore(Path(runtime_root)),
                now=getattr(base, "now", None),
                proxy_resolver=lambda: read_astrbot_http_proxy(self.controller),
            )
            services[key] = service
        return service

    def _pricing_catalog_service(self, runtime_root, session=None) -> PricingCatalogService:
        base = getattr(self.controller, "controller", self.controller)
        services = getattr(base, "_pricing_catalog_services", None)
        if not isinstance(services, dict):
            services = {}
            try:
                setattr(base, "_pricing_catalog_services", services)
            except Exception:
                pass
        key = str(Path(runtime_root).resolve())
        service = services.get(key)
        if service is None:
            import inspect
            from .quota_service import get_quota_watch_service

            def _connections():
                _p, _s, conns = collect_provider_inventory(self.controller, session)
                return conns

            def _quota_station_resolver(origin: str):
                try:
                    qsvc = get_quota_watch_service(self.controller, Path(runtime_root))
                    return qsvc.resolve_station_for_origin(origin, session=session)
                except Exception:
                    return None

            init_kwargs: dict[str, Any] = {
                "now": getattr(base, "now", None),
                "proxy_resolver": lambda: read_astrbot_http_proxy(self.controller),
                "connections_resolver": _connections,
            }
            try:
                if "quota_station_resolver" in inspect.signature(PricingCatalogService.__init__).parameters:
                    init_kwargs["quota_station_resolver"] = _quota_station_resolver
            except (TypeError, ValueError):
                pass

            service = PricingCatalogService(
                PricingSettingsStore(Path(runtime_root)),
                PriceCatalogStore(Path(runtime_root)),
                **init_kwargs,
            )
            setter = getattr(service, "set_quota_station_resolver", None)
            if callable(setter):
                setter(_quota_station_resolver)
            elif hasattr(service, "_quota_station_resolver"):
                try:
                    service._quota_station_resolver = _quota_station_resolver
                except Exception:
                    pass
            services[key] = service
        return service

    async def _authorize_pricing(self):
        async with self.controller._control_lock:
            session = self.controller.session or self.controller.last_session
            runtime = self.controller.runtime
            if self.controller._terminated:
                raise TaskError("staging_host_terminated", "plugin is stopped")
            if session is None or runtime is None:
                raise TaskError("staging_not_initialized", "load the V2 profile first")
        return await asyncio.to_thread(self._authorized, session=session, runtime=runtime)

    async def _build_pricing_response(self, session, operator, manager, runtime, settings) -> dict:
        catalog = await asyncio.to_thread(self._pricing_catalog_store(runtime).read_safe)
        host_route = self._host_route(session)
        try:
            status_outcome = await asyncio.to_thread(manager.status, operator)
            model_status = status_outcome.unwrap() if status_outcome.is_success else None
        except Exception:
            model_status = None
        runtime_models = await read_provider_stat_runtime_models(self.controller)
        return await asyncio.to_thread(
            build_pricing_payload,
            controller=self.controller,
            session=session,
            runtime=runtime,
            settings=settings,
            catalog=catalog,
            host_route=host_route,
            model_status=model_status,
            runtime_models=runtime_models,
        )

    async def pricing_status(self):
        try:
            session, operator, manager, _status = await self._authorize_pricing()
            runtime = getattr(getattr(session, "application", None), "runtime", None) or self.controller.runtime
            settings = await asyncio.to_thread(self._pricing_store(runtime).read)
            try:
                self._exchange_rate_service(runtime.data_root).maybe_schedule_background_refresh()
            except Exception:
                logger.debug("[CompanionV2] 汇率后台刷新调度跳过", exc_info=True)
            try:
                self._pricing_catalog_service(runtime.data_root, session).maybe_schedule_daily_sync()
            except Exception:
                logger.debug("[CompanionV2] 价格源后台同步调度跳过", exc_info=True)
            payload = await self._build_pricing_response(session, operator, manager, runtime, settings)
            return self._response(Outcome.success(payload))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except PricingSettingsError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (OSError, ValueError):
            return self._response(Outcome.failed("pricing_config_unavailable", "无法读取模型计价配置"))

    async def pricing_save(self):
        try:
            data = _document(await request.body(), {"revision", "changes"}, limit=524_288)
            if type(data["changes"]) is not dict:
                raise ValueError("invalid pricing changes")
            session, operator, manager, _status = await self._authorize_pricing()
            runtime = getattr(getattr(session, "application", None), "runtime", None) or self.controller.runtime
            updated = await asyncio.to_thread(
                self._pricing_store(runtime).update, data["revision"], data["changes"]
            )
            payload = await self._build_pricing_response(session, operator, manager, runtime, updated)
            return self._response(Outcome.success(payload))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except PricingSettingsError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return self._response(Outcome.failed("pricing_config_invalid", "模型计价配置字段无效"))

    async def pricing_sync_rates(self):
        try:
            raw = await request.body()
            if raw and raw.strip():
                _document_optional(raw, set(), optional=(), limit=1024)
            session, operator, manager, _status = await self._authorize_pricing()
            runtime = getattr(getattr(session, "application", None), "runtime", None) or self.controller.runtime
            fx_service = self._exchange_rate_service(runtime.data_root)
            sync_result = await fx_service.sync_now()
            session, operator, manager, _status = await self._authorize_pricing()
            runtime = getattr(getattr(session, "application", None), "runtime", None) or self.controller.runtime
            settings = await asyncio.to_thread(self._pricing_store(runtime).read)
            payload = await self._build_pricing_response(session, operator, manager, runtime, settings)
            return self._response(Outcome.success({**payload, "sync": sync_result}))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except PricingSettingsError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return self._response(Outcome.failed("pricing_sync_invalid", "汇率刷新请求无效"))

    async def pricing_sync_catalog(self):
        try:
            raw = await request.body()
            source_ids = None
            if raw and raw.strip():
                data = _document_optional(raw, set(), optional=("source_ids",), limit=4096)
                if "source_ids" in data and data["source_ids"] is not None:
                    if (
                        type(data["source_ids"]) is not list
                        or len(data["source_ids"]) > 64
                        or any(type(s) is not str or not s.strip() for s in data["source_ids"])
                    ):
                        raise ValueError("invalid source_ids")
                    source_ids = [s.strip() for s in data["source_ids"]]
            session, operator, manager, _status = await self._authorize_pricing()
            runtime = getattr(getattr(session, "application", None), "runtime", None) or self.controller.runtime
            _p, _s, connections = await asyncio.to_thread(collect_provider_inventory, self.controller, session)
            catalog_service = self._pricing_catalog_service(runtime.data_root, session)
            sync_result = await catalog_service.sync_sources(
                source_ids=source_ids, connections=connections, record_daily_timestamp=True
            )
            session, operator, manager, _status = await self._authorize_pricing()
            runtime = getattr(getattr(session, "application", None), "runtime", None) or self.controller.runtime
            settings = await asyncio.to_thread(self._pricing_store(runtime).read)
            payload = await self._build_pricing_response(session, operator, manager, runtime, settings)
            return self._response(Outcome.success({**payload, "sync": sync_result}))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except PricingSettingsError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return self._response(Outcome.failed("pricing_sync_invalid", "价格源同步请求无效"))

    async def pricing_source_toggle(self):
        try:
            data = _document_optional(
                await request.body(),
                {"source_id", "enabled"},
                optional=("sync", "revision"),
                limit=4096,
            )
            source_id = data["source_id"]
            enabled = data["enabled"]
            do_sync = data.get("sync", False)
            revision = data.get("revision")
            if type(source_id) is not str or not source_id.strip() or type(enabled) is not bool or type(do_sync) is not bool:
                raise ValueError("invalid source toggle")
            if revision is not None and type(revision) is not str:
                raise ValueError("invalid revision")
            session, operator, manager, _status = await self._authorize_pricing()
            runtime = getattr(getattr(session, "application", None), "runtime", None) or self.controller.runtime
            updated = await asyncio.to_thread(
                self._pricing_store(runtime).set_source_enabled,
                source_id.strip(),
                enabled,
                revision=revision,
            )
            sync_result = None
            if enabled and do_sync:
                _p, _s, connections = await asyncio.to_thread(collect_provider_inventory, self.controller, session)
                catalog_service = self._pricing_catalog_service(runtime.data_root, session)
                sync_result = await catalog_service.sync_sources(
                    source_ids=[source_id.strip()], connections=connections
                )
                updated = await asyncio.to_thread(self._pricing_store(runtime).read)
            payload = await self._build_pricing_response(session, operator, manager, runtime, updated)
            return self._response(Outcome.success({
                **payload,
                "source_id": source_id.strip(),
                "enabled": enabled,
                "sync": sync_result,
            }))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except PricingSettingsError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return self._response(Outcome.failed("pricing_source_invalid", "价格源切换请求无效"))

    async def pricing_source_currency(self):
        try:
            data = _document_optional(
                await request.body(),
                {"source_id", "currency_override"},
                optional=("sync", "revision", "fiat_per_base_unit"),
                limit=4096,
            )
            source_id = data["source_id"]
            currency_override = data["currency_override"]
            do_sync = data.get("sync", True)
            revision = data.get("revision")
            has_fiat_rate = "fiat_per_base_unit" in data
            raw_fiat_rate = data.get("fiat_per_base_unit") if has_fiat_rate else ...
            if (
                type(source_id) is not str or not source_id.strip()
                or type(currency_override) is not str
                or currency_override not in ("auto", "CNY", "USD")
                or type(do_sync) is not bool
            ):
                raise ValueError("invalid source currency override")
            if revision is not None and type(revision) is not str:
                raise ValueError("invalid revision")
            if has_fiat_rate and raw_fiat_rate is not None:
                if isinstance(raw_fiat_rate, bool) or type(raw_fiat_rate) not in (int, float):
                    raise ValueError("invalid fiat_per_base_unit")
            sid = source_id.strip()
            session, operator, manager, _status = await self._authorize_pricing()
            runtime = getattr(getattr(session, "application", None), "runtime", None) or self.controller.runtime
            updated = await asyncio.to_thread(
                self._pricing_store(runtime).set_source_currency_override,
                sid,
                currency_override,
                fiat_per_base_unit=raw_fiat_rate,
                revision=revision,
            )
            sync_result = None
            if do_sync:
                _p, _s, connections = await asyncio.to_thread(collect_provider_inventory, self.controller, session)
                catalog_service = self._pricing_catalog_service(runtime.data_root, session)
                sync_result = await catalog_service.sync_sources(
                    source_ids=[sid], connections=connections
                )
                updated = await asyncio.to_thread(self._pricing_store(runtime).read)
            payload = await self._build_pricing_response(session, operator, manager, runtime, updated)
            return self._response(Outcome.success({
                **payload,
                "source_id": sid,
                "currency_override": currency_override,
                "sync": sync_result,
            }))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except PricingSettingsError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return self._response(Outcome.failed("pricing_source_invalid", "价格源币种设置请求无效"))

    async def pricing_source_detect(self):
        try:
            data = _document_optional(
                await request.body(),
                {"provider_id"},
                optional=("enable",),
                limit=4096,
            )
            provider_id = data["provider_id"]
            enable = data.get("enable", True)
            if type(provider_id) is not str or not provider_id.strip() or len(provider_id) > 128 or type(enable) is not bool:
                raise ValueError("invalid detect request")
            pid = provider_id.strip()
            session, operator, manager, _status = await self._authorize_pricing()
            runtime = getattr(getattr(session, "application", None), "runtime", None) or self.controller.runtime
            providers_by_id, _suppliers, connections = await asyncio.to_thread(
                collect_provider_inventory, self.controller, session
            )
            conn = connections.get(pid)
            if not conn or not conn.get("api_base"):
                return self._response(Outcome.failed("pricing_detect_unavailable", "该供应商未配置可探测的接口地址"))
            catalog_service = self._pricing_catalog_service(runtime.data_root, session)
            prov_info = providers_by_id.get(pid) or {}
            detection = await catalog_service.detect_newapi_source(
                provider_id=pid,
                api_base=conn["api_base"],
                api_key=conn.get("api_key", ""),
                proxy=conn.get("proxy", ""),
                supplier_label=conn.get("supplier_name") or prov_info.get("supplier_name") or pid,
                cluster_id=conn.get("cluster_id") or prov_info.get("cluster_id") or pid,
                enable=enable,
                live_provider_ids=frozenset(connections),
            )
            session, operator, manager, _status = await self._authorize_pricing()
            runtime = getattr(getattr(session, "application", None), "runtime", None) or self.controller.runtime
            settings = await asyncio.to_thread(self._pricing_store(runtime).read)
            payload = await self._build_pricing_response(session, operator, manager, runtime, settings)
            return self._response(Outcome.success({**payload, "detection": detection}))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except PricingSettingsError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return self._response(Outcome.failed("pricing_detect_invalid", "New API 探测请求无效"))

    async def pricing_select(self):
        try:
            data = _document_optional(
                await request.body(),
                {"provider_id", "model", "price_key"},
                optional=("revision",),
                limit=4096,
            )
            pid = data["provider_id"]
            model = data["model"]
            price_key = data["price_key"]
            revision = data.get("revision")
            if (
                type(pid) is not str or not pid.strip()
                or type(model) is not str or not model.strip()
                or type(price_key) is not str or not price_key.strip()
            ):
                raise ValueError("invalid price selection")
            if revision is not None and type(revision) is not str:
                raise ValueError("invalid revision")
            session, operator, manager, _status = await self._authorize_pricing()
            runtime = getattr(getattr(session, "application", None), "runtime", None) or self.controller.runtime
            existing = await asyncio.to_thread(self._pricing_catalog_store(runtime).get_price, price_key.strip())
            if existing is None:
                return self._response(Outcome.failed("pricing_candidate_not_found", "未在当前价格目录中找到该候选价格"))
            updated = await asyncio.to_thread(
                self._pricing_store(runtime).set_price_selection,
                pid.strip(),
                model.strip(),
                price_key.strip(),
                revision=revision,
            )
            payload = await self._build_pricing_response(session, operator, manager, runtime, updated)
            return self._response(Outcome.success(payload))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except PricingSettingsError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return self._response(Outcome.failed("pricing_select_invalid", "价格源选择请求无效"))

    async def pricing_select_reset(self):
        try:
            data = _document_optional(
                await request.body(),
                {"provider_id"},
                optional=("model", "revision"),
                limit=4096,
            )
            pid = data["provider_id"]
            model = data.get("model")
            revision = data.get("revision")
            if type(pid) is not str or not pid.strip():
                raise ValueError("invalid provider_id")
            if model is not None and type(model) is not str:
                raise ValueError("invalid model")
            if revision is not None and type(revision) is not str:
                raise ValueError("invalid revision")
            session, operator, manager, _status = await self._authorize_pricing()
            runtime = getattr(getattr(session, "application", None), "runtime", None) or self.controller.runtime
            updated = await asyncio.to_thread(
                self._pricing_store(runtime).clear_price_selection,
                pid.strip(),
                model=model,
                revision=revision,
            )
            payload = await self._build_pricing_response(session, operator, manager, runtime, updated)
            return self._response(Outcome.success(payload))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except PricingSettingsError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return self._response(Outcome.failed("pricing_select_invalid", "清除价格源选择请求无效"))

    async def pricing_expr_validate(self):
        try:
            data = _document_optional(
                await request.body(),
                set(),
                optional=("expr", "tiers", "default_expr", "cluster_multiplier", "currency", "sample"),
                limit=32_768,
            )
            session, _operator, _manager, _status = await self._authorize_pricing()
            runtime = getattr(getattr(session, "application", None), "runtime", None) or self.controller.runtime
            settings = await asyncio.to_thread(self._pricing_store(runtime).read_safe)
            usd_cny_rate = effective_usd_cny_rate(settings)
            sample = data.get("sample")
            if sample is not None and type(sample) is not dict:
                raise ValueError("invalid sample")
            if "currency" in data and data["currency"] is not None:
                if type(data["currency"]) is not str or data["currency"] not in ("USD", "CNY"):
                    raise ValueError("invalid currency")
            rule_payload = {k: v for k, v in data.items() if k != "sample"}
            result = await asyncio.to_thread(
                validate_tiered_expr_rule, rule_payload, usd_cny_rate=usd_cny_rate, sample=sample
            )
            return self._response(Outcome.success(result))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return self._response(Outcome.failed("pricing_expr_invalid", "表达式验证请求无效"))

    async def pricing_reset(self):
        try:
            raw = await request.body()
            data = (
                _document_optional(raw, set(), optional=("scope", "provider_id", "revision"), limit=4096)
                if raw and raw.strip()
                else {}
            )
            scope = data.get("scope", "all")
            provider_id = data.get("provider_id")
            revision = data.get("revision")
            if type(scope) is not str:
                raise ValueError("invalid scope")
            if provider_id is not None and type(provider_id) is not str:
                raise ValueError("invalid provider_id")
            if revision is not None and type(revision) is not str:
                raise ValueError("invalid revision")
            session, operator, manager, _status = await self._authorize_pricing()
            runtime = getattr(getattr(session, "application", None), "runtime", None) or self.controller.runtime
            updated = await asyncio.to_thread(
                self._pricing_store(runtime).reset_pricing,
                scope=scope,
                provider_id=provider_id,
                revision=revision,
            )
            payload = await self._build_pricing_response(session, operator, manager, runtime, updated)
            return self._response(Outcome.success(payload))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except PricingSettingsError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return self._response(Outcome.failed("pricing_reset_invalid", "重置计价配置请求无效"))

    async def pricing_residue_clear(self):
        try:
            raw = await request.body()
            data = (
                _document_optional(raw, set(), optional=("provider_ids", "revision"), limit=8192)
                if raw and raw.strip()
                else {}
            )
            raw_ids = data.get("provider_ids")
            revision = data.get("revision")
            target_ids = None
            if raw_ids is not None:
                if (
                    type(raw_ids) is not list
                    or len(raw_ids) > 256
                    or any(type(p) is not str or not p.strip() for p in raw_ids)
                ):
                    raise ValueError("invalid provider_ids")
                target_ids = {p.strip() for p in raw_ids}
            if revision is not None and type(revision) is not str:
                raise ValueError("invalid revision")
            session, operator, manager, _status = await self._authorize_pricing()
            runtime = getattr(getattr(session, "application", None), "runtime", None) or self.controller.runtime
            providers_by_id, _suppliers, _conns = await asyncio.to_thread(
                collect_provider_inventory, self.controller, session
            )
            configured_pids = set(providers_by_id)
            configured_cids = {info["cluster_id"] for info in providers_by_id.values()}
            updated, cleared = await asyncio.to_thread(
                self._pricing_store(runtime).clear_residue,
                configured_provider_ids=configured_pids,
                configured_cluster_ids=configured_cids,
                target_provider_ids=target_ids,
                revision=revision,
            )
            payload = await self._build_pricing_response(session, operator, manager, runtime, updated)
            return self._response(Outcome.success({**payload, "cleared_provider_ids": cleared}))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except PricingSettingsError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return self._response(Outcome.failed("pricing_residue_invalid", "清理已删除供应商残留请求无效"))

    @staticmethod
    def _laya_error(error):
        return getattr(error, "code", "laya_unavailable"), str(getattr(error, "reason", error))

    @staticmethod
    def _laya_client_failure(error, service=None):
        """Build an ok-enveloped failure payload so the host bridge keeps safe reasons."""
        api_key = ""
        fallback_api_key = ""
        if service is not None:
            try:
                raw = service.store.raw()
                api_key = str(raw.get("api_key") or "")
                fallback_api_key = str(raw.get("fallback_api_key") or "")
            except Exception:
                api_key = ""
                fallback_api_key = ""
        code = getattr(error, "code", "laya_unavailable")
        reason = safe_laya_client_error_reason(error, api_key=api_key)
        if fallback_api_key and fallback_api_key in reason:
            reason = reason.replace(fallback_api_key, "<hidden>")
        logger.warning(
            "[CompanionV2] Laya 请求失败 code=%s status=%s error=%s",
            code,
            getattr(error, "http_status", None),
            reason,
        )
        return {
            "status": "failed",
            "code": code,
            "reason": reason,
        }

    async def laya_status(self):
        try:
            def _load(*_args):
                payload = self._laya_service().status()
                payload.setdefault("astrbot_decision", astrbot_decision_catalog(getattr(self.controller, "context", None)))
                return decorate_laya_payload(payload, astrbot_context=getattr(self.controller, "context", None))

            payload = await self._run_authorized_read(_load)
            return self._response(Outcome.success(payload))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (LayaSettingsError, OSError, ValueError) as error:
            code, reason = self._laya_error(error)
            return self._response(Outcome.failed(code, reason))

    async def laya_save(self):
        try:
            data = _document(await request.body(), {"revision", "changes"}, limit=16000)
            if type(data["changes"]) is not dict:
                raise ValueError("invalid Laya changes")

            def _save(*_args):
                service = self._laya_service()
                service.save(data["revision"], data["changes"])
                payload = service.status()
                payload.setdefault("astrbot_decision", astrbot_decision_catalog(getattr(self.controller, "context", None)))
                return decorate_laya_payload(payload, astrbot_context=getattr(self.controller, "context", None))

            payload = await self._run_authorized_read(_save)
            invalidate_perception_cache(self.controller, "model")
            return self._response(Outcome.success(payload))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (LayaSettingsError, ValueError, TypeError, KeyError, UnicodeError,
                RecursionError, OverflowError) as error:
            code, reason = self._laya_error(error)
            return self._response(Outcome.failed(code, reason))

    async def laya_logs(self):
        try:
            query = request.query or {}
            scope = query.get("scope", "all")

            def load_logs(*_args):
                if scope not in ("all", "current"):
                    raise TaskError("model_request_invalid", "invalid Laya log scope")
                service = self._laya_service()
                data = service.recent() if scope == "current" else service.recent(all_origins=True)
                data["scope"] = scope
                return data

            data = await self._run_authorized_read(load_logs, allow_query_keys={"scope"})
            return self._response(Outcome.success(data))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (LayaSettingsError, OSError, ValueError) as error:
            code, reason = self._laya_error(error)
            return self._response(Outcome.failed(code, reason))

    async def laya_test(self):
        service = None
        try:
            _document(await request.body(), set(), limit=1024)

            def _prep(*_args):
                svc = self._laya_service()
                svc.set_trace(source="probe")
                return svc

            service = await self._run_authorized_read(_prep)
            async with self._laya_lock:
                result = await service.test()
            return self._response(Outcome.success(result))
        except LayaClientError as error:
            return self._response(Outcome.success(self._laya_client_failure(error, service)))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (LayaSettingsError, OSError, ValueError, TypeError,
                KeyError, UnicodeError, RecursionError, OverflowError) as error:
            code, reason = self._laya_error(error)
            return self._response(Outcome.failed(code, reason))

    async def laya_decide(self):
        service = None
        try:
            data = _document(await request.body(), {"facts"}, limit=32000)
            if type(data["facts"]) is not dict:
                raise ValueError("facts must be an object")

            def _prep(*_args):
                svc = self._laya_service()
                svc.set_trace(source="dashboard_preview")
                return svc

            service = await self._run_authorized_read(_prep)
            async with self._laya_lock:
                result = await service.decide(data["facts"])
            return self._response(Outcome.success(result))
        except LayaClientError as error:
            return self._response(Outcome.success(self._laya_client_failure(error, service)))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (LayaSettingsError, OSError, ValueError, TypeError,
                KeyError, UnicodeError, RecursionError, OverflowError) as error:
            code, reason = self._laya_error(error)
            return self._response(Outcome.failed(code, reason))

    async def laya_dry_run(self):
        try:
            data = _document_optional(
                await request.body(),
                {"text"},
                optional=("scope_kind", "compare_bundle"),
                limit=16000,
            )
            text = data["text"]
            if type(text) is not str or not text.strip() or len(text) > 4000:
                raise ValueError("试测文本不能为空且不能超过 4000 字")
            raw_scope = data.get("scope_kind")
            if raw_scope is not None and (type(raw_scope) is not str or raw_scope not in {"private", "group"}):
                raise ValueError("scope_kind 必须是 private 或 group")
            compare_bundle = data.get("compare_bundle", False)
            if type(compare_bundle) is not bool:
                raise ValueError("compare_bundle 必须是布尔值")

            def _authorize_and_store(*_args):
                service = self._laya_service()
                default_scope = "group" if getattr(getattr(service.scope, "kind", None), "value", "") == "group" else "private"
                return service.store, raw_scope or default_scope

            store, resolved_scope = await self._run_authorized_read(_authorize_and_store)
            from .laya_client import LayaDecisionClient
            from .laya_dry_run import run_laya_dry_run
            async with self._laya_lock:
                result = await run_laya_dry_run(
                    store,
                    text=text,
                    scope_kind=resolved_scope,
                    compare_bundle=compare_bundle,
                    client_factory=LayaDecisionClient,
                    astrbot_context=getattr(self.controller, "context", None),
                    plugin_config=getattr(self.controller, "config", None),
                )
            return self._response(Outcome.success(result))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (LayaSettingsError, OSError, ValueError, TypeError,
                KeyError, UnicodeError, RecursionError, OverflowError) as error:
            code, reason = self._laya_error(error)
            return self._response(Outcome.failed(code, reason))

    async def laya_breaker_reset(self):
        try:
            _document(await request.body(), set(), limit=1024)

            def _reset(*_args):
                payload = self._laya_service().reset_breakers()
                payload.setdefault("astrbot_decision", astrbot_decision_catalog(getattr(self.controller, "context", None)))
                return decorate_laya_payload(payload, astrbot_context=getattr(self.controller, "context", None))

            payload = await self._run_authorized_read(_reset)
            return self._response(Outcome.success(payload))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (LayaSettingsError, OSError, ValueError) as error:
            code, reason = self._laya_error(error)
            return self._response(Outcome.failed(code, reason))

    async def laya_multimodal_reset(self):
        try:
            _document(await request.body(), set(), limit=1024)

            def _reset(*_args):
                payload = self._laya_service().reset_multimodal_cache()
                payload.setdefault("astrbot_decision", astrbot_decision_catalog(getattr(self.controller, "context", None)))
                return decorate_laya_payload(payload, astrbot_context=getattr(self.controller, "context", None))

            payload = await self._run_authorized_read(_reset)
            return self._response(Outcome.success(payload))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (LayaSettingsError, OSError, ValueError) as error:
            code, reason = self._laya_error(error)
            return self._response(Outcome.failed(code, reason))

    @staticmethod
    def _voice_layer_query():
        query = request.query
        if not query:
            return "role"
        if set(query.keys()) - {"layer"} or (
            callable(getattr(query, "getlist", None)) and any(len(query.getlist(key)) != 1 for key in query.keys())
        ):
            raise TaskError("model_request_invalid", "model routes do not accept target overrides")
        layer = query.get("layer", "role")
        if layer not in ("role", "window"):
            raise TaskError("model_request_invalid", "select role defaults or this conversation window")
        return layer

    def _controller_for_voice_layer(self, layer):
        return self._window_controller if layer == "window" else self.controller

    def _voice_projection(self, session, operator, *, layer="role", target=None):
        resolved_layer = ConfigLayer(layer) if layer in ("role", "window") else ConfigLayer.ROLE

        def _make_manager(for_layer):
            if target is not None:
                return ReplyManagement(session.application, target=target, layer=for_layer)
            return ReplyManagement(session.application, session.profile.target, layer=for_layer)

        status = require(_make_manager(resolved_layer).status(operator, settings_only=True))
        settings = status["settings"]
        effective_settings = settings
        role_defaults = {}
        active_channel = ""
        target_ctx = target if target is not None else getattr(session.profile, "target", None)
        scope_kind = getattr(getattr(target_ctx, "scope", None), "kind", None)
        if scope_kind is not None and getattr(scope_kind, "value", "") in VOICE_CHANNELS:
            active_channel = scope_kind.value
        if resolved_layer is ConfigLayer.ROLE:
            if active_channel in VOICE_CHANNELS:
                try:
                    window_status = require(_make_manager(ConfigLayer.WINDOW).status(operator, settings_only=True))
                    if isinstance(window_status, dict) and isinstance(window_status.get("settings"), dict):
                        effective_settings = window_status["settings"]
                except Exception:
                    effective_settings = settings
        else:
            try:
                role_status = require(_make_manager(ConfigLayer.ROLE).status(operator, settings_only=True))
                if isinstance(role_status, dict) and isinstance(role_status.get("settings"), dict):
                    role_settings = role_status["settings"]
                    role_defaults = {
                        field: role_settings[field]
                        for field in VOICE_CHANGES
                        if field in role_settings
                    }
            except Exception:
                role_defaults = {}
        raw_lang = str(
            effective_settings.get("voice_language") or settings.get("voice_language") or ""
        ).strip().lower()
        active_language = raw_lang if raw_lang in LANGUAGES else "zh"
        active_provider_id = ""
        if active_channel in VOICE_CHANNELS:
            ch_field = CHANNEL_VOICE_FIELDS[active_channel][active_language]
            active_provider_id = str(effective_settings.get(ch_field) or settings.get(ch_field) or "").strip()
        if not active_provider_id:
            lang_field = VOICE_FIELDS[active_language]
            active_provider_id = str(effective_settings.get(lang_field) or settings.get(lang_field) or "").strip()
        if not active_provider_id:
            active_provider_id = str(
                effective_settings.get("voice_provider_id") or settings.get("voice_provider_id") or ""
            ).strip()
        effective_voice_enabled = bool(effective_settings.get("voice_enabled", settings.get("voice_enabled", False)))
        catalog = ReplyWebAPI(self.controller)._tts_catalog()
        loaded_ids = {
            str(item.get("id") or "").strip()
            for item in (catalog.get("providers") or ())
            if isinstance(item, dict) and item.get("id")
        }
        default_provider_id = str(settings.get(VOICE_DEFAULT_FIELD) or "")
        fallback_provider_ids = str(settings.get("voice_fallback_provider_ids") or "")
        zh_fallback_provider_ids = str(settings.get("voice_zh_fallback_provider_ids") or "")
        ja_fallback_provider_ids = str(settings.get("voice_ja_fallback_provider_ids") or "")
        en_fallback_provider_ids = str(settings.get("voice_en_fallback_provider_ids") or "")
        effective_by_language = _compute_effective_by_language(settings, loaded_ids)
        raw_shadowed_fields = status.get("shadowed_window_fields") or []
        shadowed_window_fields = [name for name in raw_shadowed_fields if name in VOICE_CHANGES]
        shadowed_windows = []
        for entry in status.get("shadowed_windows") or ():
            if not isinstance(entry, dict):
                continue
            voice_fields = [name for name in (entry.get("fields") or ()) if name in VOICE_CHANGES]
            if voice_fields:
                shadowed_windows.append({
                    "scope_kind": str(entry.get("scope_kind") or ""),
                    "native_scope_id": str(entry.get("native_scope_id") or ""),
                    "is_current_window": bool(entry.get("is_current_window")),
                    "fields": voice_fields,
                })
        raw_window_overrides = status.get("window_override_fields") or []
        window_override_fields = [name for name in raw_window_overrides if name in VOICE_CHANGES]
        raw_provenance = status.get("provenance") if isinstance(status.get("provenance"), dict) else {}
        provenance = {name: raw_provenance[name] for name in VOICE_CHANGES if name in raw_provenance}
        return {
            "languages": [{"k": lang, "n": label, "bind": settings[field]}
                          for lang, label in LANGUAGES.items() for field in (VOICE_FIELDS[lang],)],
            "channels": [{"k": channel, "n": label,
                          "bindings": {lang: settings[CHANNEL_VOICE_FIELDS[channel][lang]]
                                       for lang in LANGUAGES}}
                         for channel, label in VOICE_CHANNELS.items()],
            "providers": catalog["providers"],
            "catalog_state": catalog["state"],
            "voice_provider_id": default_provider_id,
            "default_provider_id": default_provider_id,
            "fallback_provider_ids": fallback_provider_ids,
            "zh_fallback_provider_ids": zh_fallback_provider_ids,
            "ja_fallback_provider_ids": ja_fallback_provider_ids,
            "en_fallback_provider_ids": en_fallback_provider_ids,
            "fallback_chain": list(parse_tts_provider_chain(fallback_provider_ids)),
            "zh_fallback_chain": list(parse_tts_provider_chain(zh_fallback_provider_ids)),
            "ja_fallback_chain": list(parse_tts_provider_chain(ja_fallback_provider_ids)),
            "en_fallback_chain": list(parse_tts_provider_chain(en_fallback_provider_ids)),
            "effective_by_language": effective_by_language,
            "timeout_seconds": settings["voice_timeout_seconds"],
            "voice_enabled": settings["voice_enabled"],
            "effective_voice_enabled": effective_voice_enabled,
            "voice_language": active_language,
            "active_language": active_language,
            "active_channel": active_channel,
            "active_provider_id": active_provider_id,
            "layer": resolved_layer.value,
            "scope_kind": active_channel,
            "shadowed_window_fields": shadowed_window_fields,
            "shadowed_windows": shadowed_windows,
            "window_override_fields": window_override_fields,
            "provenance": provenance,
            "role_defaults": role_defaults,
            "edit_token": status["edit_token"],
        }

    async def image_schema(self):
        """按 provider 类型返回生图字段声明（只读，不涉及凭证）。

        页面用它在生图配置旁渲染“该服务支持哪些字段、默认值是什么”，
        让用户不必靠猜键名；真正的保存仍走既有配置接口。
        """
        try:
            await self._run_authorized_read()
            return self._response(Outcome.success({
                "image_provider_group": IMAGE_PROVIDER_GROUP}))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except StorageOpenError:
            return self._response(Outcome.failed(
                "model_storage_unavailable", "model storage is temporarily unavailable"))

    async def voice(self):
        try:
            layer = self._voice_layer_query()
            ctrl = self._controller_for_voice_layer(layer)
            if ctrl is not self.controller:
                helper = ModelWebAPI(ctrl)
                payload = await helper._run_authorized_read(
                    lambda session, operator, _manager, _status, _at: helper._voice_projection(
                        session, operator, layer=layer
                    ),
                    layer=layer,
                )
            else:
                payload = await self._run_authorized_read(
                    lambda session, operator, _manager, _status, _at: self._voice_projection(
                        session, operator, layer=layer
                    ),
                    layer=layer,
                )
            return self._response(Outcome.success(payload))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except StorageOpenError:
            return self._response(Outcome.failed(
                "model_storage_unavailable", "model storage is temporarily unavailable"))

    async def voice_save(self):
        try:
            data = _document_optional(
                await request.body(),
                {"operation_key", "edit_token", "changes"},
                optional=("layer", "reset_to_inherit"),
            )
            layer, changes, resets = _validate_voice_save_payload(data)
            configure_payload = {
                "operation_key": data["operation_key"],
                "edit_token": data["edit_token"],
                "changes": changes,
            }
            if resets:
                configure_payload["reset_to_inherit"] = resets
            ctrl = self._controller_for_voice_layer(layer)
            lock = ctrl._control_lock
            try:
                await asyncio.wait_for(lock.acquire(), timeout=VOICE_SAVE_LOCK_WAIT_SECONDS)
            except TimeoutError:
                return self._response(Outcome.failed(
                    "host_busy", "the companion host is starting or switching; nothing was written"))
            try:
                helper = ModelWebAPI(ctrl) if ctrl is not self.controller else self
                session, operator, _manager, _status = helper._authorized(layer=layer)
                saved = require(ReplyManagement(session.application, session.profile.target,
                    layer=ConfigLayer(layer)).configure(operator, configure_payload))
                invalidate_perception_cache(self.controller, "model")
                if ctrl is not self.controller:
                    invalidate_perception_cache(ctrl, "model")
                return self._response(Outcome.success({
                    **helper._voice_projection(session, operator, layer=layer),
                    "replayed": saved["replayed"],
                    "changed_fields": saved.get("changed_fields", []),
                }))
            finally:
                lock.release()
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return self._response(Outcome.failed("model_request_invalid", "invalid voice settings request"))

    async def _probe_voice_candidates(
        self,
        *,
        projection,
        language,
        provider_id="",
        channel="",
        draft_overrides=None,
        scope=None,
        authorize_recheck=None,
    ):
        """Probe either an explicit provider or the resolved effective TTS chain."""
        from .voice import _session_tts_provider

        request_id = uuid4().hex[:12]
        started = monotonic()
        loaded_ids = {
            str(item.get("id") or "").strip()
            for item in (projection.get("providers") or ())
            if isinstance(item, dict) and item.get("id")
        }
        explicit_pid = str(provider_id or "").strip()
        resolved_source = "explicit" if explicit_pid else "session"
        candidates = []
        session_fallback_provider = None

        if explicit_pid:
            candidates = [explicit_pid]
        else:
            settings_map = {
                VOICE_DEFAULT_FIELD: str(projection.get("voice_provider_id") or projection.get("default_provider_id") or ""),
                "voice_fallback_provider_ids": str(projection.get("fallback_provider_ids") or ""),
                "voice_zh_fallback_provider_ids": str(projection.get("zh_fallback_provider_ids") or ""),
                "voice_ja_fallback_provider_ids": str(projection.get("ja_fallback_provider_ids") or ""),
                "voice_en_fallback_provider_ids": str(projection.get("en_fallback_provider_ids") or ""),
            }
            for row in projection.get("languages") or ():
                if isinstance(row, dict) and row.get("k") in VOICE_FIELDS:
                    settings_map[VOICE_FIELDS[row["k"]]] = str(row.get("bind") or "")
            for ch_row in projection.get("channels") or ():
                ch_key = ch_row.get("k") if isinstance(ch_row, dict) else ""
                if ch_key in CHANNEL_VOICE_FIELDS and isinstance(ch_row.get("bindings"), dict):
                    for lang_key, field_name in CHANNEL_VOICE_FIELDS[ch_key].items():
                        settings_map[field_name] = str(ch_row["bindings"].get(lang_key) or "")
            if isinstance(draft_overrides, dict):
                for key, val in draft_overrides.items():
                    if key in VOICE_CHANGES and key != "voice_timeout_seconds" and isinstance(val, str):
                        settings_map[key] = val
            effective_map = _compute_effective_by_language(settings_map, loaded_ids)
            lang_entry = effective_map[language]
            if channel in VOICE_CHANNELS:
                ch_entry = lang_entry["by_channel"][channel]
                candidates = list(ch_entry["chain"])
                resolved_source = ch_entry["source"]
            else:
                candidates = list(lang_entry["chain"])
                resolved_source = lang_entry["source"]
            if not candidates:
                umo = _voice_umo_for_scope(scope)
                try:
                    session_fallback_provider = await _session_tts_provider(self.controller.context, umo)
                except Exception:
                    session_fallback_provider = None
                if session_fallback_provider is not None:
                    meta = session_fallback_provider.meta() if callable(getattr(session_fallback_provider, "meta", None)) else None
                    sid = str(getattr(meta, "id", "") or "session_default")
                    candidates = [sid]
                    resolved_source = "session"
                else:
                    return {
                        "provider_id": "",
                        "resolved_source": "session",
                        "attempted_providers": [],
                        "fallback_used": False,
                        "status": "unavailable",
                        "latency_ms": round((monotonic() - started) * 1000),
                        "code": "model_voice_provider_unavailable",
                        "stage": "provider_lookup",
                        "exception_type": "ProviderUnavailable",
                        "error": "No TTS provider is configured for this language or AstrBot session.",
                        "suggestion": _voice_suggestion("model_voice_provider_unavailable", "provider_lookup"),
                        "request_id": request_id,
                    }

        timeout = projection.get("timeout_seconds", 120)
        sample = {"zh": "你好。", "ja": "こんにちは。", "en": "Hello."}[language]
        attempted = []
        last_failure = None

        for idx, cand_id in enumerate(candidates):
            attempted.append(cand_id)
            use_session_obj = session_fallback_provider is not None and idx == 0 and not explicit_pid and resolved_source == "session"
            provider = None
            lookup_failure = None
            if use_session_obj:
                provider = session_fallback_provider
            else:
                if cand_id not in loaded_ids:
                    lookup_failure = {
                        "provider_id": cand_id, "status": "unavailable",
                        "code": "model_voice_provider_unavailable", "stage": "provider_lookup",
                        "exception_type": "ProviderUnavailable",
                        "error": "TTS Provider is not present in the loaded provider catalog.",
                        "suggestion": _voice_suggestion("model_voice_provider_unavailable", "provider_lookup"),
                    }
                else:
                    try:
                        provider = _find_tts_provider(self.controller.context, cand_id)
                    except Exception as error:
                        lookup_failure = {
                            "provider_id": cand_id, "status": "unknown",
                            "code": "model_voice_provider_unavailable", "stage": "provider_lookup",
                            "exception_type": type(error).__name__, "error": _voice_error_text(error),
                            "suggestion": _voice_suggestion("model_voice_provider_unavailable", "provider_lookup"),
                        }
            if lookup_failure is None and (provider is None or not callable(getattr(provider, "get_audio", None))):
                lookup_failure = {
                    "provider_id": cand_id, "status": "unavailable",
                    "code": "model_voice_provider_unavailable", "stage": "provider_lookup",
                    "exception_type": "ProviderUnavailable",
                    "error": "The loaded TTS provider has no callable get_audio method.",
                    "suggestion": _voice_suggestion("model_voice_provider_unavailable", "provider_lookup"),
                }
            if lookup_failure is not None:
                last_failure = lookup_failure
                if idx + 1 < len(candidates):
                    continue
                break

            async def synthesize(active_provider=provider):
                method = active_provider.get_audio
                result = method(sample) if inspect.iscoroutinefunction(method) else await asyncio.to_thread(method, sample)
                path = await result if inspect.isawaitable(result) else result
                if isinstance(path, (list, tuple)):
                    path = path[0] if path else None
                if path is None or not isinstance(path, (str, Path)) or not str(path).strip():
                    return path, None, None
                try:
                    audio = await asyncio.to_thread(_read_audio, path)
                except Exception as error:
                    return path, None, error
                return path, audio, None

            response = None
            try:
                audio_path, audio, read_error = await asyncio.wait_for(synthesize(), timeout=timeout)
                if read_error is not None:
                    error_text = _voice_error_text(read_error, provider)
                    logger.warning(
                        "[CompanionV2] 语音合成测试读取音频失败 provider=%s code=model_voice_audio_read_failed error=%s",
                        cand_id,
                        error_text[:320],
                    )
                    response = {"status": "unknown", "code": "model_voice_audio_read_failed",
                                "stage": "audio_read", "exception_type": type(read_error).__name__,
                                "error": error_text,
                                "suggestion": _voice_suggestion("model_voice_audio_read_failed", "audio_read")}
                elif audio is None:
                    logger.warning(
                        "[CompanionV2] 语音合成测试未返回有效音频 provider=%s code=model_voice_audio_invalid",
                        cand_id,
                    )
                    response = {"status": "unavailable", "code": "model_voice_audio_invalid",
                                "stage": "audio_read", "exception_type": "AudioValidationError",
                                "error": "The TTS provider returned no readable audio bytes.",
                                "suggestion": _voice_suggestion("model_voice_audio_invalid", "audio_read")}
                else:
                    response = {"status": "ok", "code": "", "stage": "audio_read",
                                "exception_type": "", "error": "", "suggestion": "",
                                "audio_base64": base64.b64encode(audio).decode("ascii"),
                                "audio_mime_type": VOICE_AUDIO_MIME_TYPES.get(
                                    Path(audio_path).suffix.lower(), "application/octet-stream")}
            except asyncio.TimeoutError:
                logger.warning(
                    "[CompanionV2] 语音合成测试超时 provider=%s code=model_voice_probe_timeout timeout=%ss",
                    cand_id,
                    timeout,
                )
                response = {"status": "unknown", "code": "model_voice_probe_timeout",
                            "stage": "synthesis", "exception_type": "TimeoutError",
                            "error": f"TTS synthesis exceeded the configured timeout of {timeout} seconds.",
                            "suggestion": _voice_suggestion("model_voice_probe_timeout", "synthesis")}
            except Exception as error:
                error_text = _voice_error_text(error, provider)
                logger.warning(
                    "[CompanionV2] 语音合成测试失败 provider=%s code=model_voice_probe_failed error=%s",
                    cand_id,
                    error_text[:320],
                )
                response = {"status": "unknown", "code": "model_voice_probe_failed",
                            "stage": "synthesis", "exception_type": type(error).__name__,
                            "error": error_text,
                            "suggestion": _voice_suggestion("model_voice_probe_failed", "synthesis")}

            if not use_session_obj:
                async with self.controller._control_lock:
                    if callable(authorize_recheck):
                        authorize_recheck()
                    else:
                        self._authorized()
                    try:
                        current_provider = _find_tts_provider(self.controller.context, cand_id)
                    except Exception as error:
                        current_provider = None
                        response = {"status": "unknown", "code": "model_voice_provider_changed",
                                    "stage": "provider_recheck", "exception_type": type(error).__name__,
                                    "error": _voice_error_text(error),
                                    "suggestion": _voice_suggestion("model_voice_provider_changed", "provider_recheck")}
                    if current_provider is not provider:
                        response = {"status": "unknown", "code": "model_voice_provider_changed",
                                    "stage": "provider_recheck", "exception_type": "ProviderChanged",
                                    "error": "The TTS provider instance changed while the synthesis probe was running.",
                                    "suggestion": _voice_suggestion("model_voice_provider_changed", "provider_recheck")}

            response["provider_id"] = cand_id
            if response["status"] == "ok":
                response.update({
                    "resolved_source": resolved_source,
                    "attempted_providers": attempted,
                    "fallback_used": idx > 0,
                    "latency_ms": round((monotonic() - started) * 1000),
                    "request_id": request_id,
                })
                return response
            last_failure = response
            if idx + 1 >= len(candidates):
                break

        result = dict(last_failure or {
            "provider_id": candidates[0] if candidates else "",
            "status": "unavailable",
            "code": "model_voice_provider_unavailable",
            "stage": "provider_lookup",
            "exception_type": "ProviderUnavailable",
            "error": "No TTS provider succeeded.",
            "suggestion": _voice_suggestion("model_voice_provider_unavailable", "provider_lookup"),
        })
        result.update({
            "resolved_source": resolved_source,
            "attempted_providers": attempted,
            "fallback_used": len(attempted) > 1,
            "latency_ms": round((monotonic() - started) * 1000),
            "request_id": request_id,
        })
        return result

    async def voice_test(self):
        try:
            data = _document_optional(
                await request.body(),
                {"language"},
                optional=("provider_id", "layer", "channel", "draft_overrides"),
                limit=4096,
            )
            provider_id = data.get("provider_id", "")
            language = data["language"]
            layer = data.get("layer", "role")
            channel = data.get("channel", "")
            draft_overrides = data.get("draft_overrides")
            if (type(provider_id) is not str or len(provider_id) > 128
                    or type(language) is not str or language not in LANGUAGES
                    or type(layer) is not str or layer not in ("role", "window")
                    or type(channel) is not str or (channel and channel not in VOICE_CHANNELS)):
                raise ValueError("invalid TTS probe request")
            if draft_overrides is not None:
                if type(draft_overrides) is not dict or set(draft_overrides) - (VOICE_CHANGES - {"voice_timeout_seconds"}):
                    raise ValueError("invalid TTS draft overrides")
                for key, val in draft_overrides.items():
                    max_len = 512 if key in VOICE_FALLBACK_FIELD_SET else 128
                    if type(val) is not str or len(val) > max_len:
                        raise ValueError("invalid TTS draft override value")
            ctrl = self._controller_for_voice_layer(layer)
            helper = ModelWebAPI(ctrl) if ctrl is not self.controller else self
            async with ctrl._control_lock:
                session, operator, _manager, _status = helper._authorized(layer=layer)
                projection = helper._voice_projection(session, operator, layer=layer)
                scope = getattr(getattr(session.profile, "target", None), "scope", None)
            response = await helper._probe_voice_candidates(
                projection=projection,
                language=language,
                provider_id=provider_id,
                channel=channel,
                draft_overrides=draft_overrides,
                scope=scope,
                authorize_recheck=lambda: helper._authorized(layer=layer),
            )
            return self._response(Outcome.success(response))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return self._response(Outcome.failed("model_request_invalid", "invalid voice probe request"))

    def _preferred_image_projection(self, registry):
        """The first named model in the configured generate queue, not the native owner id."""
        try:
            getter = getattr(registry, "image_extension_api", None)
            api = getter() if callable(getter) else None
            reader = getattr(api, "output_configuration", None)
            if not callable(reader):
                return {}
            projected = reader()
            settings = projected.get("settings") if isinstance(projected, dict) else None
            if not isinstance(settings, dict):
                return {}
            endpoints = {
                item.get("id"): item for item in settings.get("endpoints", [])
                if isinstance(item, dict) and isinstance(item.get("id"), str)
            }
            routes = settings.get("operation_routes", {}).get("generate", [])
            if not isinstance(routes, list):
                return {}
            first_configured = None
            for route in routes:
                if route == "nai":
                    nai = projected.get("nai") or {}
                    model = nai.get("default_model", "")
                    candidate = {
                        "model": model.strip() if isinstance(model, str) else "",
                        "name": "NAI 生图插件",
                        "route": route,
                        "enabled": settings.get("enabled") is True and nai.get("available") is True
                                   and "generate" in (nai.get("operations") or ()),
                    }
                    if first_configured is None:
                        first_configured = candidate
                    if candidate["enabled"]:
                        return candidate
                    continue
                if not isinstance(route, str) or not route.startswith("online:"):
                    continue
                endpoint = endpoints.get(route[7:])
                if not isinstance(endpoint, dict):
                    continue
                model = endpoint.get("model")
                if not isinstance(model, str) or not model.strip():
                    continue
                name = endpoint.get("name")
                name = name.strip() if isinstance(name, str) else ""
                candidate = {
                    "model": model,
                    "name": name or model,
                    "route": route,
                    "enabled": settings.get("enabled") is True and endpoint.get("enabled") is True,
                }
                if first_configured is None:
                    first_configured = candidate
                if candidate["enabled"]:
                    return candidate
            return first_configured or {}
        except Exception:
            # The status endpoint must still expose action readiness even when
            # the image configuration cannot be projected.
            return {}
        return {}

    def _image_projection(self):
        registry = self.controller.native_extensions
        path = Path(self.controller.data_root) / IMAGE_SETTINGS
        enabled = registry.image_enabled if registry is not None else read_image_settings(path)
        declarations = registry.declarations() if registry is not None else ()
        module = (registry.status("image") if registry is not None
                  else {"state": "unavailable", "error_code": "native_registry_unavailable"})
        issue_code = next((code for package_id, code in getattr(registry, "issues", ())
                           if isinstance(package_id, str) and package_id.endswith(".image")), "")
        base = getattr(self.controller, "controller", self.controller)
        session = base.session or base.last_session
        external = getattr(getattr(session, "application", None), "external", None)
        rows = []
        for action in sorted(IMAGE_ACTIONS):
            owners = [item for item in declarations if item.descriptor.tool.action == action]
            owner = owners[0] if len(owners) == 1 else None
            current = bool(owner and registry.current_declaration(owner.host_tool_id) == owner)
            readiness = (registry.declaration_readiness(owner.host_tool_id)
                         if owner and callable(getattr(registry, "declaration_readiness", None))
                         else "ready" if current else "stale")
            registered = bool(owner and external and external.providers.get(action)
                              and external.providers[action].descriptor == owner.descriptor)
            if not enabled[action]:
                diagnostic = "image_action_disabled"
            elif not owner:
                diagnostic = issue_code or module.get("error_code") or "native_image_declaration_missing"
            elif readiness == "unsupported":
                diagnostic = "native_image_operation_unavailable"
            elif not current:
                diagnostic = "native_declaration_stale"
            elif not registered:
                diagnostic = "native_host_registration_missing"
            else:
                diagnostic = ""
            rows.append({"action": action, "enabled": enabled[action],
                         "owner": owner.descriptor.package.extension_id if owner else "",
                         "provider_id": owner.descriptor.binding.provider if owner else "",
                         "loaded": bool(owner), "current": current, "registered": registered,
                         "diagnostic_code": diagnostic,
                         "state": "disabled" if not enabled[action] else
                                  "ready" if current and registered else
                                  "unsupported" if readiness == "unsupported" else "unavailable"})
        module = {**module, "issue_code": issue_code,
                  "declared_actions": sum(item.descriptor.package.extension_id == "image"
                                           for item in declarations)}
        return {"actions": rows, "enabled": dict(enabled), "module": module,
                "authorization": "checked_for_each_invocation",
                "preferred_image": self._preferred_image_projection(registry)}

    async def image(self):
        try:
            payload = await self._run_authorized_read(lambda *_: self._image_projection())
            return self._response(Outcome.success(payload))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except StorageOpenError:
            return self._response(Outcome.failed(
                "model_storage_unavailable", "model storage is temporarily unavailable"))

    def _invalidate_image_runtime_caches(self):
        """Clear in-memory image config, chat-image readiness, and tool manifest caches."""
        try:
            from .core_reply_tools import clear_core_reply_tool_caches
            clear_core_reply_tool_caches()
            return
        except Exception:
            pass
        try:
            from .model_route_material import clear_image_configuration_cache
            clear_image_configuration_cache()
        except Exception:
            pass
        try:
            from .image_access import clear_image_access_cache
            clear_image_access_cache()
        except Exception:
            pass

    async def image_save(self):
        try:
            data = _document(await request.body(), {"enabled"}, limit=1024)
            enabled = data["enabled"]
            if type(enabled) is not dict or set(enabled) != IMAGE_ACTIONS or any(
                    type(value) is not bool for value in enabled.values()):
                raise ValueError("invalid native image switches")
            should_auto_reconnect = False
            async with self.controller._control_lock:
                self._authorized()
                registry = self.controller.native_extensions
                write_image_settings(Path(self.controller.data_root) / IMAGE_SETTINGS, enabled)
                if registry is not None:
                    registry.set_image_enabled(enabled)
                should_auto_reconnect = (
                    any(enabled.values())
                    and not self._image_host_registered()
                    and callable(getattr(self.controller, "reconnect_native", None))
                )
            if should_auto_reconnect:
                try:
                    await self.controller.reconnect_native()
                except Exception as exc:
                    logger.warning(
                        "[CompanionV2] 保存生图开关后自动重连执行器失败 error_type=%s",
                        type(exc).__name__,
                    )
            self._invalidate_image_runtime_caches()
            invalidate_perception_cache(self.controller, "model")
            async with self.controller._control_lock:
                self._authorized()
                return self._response(Outcome.success(self._image_projection()))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return self._response(Outcome.failed("model_request_invalid", "invalid image settings request"))

    async def image_test(self):
        try:
            data = _document(await request.body(), {"action"}, limit=1024)
            if type(data["action"]) is not str or data["action"] not in IMAGE_ACTIONS:
                raise ValueError("invalid native image action")
            async with self.controller._control_lock:
                self._authorized()
                row = next(item for item in self._image_projection()["actions"] if item["action"] == data["action"])
                return self._response(Outcome.success({**row, "check": "registration_only"}))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return self._response(Outcome.failed("model_request_invalid", "invalid image check request"))

    # ---------- TTS provider management (AstrBot ProviderManager is the owner) ----------
    def _provider_manager(self):
        manager = getattr(self.controller.context, "provider_manager", None)
        if manager is None:
            raise TaskError("tts_provider_unsupported", "this AstrBot build has no provider manager")
        return manager

    def _tts_schema_bundle(self):
        """Build a stable, V1-compatible projection of AstrBot's TTS schema.

        AstrBot's metadata is the source of truth for defaults, options and
        limits, but older builds sometimes expose unresolved i18n keys (and
        some builds do not expose the metadata at all).  The page must still
        provide a usable editor in those cases, so labels, secrets and the
        Fish Audio model list have explicit fallbacks here.
        """
        config_templates, field_metadata = {}, {}
        try:
            from astrbot.core.config.default import CONFIG_METADATA_2
            provider_metadata = (CONFIG_METADATA_2.get("provider_group", {})
                                 .get("metadata", {}).get("provider", {}))
            config_templates = deepcopy(provider_metadata.get("config_template", {}) or {})
            field_metadata = deepcopy(provider_metadata.get("items", {}) or {})
        except Exception:
            # Derive a minimal schema from the live configs when the metadata
            # index is unavailable.  This keeps existing providers editable;
            # creation simply shows no unsupported templates in that case.
            try:
                manager = self._provider_manager()
                for item in list(getattr(manager, "providers_config", None) or []):
                    if isinstance(item, dict) and _is_tts_provider_config(item):
                        config_templates.setdefault(str(item.get("type") or ""), deepcopy(item))
            except Exception:
                config_templates = {}

        templates, by_type = [], {}
        for display_name, source in config_templates.items():
            if not _is_tts_provider_config(source):
                continue
            defaults = deepcopy(source)
            provider_type = _single_line(defaults.get("type"), 80)
            if not provider_type:
                continue
            if provider_type == "fishaudio_tts_api":
                defaults.setdefault("model", "s2.1-pro-free")
            # An older host can supply live provider configs as template defaults.
            for key, value in defaults.items():
                if _tts_secret_field(key):
                    defaults[key] = {list: [], dict: {}}.get(type(value), "")
            fields = _schema_fields(defaults, field_metadata, provider_type)
            name = _single_line(display_name, 120)
            if not name or _metadata_unresolved(name) or "�" in name:
                name = TTS_PROVIDER_LABELS.get(provider_type, provider_type)
            template = {
                "name": name,
                "label": name,
                "type": provider_type,
                "provider": _single_line(defaults.get("provider"), 80),
                "hint": _multi_line(defaults.get("hint"), 600),
                "default_id": _single_line(defaults.get("id"), 80),
                "defaults": {key: deepcopy(value) for key, value in defaults.items() if key != "hint"},
                "fields": fields,
            }
            templates.append(template)
            by_type[provider_type] = template
        # 宿主没有 Breeze 适配器类型时，插件自带的适配器已由 initialize() 注册；
        # 这里把它的「新建连接」模板补进同一份 bundle（云端 API / 本地引擎两份），
        # 类型下拉与 POST /tts/providers/create 的校验共用它，避免另起一份模板逻辑。
        # by_type 仍指向合并模板：已存在的旧连接（含旧合并配置）照旧用超集编辑区。
        if ensure_breeze_provider(logger) not in ("unavailable", "failed"):
            merge_breeze_template(templates)
            by_type[BREEZE_PROVIDER_TYPE] = breeze_editor_template()
        templates.sort(key=lambda item: (item["name"].lower(), item["type"]))
        return {"templates": templates, "by_type": by_type,
                "image_provider_group": IMAGE_PROVIDER_GROUP}

    def _tts_templates(self):
        bundle = self._tts_schema_bundle()
        return {item["type"]: item for item in bundle.get("templates", [])}

    # Keep the V1 helper name available for diagnostics and parity tests while
    # the V2 route continues to expose its compact template map internally.
    def _tts_provider_schema_bundle(self):
        return self._tts_schema_bundle()

    def _tts_provider_payload(self):
        manager = self._provider_manager()
        bundle = self._tts_schema_bundle()
        templates = bundle.get("by_type", {})
        # Breeze 连接按 api_base 选云端/本地模板字段：新建时只填一套，编辑时也只
        # 展示该套字段；旧合并配置里被赋值过的另一套参数仍会展示出来，不会藏数据。
        loaded = set()
        try:
            for provider in self.controller.context.get_all_tts_providers():
                meta = provider.meta() if callable(getattr(provider, "meta", None)) else None
                identifier = getattr(meta, "id", "") or getattr(provider, "id", "")
                if type(identifier) is str and identifier:
                    loaded.add(identifier)
        except Exception:
            loaded = set()
        using_id = ""
        try:
            getter = getattr(self.controller.context, "get_using_tts_provider", None)
            if callable(getter):
                using = getter()
                meta = using.meta() if callable(getattr(using, "meta", None)) else None
                using_id = str(getattr(meta, "id", "") or getattr(using, "id", "") or "")
        except Exception:
            using_id = ""
        items = []
        for config in list(getattr(manager, "providers_config", None) or []):
            if not _is_tts_provider_config(config):
                continue
            provider_type = _single_line(config.get("type"), 80)
            template = templates.get(provider_type) or {"name": provider_type, "label": provider_type, "fields": []}
            merged = deepcopy(config)
            merger = getattr(manager, "get_merged_provider_config", None)
            if callable(merger):
                try:
                    candidate = merger(config)
                    merged = deepcopy(candidate if isinstance(candidate, dict) else config)
                except Exception:
                    merged = deepcopy(config)
            field_source = deepcopy(template.get("fields", []) or [])
            item_label = _single_line(template.get("name") or provider_type, 120)
            if provider_type == BREEZE_PROVIDER_TYPE:
                field_source = breeze_fields_for_config(merged)
                item_label = breeze_label_for_config(merged)
                known = {field["key"] for field in field_source} | breeze_field_keys()
            else:
                known = {field["key"] for field in field_source}
            fields = []
            for field in field_source:
                key = field["key"]
                value = merged.get(key, field.get("default"))
                entry = dict(field)
                is_set = value not in (None, "", [], {})
                if field["secret"]:
                    entry.update({"value": "", "set": is_set, "secret_hint": _tts_secret_hint(key, value)})
                else:
                    entry.update({"value": value, "set": is_set})
                fields.append(entry)
            for key, value in sorted(merged.items()):
                if key in known or key in TTS_PROVIDER_SYSTEM_KEYS:
                    continue
                secret = _tts_secret_field(key)
                is_set = value not in (None, "", [], {})
                entry = {"key": key, "type": _field_type(value, {}), "label": _tts_fallback_label(key),
                    "hint": _tts_fallback_hint(key), "options": [], "secret": secret, "default": None,
                    "group": _tts_field_group(key), "value": "" if secret else value,
                    "set": is_set}
                if secret:
                    entry["secret_hint"] = _tts_secret_hint(key, value)
                fields.append(entry)
            values, secret_configured, secret_hints = {}, {}, {}
            for field in fields:
                key = field["key"]
                value = deepcopy(merged.get(key, field.get("default")))
                if field.get("secret"):
                    is_set = value not in (None, "", [], {})
                    secret_configured[key] = is_set
                    secret_hints[key] = field["secret_hint"]
                    value = ""
                values[key] = value
            provider_id = _single_line(config.get("id"), 128)
            items.append({"id": provider_id, "type": provider_type,
                "label": item_label,
                "name": item_label,
                "provider": _single_line(config.get("provider"), 80),
                "provider_source_id": _single_line(config.get("provider_source_id"), 160),
                "enable": config.get("enable") is True, "loaded": provider_id in loaded,
                "is_default": provider_id == using_id, "model": _single_line(merged.get("model") or merged.get("gemini_tts_model"), 160),
                "fields": fields, "values": values, "secret_configured": secret_configured,
                "secret_hints": secret_hints})
        items.sort(key=lambda item: (not item["enable"], not item["loaded"], item["name"].lower(), item["id"].lower()))
        return {"items": items, "templates": list(bundle.get("templates", [])),
                "fish_audio_models": deepcopy(FISH_AUDIO_MODEL_OPTIONS),
                "total": len(items), "enabled": sum(1 for item in items if item["enable"]),
                "loaded": sum(1 for item in items if item["loaded"])}

    def _coerce_tts_value(self, field, value):
        ftype = field["type"]
        if ftype == "bool":
            if type(value) is bool:
                return value
            return str(value or "").strip().lower() in {"1", "true", "yes", "on"}
        if ftype in {"int", "float"}:
            text = str(value if value is not None else "").strip()
            if not text:
                raise TaskError("tts_provider_invalid", field["label"] + " is required")
            try:
                return int(text) if ftype == "int" else float(text)
            except ValueError:
                raise TaskError("tts_provider_invalid", field["label"] + " must be a number")
        if ftype in {"object", "list"}:
            if isinstance(value, dict) or isinstance(value, list):
                parsed = value
                if ftype == "object" and not isinstance(parsed, dict):
                    raise TaskError("tts_provider_invalid", field["label"] + " must be a JSON object")
                if ftype == "list" and not isinstance(parsed, list):
                    raise TaskError("tts_provider_invalid", field["label"] + " must be a JSON list")
                return parsed
            text = str(value or "").strip()
            if not text:
                return {} if ftype == "object" else []
            try:
                parsed = json.loads(text)
            except ValueError:
                raise TaskError("tts_provider_invalid", field["label"] + " must be valid JSON")
            if ftype == "object" and not isinstance(parsed, dict):
                raise TaskError("tts_provider_invalid", field["label"] + " must be a JSON object")
            if ftype == "list" and not isinstance(parsed, list):
                raise TaskError("tts_provider_invalid", field["label"] + " must be a JSON list")
            return parsed
        return str(value if value is not None else "")[:12000]

    def _tts_provider_by_id(self, manager, provider_id):
        getter = getattr(manager, "get_provider_config_by_id", None)
        current = deepcopy(getter(provider_id)) if callable(getter) else None
        if not _is_tts_provider_config(current):
            current = next((deepcopy(item) for item in getattr(manager, "providers_config", None) or []
                            if isinstance(item, dict) and str(item.get("id") or "") == provider_id), None)
        if not _is_tts_provider_config(current):
            raise TaskError("tts_provider_missing", "TTS provider not found")
        return current

    def _normalized_tts_provider_update(self, current, incoming, schema_bundle=None):
        """Normalize the V1 ``{enable, values}`` editor contract for V2 routes."""
        schema_bundle = schema_bundle or self._tts_schema_bundle()
        provider_type = _single_line(current.get("type"), 80)
        template = schema_bundle.get("by_type", {}).get(provider_type, {})
        field_map = {str(field.get("key")): field for field in template.get("fields", []) or []}
        field_map.setdefault("enable", {"key": "enable", "type": "bool", "label": "启用", "secret": False})
        for key, value in current.items():
            if key in TTS_PROVIDER_SYSTEM_KEYS or key in field_map:
                continue
            field_map[key] = {"key": key, "type": _field_type(value, {}), "label": _tts_fallback_label(key),
                              "hint": _tts_fallback_hint(key), "secret": _tts_secret_field(key)}

        normalized = deepcopy(current)
        if isinstance(incoming, dict) and "enable" in incoming:
            normalized["enable"] = self._coerce_tts_value(field_map["enable"], incoming.get("enable"))
        values = incoming.get("values") if isinstance(incoming, dict) and isinstance(incoming.get("values"), dict) else {}
        clear_secrets = set()
        replaced_secrets = set()
        raw_clear_list = incoming.get("clear_secrets") if isinstance(incoming, dict) else None
        if isinstance(raw_clear_list, (list, tuple, set)):
            for item in raw_clear_list:
                if isinstance(item, str) and field_map.get(item, {}).get("secret"):
                    clear_secrets.add(item)
        for key, value in values.items():
            field_key = str(key)
            if field_key.startswith("clear_"):
                target_key = field_key[6:]
                target_field = field_map.get(target_key)
                if target_field is not None and target_field.get("secret"):
                    if type(value) is not bool:
                        raise TaskError("tts_provider_invalid", field_key + " must be boolean")
                    if value:
                        clear_secrets.add(target_key)
                    continue
            field = field_map.get(field_key)
            if field is None:
                continue
            if field.get("secret"):
                if value is None or (isinstance(value, str) and not value.strip()):
                    continue
                coerced = self._coerce_tts_value(field, value)
                if isinstance(coerced, str):
                    coerced = (
                        _normalize_bearer_secret(coerced)
                        if _tts_bearer_secret_field(field_key)
                        else coerced.strip()
                    )
                    if not coerced:
                        continue
                elif coerced in ([], {}):
                    continue
                replaced_secrets.add(field_key)
                normalized[field_key] = coerced
                continue
            coerced = self._coerce_tts_value(field, value)
            if isinstance(coerced, str) and _tts_strip_field(field_key):
                coerced = coerced.strip()
            normalized[field_key] = coerced
        if replaced_secrets & clear_secrets:
            raise TaskError("tts_provider_invalid", "不能同时填写新密钥与清除已保存密钥")
        for secret_key in clear_secrets:
            normalized[secret_key] = {"list": [], "object": {}}.get(field_map[secret_key]["type"], "")
        if provider_type == "fishaudio_tts_api" and "model" in values:
            model = str(normalized.get("model") or "").strip().lower()
            old_model = str(current.get("model") or "").strip().lower()
            allowed = {item["value"] for item in FISH_AUDIO_MODEL_OPTIONS}
            if model not in allowed and model != old_model:
                raise TaskError("tts_provider_invalid", "Fish Audio 模型不在支持列表中")
            normalized["model"] = model
        normalized["id"] = _single_line(current.get("id"), 128)
        normalized["type"] = provider_type
        normalized["provider_type"] = "text_to_speech"
        return normalized

    async def tts_providers(self):
        try:
            payload = await self._run_authorized_read(lambda *_: self._tts_provider_payload())
            return self._response(Outcome.success(payload))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except Exception:
            return self._response(Outcome.failed("tts_provider_failed", "the TTS provider catalog could not be read"))

    async def tts_provider_create(self):
        try:
            data = _document_optional(await request.body(), {"type", "id"}, {"variant"}, limit=2048)
            provider_type = str(data["type"] or "").strip()[:80]
            # 同一类型可能有多套模板（如 Breeze 云端 / 本地），用 variant 指定；宿主类型无该字段。
            variant = str(data.get("variant") or "").strip()[:40]
            provider_id = str(data["id"] or "").strip()[:80]
            if not PROVIDER_ID_PATTERN.fullmatch(provider_id):
                raise TaskError("tts_provider_invalid", "Provider ID only allows letters, digits, dot, underscore, colon and dash")
            async with self.controller._control_lock:
                self._authorized()
                manager = self._provider_manager()
                template = _select_tts_template(self._tts_schema_bundle(), provider_type, variant)
                if template is None:
                    raise TaskError("tts_provider_invalid", "unsupported TTS provider type")
                if provider_id in {str(item.get("id") or "") for item in getattr(manager, "providers_config", None) or []}:
                    raise TaskError("tts_provider_exists", "Provider ID already exists")
                config = {field["key"]: field["default"] for field in template["fields"]}
                config.update({"id": provider_id, "type": provider_type, "provider": template["provider"],
                               "provider_type": "text_to_speech", "enable": False})
                creator = getattr(manager, "create_provider", None)
                if not callable(creator):
                    raise TaskError("tts_provider_unsupported", "dynamic provider creation is unavailable")
                await creator(config)
                payload = self._tts_provider_payload()
            invalidate_perception_cache(self.controller, "model")
            return self._response(Outcome.success(payload))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except Exception:
            return self._response(Outcome.failed("tts_provider_failed", "the TTS provider could not be created"))

    async def tts_provider_update(self):
        try:
            data = _document(await request.body(), {"provider_id", "values"}, limit=32768)
            provider_id = str(data["provider_id"] or "").strip()[:128]
            values = data["values"]
            if type(values) is not dict:
                raise ValueError("empty provider update")
            async with self.controller._control_lock:
                self._authorized()
                manager = self._provider_manager()
                current = self._tts_provider_by_id(manager, provider_id)
                normalized = self._normalized_tts_provider_update(current, {"values": values}, self._tts_schema_bundle())
                # The V2 page keeps enable inside values; accept both shapes so
                # V1-compatible clients can post it at the top level too.
                if "enable" in values:
                    normalized["enable"] = self._coerce_tts_value(
                        {"key": "enable", "type": "bool", "label": "启用"}, values["enable"])
                if normalized != current:
                    updater = getattr(manager, "update_provider", None)
                    if not callable(updater):
                        raise TaskError("tts_provider_unsupported", "dynamic provider updates are unavailable")
                    await updater(provider_id, normalized)
                if current.get("type") == BREEZE_PROVIDER_TYPE:
                    old_base = str(current.get("api_base") or "").strip()
                    new_base = str(normalized.get("api_base") or "").strip()
                    if new_base:
                        clear_local_probe_cache(new_base)
                    if old_base and old_base != new_base:
                        clear_local_probe_cache(old_base)
                    if not old_base and not new_base:
                        clear_local_probe_cache(None)
                payload = self._tts_provider_payload()
            invalidate_perception_cache(self.controller, "model")
            return self._response(Outcome.success(payload))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return self._response(Outcome.failed("model_request_invalid", "invalid provider update"))
        except Exception:
            return self._response(Outcome.failed("tts_provider_failed", "the TTS provider could not be saved"))

    async def tts_provider_clone(self):
        try:
            data = _document_optional(await request.body(), {"provider_id", "language"}, {"config"}, limit=32768)
            provider_id = str(data["provider_id"] or "").strip()[:128]
            language = str(data["language"] or "").strip()
            if language not in {"zh", "ja", "en"}:
                raise ValueError("invalid clone language")
            async with self.controller._control_lock:
                self._authorized()
                manager = self._provider_manager()
                source = self._tts_provider_by_id(manager, provider_id)
                ids = {str(item.get("id") or "") for item in getattr(manager, "providers_config", None) or []}
                base = re.sub(r"[^A-Za-z0-9._:-]+", "-", provider_id).strip("._:-") or "tts"
                existing_lower = {item.lower() for item in ids}
                for index in range(1, 1000):
                    suffix = f"-{language}" if index == 1 else f"-{language}-{index}"
                    candidate = f"{base[:80 - len(suffix)]}{suffix}"
                    if candidate.lower() not in existing_lower:
                        break
                else:
                    raise TaskError("tts_provider_invalid", "无法生成不重复的语种专用 Provider ID")
                incoming = data.get("config") if isinstance(data.get("config"), dict) else {}
                config = self._normalized_tts_provider_update(source, incoming, self._tts_schema_bundle()) if incoming else deepcopy(source)
                config["id"] = candidate
                if "enable" not in incoming:
                    config["enable"] = False
                creator = getattr(manager, "create_provider", None)
                if not callable(creator):
                    raise TaskError("tts_provider_unsupported", "dynamic provider creation is unavailable")
                await creator(config)
                if source.get("type") == BREEZE_PROVIDER_TYPE and str(config.get("api_base") or "").strip():
                    clear_local_probe_cache(str(config.get("api_base") or "").strip())
                payload = {**self._tts_provider_payload(), "created_id": candidate,
                           "provider_id": candidate, "source_provider_id": provider_id, "language": language}
            invalidate_perception_cache(self.controller, "model")
            return self._response(Outcome.success(payload))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return self._response(Outcome.failed("model_request_invalid", "invalid provider clone"))
        except Exception:
            return self._response(Outcome.failed("tts_provider_failed", "the TTS provider could not be cloned"))

    async def tts_provider_test(self):
        """Run the native Provider self-test without exposing its credentials."""
        try:
            data = _document(await request.body(), {"provider_id"}, limit=2048)
            provider_id = _single_line(data["provider_id"], 128)
            if not provider_id:
                raise ValueError("invalid provider id")
            started = monotonic()
            async with self.controller._control_lock:
                self._authorized()
                manager = self._provider_manager()
                current = self._tts_provider_by_id(manager, provider_id)
                instance = (getattr(manager, "inst_map", {}) or {}).get(provider_id)
                if instance is None:
                    return self._response(Outcome.success({
                        "provider_id": provider_id, "status": "unavailable", "code": "tts_provider_unloaded",
                        "error": "Provider 尚未启用或加载失败，请先保存并启用。",
                        "suggestion": "确认连接参数和凭据后启用 Provider；若已启用，请刷新宿主状态。",
                        "steps": [{"name": "配置检查", "status": "ok", "detail": "已找到 Provider 配置"},
                                  {"name": "实例加载", "status": "error", "detail": "当前 Provider 没有已加载实例"}],
                        "elapsed_ms": round((monotonic() - started) * 1000),
                    }))
                tester = getattr(instance, "test", None)
                if not callable(tester):
                    return self._response(Outcome.success({
                        "provider_id": provider_id, "status": "unsupported", "code": "tts_provider_test_unsupported",
                        "error": "该 Provider 没有提供连接自检入口。",
                        "suggestion": "可以直接使用“测试合成”验证实际语音路径。",
                        "steps": [{"name": "配置检查", "status": "ok", "detail": "已找到并加载 Provider"},
                                  {"name": "Provider 自检", "status": "error", "detail": "未实现 test()"}],
                        "elapsed_ms": round((monotonic() - started) * 1000),
                    }))
            try:
                await asyncio.wait_for(tester(), timeout=90.0)
            except asyncio.TimeoutError:
                logger.warning(
                    "[CompanionV2] TTS Provider 连接自检超时 provider=%s timeout=90s",
                    provider_id,
                )
                status, code, error, suggestion = "unknown", "tts_provider_test_timeout", "Provider 自检超过 90 秒仍未完成。", "检查网络、代理和上游服务状态后重试。"
            except Exception as exc:
                # Provider exceptions can contain request URLs or credentials;
                # keep the response actionable without echoing raw secrets.
                detail = _redact_tts_config_secrets(str(exc)[:360], current, placeholder="<已隐藏>")
                detail = re.sub(r"(?i)(bearer\s+)[^\s,;]+", r"\1<已隐藏>", detail)
                detail = re.sub(r"(?i)((?:api[_-]?key|token|secret|password)\s*[:=]\s*)[^&\s,;]+", r"\1<已隐藏>", detail)
                detail = re.sub(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{12,}", "<已隐藏>", detail)
                logger.warning(
                    "[CompanionV2] TTS Provider 连接自检失败 provider=%s error=%s",
                    provider_id,
                    _redact_tts_config_secrets(_probe_error_summary(exc), current),
                )
                status, code, error, suggestion = "unknown", "tts_provider_test_failed", f"{exc.__class__.__name__}: {detail}", "核对 API 地址、密钥、代理和模型参数，再查看 AstrBot 后端日志。"
            else:
                status, code, error, suggestion = "ok", "", "", ""
            async with self.controller._control_lock:
                self._authorized()
                if (getattr(manager, "inst_map", {}) or {}).get(provider_id) is not instance:
                    raise TaskError("tts_provider_changed", "Provider 在测试期间发生变化，请刷新后重试")
            result = {"provider_id": provider_id, "status": status, "code": code,
                      "elapsed_ms": round((monotonic() - started) * 1000), "error": error,
                      "suggestion": suggestion,
                      "steps": [{"name": "配置检查", "status": "ok", "detail": "已找到并加载 Provider"},
                                {"name": "Provider 自检", "status": "ok" if status == "ok" else "error",
                                 "detail": "test() 调用成功完成" if status == "ok" else error}]}
            return self._response(Outcome.success(result))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return self._response(Outcome.failed("model_request_invalid", "invalid TTS provider test request"))

    # ---------- image extension route configuration (owned by the extension) ----------
    def _image_extension_api(self):
        registry = self.controller.native_extensions
        api = registry.image_extension_api() if registry is not None else None
        if api is None:
            raise TaskError("model_image_output_unavailable", "the image extension is not loaded")
        return api

    def _image_host_registered(self):
        registry = getattr(self.controller, "native_extensions", None)
        base = getattr(self.controller, "controller", self.controller)
        session = getattr(base, "session", None) or getattr(base, "last_session", None)
        if registry is None or session is None:
            return False
        declarations = [item for item in registry.declarations()
                        if item.descriptor.package.extension_id == "image"]
        application = getattr(session, "application", None)
        external = getattr(application, "external", None)
        if not declarations or external is None:
            return False

        readiness = getattr(registry, "declaration_readiness", None)
        current_declaration = getattr(registry, "current_declaration", None)
        registered_actions = 0
        for item in declarations:
            action = item.descriptor.tool.action
            if action not in IMAGE_ACTIONS:
                continue
            state = readiness(item.host_tool_id) if callable(readiness) else "ready"
            if state in {"disabled", "unsupported"}:
                continue
            if state != "ready":
                return False
            if callable(current_declaration) and current_declaration(item.host_tool_id) != item:
                return False
            provider = external.providers.get(action)
            if provider is None or provider.descriptor != item.descriptor:
                return False
            registered_actions += 1
        return registered_actions > 0

    def _image_animation_studio_model_catalog(self):
        api = self._image_extension_api()
        configuration = api.output_configuration()
        settings = configuration.get("settings", {})
        provider = api.companion_v2_native()
        if (settings.get("enabled") is not True or not configuration.get("live")
                or provider is None or provider._closed or not self._image_host_registered()):
            return []

        endpoints = {item.get("id"): item for item in settings.get("endpoints", [])
                     if isinstance(item, dict) and isinstance(item.get("id"), str)}
        choices = []
        for route_id, _backend in provider.owner.backend.available_routes("edit"):
            if route_id.startswith("online:"):
                endpoint = endpoints.get(route_id[7:], {})
                platform = str(endpoint.get("platform") or "在线模型")
                model = str(endpoint.get("model") or endpoint.get("name") or "在线图像模型")
                label = model + " · " + platform
            elif route_id == "comfyui":
                label = "ComfyUI 本地工作流"
            elif route_id == "sd_webui":
                label = "Stable Diffusion WebUI 本地模型"
            elif route_id == "nai":
                label = "NovelAI"
            else:
                continue
            choices.append({"id": route_id, "name": label})
        return choices

    async def image_animation_studio_models(self):
        try:
            models = await self._run_authorized_read(
                lambda *_args: self._image_animation_studio_model_catalog())
            return self._response(Outcome.success({"models": models}))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except Exception:
            return self._response(Outcome.failed(
                "model_image_studio_unavailable", "registered image-edit routes could not be read"))

    async def image_animation_studio_generate(self):
        try:
            data = _document(await request.body(),
                             {"request_id", "model_id", "prompt", "images"},
                             limit=48 * 1024 * 1024)
            request_id = data["request_id"]
            model_id = data["model_id"]
            prompt = data["prompt"]
            images = data["images"]
            if (type(request_id) is not str or not request_id.strip() or len(request_id) > 128
                    or "\x00" in request_id or type(model_id) is not str or len(model_id) > 160
                    or type(prompt) is not str or not prompt.strip() or len(prompt) > 24000
                    or type(images) is not list or not 1 <= len(images) <= MAX_REFERENCE_IMAGES):
                raise ValueError("invalid animation image request")

            session, *_ = await self._run_authorized_read()
            api = self._image_extension_api()
            provider = api.companion_v2_native()
            if provider is None or provider._closed:
                raise TaskError("model_image_output_unavailable", "the registered image provider is not active")
            model_ids = {item["id"] for item in self._image_animation_studio_model_catalog()}
            if model_id not in model_ids:
                raise TaskError("model_image_route_unavailable", "the selected image-edit route is no longer available")

            from companion_v2.execution.models import encode
            from .native_extensions.image_native.adapter import scope_key
            from .native_extensions.image_native.types import ImageInvocation, ReferenceImage, inspect_image

            context = json.loads(encode(session.profile.target))
            scope = scope_key(context)
            references = []
            total_bytes = 0
            allowed_roles = {"edit_source", "identity", "outfit", "pose", "style", "background", "continuity"}
            for index, item in enumerate(images):
                if (type(item) is not dict or set(item) != {"role", "data_url"}
                        or item["role"] not in allowed_roles or type(item["data_url"]) is not str
                        or len(item["data_url"]) > 14 * 1024 * 1024):
                    raise ValueError("invalid animation image reference")
                match = re.fullmatch(
                    r"data:(image/(?:png|jpeg|webp));base64,([A-Za-z0-9+/]*={0,2})",
                    item["data_url"])
                if not match:
                    raise ValueError("unsupported animation image reference")
                raw = base64.b64decode(match.group(2), validate=True)
                total_bytes += len(raw)
                if len(raw) > 10 * 1024 * 1024 or total_bytes > 32 * 1024 * 1024:
                    raise ValueError("animation image references exceed the size limit")
                metadata = inspect_image(raw)
                references.append(ReferenceImage(
                    reference_id="studio-" + request_id + "-" + str(index), data=raw,
                    source_key="animation-studio", sha256=metadata["sha256"], role=item["role"]))
            if references[0].role != "edit_source" or sum(
                    reference.role == "edit_source" for reference in references) != 1:
                raise ValueError("the animation sheet must be the only edit-source reference")

            invocation = ImageInvocation(
                scope_key=scope, request_id=request_id, invocation_id=request_id,
                origin_key="animation-studio:" + scope, operation="edit", prompt=prompt,
                parameters={"aspect_ratio": "16:9"},
                reference_ids=tuple(reference.reference_id for reference in references),
                envelope={"animation_studio_route_id": model_id})

            async def authorize_route():
                current, *_ = await self._run_authorized_read()
                if (getattr(current.profile.target, "key", "")
                        != getattr(session.profile.target, "key", "")
                        or self._image_extension_api() is not api
                        or api.companion_v2_native() is not provider):
                    raise TaskError("model_image_studio_context_changed", "the active role or image provider changed")

            result = await provider.owner.execute(
                invocation, references=tuple(references), before_dispatch=authorize_route)
            deadline = monotonic() + min(300.0, max(1.0, float(provider.wait_budget_seconds)))
            while result.get("state") == "pending" and monotonic() < deadline:
                await asyncio.sleep(min(float(provider.poll_interval_seconds), 1.0))
                result = await provider.owner.recover(
                    scope, result["id"], authorize=authorize_route)

            status = str(result.get("state") or "unknown")
            payload = {"status": status, "operation_id": result.get("id", ""), "model_id": model_id,
                       "error": str(result.get("error") or "")}
            if status == "succeeded":
                artifacts = result.get("receipt", {}).get("artifacts", [])
                if not artifacts:
                    raise TaskError("model_image_studio_output_missing", "the image provider returned no image")
                artifact, raw = provider.owner.store.artifact(scope, artifacts[0]["artifact_id"])
                payload["data_url"] = "data:" + artifact["media_type"] + ";base64," + base64.b64encode(raw).decode("ascii")
            elif status == "pending":
                payload["error"] = "图片仍在生成。再次检查会继续读取同一任务，不会重新提交。"
            elif status == "unknown":
                payload["error"] = "模型任务结果尚未确认。请先查看生图记录，再决定是否重新生成。"
            elif status == "failed":
                payload["error"] = "模型拒绝或未能完成本次改图。可以修改设置后重新提交。"
            return self._response(Outcome.success(payload))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return self._response(Outcome.failed(
                "model_request_invalid", "invalid animation image generation request"))
        except Exception:
            logger.exception("animation studio image generation failed")
            return self._response(Outcome.failed(
                "model_image_studio_failed", "animation image generation did not complete"))

    def _image_has_unregistered_ready_actions(self) -> bool:
        registry = self.controller.native_extensions
        session = self.controller.session or self.controller.last_session
        if registry is None or session is None:
            return False
        declarations = [
            item for item in registry.declarations()
            if item.descriptor.package.extension_id == "image"
            and item.descriptor.tool.action in IMAGE_ACTIONS
        ]
        if not declarations:
            issues = getattr(registry, "issues", ()) or ()
            return any(
                isinstance(entry, (tuple, list))
                and len(entry) >= 1
                and entry[0] == "astrbot_plugin_private_companion.image"
                for entry in issues
            )
        # If the image extension itself reports zero enabled/configured backend
        # operations, no action can be registered yet -> reconnected_no_ops.
        api_getter = getattr(registry, "image_extension_api", None)
        api = api_getter() if callable(api_getter) else None
        if api is not None:
            provider_getter = getattr(api, "companion_v2_native", None)
            native_provider = provider_getter() if callable(provider_getter) else None
            backend = getattr(getattr(native_provider, "owner", None), "backend", None)
            operations = getattr(backend, "operations", None)
            if operations is not None and not operations:
                return False
        readiness = getattr(registry, "declaration_readiness", None)
        current_declaration = getattr(registry, "current_declaration", None)
        external = getattr(getattr(session, "application", None), "external", None)
        providers = getattr(external, "providers", None)
        for item in declarations:
            action = item.descriptor.tool.action
            state = readiness(item.host_tool_id) if callable(readiness) else "ready"
            if state in {"disabled", "unsupported"}:
                continue
            if state != "ready":
                return True
            if callable(current_declaration) and current_declaration(item.host_tool_id) != item:
                return True
            if not isinstance(providers, dict):
                return True
            provider = providers.get(action)
            if provider is None or provider.descriptor != item.descriptor:
                return True
        return False

    def _image_reconnect_outcome(self, *, reconnected: bool, host_registered: bool) -> tuple[str, str]:
        if not reconnected:
            return ("reconnect_failed", "V2 会话未能接入图片能力，请刷新状态后重试。")
        if host_registered:
            return ("reconnected", "V2 执行器已重连，图片能力已接入当前会话。")
        if self._image_has_unregistered_ready_actions():
            return (
                "reconnect_registration_incomplete",
                "V2 会话已重连，但已启用的生图能力尚未完成宿主注册，请稍后刷新或查看 CompanionV2 日志。",
            )
        return (
            "reconnected_no_ops",
            "V2 执行器已成功重连；当前尚未配置或启用可用的生图后端，请先在「模型与连接 → 生图模型」添加模型或启用本地后端。",
        )

    async def image_output(self):
        try:
            def load_output(*_args):
                api = self._image_extension_api()
                reader = getattr(api, "output_configuration", None)
                if not callable(reader):
                    raise TaskError("model_image_output_unavailable", "update the image extension to enable the V2 editor")
                result = reader()
                result["host_registered"] = self._image_host_registered()
                return result

            result = await self._run_authorized_read(load_output)
            return self._response(Outcome.success(result))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except Exception:
            return self._response(Outcome.failed("model_image_output_failed", "image backend settings could not be read"))

    def _image_capture_root(self):
        api = self._image_extension_api()
        directory = getattr(api, "data_dir", None)
        if directory is None:
            raise TaskError("model_image_output_unavailable", "the image capture store is unavailable")
        return Path(directory)

    @staticmethod
    def _image_capture_scopes(session):
        from companion_v2.execution.models import encode
        from .native_extensions.image_native.adapter import role_scope_key, scope_key
        encoded = json.loads(encode(session.profile.target))
        primary = scope_key(encoded)
        role_scope = role_scope_key(encoded)
        if role_scope and role_scope != primary:
            return role_scope, (primary,)
        return primary, ()

    @classmethod
    def _image_capture_scope(cls, session):
        scope, _ = cls._image_capture_scopes(session)
        return scope

    async def image_prompt_captures(self):
        try:
            from .native_extensions.image_prompt_capture import listing
            def _read(session, *_):
                scope, legacy_scopes = self._image_capture_scopes(session)
                return listing(self._image_capture_root(), scope, legacy_scopes=legacy_scopes)
            payload = await self._run_authorized_read(_read)
            return self._response(Outcome.success(payload))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (OSError, ValueError, TypeError):
            return self._response(Outcome.failed("image_prompt_capture_unavailable", "prompt captures could not be read"))

    async def image_prompt_capture_settings(self):
        try:
            data = _document(await request.body(), {"enabled"}, limit=4096)
            if type(data["enabled"]) is not bool:
                raise ValueError("invalid setting")
            from .native_extensions.image_prompt_capture import settings
            async with self.controller._control_lock:
                session, *_ = self._authorized()
                scope, legacy_scopes = self._image_capture_scopes(session)
                result = settings(self._image_capture_root(), scope, data["enabled"], legacy_scopes=legacy_scopes)
            return self._response(Outcome.success(result))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (OSError, ValueError, TypeError, KeyError):
            return self._response(Outcome.failed("image_prompt_capture_invalid", "prompt capture setting was not saved"))

    async def image_prompt_capture_clear(self):
        try:
            _document(await request.body(), set(), limit=1024)
            from .native_extensions.image_prompt_capture import clear
            async with self.controller._control_lock:
                session, *_ = self._authorized()
                scope, legacy_scopes = self._image_capture_scopes(session)
                result = clear(self._image_capture_root(), scope, legacy_scopes=legacy_scopes)
            return self._response(Outcome.success(result))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (OSError, ValueError, TypeError):
            return self._response(Outcome.failed("image_prompt_capture_clear_failed", "prompt captures could not be cleared"))

    async def image_prompt_capture_detail(self):
        try:
            data = _document(await request.body(), {"id"}, limit=4096)
            from .native_extensions.image_prompt_capture import detail
            def _read(session, *_):
                scope, legacy_scopes = self._image_capture_scopes(session)
                return detail(self._image_capture_root(), scope, data["id"], legacy_scopes=legacy_scopes)
            payload = await self._run_authorized_read(_read)
            return self._response(Outcome.success(payload))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (OSError, ValueError, TypeError, KeyError):
            return self._response(Outcome.failed("image_prompt_capture_missing", "prompt capture is unavailable in this role"))

    async def image_output_reconnect(self):
        try:
            async with self.controller._control_lock:
                self._authorized()
            result = await self.controller.reconnect_native()
            if result.failure is not None:
                return self._response(result)
            data = result.unwrap()
            async with self.controller._control_lock:
                self._authorized()
                host_registered = bool(self._image_host_registered())
                data["host_registered"] = host_registered
                status, message = self._image_reconnect_outcome(
                    reconnected=bool(data.get("reconnected")),
                    host_registered=host_registered,
                )
                data["status"] = status
                data["message"] = message
            self._invalidate_image_runtime_caches()
            invalidate_perception_cache(self.controller, "model")
            return self._response(Outcome.success(data))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except Exception as error:
            frames = traceback.extract_tb(error.__traceback__, limit=-4)
            logger.error("[CompanionV2] 图像执行器重连接口异常 error_type=%s\n%s",
                         type(error).__name__, "".join(traceback.format_list(frames)))
            return self._response(Outcome.failed("staging_native_reconnect_failed", "the V2 session could not reconnect"))

    async def image_review_providers(self):
        try:
            def load_providers(session, *_args):
                live = (session.application.router.live_providers()
                        if callable(getattr(session.application.router, "live_providers", None))
                        else session.application.router.providers)
                return [{"id": identifier, "name": identifier}
                        for identifier, provider in live.items()
                        if "image" in provider.capabilities]

            providers = await self._run_authorized_read(load_providers)
            return self._response(Outcome.success({"providers": providers}))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except Exception:
            return self._response(Outcome.failed("model_catalog_unavailable", "image review model catalog is unavailable"))

    async def image_observability(self):
        try:
            def load_observability(session, _operator, _manager, _status, observed_at):
                context = session.profile.target
                images = session.application.messages.generated_images.observability_page(
                    context, observed_at)
                content = {"available": False, "works_count": None,
                           "candidate_count": None, "updated_at": None}
                registry = self.controller.native_extensions
                consumer = getattr(registry, "content", None) if registry is not None else None
                if consumer is not None and consumer.application is session.application:
                    try:
                        content = consumer.dashboard_summary(context, observed_at)
                    except TaskError:
                        pass
                return {"images": images, "content": content}

            payload = await self._run_authorized_read(load_observability)
            return self._response(Outcome.success(payload))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except Exception:
            return self._response(Outcome.failed("model_image_observability_unavailable", "output diagnostics are unavailable"))

    async def image_output_save(self):
        try:
            data = _document(await request.body(), {"revision", "changes"}, limit=1048576)
            if (type(data["revision"]) is not str or len(data["revision"]) != 64
                    or type(data["changes"]) is not dict or not data["changes"]):
                raise ValueError("invalid image backend changes")
            should_auto_reconnect = False
            async with self.controller._control_lock:
                self._authorized()
                api = self._image_extension_api()
                writer = getattr(api, "save_output_configuration", None)
                if not callable(writer):
                    raise TaskError("model_image_output_unavailable", "update the image extension")
                try:
                    result = writer(data["revision"], data["changes"])
                    host_registered = bool(self._image_host_registered())
                    result["host_registered"] = host_registered
                    result["auto_reconnected"] = False
                    should_auto_reconnect = (
                        bool(result.get("settings", {}).get("enabled"))
                        and not host_registered
                        and callable(getattr(self.controller, "reconnect_native", None))
                    )
                except Exception as error:
                    code = getattr(error, "code", "")
                    if code == "comfyui_idle_unload_invalid":
                        raise TaskError(
                            "model_image_output_idle_unload_invalid",
                            "ComfyUI 空闲自动释放显存等待秒数仅支持 0（关闭）或 60–3600 之间的整数秒",
                        ) from error
                    if code == "native_endpoint_unconfigured":
                        raise TaskError(
                            "model_image_output_unconfigured",
                            "no enabled image backend can run the requested operations",
                        ) from error
                    if code in {"configuration_store_unavailable", "configuration_save_failed"}:
                        raise TaskError(
                            "model_image_output_store_failed",
                            "image backend settings could not be written to the data directory",
                        ) from error
                    if code not in {"configuration_conflict", "configuration_busy", "invalid_configuration"}:
                        logger.exception("image output configuration save failed (code=%s)", code or "unexpected")
                    suffix = "conflict" if code == "configuration_conflict" else (
                        "busy" if code == "configuration_busy" else "invalid" if code == "invalid_configuration" else "failed")
                    raise TaskError("model_image_output_" + suffix, "image backend settings were not saved") from error
            if should_auto_reconnect:
                try:
                    reconnect_outcome = await self.controller.reconnect_native()
                    reconnected = bool(
                        reconnect_outcome.is_success
                        and isinstance(reconnect_outcome.unwrap(), dict)
                        and reconnect_outcome.unwrap().get("reconnected")
                    )
                except Exception as exc:
                    logger.warning(
                        "[CompanionV2] 保存生图配置后自动重连执行器失败 error_type=%s",
                        type(exc).__name__,
                    )
                    reconnected = False
                async with self.controller._control_lock:
                    result["host_registered"] = bool(self._image_host_registered())
                    result["auto_reconnected"] = reconnected
            self._invalidate_image_runtime_caches()
            invalidate_perception_cache(self.controller, "model")
            return self._response(Outcome.success(result))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError):
            return self._response(Outcome.failed("model_request_invalid", "invalid image backend request"))

    async def image_output_test(self):
        try:
            data = _document(await request.body(), {"endpoint_id", "operation_key"}, limit=4096)
            if any(type(data[key]) is not str or not data[key] or len(data[key]) > 128 for key in data):
                raise ValueError("invalid endpoint test")
            async with self.controller._control_lock:
                self._authorized()
                api = self._image_extension_api()
                tester = getattr(api, "test_output_endpoint", None)
                if not callable(tester):
                    raise TaskError("model_image_output_unavailable", "update the image extension")

            def authorize():
                self._authorized()
                if api is not self._image_extension_api():
                    raise TaskError("native_provider_changed", "the image provider changed during testing")

            result = await tester(data["endpoint_id"], data["operation_key"], before_dispatch=authorize)
            return self._response(Outcome.success(result))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError):
            return self._response(Outcome.failed("model_request_invalid", "invalid endpoint test request"))
        except Exception:
            return self._response(Outcome.failed("model_image_output_failed", "the endpoint test did not complete"))

    async def image_local_probe(self):
        try:
            data = _document_optional(
                await request.body(),
                {"backend"},
                ("base_url", "api_key", "workflows"),
                limit=524288,
            )
            backend = data.get("backend")
            if backend not in {"comfyui", "sd_webui"}:
                raise ValueError("invalid local backend")
            overrides = {}
            for key in ("base_url", "api_key"):
                if key in data:
                    if type(data[key]) is not str or len(data[key]) > 2048:
                        raise ValueError("invalid connection override")
                    overrides[key] = data[key]
            if "workflows" in data:
                if type(data["workflows"]) is not dict:
                    raise ValueError("invalid workflows override")
                overrides["workflows"] = data["workflows"]
            async with self.controller._control_lock:
                self._authorized()
                api = self._image_extension_api()
                prober = getattr(api, "probe_local_backend", None)
                if not callable(prober):
                    raise TaskError("model_image_output_unavailable", "update the image extension")
            result = await prober(backend, overrides or None)
            return self._response(Outcome.success(result))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError):
            return self._response(Outcome.failed("model_request_invalid", "invalid local image probe request"))
        except Exception:
            return self._response(Outcome.failed("model_image_local_probe_failed", "local image probe did not complete"))

    async def image_comfyui_import_workflow(self):
        try:
            data = _document_optional(
                await request.body(),
                {"workflow"},
                ("operation", "probe_nodes", "base_url", "api_key"),
                limit=1048576,
            )
            operation = data.get("operation", "generate")
            if operation not in {"generate", "edit", "mask_edit"}:
                raise ValueError("invalid operation")
            probe_nodes = data.get("probe_nodes", False)
            if type(probe_nodes) is not bool:
                raise ValueError("invalid probe_nodes flag")
            overrides = {}
            for key in ("base_url", "api_key"):
                if key in data:
                    if type(data[key]) is not str or len(data[key]) > 2048:
                        raise ValueError("invalid connection override")
                    overrides[key] = data[key]
            async with self.controller._control_lock:
                self._authorized()
                api = self._image_extension_api()
                importer = getattr(api, "import_comfyui_workflow", None)
                if not callable(importer):
                    raise TaskError("model_image_output_unavailable", "update the image extension")
            result = await importer(
                data["workflow"],
                operation=operation,
                probe_nodes=probe_nodes,
                overrides=overrides or None,
            )
            return self._response(Outcome.success(result))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError):
            return self._response(Outcome.failed("model_request_invalid", "invalid ComfyUI workflow import request"))
        except Exception:
            return self._response(Outcome.failed("model_image_workflow_import_failed", "ComfyUI workflow import failed"))

    async def image_comfyui_templates(self):
        try:
            def load_templates(*_args):
                api = self._image_extension_api()
                reader = getattr(api, "local_templates_and_presets", None)
                if not callable(reader):
                    raise TaskError("model_image_output_unavailable", "update the image extension")
                return reader()

            result = await self._run_authorized_read(load_templates)
            return self._response(Outcome.success(result))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except Exception:
            return self._response(Outcome.failed("model_image_templates_unavailable", "local image templates are unavailable"))

    async def image_local_free_vram(self):
        try:
            data = _document_optional(
                await request.body(),
                {"backend"},
                ("base_url", "api_key"),
                limit=8192,
            )
            backend = data.get("backend")
            if backend not in {"comfyui", "sd_webui"}:
                raise ValueError("invalid local backend")
            overrides = {}
            for key in ("base_url", "api_key"):
                if key in data:
                    if type(data[key]) is not str or len(data[key]) > 2048:
                        raise ValueError("invalid connection override")
                    overrides[key] = data[key]
            async with self.controller._control_lock:
                self._authorized()
                api = self._image_extension_api()
                releaser = getattr(api, "free_local_vram", None)
                if not callable(releaser):
                    raise TaskError("model_image_output_unavailable", "update the image extension")
            result = await releaser(backend, overrides or None)
            return self._response(Outcome.success(result))
        except TaskError as error:
            return self._response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError):
            return self._response(Outcome.failed("model_request_invalid", "invalid VRAM release request"))
        except Exception:
            return self._response(Outcome.failed("model_image_free_vram_failed", "VRAM release request failed"))
