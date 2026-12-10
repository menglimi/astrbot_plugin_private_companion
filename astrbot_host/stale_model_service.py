"""Stale model provider health scanner and atomic batch replacer (SSOT).

Every persisted and in-memory provider reference in Companion V2 is declared once
in ``PROVIDER_REF_DESCRIPTORS``. Both ``scan_stale_providers`` and
``replace_stale_provider`` execute against this single source of truth so that:

- writable Companion references are 1-to-1 symmetric between scan and replace;
- clearing a sparse ``configuration_values`` override (``to_provider_id == ""``)
  deletes the row to restore inheritance instead of persisting an explicit ``""``;
- capability guards prevent text-only targets from overwriting vision/video slots;
- primary/fallback collisions are deduplicated atomically across all layers;
- non-text capability domains (TTS/STT/Embedding/Rerank/Decision), cross-site
  metadata bindings (Pricing/Quota/Balance), and AstrBot host read-only configs
  are cleanly separated and never conflated with writable text LLM replacements.
"""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
import inspect
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

from companion_v2.conversation.media.output_settings import GROUP as IMAGE_OUTPUT_GROUP
from companion_v2.conversation.media.review import (
    DUAL_PROVIDER_FIELD,
    LEGACY_INVALID_REVIEW_PROVIDERS,
    PROVIDER_FIELD as IMAGE_REVIEW_PROVIDER_FIELD,
)
from companion_v2.execution.models import TaskError, digest, encode as canonical_encode
from companion_v2.model_gateway.fallbacks import fallback_ids
from companion_v2.storage.codec import encode_timestamp
from companion_v2.storage.sqlite_tuning import apply_sidecar_pragmas

from .live_provider_catalog import (
    list_live_providers,
    live_provider_ids_if_available,
    provider_id_of,
)
from .model_settings import write_fallback_ids

logger = logging.getLogger(__name__)

DESCRIPTORS_VERSION = "stale-health-ssot.v2"

IMAGE_REVIEW_FIELDS = frozenset({IMAGE_REVIEW_PROVIDER_FIELD, DUAL_PROVIDER_FIELD})
IMAGE_OUTPUT_ENRICHMENT_FIELD = f"{IMAGE_OUTPUT_GROUP}.enrichment_provider_id"
LEGACY_INVALID_IMAGE_REVIEW_VALUES = LEGACY_INVALID_REVIEW_PROVIDERS
SEMANTIC_PROVIDER_FIELDS = (
    "analysis_provider",
    "vision_review_provider",
    "vision_review_fallback_provider",
)
SEMANTIC_FIELD_CAPS: Mapping[str, tuple[str, ...]] = {
    "analysis_provider": ("text",),
    "vision_review_provider": ("text", "image"),
    "vision_review_fallback_provider": ("text", "image"),
}
SEMANTIC_FIELD_LABELS: Mapping[str, str] = {
    "analysis_provider": "语义目录 · 语义分析模型",
    "vision_review_provider": "语义目录 · 表情视觉审查主模型",
    "vision_review_fallback_provider": "语义目录 · 表情视觉审查备用模型",
}
SEMANTIC_NON_TEXT_FIELDS: tuple[tuple[str, str, str], ...] = (
    ("embedding_provider", "embedding", "语义目录 · 向量模型"),
    ("rerank_provider", "rerank", "语义目录 · 重排模型"),
)
VOICE_REPLY_PLUGIN_FIELDS: tuple[str, ...] = (
    "provider_id",
    "fallback_provider_ids",
    "zh_provider_id",
    "ja_provider_id",
    "ja_fallback_provider_ids",
    "en_provider_id",
    "private_zh_provider_id",
    "private_ja_provider_id",
    "private_en_provider_id",
    "group_zh_provider_id",
    "group_ja_provider_id",
    "group_en_provider_id",
)
RULE_PROVIDER_KEYS = ("provider_id", "provider", "target_provider")
_TOGETHER_BUILTIN_STT_IDS = frozenset({"deepseek_asr", "builtin:deepseek_asr"})
_HOST_ADVISORY_GUIDE: Mapping[str, tuple[str, str]] = {
    "provider_settings.default_image_caption_provider_id": (
        "图片转述模型",
        "AstrBot「配置文件 → AI → 模型 → 图片转述模型」",
    ),
    "provider_settings.fallback_chat_models": (
        "旧版回退对话模型",
        "AstrBot「配置文件 → AI → 模型 → 回退对话模型」",
    ),
    "provider_settings.default_provider_id": (
        "旧版默认对话模型",
        "AstrBot「配置文件 → AI → 模型 → 对话模型」",
    ),
    "config.model.provider_id": (
        "默认对话模型",
        "AstrBot「配置文件 → AI → 模型 → 对话模型」",
    ),
    "config.model.fallback_provider_ids": (
        "回退对话模型",
        "AstrBot「配置文件 → AI → 模型 → 回退对话模型」",
    ),
    "config.compression.provider_id": (
        "上下文压缩模型",
        "AstrBot「配置文件 → AI → 压缩」",
    ),
}
_MULTI_PROVIDER_SPLIT_RE = re.compile(r"[\s,，;；\r\n]+")

LAYER_LABELS: Mapping[str, str] = {
    "installation": "全局默认层",
    "role": "角色默认层",
    "window": "会话窗口层",
    "global": "插件全局",
    "extension": "扩展配置",
    "runtime": "运行内存",
    "metadata": "站点元数据",
    "host": "AstrBot 宿主",
    "unknown": "配置层",
}

DOMAIN_LABELS: Mapping[str, str] = {
    "text": "文本对话",
    "vision": "多模态视觉",
    "video": "多模态视频",
    "tts": "语音合成 TTS",
    "stt": "语音识别 STT",
    "embedding": "向量模型 Embedding",
    "rerank": "重排模型 Rerank",
    "decision": "Laya 决策模型",
    "metadata": "跨站元数据绑定",
    "host_advisory": "AstrBot 宿主只读配置",
}

CAPABILITY_LABELS: Mapping[str, str] = {
    "text": "文本",
    "image": "视觉识图",
    "video": "视频理解",
    "audio": "音频",
    "tools": "工具调用",
}

TASK_DISPLAY_LABELS: Mapping[str, str] = {
    "conversation.reply": "对话回复",
    "conversation.poke_reply": "戳一戳回复",
    "conversation.context_image_caption": "图片摘要",
    "conversation.image_narration": "当前图片转述",
    "conversation.video_narration": "原生视频转述",
    "screen.interpretation": "屏幕解读",
    "conversation.image_review": "图片审核",
    "reality.text": "现实提醒文案",
    "proactive.plan": "主动联系规划",
    "proactive.compose": "主动联系写作",
    "proactive.judge": "主动联系复核",
    "memory.reflect": "事实整理",
    "memory.synthesis": "记忆综合",
    "calendar.plan": "日程规划",
    "role.state.maintain": "角色状态",
    "role.reading.consume": "阅读理解",
    "role.growth.progress": "成长进展",
    "role.journal.diary": "日记",
    "role.journal.dream": "梦境",
    "role.journal.derive": "书写整理",
    "role.journal.select": "素材选择",
    "role.expression.learn": "表达学习",
    "role.expression.review": "回复表达复核",
    "role.expression.contact_review": "主动表达复核",
    "role.self_review": "每日复盘",
    "content.authoring.draft": "内容起草",
    "image.prompt_authoring": "文生图文案与提示词润色",
}

TASK_REQUIRED_CAPABILITIES: Mapping[str, tuple[str, ...]] = {
    "conversation.image_narration": ("text", "image"),
    "conversation.context_image_caption": ("text", "image"),
    "screen.interpretation": ("text", "image"),
    "conversation.image_review": ("text", "image"),
    "conversation.video_narration": ("text", "video"),
}

_NON_TEXT_PROVIDER_TYPES = frozenset({
    "text_to_speech",
    "tts",
    "speech_to_text",
    "stt",
    "embedding",
    "rerank",
})

_DEFAULT_WRITABLE_SCOPES = frozenset({
    "model_tasks",
    "replacement_rules",
    "image_review",
    "image_output",
    "semantic_catalog",
    "global_defaults",
    "dsh_tasks",
    "search",
    "together",
    "reality",
    "game",
    "runtime_memory",
})

VALID_SCOPES = _DEFAULT_WRITABLE_SCOPES | frozenset({
    "configuration",
    "extensions",
})

_EXTENSION_FIELD_SPECS: tuple[tuple[str, str, str, tuple[str, ...], str], ...] = (
    ("ext.together.chat_provider_id", "together", "conversation.chat_provider_id", ("text",), "一起房间 · 对话模型"),
    ("ext.together.vision_provider_id", "together", "conversation.vision_provider_id", ("text", "image"), "一起房间 · 视觉模型"),
    ("ext.reality.vision_provider_id", "reality", "vision_provider_id", ("text", "image"), "现实触及 · 视觉模型"),
    ("ext.game.draw_guess.vision_provider_id", "game", "draw_guess.vision_provider_id", ("text", "image"), "你画我猜 · 视觉模型"),
)


@dataclass(frozen=True)
class ProviderRefDescriptor:
    """Declarative single-source-of-truth specification for one provider reference slot."""

    ref_id: str
    scope: str
    storage_kind: str
    domain: str
    clear_policy: str
    writable: bool
    location: str
    display_name: str
    required_capabilities: tuple[str, ...] = ("text",)
    field_path: str = ""


PROVIDER_REF_DESCRIPTORS: tuple[ProviderRefDescriptor, ...] = (
    # Writable Companion text / multimodal LLM references (Scanner <-> Replacer SSOT)
    ProviderRefDescriptor(
        "config.model_task.provider",
        "model_tasks",
        "configuration_values",
        "text",
        "delete_row",
        True,
        "configuration_values",
        "任务主模型",
        ("text",),
        "model.*.provider",
    ),
    ProviderRefDescriptor(
        "config.model_task.fallback",
        "model_tasks",
        "configuration_values",
        "text",
        "delete_row",
        True,
        "configuration_values",
        "任务备用模型",
        ("text",),
        "model.*.fallback",
    ),
    ProviderRefDescriptor(
        "config.model_task.replacement_rules",
        "replacement_rules",
        "configuration_values",
        "text",
        "disable_rule",
        True,
        "configuration_values",
        "任务替换规则",
        ("text",),
        "model.*.replacement_rules",
    ),
    ProviderRefDescriptor(
        "config.image_review.provider",
        "image_review",
        "configuration_values",
        "vision",
        "delete_row",
        True,
        "configuration_values",
        "图片审核 · 主审模型",
        ("text", "image"),
        IMAGE_REVIEW_PROVIDER_FIELD,
    ),
    ProviderRefDescriptor(
        "config.image_review.dual_provider",
        "image_review",
        "configuration_values",
        "vision",
        "delete_row",
        True,
        "configuration_values",
        "图片审核 · 复审模型",
        ("text", "image"),
        DUAL_PROVIDER_FIELD,
    ),
    ProviderRefDescriptor(
        "config.image_output.enrichment",
        "image_output",
        "configuration_values",
        "text",
        "delete_row",
        True,
        "configuration_values",
        "生图提示词增强模型",
        ("text",),
        IMAGE_OUTPUT_ENRICHMENT_FIELD,
    ),
    ProviderRefDescriptor(
        "semantic.analysis_provider",
        "semantic_catalog",
        "semantic_sqlite",
        "text",
        "set_empty",
        True,
        "semantic-catalog.sqlite3",
        SEMANTIC_FIELD_LABELS["analysis_provider"],
        ("text",),
        "analysis_provider",
    ),
    ProviderRefDescriptor(
        "semantic.vision_review_provider",
        "semantic_catalog",
        "semantic_sqlite",
        "vision",
        "set_empty",
        True,
        "semantic-catalog.sqlite3",
        SEMANTIC_FIELD_LABELS["vision_review_provider"],
        ("text", "image"),
        "vision_review_provider",
    ),
    ProviderRefDescriptor(
        "semantic.vision_review_fallback_provider",
        "semantic_catalog",
        "semantic_sqlite",
        "vision",
        "set_empty",
        True,
        "semantic-catalog.sqlite3",
        SEMANTIC_FIELD_LABELS["vision_review_fallback_provider"],
        ("text", "image"),
        "vision_review_fallback_provider",
    ),
    ProviderRefDescriptor(
        "plugin.model.provider_id",
        "global_defaults",
        "plugin_config",
        "text",
        "set_empty",
        True,
        "plugin_config",
        "插件全局默认 · 主模型",
        ("text",),
        "model.provider_id",
    ),
    ProviderRefDescriptor(
        "plugin.model.fallback_provider_id",
        "global_defaults",
        "plugin_config",
        "text",
        "set_empty",
        True,
        "plugin_config",
        "插件全局默认 · 备用模型（兼容项）",
        ("text",),
        "model.fallback_provider_id",
    ),
    ProviderRefDescriptor(
        "plugin.model.fallback_provider_ids",
        "global_defaults",
        "plugin_config",
        "text",
        "set_empty",
        True,
        "plugin_config",
        "插件全局默认 · 备用模型链",
        ("text",),
        "model.fallback_provider_ids",
    ),
    ProviderRefDescriptor(
        "plugin.model.replacement_rules",
        "global_defaults",
        "plugin_config",
        "text",
        "disable_rule",
        True,
        "plugin_config",
        "插件全局 · 替换规则",
        ("text",),
        "model.replacement_rules",
    ),
    ProviderRefDescriptor(
        "plugin.model.additional_providers",
        "global_defaults",
        "plugin_config",
        "text",
        "set_empty",
        True,
        "plugin_config",
        "插件全局 · 附加提供方覆写",
        ("text",),
        "model.additional_providers",
    ),
    ProviderRefDescriptor(
        "plugin.dsh_tasks.summary_provider_id",
        "dsh_tasks",
        "plugin_config",
        "text",
        "set_empty",
        True,
        "plugin_config",
        "DSH 任务 · 摘要模型",
        ("text",),
        "dsh_tasks.summary_provider_id",
    ),
    ProviderRefDescriptor(
        "search.deepseek_provider_id",
        "search",
        "json_file",
        "text",
        "set_empty",
        True,
        "search/settings.json",
        "联网搜索 · DeepSeek 模型",
        ("text",),
        "deepseek_provider_id",
    ),
    ProviderRefDescriptor(
        "ext.together.chat_provider_id",
        "together",
        "json_file",
        "text",
        "set_empty",
        True,
        "extensions/together/config.json",
        "一起房间 · 对话模型",
        ("text",),
        "together.conversation.chat_provider_id",
    ),
    ProviderRefDescriptor(
        "ext.together.vision_provider_id",
        "together",
        "json_file",
        "vision",
        "set_empty",
        True,
        "extensions/together/config.json",
        "一起房间 · 视觉模型",
        ("text", "image"),
        "together.conversation.vision_provider_id",
    ),
    ProviderRefDescriptor(
        "ext.reality.vision_provider_id",
        "reality",
        "json_file",
        "vision",
        "set_empty",
        True,
        "extensions/reality/config.json",
        "现实触及 · 视觉模型",
        ("text", "image"),
        "reality.vision_provider_id",
    ),
    ProviderRefDescriptor(
        "ext.game.draw_guess.vision_provider_id",
        "game",
        "json_file",
        "vision",
        "set_empty",
        True,
        "extensions/game/config.json",
        "你画我猜 · 视觉模型",
        ("text", "image"),
        "game.draw_guess.vision_provider_id",
    ),
    ProviderRefDescriptor(
        "ext.together.live_rooms",
        "together",
        "runtime_memory",
        "text",
        "set_empty",
        True,
        "extensions/together/rooms",
        "一起房间 · 运行中房间模型",
        ("text",),
        "together.room.model_provider_id",
    ),
    ProviderRefDescriptor(
        "runtime.session_defaults",
        "runtime_memory",
        "runtime_memory",
        "text",
        "set_empty",
        True,
        "runtime_memory",
        "运行期内存默认模型",
        ("text",),
        "runtime.default_provider",
    ),
    # Non-text domain references (strictly isolated from text LLM replacement)
    ProviderRefDescriptor(
        "plugin.voice_reply.tts",
        "voice_tts",
        "plugin_config",
        "tts",
        "read_only",
        False,
        "plugin_config",
        "语音回复 · 全局 TTS 绑定",
        ("tts",),
        "voice_reply.*",
    ),
    ProviderRefDescriptor(
        "config.presentation.voice_tts",
        "voice_tts",
        "configuration_values",
        "tts",
        "read_only",
        False,
        "configuration_values",
        "语音回复 · 角色/窗口 TTS 绑定",
        ("tts",),
        "conversation.presentation.voice_*",
    ),
    ProviderRefDescriptor(
        "ext.together.speech.tts_provider_id",
        "together_speech",
        "json_file",
        "tts",
        "read_only",
        False,
        "extensions/together/config.json",
        "一起房间 · 语音合成 TTS",
        ("tts",),
        "together.speech.tts_provider_id",
    ),
    ProviderRefDescriptor(
        "ext.together.speech.stt_provider_id",
        "together_speech",
        "json_file",
        "stt",
        "read_only",
        False,
        "extensions/together/config.json",
        "一起房间 · 语音识别 STT",
        ("stt",),
        "together.speech.stt_provider_id",
    ),
    ProviderRefDescriptor(
        "semantic.embedding_provider",
        "semantic_non_text",
        "semantic_sqlite",
        "embedding",
        "read_only",
        False,
        "semantic-catalog.sqlite3",
        "语义目录 · 向量模型",
        ("embedding",),
        "embedding_provider",
    ),
    ProviderRefDescriptor(
        "semantic.rerank_provider",
        "semantic_non_text",
        "semantic_sqlite",
        "rerank",
        "read_only",
        False,
        "semantic-catalog.sqlite3",
        "语义目录 · 重排模型",
        ("rerank",),
        "rerank_provider",
    ),
    ProviderRefDescriptor(
        "decision.laya.astrbot_provider_id",
        "decision",
        "json_file",
        "decision",
        "read_only",
        False,
        "decision/settings.json",
        "Laya 决策 · AstrBot 决策模型",
        ("decision",),
        "decision.astrbot_provider_id",
    ),
    # Metadata / cross-site advisories (never blindly overwritten across stations)
    ProviderRefDescriptor(
        "pricing.price_sources",
        "pricing",
        "metadata",
        "metadata",
        "read_only",
        False,
        "pricing/settings.json",
        "计价源 · 供应商绑定",
        (),
        "pricing.price_sources",
    ),
    ProviderRefDescriptor(
        "quota.stations",
        "quota",
        "metadata",
        "metadata",
        "read_only",
        False,
        "quota/stations.json",
        "额度站点 · 提供方绑定",
        (),
        "quota.stations",
    ),
    ProviderRefDescriptor(
        "plugin.service_balance.advanced_provider_id",
        "service_balance",
        "metadata",
        "metadata",
        "read_only",
        False,
        "plugin_config",
        "余额查询 · 绑定提供方",
        (),
        "service_balance.advanced_provider_id",
    ),
    # AstrBot host read-only advisories (never mutates cmd_config.json)
    ProviderRefDescriptor(
        "host.astrbot.cmd_config",
        "astrbot_host",
        "host_readonly",
        "host_advisory",
        "read_only",
        False,
        "cmd_config.json",
        "AstrBot 宿主主配置",
        (),
        "cmd_config.*",
    ),
)

DESCRIPTOR_BY_ID: Mapping[str, ProviderRefDescriptor] = {
    desc.ref_id: desc for desc in PROVIDER_REF_DESCRIPTORS
}


@dataclass(frozen=True)
class LiveCatalogSnapshot:
    """Unified live AstrBot provider inventory across all capability domains."""

    text_ids: frozenset[str]
    text_capabilities: Mapping[str, frozenset[str]]
    video_relay_ids: frozenset[str]
    tts_ids: frozenset[str] | None = None
    stt_ids: frozenset[str] | None = None
    embedding_ids: frozenset[str] | None = None
    rerank_ids: frozenset[str] | None = None
    decision_ids: frozenset[str] | None = None
    source_ids: frozenset[str] = frozenset()

    def supports_target(
        self,
        provider_id: str,
        required_caps: tuple[str, ...],
        *,
        task_kind: str = "",
    ) -> tuple[bool, tuple[str, ...]]:
        if not provider_id:
            return True, ()
        if provider_id not in self.text_ids:
            return False, required_caps or ("text",)
        caps = self.text_capabilities.get(provider_id, frozenset({"text"}))
        req = tuple(required_caps or ("text",))
        if set(req).issubset(caps):
            return True, ()
        if (
            task_kind == "conversation.video_narration"
            and provider_id in self.video_relay_ids
            and "text" in caps
        ):
            return True, ()
        missing = tuple(cap for cap in req if cap not in caps)
        return False, missing


def _base_controller(controller: Any) -> Any:
    return getattr(controller, "controller", controller)


def _layer_label(layer: str) -> str:
    return LAYER_LABELS.get(str(layer or "unknown"), "配置层")


def _task_kind_from_field(field_id: str) -> str:
    if not field_id.startswith("model."):
        return ""
    for suffix in (".provider", ".fallback", ".replacement_rules"):
        if field_id.endswith(suffix):
            return field_id[len("model.") : -len(suffix)]
    return ""


def _task_label(task_kind: str) -> str:
    return TASK_DISPLAY_LABELS.get(task_kind, task_kind or "模型任务")


def _required_caps_for_task(task_kind: str, session: Any = None) -> tuple[str, ...]:
    router = getattr(getattr(session, "application", None), "router", None)
    profiles = getattr(router, "profiles", None)
    if profiles is not None and task_kind in profiles:
        caps = tuple(getattr(profiles[task_kind], "capabilities", ()) or ("text",))
        if caps:
            return caps
    return TASK_REQUIRED_CAPABILITIES.get(task_kind, ("text",))


def _capability_mismatch_label(missing_caps: tuple[str, ...]) -> str:
    names = "、".join(CAPABILITY_LABELS.get(cap, cap) for cap in missing_caps) or "所需能力"
    return f"目标模型不支持该槽位所需的{names}能力"


def _extract_provider_id(provider: Any) -> str:
    pid = provider_id_of(provider)
    if pid:
        return pid
    cfg = getattr(provider, "provider_config", None) or getattr(provider, "config", None)
    for candidate in (
        cfg.get("id") if isinstance(cfg, Mapping) else getattr(cfg, "id", ""),
        getattr(provider, "provider_id", ""),
        getattr(provider, "id", ""),
    ):
        text = str(candidate or "").strip()
        if text:
            return text
    return ""


def _is_text_provider(provider: Any, expected_type: Any = None) -> bool:
    if expected_type is not None:
        try:
            from .bootstrap_provider import supported_text_provider

            return bool(supported_text_provider(provider, expected_type))
        except Exception:
            pass
    cfg = getattr(provider, "provider_config", None)
    if isinstance(cfg, Mapping):
        ptype = str(cfg.get("provider_type") or "").strip().lower()
        if ptype in _NON_TEXT_PROVIDER_TYPES:
            return False
    return callable(getattr(provider, "text_chat", None)) or not callable(getattr(provider, "get_audio", None))


def build_live_catalog(controller: Any, session: Any = None) -> LiveCatalogSnapshot:
    """Build a unified, zombie-filtered live provider catalog across all domains without ``get_provider_by_id``."""
    base = _base_controller(controller)
    context = getattr(base, "context", None)
    native_types = getattr(base, "native_types", None)
    video_type = getattr(native_types, "video_provider_type", None)
    expected_type = None
    try:
        from .bootstrap_provider import provider_capabilities, text_provider_predicate

        expected_type = text_provider_predicate(native_types)
    except Exception:
        provider_capabilities = None  # type: ignore[assignment]
        expected_type = None

    text_caps: dict[str, frozenset[str]] = {}
    video_relay_ids: set[str] = set()

    has_text_inventory = False
    if context is not None:
        pm = getattr(context, "provider_manager", None)
        has_text_inventory = callable(getattr(context, "get_all_providers", None)) or (
            pm is not None and hasattr(pm, "provider_insts")
        )
    if has_text_inventory:
        for provider in list_live_providers(context, kind="text"):
            if not _is_text_provider(provider, expected_type):
                continue
            pid = _extract_provider_id(provider)
            if not pid:
                continue
            if callable(provider_capabilities):
                try:
                    caps = frozenset(provider_capabilities(provider, video_type=video_type))
                except Exception:
                    caps = frozenset({"text", "tools", "image", "audio"})
            else:
                caps = frozenset({"text", "tools", "image", "audio"})
            text_caps[pid] = caps
            if "image" in caps and "text" in caps and getattr(provider, "supports_video_relay", False) is True:
                video_relay_ids.add(pid)

    active_session = session or getattr(base, "session", None) or getattr(base, "last_session", None)
    router = getattr(getattr(active_session, "application", None), "router", None)
    if router is not None and callable(getattr(router, "sync_live_providers", None)):
        try:
            router.sync_live_providers(register_missing=True)
        except Exception:
            pass
    router_providers = getattr(router, "providers", None)
    if isinstance(router_providers, Mapping) or hasattr(router_providers, "items"):
        for pid, provider in tuple(router_providers.items()):
            cleaned = str(pid or "").strip()
            if not cleaned:
                continue
            caps = frozenset(getattr(provider, "capabilities", ()) or ("text",))
            if getattr(provider, "supports_video_relay", False) is True:
                video_relay_ids.add(cleaned)
            if not has_text_inventory:
                if not caps or "text" in caps:
                    text_caps[cleaned] = caps or frozenset({"text"})
            elif cleaned in text_caps:
                # Merge router-derived capabilities (e.g. attached native video)
                if "video" in caps and "video" not in text_caps[cleaned]:
                    text_caps[cleaned] = text_caps[cleaned] | {"video"}

    tts_ids = live_provider_ids_if_available(context, kind="tts") if context is not None else None
    stt_ids = live_provider_ids_if_available(context, kind="stt") if context is not None else None
    embedding_ids = live_provider_ids_if_available(context, kind="embedding") if context is not None else None
    rerank_ids = live_provider_ids_if_available(context, kind="rerank") if context is not None else None

    decision_ids: frozenset[str] | None = None
    if context is not None:
        try:
            from .laya_client import astrbot_decision_catalog

            dec = astrbot_decision_catalog(context)
            if isinstance(dec, Mapping) and dec.get("supported"):
                decision_ids = frozenset(
                    str(item.get("id") or "").strip()
                    for item in (dec.get("providers") or ())
                    if isinstance(item, Mapping) and str(item.get("id") or "").strip()
                )
        except Exception:
            decision_ids = None

    source_ids: set[str] = set()
    pm = getattr(context, "provider_manager", None) if context is not None else None
    for raw_src in (getattr(pm, "provider_sources_config", None) or ()):
        if isinstance(raw_src, Mapping):
            sid = str(raw_src.get("id") or "").strip()
            if sid:
                source_ids.add(sid)

    return LiveCatalogSnapshot(
        text_ids=frozenset(text_caps),
        text_capabilities=text_caps,
        video_relay_ids=frozenset(video_relay_ids),
        tts_ids=tts_ids,
        stt_ids=stt_ids,
        embedding_ids=embedding_ids,
        rerank_ids=rerank_ids,
        decision_ids=decision_ids,
        source_ids=frozenset(source_ids),
    )


def live_text_provider_ids(controller: Any, session: Any = None) -> list[str]:
    """Collect loaded AstrBot text/chat provider IDs without ever calling ``get_provider_by_id``."""
    return sorted(build_live_catalog(controller, session=session).text_ids)


def _split_provider_tokens(raw: str) -> tuple[list[str], bool]:
    """Return ``(tokens, is_multi_token)`` for a provider/fallback string."""
    stripped = raw.strip()
    if not stripped:
        return [], False
    if any(sep in stripped for sep in (",", "，", ";", "；", "\n", "\r")):
        tokens = [part.strip() for part in _MULTI_PROVIDER_SPLIT_RE.split(stripped) if part.strip()]
        return tokens, True
    return [stripped], False


def _replace_provider_tokens(
    raw: str,
    from_pid: str,
    to_pid: str,
    *,
    exclude: frozenset[str] = frozenset(),
) -> tuple[str, int, bool]:
    """Replace ``from_pid`` with ``to_pid`` (or drop), deduplicating and removing ``exclude``."""
    tokens, is_multi = _split_provider_tokens(raw)
    if not tokens:
        return raw, 0, False
    replaced = 0
    dedup_removed = False
    updated: list[str] = []
    for token in tokens:
        if token == from_pid:
            replaced += 1
            if to_pid:
                if to_pid in exclude:
                    dedup_removed = True
                elif to_pid not in updated:
                    updated.append(to_pid)
        else:
            if token in exclude:
                dedup_removed = True
            elif token not in updated:
                updated.append(token)
    if not replaced and not dedup_removed:
        return raw, 0, False
    if not updated:
        return "", replaced, dedup_removed
    if not is_multi and len(updated) == 1:
        return updated[0], replaced, dedup_removed
    sep = "\n" if "\n" in raw else ","
    return sep.join(updated), replaced, dedup_removed


def _parse_target_meta(target_json: str | None) -> dict[str, Any]:
    if not target_json:
        return {"layer": "unknown", "role_id": None, "bot_id": None, "scope": None}
    try:
        doc = json.loads(target_json)
    except Exception:
        return {"layer": "unknown", "role_id": None, "bot_id": None, "scope": None}
    if not isinstance(doc, dict):
        return {"layer": "unknown", "role_id": None, "bot_id": None, "scope": None}
    return {
        "layer": str(doc.get("layer") or "unknown"),
        "role_id": doc.get("role_id"),
        "bot_id": doc.get("bot_id"),
        "scope": doc.get("scope"),
    }


def _config_store(runtime: Any) -> Any:
    return getattr(runtime, "configuration_store", None) or runtime


def _is_model_provider_field(field_id: str) -> bool:
    return field_id.startswith("model.") and field_id.endswith((".provider", ".fallback"))


def _is_replacement_rules_field(field_id: str) -> bool:
    return field_id.startswith("model.") and field_id.endswith(".replacement_rules")


def _is_voice_tts_config_field(field_id: str) -> bool:
    return field_id.startswith("conversation.presentation.voice_") and field_id.endswith("_provider_id")


def _group_id_for_field(field_id: str) -> str:
    if field_id.startswith("model."):
        task_kind = _task_kind_from_field(field_id)
        if task_kind:
            return f"model.{task_kind}"
    if "." in field_id:
        return field_id.rsplit(".", 1)[0]
    return field_id


def _atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    temporary = path.with_name(f".{path.name}-{uuid4().hex}.tmp")
    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _read_ext_dotted(data: dict[str, Any], dotted_key: str) -> tuple[str, str]:
    """Read a flat or nested extension config string; returns ``(value, storage_mode)``."""
    if dotted_key in data and isinstance(data.get(dotted_key), str):
        return str(data[dotted_key]).strip(), "flat"
    parts = dotted_key.split(".")
    cur: Any = data
    for part in parts:
        if not isinstance(cur, dict) or part not in cur:
            return "", "missing"
        cur = cur[part]
    if isinstance(cur, str):
        return cur.strip(), "nested"
    return "", "missing"


def _write_ext_dotted(data: dict[str, Any], dotted_key: str, value: str, *, mode: str = "auto") -> bool:
    """Update flat or nested extension config key in place. Returns True if mutated."""
    changed = False
    if dotted_key in data:
        if data.get(dotted_key) != value:
            data[dotted_key] = value
            changed = True
        if mode == "flat":
            return changed
    parts = dotted_key.split(".")
    if len(parts) == 1:
        if data.get(dotted_key) != value:
            data[dotted_key] = value
            return True
        return changed
    cur: Any = data
    for part in parts[:-1]:
        nxt = cur.get(part)
        if not isinstance(nxt, dict):
            if changed:
                return True
            nxt = {}
            cur[part] = nxt
        cur = nxt
    leaf = parts[-1]
    if cur.get(leaf) != value:
        cur[leaf] = value
        changed = True
    return changed


def _extension_service(controller: Any, name: str) -> Any:
    base = _base_controller(controller)
    registry = getattr(base, "native_extensions", None)
    if registry is None:
        return None
    for method_name in ("service", "active_service", "api"):
        getter = getattr(registry, method_name, None)
        if callable(getter):
            try:
                svc = getter(name)
                if svc is not None:
                    return svc
            except Exception:
                continue
    return None


def _make_item(
    descriptor: ProviderRefDescriptor,
    *,
    provider_id: str,
    layer: str,
    field_id: str,
    display_label: str,
    reason: str = "provider_not_loaded",
    required_capabilities: tuple[str, ...] | None = None,
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    req_caps = tuple(required_capabilities if required_capabilities is not None else descriptor.required_capabilities)
    item: dict[str, Any] = {
        "descriptor_id": descriptor.ref_id,
        "scope": descriptor.scope,
        "storage_kind": descriptor.storage_kind,
        "domain": descriptor.domain,
        "domain_label": DOMAIN_LABELS.get(descriptor.domain, descriptor.domain),
        "writable": descriptor.writable,
        "clear_policy": descriptor.clear_policy,
        "required_capabilities": list(req_caps),
        "location": descriptor.location,
        "layer": layer,
        "layer_label": _layer_label(layer),
        "field_id": field_id,
        "display_label": display_label,
        "provider_id": provider_id,
        "reason": reason,
    }
    if extra:
        item.update(extra)
    return item


def _make_detail(
    descriptor: ProviderRefDescriptor,
    *,
    layer: str,
    field_id: str,
    display_label: str,
    from_pid: str,
    to_pid: str,
    action: str,
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    detail: dict[str, Any] = {
        "descriptor_id": descriptor.ref_id,
        "scope": descriptor.scope,
        "storage_kind": descriptor.storage_kind,
        "location": descriptor.location,
        "layer": layer,
        "layer_label": _layer_label(layer),
        "field_id": field_id,
        "display_label": display_label,
        "from_provider_id": from_pid,
        "to_provider_id": to_pid,
        "action": action,
    }
    if extra:
        detail.update(extra)
    return detail


def _make_skip(
    descriptor: ProviderRefDescriptor,
    *,
    layer: str,
    field_id: str,
    display_label: str,
    provider_id: str,
    reason: str,
    reason_label: str,
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    skipped: dict[str, Any] = {
        "descriptor_id": descriptor.ref_id,
        "scope": descriptor.scope,
        "storage_kind": descriptor.storage_kind,
        "location": descriptor.location,
        "layer": layer,
        "layer_label": _layer_label(layer),
        "field_id": field_id,
        "display_label": display_label,
        "provider_id": provider_id,
        "reason": reason,
        "reason_label": reason_label,
    }
    if extra:
        skipped.update(extra)
    return skipped


def _room_provider_slots(room: Any) -> list[tuple[str, str]]:
    """Inspect all 3 provider storage sites on a Together RoomSession without short-circuiting."""
    found: list[tuple[str, str]] = []
    native_v2 = getattr(room, "native_v2", None)
    if isinstance(native_v2, Mapping):
        val = str(native_v2.get("model_provider_id") or "").strip()
        if val:
            found.append(("native_v2_dict", val))
    elif native_v2 is not None:
        val = str(getattr(native_v2, "model_provider_id", "") or "").strip()
        if val:
            found.append(("native_v2_attr", val))
    direct = str(getattr(room, "model_provider_id", "") or "").strip()
    if direct:
        found.append(("room_attr", direct))
    execution = getattr(room, "execution", None)
    if isinstance(execution, Mapping):
        val = str(execution.get("model_provider_id") or "").strip()
        if val:
            found.append(("execution_dict", val))
    return found


def _scan_configuration_values(
    runtime: Any,
    catalog: LiveCatalogSnapshot,
    *,
    session: Any = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    writable_items: list[dict[str, Any]] = []
    non_text_items: list[dict[str, Any]] = []
    store = _config_store(runtime)
    if store is None or not callable(getattr(store, "read_all", None)):
        return writable_items, non_text_items
    try:
        rows = store.read_all(
            """SELECT v.target_key, v.field_id, v.value_json, v.revision, t.target_json
               FROM configuration_values v
               LEFT JOIN configuration_targets t ON t.target_key = v.target_key""",
            (),
        )
    except Exception:
        logger.debug("[CompanionV2] 扫描 configuration_values 失败", exc_info=True)
        return writable_items, non_text_items

    live_set = catalog.text_ids
    for row in rows:
        target_key = str(row["target_key"])
        field_id = str(row["field_id"])
        meta = _parse_target_meta(row["target_json"])
        layer = meta["layer"]
        try:
            value = json.loads(row["value_json"])
        except Exception:
            continue

        if _is_model_provider_field(field_id):
            if not isinstance(value, str) or not value.strip():
                continue
            task_kind = _task_kind_from_field(field_id)
            is_fb = field_id.endswith(".fallback")
            desc = DESCRIPTOR_BY_ID["config.model_task.fallback" if is_fb else "config.model_task.provider"]
            req_caps = _required_caps_for_task(task_kind, session)
            slot_label = "备用模型" if is_fb else "主模型"
            display = f"{_layer_label(layer)} · {_task_label(task_kind)} · {slot_label}"
            tokens, _ = _split_provider_tokens(value)
            seen_tokens: set[str] = set()
            for token in tokens:
                if token in seen_tokens or token in live_set:
                    continue
                seen_tokens.add(token)
                writable_items.append(
                    _make_item(
                        desc,
                        provider_id=token,
                        layer=layer,
                        field_id=field_id,
                        display_label=display,
                        required_capabilities=req_caps,
                        extra={
                            "target_key": target_key,
                            "role_id": meta["role_id"],
                            "bot_id": meta["bot_id"],
                            "task_kind": task_kind,
                            "value_kind": "fallback" if is_fb else "provider",
                        },
                    )
                )
        elif _is_replacement_rules_field(field_id):
            rules = value
            if isinstance(value, str):
                if not value.strip():
                    continue
                try:
                    rules = json.loads(value)
                except Exception:
                    continue
            if isinstance(rules, dict):
                rules = [rules]
            if not isinstance(rules, list):
                continue
            task_kind = _task_kind_from_field(field_id)
            desc = DESCRIPTOR_BY_ID["config.model_task.replacement_rules"]
            req_caps = _required_caps_for_task(task_kind, session)
            for idx, rule in enumerate(rules):
                if not isinstance(rule, dict):
                    continue
                rule_id = str(rule.get("id") or rule.get("name") or f"rule-{idx + 1}")
                for key in RULE_PROVIDER_KEYS:
                    raw_pid = rule.get(key)
                    if isinstance(raw_pid, str) and raw_pid.strip() and raw_pid.strip() not in live_set:
                        writable_items.append(
                            _make_item(
                                desc,
                                provider_id=raw_pid.strip(),
                                layer=layer,
                                field_id=field_id,
                                display_label=f"{_layer_label(layer)} · {_task_label(task_kind)} · 替换规则({rule_id})",
                                required_capabilities=req_caps,
                                extra={
                                    "target_key": target_key,
                                    "role_id": meta["role_id"],
                                    "bot_id": meta["bot_id"],
                                    "task_kind": task_kind,
                                    "rule_id": rule_id,
                                    "rule_key": key,
                                },
                            )
                        )
        elif field_id in IMAGE_REVIEW_FIELDS:
            if not isinstance(value, str):
                continue
            cleaned = value.strip()
            if not cleaned:
                continue
            is_legacy_invalid = cleaned.lower() in LEGACY_INVALID_IMAGE_REVIEW_VALUES
            if is_legacy_invalid or cleaned not in live_set:
                desc = DESCRIPTOR_BY_ID[
                    "config.image_review.dual_provider"
                    if field_id == DUAL_PROVIDER_FIELD
                    else "config.image_review.provider"
                ]
                writable_items.append(
                    _make_item(
                        desc,
                        provider_id=cleaned,
                        layer=layer,
                        field_id=field_id,
                        display_label=f"{_layer_label(layer)} · {desc.display_name}",
                        reason="invalid_legacy_value" if is_legacy_invalid else "provider_not_loaded",
                        extra={
                            "target_key": target_key,
                            "role_id": meta["role_id"],
                            "bot_id": meta["bot_id"],
                            "task_kind": "conversation.image_review",
                        },
                    )
                )
        elif field_id == IMAGE_OUTPUT_ENRICHMENT_FIELD:
            if not isinstance(value, str):
                continue
            cleaned = value.strip()
            if cleaned and cleaned not in live_set:
                desc = DESCRIPTOR_BY_ID["config.image_output.enrichment"]
                writable_items.append(
                    _make_item(
                        desc,
                        provider_id=cleaned,
                        layer=layer,
                        field_id=field_id,
                        display_label=f"{_layer_label(layer)} · {desc.display_name}",
                        extra={
                            "target_key": target_key,
                            "role_id": meta["role_id"],
                            "bot_id": meta["bot_id"],
                        },
                    )
                )
        elif _is_voice_tts_config_field(field_id) and catalog.tts_ids is not None:
            if not isinstance(value, str):
                continue
            cleaned = value.strip()
            if cleaned and cleaned not in catalog.tts_ids:
                desc = DESCRIPTOR_BY_ID["config.presentation.voice_tts"]
                non_text_items.append(
                    _make_item(
                        desc,
                        provider_id=cleaned,
                        layer=layer,
                        field_id=field_id,
                        display_label=f"{_layer_label(layer)} · 语音合成绑定({field_id.rsplit('.', 1)[-1]})",
                        extra={
                            "target_key": target_key,
                            "role_id": meta["role_id"],
                            "bot_id": meta["bot_id"],
                            "detail": f"当前语音合成服务「{cleaned}」未加载或已移除，可前往「语音模型」重新选择。",
                            "nav_target": "model_tab:voice",
                        },
                    )
                )
    return writable_items, non_text_items


def _scan_semantic_catalog(
    data_root: Path,
    catalog: LiveCatalogSnapshot,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    writable_items: list[dict[str, Any]] = []
    non_text_items: list[dict[str, Any]] = []
    db_path = data_root / "semantic-catalog.sqlite3"
    if not db_path.is_file():
        return writable_items, non_text_items
    conn = sqlite3.connect(str(db_path), timeout=5.0)
    try:
        conn.row_factory = sqlite3.Row
        apply_sidecar_pragmas(conn, enable_wal=False, read_only=True, busy_timeout_ms=5000)
        row = conn.execute("SELECT payload FROM settings WHERE id=1").fetchone()
        if row is None:
            return writable_items, non_text_items
        payload = json.loads(row["payload"] or "{}")
        if not isinstance(payload, dict):
            return writable_items, non_text_items
        for field in SEMANTIC_PROVIDER_FIELDS:
            raw = payload.get(field)
            if isinstance(raw, str) and raw.strip() and raw.strip() not in catalog.text_ids:
                desc = DESCRIPTOR_BY_ID[f"semantic.{field}"]
                writable_items.append(
                    _make_item(
                        desc,
                        provider_id=raw.strip(),
                        layer="global",
                        field_id=field,
                        display_label=desc.display_name,
                    )
                )
        for field, domain, label in SEMANTIC_NON_TEXT_FIELDS:
            live_domain = catalog.embedding_ids if domain == "embedding" else catalog.rerank_ids
            if live_domain is None:
                continue
            raw = payload.get(field)
            if isinstance(raw, str) and raw.strip() and raw.strip() not in live_domain:
                desc = DESCRIPTOR_BY_ID[f"semantic.{field}"]
                non_text_items.append(
                    _make_item(
                        desc,
                        provider_id=raw.strip(),
                        layer="global",
                        field_id=field,
                        display_label=label,
                        extra={
                            "detail": f"语义目录配置的「{raw.strip()}」未加载或已移除，可前往「语义目录」重新选择。",
                            "nav_target": "manage:learning:semantic",
                        },
                    )
                )
    except Exception:
        logger.debug("[CompanionV2] 扫描 semantic-catalog.sqlite3 失败", exc_info=True)
    finally:
        conn.close()
    return writable_items, non_text_items


def _scan_plugin_config(
    controller: Any,
    catalog: LiveCatalogSnapshot,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    writable_items: list[dict[str, Any]] = []
    non_text_items: list[dict[str, Any]] = []
    metadata_advisories: list[dict[str, Any]] = []
    base = _base_controller(controller)
    config = getattr(base, "config", None)
    if not isinstance(config, dict):
        return writable_items, non_text_items, metadata_advisories

    live_set = catalog.text_ids
    model_cfg = config.get("model")
    if isinstance(model_cfg, dict):
        raw_primary = model_cfg.get("provider_id")
        if isinstance(raw_primary, str) and raw_primary.strip() and raw_primary.strip() not in live_set:
            desc = DESCRIPTOR_BY_ID["plugin.model.provider_id"]
            writable_items.append(
                _make_item(
                    desc,
                    provider_id=raw_primary.strip(),
                    layer="global",
                    field_id="model.provider_id",
                    display_label=desc.display_name,
                )
            )
        raw_fb_single = model_cfg.get("fallback_provider_id")
        if isinstance(raw_fb_single, str) and raw_fb_single.strip():
            desc = DESCRIPTOR_BY_ID["plugin.model.fallback_provider_id"]
            tokens, _ = _split_provider_tokens(raw_fb_single)
            seen_fb: set[str] = set()
            for token in tokens:
                if token in seen_fb or token in live_set:
                    continue
                seen_fb.add(token)
                writable_items.append(
                    _make_item(
                        desc,
                        provider_id=token,
                        layer="global",
                        field_id="model.fallback_provider_id",
                        display_label=desc.display_name,
                    )
                )
        raw_list = model_cfg.get("fallback_provider_ids")
        desc_list = DESCRIPTOR_BY_ID["plugin.model.fallback_provider_ids"]
        if isinstance(raw_list, list):
            seen_list: set[str] = set()
            for entry in raw_list:
                if isinstance(entry, str) and entry.strip():
                    cleaned = entry.strip()
                    if cleaned not in seen_list and cleaned not in live_set:
                        seen_list.add(cleaned)
                        writable_items.append(
                            _make_item(
                                desc_list,
                                provider_id=cleaned,
                                layer="global",
                                field_id="model.fallback_provider_ids",
                                display_label=desc_list.display_name,
                            )
                        )
        elif isinstance(raw_list, str) and raw_list.strip():
            tokens, _ = _split_provider_tokens(raw_list)
            seen_list_str: set[str] = set()
            for token in tokens:
                if token not in seen_list_str and token not in live_set:
                    seen_list_str.add(token)
                    writable_items.append(
                        _make_item(
                            desc_list,
                            provider_id=token,
                            layer="global",
                            field_id="model.fallback_provider_ids",
                            display_label=desc_list.display_name,
                        )
                    )
        # Global replacement_rules
        raw_rules = model_cfg.get("replacement_rules")
        rules = raw_rules
        if isinstance(raw_rules, str) and raw_rules.strip():
            try:
                rules = json.loads(raw_rules)
            except Exception:
                rules = None
        if isinstance(rules, dict):
            rules = [rules]
        if isinstance(rules, list):
            desc_rules = DESCRIPTOR_BY_ID["plugin.model.replacement_rules"]
            for idx, rule in enumerate(rules):
                if not isinstance(rule, dict):
                    continue
                rule_id = str(rule.get("id") or rule.get("name") or f"rule-{idx + 1}")
                for key in RULE_PROVIDER_KEYS:
                    raw_pid = rule.get(key)
                    if isinstance(raw_pid, str) and raw_pid.strip() and raw_pid.strip() not in live_set:
                        writable_items.append(
                            _make_item(
                                desc_rules,
                                provider_id=raw_pid.strip(),
                                layer="global",
                                field_id="model.replacement_rules",
                                display_label=f"插件全局 · 替换规则({rule_id})",
                                extra={"rule_id": rule_id, "rule_key": key},
                            )
                        )
        # Global additional_providers
        raw_additional = model_cfg.get("additional_providers")
        if isinstance(raw_additional, list):
            desc_add = DESCRIPTOR_BY_ID["plugin.model.additional_providers"]
            seen_add: set[str] = set()
            for idx, entry in enumerate(raw_additional):
                if not isinstance(entry, dict):
                    continue
                pid = str(entry.get("provider_id") or "").strip()
                if pid and pid not in live_set and pid not in seen_add:
                    seen_add.add(pid)
                    writable_items.append(
                        _make_item(
                            desc_add,
                            provider_id=pid,
                            layer="global",
                            field_id="model.additional_providers",
                            display_label=f"插件全局 · 附加提供方覆写 #{idx + 1}",
                            extra={"entry_index": idx},
                        )
                    )

    # DSH summary_provider_id
    dsh_cfg = config.get("dsh_tasks")
    if isinstance(dsh_cfg, dict):
        dsh_pid = str(dsh_cfg.get("summary_provider_id") or "").strip()
        if dsh_pid and dsh_pid not in live_set:
            desc_dsh = DESCRIPTOR_BY_ID["plugin.dsh_tasks.summary_provider_id"]
            writable_items.append(
                _make_item(
                    desc_dsh,
                    provider_id=dsh_pid,
                    layer="global",
                    field_id="dsh_tasks.summary_provider_id",
                    display_label=desc_dsh.display_name,
                )
            )

    # Non-text domain: voice_reply TTS bindings
    voice_cfg = config.get("voice_reply")
    if isinstance(voice_cfg, dict) and catalog.tts_ids is not None:
        desc_voice = DESCRIPTOR_BY_ID["plugin.voice_reply.tts"]
        for key in VOICE_REPLY_PLUGIN_FIELDS:
            raw_v = voice_cfg.get(key)
            candidates: list[str] = []
            if isinstance(raw_v, str) and raw_v.strip():
                tokens, _ = _split_provider_tokens(raw_v)
                candidates.extend(tokens)
            elif isinstance(raw_v, list):
                candidates.extend(str(x).strip() for x in raw_v if isinstance(x, str) and x.strip())
            seen_v: set[str] = set()
            for token in candidates:
                if token in seen_v or token in catalog.tts_ids:
                    continue
                seen_v.add(token)
                non_text_items.append(
                    _make_item(
                        desc_voice,
                        provider_id=token,
                        layer="global",
                        field_id=f"voice_reply.{key}",
                        display_label=f"语音回复 · {key}",
                        extra={
                            "detail": f"全局语音合成服务「{token}」未加载或已移除，可前往「语音模型」重新选择。",
                            "nav_target": "model_tab:voice",
                        },
                    )
                )

    # Metadata advisory: service_balance.advanced_provider_id
    bal_cfg = config.get("service_balance")
    if isinstance(bal_cfg, dict):
        adv_pid = str(bal_cfg.get("advanced_provider_id") or "").strip()
        if adv_pid and adv_pid not in live_set and adv_pid not in catalog.source_ids:
            desc_bal = DESCRIPTOR_BY_ID["plugin.service_balance.advanced_provider_id"]
            metadata_advisories.append({
                "descriptor_id": desc_bal.ref_id,
                "scope": desc_bal.scope,
                "location": desc_bal.location,
                "field_id": "service_balance.advanced_provider_id",
                "display_label": desc_bal.display_name,
                "provider_id": adv_pid,
                "read_only": True,
                "nav_target": "model_tab:quota",
                "message": f"余额查询绑定了未加载的提供方「{adv_pid}」，涉及中转站凭据归属，请前往「额度与余额」手动核对。",
            })

    return writable_items, non_text_items, metadata_advisories


def _scan_search_settings(data_root: Path, catalog: LiveCatalogSnapshot) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    path = data_root / "search" / "settings.json"
    if not path.is_file():
        return items
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        logger.debug("[CompanionV2] 扫描 search/settings.json 失败", exc_info=True)
        return items
    if not isinstance(data, dict):
        return items
    pid = str(data.get("deepseek_provider_id") or "").strip()
    if pid and pid not in catalog.text_ids:
        desc = DESCRIPTOR_BY_ID["search.deepseek_provider_id"]
        items.append(
            _make_item(
                desc,
                provider_id=pid,
                layer="global",
                field_id="search.deepseek_provider_id",
                display_label=desc.display_name,
            )
        )
    return items


def _scan_decision_settings(data_root: Path, catalog: LiveCatalogSnapshot) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    if catalog.decision_ids is None:
        return items
    path = data_root / "decision" / "settings.json"
    if not path.is_file():
        return items
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return items
    if not isinstance(data, dict) or not data.get("enabled"):
        return items
    if str(data.get("mode") or "local").strip().lower() != "astrbot":
        return items
    pid = str(data.get("astrbot_provider_id") or "").strip()
    if pid and pid.lower() != "default" and pid not in catalog.decision_ids:
        desc = DESCRIPTOR_BY_ID["decision.laya.astrbot_provider_id"]
        items.append(
            _make_item(
                desc,
                provider_id=pid,
                layer="global",
                field_id="decision.astrbot_provider_id",
                display_label=desc.display_name,
                extra={
                    "detail": f"Laya 决策模型「{pid}」未加载或已移除，可前往「Laya 决策」重新选择。",
                    "nav_target": "model_tab:laya",
                },
            )
        )
    return items


def _normalize_newapi_pricing_url(raw: object) -> str | None:
    """Pure-stdlib canonical ``<root>/api/pricing`` URL normalizer for same-station matching."""
    if type(raw) is not str or not raw.strip():
        return None
    try:
        parsed = urlsplit(raw.strip())
    except ValueError:
        return None
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https"):
        return None
    host = (parsed.hostname or "").strip().lower()
    if not host:
        return None
    try:
        port = parsed.port
    except ValueError:
        return None
    default_port = 443 if scheme == "https" else 80
    eff_port = default_port if port is None else port
    host_display = f"[{host}]" if ":" in host else host
    netloc = host_display if eff_port == default_port else f"{host_display}:{eff_port}"
    path = (parsed.path or "").rstrip("/")
    lower_path = path.lower()
    if lower_path.endswith("/api/pricing"):
        return f"{scheme}://{netloc}{path}".lower()
    if lower_path.endswith("/v1"):
        path = path[:-3].rstrip("/")
    elif lower_path.endswith("/v1beta"):
        path = path[:-7].rstrip("/")
    return f"{scheme}://{netloc}{path}/api/pricing".lower()


def _collect_active_newapi_stations(
    controller: Any,
    catalog: LiveCatalogSnapshot,
) -> tuple[set[str], set[str]]:
    """Collect normalized ``/api/pricing`` URLs and station prefixes serving live models."""
    active_urls: set[str] = set()
    active_prefixes: set[str] = {sid.lower() for sid in catalog.source_ids if sid}
    for tid in catalog.text_ids:
        if "/" in tid:
            prefix = tid.split("/", 1)[0].strip().lower()
            if prefix:
                active_prefixes.add(prefix)

    base = _base_controller(controller) if controller is not None else None
    context = getattr(base, "context", None) if base is not None else None
    if context is None:
        return active_urls, active_prefixes

    def _record_base(raw_base: object) -> None:
        norm = _normalize_newapi_pricing_url(raw_base)
        if norm:
            active_urls.add(norm)

    # 1. Live provider instances
    try:
        for provider in list_live_providers(context, kind="text"):
            for attr in ("provider_config", "config"):
                pcfg = getattr(provider, attr, None)
                if isinstance(pcfg, Mapping):
                    _record_base(pcfg.get("api_base") or pcfg.get("openai_api_base"))
    except Exception:
        pass

    # 2. Provider manager source configs
    pm = getattr(context, "provider_manager", None)
    for raw_src in (getattr(pm, "provider_sources_config", None) or ()):
        if not isinstance(raw_src, Mapping) or raw_src.get("enable") is False:
            continue
        sid = str(raw_src.get("id") or "").strip()
        if sid and (sid in catalog.source_ids or sid.lower() in active_prefixes):
            _record_base(raw_src.get("api_base") or raw_src.get("openai_api_base"))

    # 3. Host config active providers & provider_sources
    getter = getattr(context, "get_config", None)
    if callable(getter):
        try:
            host_cfg = getter()
        except Exception:
            host_cfg = None
        if isinstance(host_cfg, Mapping):
            live_ids = catalog.text_ids | catalog.source_ids
            for entry in (host_cfg.get("provider") or ()):
                if not isinstance(entry, Mapping) or entry.get("enable") is False:
                    continue
                eid = str(entry.get("id") or "").strip()
                src_id = str(entry.get("provider_source_id") or "").strip()
                if eid in live_ids or (src_id and src_id.lower() in active_prefixes):
                    _record_base(entry.get("api_base") or entry.get("openai_api_base"))
            for src in (host_cfg.get("provider_sources") or ()):
                if not isinstance(src, Mapping) or src.get("enable") is False:
                    continue
                sid = str(src.get("id") or "").strip()
                if sid and (sid in live_ids or sid.lower() in active_prefixes):
                    _record_base(src.get("api_base") or src.get("openai_api_base"))

    return active_urls, active_prefixes


def _together_deepseek_asr_ready(controller: Any, together_data: Mapping[str, Any]) -> bool:
    """Check whether Together's built-in DeepSeek ASR adapter has usable credentials."""
    speech = together_data.get("speech")
    speech_map = speech if isinstance(speech, Mapping) else {}
    explicit_key = str(speech_map.get("deepseek_asr_api_key") or "").strip()
    explicit_base = str(speech_map.get("deepseek_asr_api_base") or "").strip()
    base = _base_controller(controller) if controller is not None else None
    context = getattr(base, "context", None) if base is not None else None
    try:
        from .native_extensions.together.deepseek_asr import resolve_deepseek_asr_credentials

        if (
            resolve_deepseek_asr_credentials(
                context,
                explicit_api_key=explicit_key,
                explicit_api_base=explicit_base,
            )
            is not None
        ):
            return True
    except Exception:
        logger.debug("[CompanionV2] 校验一起房间内置 DeepSeek ASR 凭据失败", exc_info=True)

    together_svc = _extension_service(controller, "together") if controller is not None else None
    if together_svc is not None:
        getter = getattr(together_svc, "_get_deepseek_asr_provider", None)
        if callable(getter):
            try:
                if getter() is not None:
                    return True
            except Exception:
                pass
    return False


def _scan_metadata_files(
    data_root: Path,
    catalog: LiveCatalogSnapshot,
    controller: Any = None,
) -> list[dict[str, Any]]:
    advisories: list[dict[str, Any]] = []
    live_ids = catalog.text_ids | catalog.source_ids

    pricing_path = data_root / "pricing" / "settings.json"
    if pricing_path.is_file():
        try:
            pricing_doc = json.loads(pricing_path.read_text(encoding="utf-8"))
        except Exception:
            pricing_doc = None
        catalog_sources: Mapping[str, Any] = {}
        catalog_path = data_root / "pricing" / "catalog.json"
        if catalog_path.is_file():
            try:
                cat_doc = json.loads(catalog_path.read_text(encoding="utf-8"))
                if isinstance(cat_doc, Mapping) and isinstance(cat_doc.get("sources"), Mapping):
                    catalog_sources = cat_doc["sources"]
            except Exception:
                catalog_sources = {}
        sources = pricing_doc.get("price_sources") if isinstance(pricing_doc, dict) else None
        if isinstance(sources, dict):
            active_urls, active_prefixes = _collect_active_newapi_stations(controller, catalog)
            desc_p = DESCRIPTOR_BY_ID["pricing.price_sources"]
            for source_id, cfg in sources.items():
                if not isinstance(cfg, dict):
                    continue
                if cfg.get("enabled") is False:
                    continue
                pid = str(cfg.get("provider_id") or "").strip()
                if not pid or pid in live_ids:
                    continue
                sid_text = str(source_id)
                cat_entry = catalog_sources.get(sid_text)
                cat_map = cat_entry if isinstance(cat_entry, Mapping) else {}
                is_newapi = sid_text.startswith("newapi:") or str(cfg.get("kind") or "").strip().lower() == "newapi"
                auth_mode = str(cfg.get("auth_mode") or cat_map.get("auth_mode") or "").strip().lower()
                if is_newapi and auth_mode != "bearer":
                    norm_src_url = _normalize_newapi_pricing_url(cfg.get("url") or cat_map.get("url"))
                    cat_ok = str(cat_map.get("status") or "").strip().lower() == "ok"
                    station_candidates: set[str] = set()
                    if "/" in pid:
                        station_candidates.add(pid.split("/", 1)[0].strip().lower())
                    for raw_hint in (cfg.get("label"), cat_map.get("quota_station_id")):
                        cleaned_hint = str(raw_hint or "").strip().lower()
                        if cleaned_hint:
                            station_candidates.add(cleaned_hint)
                    same_station_active = bool(
                        (norm_src_url and norm_src_url in active_urls)
                        or (station_candidates & active_prefixes)
                    )
                    if cat_ok or same_station_active:
                        continue
                source_label = str(cfg.get("label") or sid_text)
                advisories.append({
                    "descriptor_id": desc_p.ref_id,
                    "scope": desc_p.scope,
                    "location": desc_p.location,
                    "source_id": sid_text,
                    "field_id": f"pricing.price_sources.{sid_text}.provider_id",
                    "display_label": f"计价源({source_label})",
                    "provider_id": pid,
                    "read_only": True,
                    "nav_target": "model_tab:pricing",
                    "message": (
                        f"计价源「{source_label}」使用需要鉴权的提供方「{pid}」，但该提供方已移除，请前往「计价与汇率」重新探测或停用。"
                        if is_newapi and auth_mode == "bearer"
                        else f"计价源「{source_label}」关联的提供方「{pid}」已移除且当前未匹配活跃站点，可前往「计价与汇率」按需停用或重新探测。"
                    ),
                })

    quota_path = data_root / "quota" / "stations.json"
    if quota_path.is_file():
        try:
            quota_doc = json.loads(quota_path.read_text(encoding="utf-8"))
        except Exception:
            quota_doc = None
        stations = quota_doc.get("stations") if isinstance(quota_doc, dict) else None
        if isinstance(stations, list):
            desc_q = DESCRIPTOR_BY_ID["quota.stations"]
            for st in stations:
                if not isinstance(st, dict):
                    continue
                if st.get("enabled") is False:
                    continue
                pid = str(st.get("astrbot_provider_id") or "").strip()
                if pid and pid not in live_ids:
                    st_name = str(st.get("name") or st.get("id") or "站点")
                    advisories.append({
                        "descriptor_id": desc_q.ref_id,
                        "scope": desc_q.scope,
                        "location": desc_q.location,
                        "station_id": str(st.get("id") or ""),
                        "field_id": f"quota.stations.{st.get('id') or st_name}.astrbot_provider_id",
                        "display_label": f"额度站点({st_name})",
                        "provider_id": pid,
                        "read_only": True,
                        "nav_target": "model_tab:quota",
                        "message": f"额度站点「{st_name}」关联了未加载的提供方「{pid}」，请前往「额度与余额」手动核对更新。",
                    })

    return advisories


def _scan_extensions(
    controller: Any,
    data_root: Path,
    catalog: LiveCatalogSnapshot,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    writable_items: list[dict[str, Any]] = []
    non_text_items: list[dict[str, Any]] = []
    ext_root = data_root / "extensions"
    loaded_by_ext: dict[str, dict[str, Any]] = {}

    for ext_name in ("together", "reality", "game"):
        cfg_path = ext_root / ext_name / "config.json"
        if cfg_path.is_file():
            try:
                loaded = json.loads(cfg_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    loaded_by_ext[ext_name] = loaded
            except Exception:
                logger.debug("[CompanionV2] 读取扩展配置失败 ext=%s", ext_name, exc_info=True)

    for desc_id, ext_name, dotted_key, req_caps, display in _EXTENSION_FIELD_SPECS:
        data = loaded_by_ext.get(ext_name)
        if data is None:
            continue
        val, _mode = _read_ext_dotted(data, dotted_key)
        if val and val not in catalog.text_ids:
            desc = DESCRIPTOR_BY_ID[desc_id]
            writable_items.append(
                _make_item(
                    desc,
                    provider_id=val,
                    layer="extension",
                    field_id=f"{ext_name}.{dotted_key}",
                    display_label=display,
                    required_capabilities=req_caps,
                )
            )

    # Non-text speech slots on together/config.json
    together_data = loaded_by_ext.get("together")
    if together_data is not None:
        if catalog.tts_ids is not None:
            tts_val, _ = _read_ext_dotted(together_data, "speech.tts_provider_id")
            if tts_val and tts_val not in catalog.tts_ids:
                desc_tts = DESCRIPTOR_BY_ID["ext.together.speech.tts_provider_id"]
                non_text_items.append(
                    _make_item(
                        desc_tts,
                        provider_id=tts_val,
                        layer="extension",
                        field_id="together.speech.tts_provider_id",
                        display_label=desc_tts.display_name,
                        extra={
                            "detail": f"一起房间语音合成服务「{tts_val}」未加载或已移除，可前往「一起房间」重新选择。",
                            "nav_target": "ext:together:speech.tts_provider_id",
                        },
                    )
                )
        stt_val, _ = _read_ext_dotted(together_data, "speech.stt_provider_id")
        if stt_val:
            desc_stt = DESCRIPTOR_BY_ID["ext.together.speech.stt_provider_id"]
            if stt_val.lower() in _TOGETHER_BUILTIN_STT_IDS:
                if not _together_deepseek_asr_ready(controller, together_data):
                    non_text_items.append(
                        _make_item(
                            desc_stt,
                            provider_id=stt_val,
                            layer="extension",
                            field_id="together.speech.stt_provider_id",
                            display_label=desc_stt.display_name,
                            extra={
                                "reason": "deepseek_asr_missing_credentials",
                                "detail": "一起房间内置 DeepSeek 语音识别缺少可用凭证，请检查 DeepSeek 模型或语音配置。",
                                "nav_target": "ext:together:speech.stt_provider_id",
                            },
                        )
                    )
            elif catalog.stt_ids is not None and stt_val not in catalog.stt_ids:
                non_text_items.append(
                    _make_item(
                        desc_stt,
                        provider_id=stt_val,
                        layer="extension",
                        field_id="together.speech.stt_provider_id",
                        display_label=desc_stt.display_name,
                        extra={
                            "detail": f"一起房间语音识别服务「{stt_val}」未加载或已移除，可前往「一起房间」重新选择。",
                            "nav_target": "ext:together:speech.stt_provider_id",
                        },
                    )
                )

    # Live together rooms / detached_rooms (NO short-circuit: inspect all 3 sites!)
    together_svc = _extension_service(controller, "together")
    if together_svc is not None:
        desc_room = DESCRIPTOR_BY_ID["ext.together.live_rooms"]
        seen_rooms: set[int] = set()
        for bucket_name in ("rooms", "detached_rooms"):
            bucket = getattr(together_svc, bucket_name, None)
            if not isinstance(bucket, dict):
                continue
            for room in tuple(bucket.values()):
                if room is None or id(room) in seen_rooms:
                    continue
                seen_rooms.add(id(room))
                room_id = str(getattr(room, "room_id", "") or getattr(room, "id", "") or "")
                seen_room_pids: set[str] = set()
                for _slot_kind, room_pid in _room_provider_slots(room):
                    if room_pid in seen_room_pids or room_pid in catalog.text_ids:
                        continue
                    seen_room_pids.add(room_pid)
                    writable_items.append(
                        _make_item(
                            desc_room,
                            provider_id=room_pid,
                            layer="runtime",
                            field_id="together.room.model_provider_id",
                            display_label=f"一起房间 · 运行中房间({room_id or bucket_name})",
                            extra={
                                "location": f"extensions/together/{bucket_name}",
                                "room_id": room_id,
                            },
                        )
                    )
    return writable_items, non_text_items


def _scan_runtime_memory(
    controller: Any,
    catalog: LiveCatalogSnapshot,
    *,
    session: Any = None,
) -> list[dict[str, Any]]:
    """Detect boot-frozen stale provider IDs lingering in live session memory."""
    items: list[dict[str, Any]] = []
    base = _base_controller(controller)
    active_session = session or getattr(base, "session", None) or getattr(base, "last_session", None)
    desc = DESCRIPTOR_BY_ID["runtime.session_defaults"]
    live_set = catalog.text_ids

    if active_session is not None:
        # 1. Session settings common.provider_id / profile.provider_id
        sess_common = getattr(getattr(active_session, "settings", None), "common", None)
        sess_pid = str(
            getattr(sess_common, "provider_id", "")
            or getattr(getattr(active_session, "profile", None), "provider_id", "")
            or ""
        ).strip()
        if sess_pid and sess_pid not in live_set:
            items.append(
                _make_item(
                    desc,
                    provider_id=sess_pid,
                    layer="runtime",
                    field_id="runtime.session.provider_id",
                    display_label="运行内存 · 会话全局默认模型",
                )
            )
        # 2. Router ModelTaskProfile default_provider / default_fallback
        router = getattr(getattr(active_session, "application", None), "router", None)
        profiles = getattr(router, "profiles", None)
        if isinstance(profiles, Mapping) or hasattr(profiles, "values"):
            for profile in tuple(profiles.values()):
                kind = str(getattr(profile, "kind", "") or "")
                req_caps = tuple(getattr(profile, "capabilities", ()) or ("text",))
                dp = str(getattr(profile, "default_provider", "") or "").strip()
                if dp and dp not in live_set:
                    items.append(
                        _make_item(
                            desc,
                            provider_id=dp,
                            layer="runtime",
                            field_id=f"runtime.profile.{kind}.default_provider",
                            display_label=f"运行内存默认 · {_task_label(kind)} · 主模型",
                            required_capabilities=req_caps,
                            extra={"task_kind": kind},
                        )
                    )
                dfb = str(getattr(profile, "default_fallback", "") or "").strip()
                if dfb:
                    for fb_id in fallback_ids(dfb):
                        if fb_id not in live_set:
                            items.append(
                                _make_item(
                                    desc,
                                    provider_id=fb_id,
                                    layer="runtime",
                                    field_id=f"runtime.profile.{kind}.default_fallback",
                                    display_label=f"运行内存默认 · {_task_label(kind)} · 备用模型",
                                    required_capabilities=req_caps,
                                    extra={"task_kind": kind},
                                )
                            )

    # 3. native_extensions.together_execution["model_provider_id"]
    native_ext = getattr(base, "native_extensions", None)
    tog_exec = getattr(native_ext, "together_execution", None)
    if isinstance(tog_exec, Mapping):
        tog_pid = str(tog_exec.get("model_provider_id") or "").strip()
        if tog_pid and tog_pid not in live_set:
            items.append(
                _make_item(
                    desc,
                    provider_id=tog_pid,
                    layer="runtime",
                    field_id="runtime.together_execution.model_provider_id",
                    display_label="运行内存 · 一起房间默认执行模型",
                )
            )

    return items


def _scan_astrbot_advisories(controller: Any, catalog: LiveCatalogSnapshot) -> list[dict[str, Any]]:
    """Read-only advisory check on AstrBot's main config (never mutates cmd_config.json)."""
    advisories: list[dict[str, Any]] = []
    base = _base_controller(controller)
    context = getattr(base, "context", None)
    getter = getattr(context, "get_config", None) if context is not None else None
    if not callable(getter):
        return advisories
    try:
        cfg = getter()
    except Exception:
        return advisories
    if not isinstance(cfg, dict):
        return advisories

    live_set = catalog.text_ids
    seen: set[tuple[str, str]] = set()

    def _lookup_host_guide(path: str) -> tuple[str, str]:
        if path in _HOST_ADVISORY_GUIDE:
            return _HOST_ADVISORY_GUIDE[path]
        for suffix, info in _HOST_ADVISORY_GUIDE.items():
            if path.endswith("." + suffix):
                return info
        return ("模型配置项", "AstrBot「配置文件 → AI → 模型」")

    def _add(path: str, pid: str) -> None:
        cleaned = pid.strip()
        if not cleaned or cleaned in live_set or (path, cleaned) in seen:
            return
        seen.add((path, cleaned))
        label, guide = _lookup_host_guide(path)
        advisories.append({
            "path": path,
            "label": label,
            "guide": guide,
            "provider_id": cleaned,
            "read_only": True,
            "message": f"AstrBot「{label}」仍指向已移除的模型「{cleaned}」，请前往 {guide} 改选可用模型或留空（原字段：{path}）。",
        })

    provider_settings = cfg.get("provider_settings")
    if isinstance(provider_settings, dict):
        caption_pid = provider_settings.get("default_image_caption_provider_id")
        if isinstance(caption_pid, str):
            _add("provider_settings.default_image_caption_provider_id", caption_pid)
        legacy_fb = provider_settings.get("fallback_chat_models")
        if isinstance(legacy_fb, list):
            for item in legacy_fb:
                if isinstance(item, str):
                    _add("provider_settings.fallback_chat_models", item)
        elif isinstance(legacy_fb, str) and legacy_fb.strip():
            tokens, _ = _split_provider_tokens(legacy_fb)
            for token in tokens:
                _add("provider_settings.fallback_chat_models", token)

    from .astrbot_compat import default_chat_provider_id, fallback_chat_provider_ids, host_agent_section

    agent_key, agent_section = host_agent_section(cfg)
    if agent_key:
        primary_pid = default_chat_provider_id(cfg)
        if isinstance(primary_pid, str) and primary_pid:
            _add(f"{agent_key}.config.model.provider_id", primary_pid)
        fb_path, fb = fallback_chat_provider_ids(cfg)
        if isinstance(fb, list):
            for item in fb:
                if isinstance(item, str):
                    _add(fb_path, item)
        elif isinstance(fb, str) and fb.strip():
            tokens, _ = _split_provider_tokens(fb)
            for token in tokens:
                _add(fb_path, token)
        # AstrBot 4.30 context compression model
        agent_cfg = agent_section.get("config") if isinstance(agent_section, Mapping) else None
        compression = agent_cfg.get("compression") if isinstance(agent_cfg, Mapping) else None
        if isinstance(compression, Mapping):
            comp_pid = compression.get("provider_id")
            if isinstance(comp_pid, str):
                _add(f"{agent_key}.config.compression.provider_id", comp_pid)
    elif isinstance(provider_settings, dict):
        legacy_default = provider_settings.get("default_provider_id")
        if isinstance(legacy_default, str):
            _add("provider_settings.default_provider_id", legacy_default)

    return advisories


def scan_stale_providers(controller: Any, runtime: Any, session: Any = None) -> dict[str, Any]:
    """Scan all Companion V2 & AstrBot provider reference descriptors without side effects."""
    catalog = build_live_catalog(controller, session=session)
    live = sorted(catalog.text_ids)
    data_root = Path(
        getattr(runtime, "data_root", getattr(_base_controller(controller), "data_root", Path.cwd()))
    ).resolve()

    items: list[dict[str, Any]] = []
    non_text_items: list[dict[str, Any]] = []
    metadata_advisories: list[dict[str, Any]] = []

    cfg_items, cfg_non_text = _scan_configuration_values(runtime, catalog, session=session)
    items.extend(cfg_items)
    non_text_items.extend(cfg_non_text)

    sem_items, sem_non_text = _scan_semantic_catalog(data_root, catalog)
    items.extend(sem_items)
    non_text_items.extend(sem_non_text)

    plug_items, plug_non_text, plug_meta = _scan_plugin_config(controller, catalog)
    items.extend(plug_items)
    non_text_items.extend(plug_non_text)
    metadata_advisories.extend(plug_meta)

    items.extend(_scan_search_settings(data_root, catalog))
    non_text_items.extend(_scan_decision_settings(data_root, catalog))
    metadata_advisories.extend(_scan_metadata_files(data_root, catalog, controller=controller))

    ext_items, ext_non_text = _scan_extensions(controller, data_root, catalog)
    items.extend(ext_items)
    non_text_items.extend(ext_non_text)

    items.extend(_scan_runtime_memory(controller, catalog, session=session))
    advisories = _scan_astrbot_advisories(controller, catalog)

    by_provider: dict[str, list[dict[str, Any]]] = {}
    for entry in items:
        by_provider.setdefault(entry["provider_id"], []).append(entry)

    return {
        "descriptors_version": DESCRIPTORS_VERSION,
        "live_providers": live,
        "stale_provider_ids": sorted(by_provider),
        "stale_count": len(items),
        "writable_count": len(items),
        "items": items,
        "by_provider": by_provider,
        "non_text_items": non_text_items,
        "metadata_advisories": metadata_advisories,
        "astrbot_advisories": advisories,
    }


def _normalize_scopes(scopes: Any) -> set[str]:
    if scopes is None:
        return set(_DEFAULT_WRITABLE_SCOPES)
    if not isinstance(scopes, (list, tuple, set)):
        raise TaskError("stale_replace_invalid_scope", "scopes must be a list of scope identifiers")
    expanded: set[str] = set()
    for raw in scopes:
        if type(raw) is not str or not raw.strip():
            raise TaskError("stale_replace_invalid_scope", "scope identifier must be a non-empty string")
        name = raw.strip().lower()
        if name not in VALID_SCOPES:
            raise TaskError("stale_replace_invalid_scope", f"unsupported stale replacement scope: {name}")
        if name == "configuration":
            expanded.update({"model_tasks", "replacement_rules", "image_review", "image_output"})
        elif name == "extensions":
            expanded.update({"together", "reality", "game"})
        else:
            expanded.add(name)
    if not expanded:
        raise TaskError("stale_replace_invalid_scope", "select at least one scope to replace")
    return expanded


def _record_configuration_audit(
    conn: sqlite3.Connection,
    *,
    installation_id: str,
    touched_groups: dict[tuple[str, str], list[str]],
    now: datetime,
) -> None:
    """Append batch audit rows to ``operations`` + ``configuration_changes`` when schema supports them."""
    if not touched_groups:
        return
    tables = {
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name IN ('operations', 'configuration_changes')"
        ).fetchall()
    }
    if not {"operations", "configuration_changes"}.issubset(tables):
        return
    ts = encode_timestamp(now)
    for (target_key, group_id), changed_fields in touched_groups.items():
        op_id = f"stale-replace:{uuid4().hex}"
        param_hash = digest({
            "target_key": target_key,
            "group_id": group_id,
            "changed_fields": sorted(changed_fields),
        })
        conn.execute(
            """INSERT INTO operations(
                   operation_id, owner, installation_id, platform, scope_kind, native_scope_id,
                   lineage_id, operation_revision, idempotency_key, parameter_hash,
                   state, commit_state, created_at, updated_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?, 'completed', 'committed', ?, ?)""",
            (
                op_id,
                "stale_model_service",
                installation_id,
                "companion",
                "system",
                "stale_replace",
                op_id,
                op_id,
                param_hash,
                ts,
                ts,
            ),
        )
        rev_row = conn.execute(
            "SELECT revision FROM configuration_targets WHERE target_key = ?",
            (target_key,),
        ).fetchone()
        revision = int(rev_row["revision"]) if rev_row is not None else 1
        result_doc = {
            "operation_id": op_id,
            "target_key": target_key,
            "revision": revision,
            "changed_fields": sorted(set(changed_fields)),
        }
        conn.execute(
            """INSERT INTO configuration_changes(
                   operation_id, target_key, group_id, changed, result_json, created_at
               ) VALUES (?, ?, ?, 1, ?, ?)""",
            (op_id, target_key, group_id, canonical_encode(result_doc), ts),
        )


def _replace_configuration_values(
    runtime: Any,
    catalog: LiveCatalogSnapshot,
    *,
    from_pid: str,
    to_pid: str,
    active_scopes: set[str],
    now: datetime,
    session: Any = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    details: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    if not (active_scopes & {"model_tasks", "replacement_rules", "image_review", "image_output"}):
        return details, skipped
    store = _config_store(runtime)
    if store is None or not callable(getattr(store, "transaction", None)):
        return details, skipped

    touched_targets: set[str] = set()
    touched_groups: dict[tuple[str, str], list[str]] = {}
    installation_id = str(getattr(runtime, "installation_id", "companion") or "companion")

    def _mark_touched(target_key: str, field_id: str) -> None:
        touched_targets.add(target_key)
        touched_groups.setdefault((target_key, _group_id_for_field(field_id)), []).append(field_id)

    with store.transaction() as conn:
        rows = conn.execute(
            """SELECT v.target_key, v.field_id, v.value_json, v.revision, t.target_json
               FROM configuration_values v
               LEFT JOIN configuration_targets t ON t.target_key = v.target_key"""
        ).fetchall()

        # Index all model.<kind>.(provider|fallback) rows per (target_key, task_kind)
        # so primary and fallback mutations happen together with collision dedup.
        task_slots: dict[tuple[str, str], dict[str, Any]] = {}
        other_rows: list[Any] = []
        for row in rows:
            field_id = str(row["field_id"])
            if _is_model_provider_field(field_id):
                target_key = str(row["target_key"])
                task_kind = _task_kind_from_field(field_id)
                bucket = task_slots.setdefault(
                    (target_key, task_kind),
                    {"meta": _parse_target_meta(row["target_json"]), "provider": None, "fallback": None},
                )
                slot = "fallback" if field_id.endswith(".fallback") else "provider"
                try:
                    bucket[slot] = (field_id, json.loads(row["value_json"]))
                except Exception:
                    bucket[slot] = None
            else:
                other_rows.append(row)

        if "model_tasks" in active_scopes:
            for (target_key, task_kind), bucket in task_slots.items():
                meta = bucket["meta"]
                layer = meta["layer"]
                req_caps = _required_caps_for_task(task_kind, session)
                prov_entry = bucket["provider"]
                fb_entry = bucket["fallback"]
                effective_primary = ""
                primary_mutated_to = ""

                # 1. Handle .provider
                if prov_entry is not None:
                    prov_fid, prov_val = prov_entry
                    if isinstance(prov_val, str) and prov_val.strip():
                        effective_primary = prov_val.strip()
                        tokens, _ = _split_provider_tokens(prov_val)
                        if from_pid in tokens:
                            desc_p = DESCRIPTOR_BY_ID["config.model_task.provider"]
                            display_p = f"{_layer_label(layer)} · {_task_label(task_kind)} · 主模型"
                            ok, missing = catalog.supports_target(to_pid, req_caps, task_kind=task_kind)
                            if not ok:
                                skipped.append(
                                    _make_skip(
                                        desc_p,
                                        layer=layer,
                                        field_id=prov_fid,
                                        display_label=display_p,
                                        provider_id=from_pid,
                                        reason="capability_mismatch",
                                        reason_label=_capability_mismatch_label(missing),
                                        extra={
                                            "target_key": target_key,
                                            "role_id": meta["role_id"],
                                            "task_kind": task_kind,
                                            "missing_capabilities": list(missing),
                                        },
                                    )
                                )
                            else:
                                new_val, count, _ = _replace_provider_tokens(prov_val, from_pid, to_pid)
                                if count:
                                    if not new_val:
                                        # DELETE_ROW: restore inheritance instead of persisting ""
                                        conn.execute(
                                            "DELETE FROM configuration_values WHERE target_key = ? AND field_id = ?",
                                            (target_key, prov_fid),
                                        )
                                        effective_primary = ""
                                        action = "deleted_to_inherit"
                                    else:
                                        conn.execute(
                                            "UPDATE configuration_values SET value_json = ?, revision = revision + 1 WHERE target_key = ? AND field_id = ?",
                                            (canonical_encode(new_val), target_key, prov_fid),
                                        )
                                        effective_primary = new_val
                                        primary_mutated_to = new_val
                                        action = "replaced"
                                    _mark_touched(target_key, prov_fid)
                                    details.append(
                                        _make_detail(
                                            desc_p,
                                            layer=layer,
                                            field_id=prov_fid,
                                            display_label=display_p,
                                            from_pid=from_pid,
                                            to_pid=to_pid,
                                            action=action,
                                            extra={
                                                "target_key": target_key,
                                                "role_id": meta["role_id"],
                                                "task_kind": task_kind,
                                            },
                                        )
                                    )

                # 2. Handle .fallback (including primary/fallback collision dedup)
                if fb_entry is not None:
                    fb_fid, fb_val = fb_entry
                    if isinstance(fb_val, str) and fb_val.strip():
                        tokens, _ = _split_provider_tokens(fb_val)
                        has_from = from_pid in tokens
                        has_primary_collision = bool(primary_mutated_to and primary_mutated_to in tokens)
                        if has_from or has_primary_collision:
                            desc_f = DESCRIPTOR_BY_ID["config.model_task.fallback"]
                            display_f = f"{_layer_label(layer)} · {_task_label(task_kind)} · 备用模型"
                            if has_from and to_pid:
                                ok, missing = catalog.supports_target(to_pid, req_caps, task_kind=task_kind)
                                if not ok:
                                    skipped.append(
                                        _make_skip(
                                            desc_f,
                                            layer=layer,
                                            field_id=fb_fid,
                                            display_label=display_f,
                                            provider_id=from_pid,
                                            reason="capability_mismatch",
                                            reason_label=_capability_mismatch_label(missing),
                                            extra={
                                                "target_key": target_key,
                                                "role_id": meta["role_id"],
                                                "task_kind": task_kind,
                                                "missing_capabilities": list(missing),
                                            },
                                        )
                                    )
                                    continue
                            exclude_set = frozenset({effective_primary}) if effective_primary else frozenset()
                            new_fb, count, deduped = _replace_provider_tokens(
                                fb_val,
                                from_pid,
                                to_pid,
                                exclude=exclude_set,
                            )
                            if count or deduped:
                                if not new_fb:
                                    conn.execute(
                                        "DELETE FROM configuration_values WHERE target_key = ? AND field_id = ?",
                                        (target_key, fb_fid),
                                    )
                                    action = "deleted_to_inherit" if not to_pid else "removed_duplicate"
                                else:
                                    conn.execute(
                                        "UPDATE configuration_values SET value_json = ?, revision = revision + 1 WHERE target_key = ? AND field_id = ?",
                                        (canonical_encode(new_fb), target_key, fb_fid),
                                    )
                                    action = "replaced" if (count and to_pid) else (
                                        "removed_duplicate" if deduped else "deleted_to_inherit"
                                    )
                                _mark_touched(target_key, fb_fid)
                                if count:
                                    details.append(
                                        _make_detail(
                                            desc_f,
                                            layer=layer,
                                            field_id=fb_fid,
                                            display_label=display_f,
                                            from_pid=from_pid,
                                            to_pid=to_pid,
                                            action=action,
                                            extra={
                                                "target_key": target_key,
                                                "role_id": meta["role_id"],
                                                "task_kind": task_kind,
                                                "deduped_primary_collision": bool(deduped),
                                            },
                                        )
                                    )

        # 3. Non-primary/fallback configuration_values fields (replacement_rules, image_review, image_output)
        for row in other_rows:
            target_key = str(row["target_key"])
            field_id = str(row["field_id"])
            meta = _parse_target_meta(row["target_json"])
            layer = meta["layer"]
            try:
                value = json.loads(row["value_json"])
            except Exception:
                continue

            if "replacement_rules" in active_scopes and _is_replacement_rules_field(field_id):
                was_string = isinstance(value, str)
                rules = value
                if was_string:
                    if not value.strip():
                        continue
                    try:
                        rules = json.loads(value)
                    except Exception:
                        continue
                was_single_dict = isinstance(rules, dict)
                if was_single_dict:
                    rules = [rules]
                if not isinstance(rules, list):
                    continue
                task_kind = _task_kind_from_field(field_id)
                desc_r = DESCRIPTOR_BY_ID["config.model_task.replacement_rules"]
                req_caps = _required_caps_for_task(task_kind, session)
                mutated_rules = deepcopy(rules)
                rule_hits = 0
                for idx, rule in enumerate(mutated_rules):
                    if not isinstance(rule, dict):
                        continue
                    rule_id = str(rule.get("id") or rule.get("name") or f"rule-{idx + 1}")
                    for key in RULE_PROVIDER_KEYS:
                        raw_pid = rule.get(key)
                        if isinstance(raw_pid, str) and raw_pid.strip() == from_pid:
                            display_r = f"{_layer_label(layer)} · {_task_label(task_kind)} · 替换规则({rule_id})"
                            ok, missing = catalog.supports_target(to_pid, req_caps, task_kind=task_kind)
                            if not ok:
                                skipped.append(
                                    _make_skip(
                                        desc_r,
                                        layer=layer,
                                        field_id=field_id,
                                        display_label=display_r,
                                        provider_id=from_pid,
                                        reason="capability_mismatch",
                                        reason_label=_capability_mismatch_label(missing),
                                        extra={
                                            "target_key": target_key,
                                            "role_id": meta["role_id"],
                                            "task_kind": task_kind,
                                            "rule_id": rule_id,
                                            "rule_key": key,
                                            "missing_capabilities": list(missing),
                                        },
                                    )
                                )
                                continue
                            rule[key] = to_pid
                            if not to_pid:
                                rule["enabled"] = False
                            rule_hits += 1
                            details.append(
                                _make_detail(
                                    desc_r,
                                    layer=layer,
                                    field_id=field_id,
                                    display_label=display_r,
                                    from_pid=from_pid,
                                    to_pid=to_pid,
                                    action="disabled_rule" if not to_pid else "replaced",
                                    extra={
                                        "target_key": target_key,
                                        "role_id": meta["role_id"],
                                        "task_kind": task_kind,
                                        "rule_id": rule_id,
                                        "rule_key": key,
                                    },
                                )
                            )
                if rule_hits:
                    stored_obj: Any = mutated_rules[0] if was_single_dict else mutated_rules
                    stored_value = json.dumps(stored_obj, ensure_ascii=False) if was_string else stored_obj
                    conn.execute(
                        "UPDATE configuration_values SET value_json = ?, revision = revision + 1 WHERE target_key = ? AND field_id = ?",
                        (canonical_encode(stored_value), target_key, field_id),
                    )
                    _mark_touched(target_key, field_id)

            elif "image_review" in active_scopes and field_id in IMAGE_REVIEW_FIELDS:
                if not isinstance(value, str):
                    continue
                cleaned = value.strip()
                matched = (
                    cleaned == from_pid
                    or (from_pid.lower() in LEGACY_INVALID_IMAGE_REVIEW_VALUES and cleaned.lower() == from_pid.lower())
                )
                if not matched:
                    continue
                desc_ir = DESCRIPTOR_BY_ID[
                    "config.image_review.dual_provider"
                    if field_id == DUAL_PROVIDER_FIELD
                    else "config.image_review.provider"
                ]
                display_ir = f"{_layer_label(layer)} · {desc_ir.display_name}"
                ok, missing = catalog.supports_target(to_pid, desc_ir.required_capabilities)
                if not ok:
                    skipped.append(
                        _make_skip(
                            desc_ir,
                            layer=layer,
                            field_id=field_id,
                            display_label=display_ir,
                            provider_id=cleaned,
                            reason="capability_mismatch",
                            reason_label=_capability_mismatch_label(missing),
                            extra={
                                "target_key": target_key,
                                "role_id": meta["role_id"],
                                "task_kind": "conversation.image_review",
                                "missing_capabilities": list(missing),
                            },
                        )
                    )
                    continue
                if not to_pid:
                    conn.execute(
                        "DELETE FROM configuration_values WHERE target_key = ? AND field_id = ?",
                        (target_key, field_id),
                    )
                    action = "deleted_to_inherit"
                else:
                    conn.execute(
                        "UPDATE configuration_values SET value_json = ?, revision = revision + 1 WHERE target_key = ? AND field_id = ?",
                        (canonical_encode(to_pid), target_key, field_id),
                    )
                    action = "replaced"
                _mark_touched(target_key, field_id)
                details.append(
                    _make_detail(
                        desc_ir,
                        layer=layer,
                        field_id=field_id,
                        display_label=display_ir,
                        from_pid=cleaned,
                        to_pid=to_pid,
                        action=action,
                        extra={
                            "target_key": target_key,
                            "role_id": meta["role_id"],
                            "task_kind": "conversation.image_review",
                        },
                    )
                )

            elif "image_output" in active_scopes and field_id == IMAGE_OUTPUT_ENRICHMENT_FIELD:
                if isinstance(value, str) and value.strip() == from_pid:
                    desc_io = DESCRIPTOR_BY_ID["config.image_output.enrichment"]
                    display_io = f"{_layer_label(layer)} · {desc_io.display_name}"
                    if not to_pid:
                        conn.execute(
                            "DELETE FROM configuration_values WHERE target_key = ? AND field_id = ?",
                            (target_key, field_id),
                        )
                        action = "deleted_to_inherit"
                    else:
                        conn.execute(
                            "UPDATE configuration_values SET value_json = ?, revision = revision + 1 WHERE target_key = ? AND field_id = ?",
                            (canonical_encode(to_pid), target_key, field_id),
                        )
                        action = "replaced"
                    _mark_touched(target_key, field_id)
                    details.append(
                        _make_detail(
                            desc_io,
                            layer=layer,
                            field_id=field_id,
                            display_label=display_io,
                            from_pid=from_pid,
                            to_pid=to_pid,
                            action=action,
                            extra={"target_key": target_key, "role_id": meta["role_id"]},
                        )
                    )

        if touched_targets:
            ts = encode_timestamp(now)
            for target_key in touched_targets:
                conn.execute(
                    "UPDATE configuration_targets SET revision = revision + 1, updated_at = ? WHERE target_key = ?",
                    (ts, target_key),
                )
            _record_configuration_audit(
                conn,
                installation_id=installation_id,
                touched_groups=touched_groups,
                now=now,
            )

    return details, skipped


def _replace_semantic_catalog(
    data_root: Path,
    catalog: LiveCatalogSnapshot,
    *,
    from_pid: str,
    to_pid: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    details: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    db_path = data_root / "semantic-catalog.sqlite3"
    if not db_path.is_file():
        return details, skipped
    conn = sqlite3.connect(str(db_path), timeout=5.0)
    try:
        conn.row_factory = sqlite3.Row
        apply_sidecar_pragmas(conn, enable_wal=False, read_only=False, busy_timeout_ms=5000)
        with conn:
            columns = {r["name"] for r in conn.execute("PRAGMA table_info(settings)")}
            has_explicit = "explicit" in columns
            row = conn.execute(
                "SELECT revision, payload" + (", explicit" if has_explicit else "") + " FROM settings WHERE id=1"
            ).fetchone()
            if row is None:
                return details, skipped
            payload = json.loads(row["payload"] or "{}")
            if not isinstance(payload, dict):
                return details, skipped
            explicit_set: set[str] = set()
            if has_explicit:
                try:
                    raw_exp = json.loads(row["explicit"] or "[]")
                    if isinstance(raw_exp, list):
                        explicit_set = {str(x) for x in raw_exp if isinstance(x, str)}
                except Exception:
                    explicit_set = set()
            changed = False
            for field in SEMANTIC_PROVIDER_FIELDS:
                raw = payload.get(field)
                if not (isinstance(raw, str) and raw.strip() == from_pid):
                    continue
                desc = DESCRIPTOR_BY_ID[f"semantic.{field}"]
                ok, missing = catalog.supports_target(to_pid, desc.required_capabilities)
                if not ok:
                    skipped.append(
                        _make_skip(
                            desc,
                            layer="global",
                            field_id=field,
                            display_label=desc.display_name,
                            provider_id=from_pid,
                            reason="capability_mismatch",
                            reason_label=_capability_mismatch_label(missing),
                            extra={"missing_capabilities": list(missing)},
                        )
                    )
                    continue
                payload[field] = to_pid
                if to_pid:
                    explicit_set.add(field)
                else:
                    explicit_set.discard(field)
                changed = True
                details.append(
                    _make_detail(
                        desc,
                        layer="global",
                        field_id=field,
                        display_label=desc.display_name,
                        from_pid=from_pid,
                        to_pid=to_pid,
                        action="replaced" if to_pid else "deleted_to_inherit",
                    )
                )
            # Prevent vision_review_provider == vision_review_fallback_provider collision
            v_primary = str(payload.get("vision_review_provider") or "").strip()
            v_fallback = str(payload.get("vision_review_fallback_provider") or "").strip()
            if v_primary and v_fallback and v_primary == v_fallback:
                payload["vision_review_fallback_provider"] = ""
                explicit_set.discard("vision_review_fallback_provider")
                changed = True
            if changed:
                if has_explicit:
                    conn.execute(
                        "UPDATE settings SET revision = revision + 1, payload = ?, explicit = ? WHERE id = 1",
                        (canonical_encode(payload), canonical_encode(sorted(explicit_set))),
                    )
                else:
                    conn.execute(
                        "UPDATE settings SET revision = revision + 1, payload = ? WHERE id = 1",
                        (canonical_encode(payload),),
                    )
    finally:
        conn.close()
    return details, skipped


def _replace_plugin_config(
    controller: Any,
    *,
    from_pid: str,
    to_pid: str,
    active_scopes: set[str],
    defer_runtime_rebind: bool = False,
) -> list[dict[str, Any]]:
    details: list[dict[str, Any]] = []
    if not (active_scopes & {"global_defaults", "dsh_tasks"}):
        return details
    base = _base_controller(controller)
    config = getattr(base, "config", None)
    if not isinstance(config, dict):
        return details

    candidate = deepcopy(dict(config))
    changed = False

    if "global_defaults" in active_scopes:
        cand_model = candidate.get("model")
        if isinstance(cand_model, dict):
            # 1. Primary provider_id
            raw_primary = cand_model.get("provider_id")
            if isinstance(raw_primary, str) and raw_primary.strip() == from_pid:
                cand_model["provider_id"] = to_pid
                changed = True
                desc_p = DESCRIPTOR_BY_ID["plugin.model.provider_id"]
                details.append(
                    _make_detail(
                        desc_p,
                        layer="global",
                        field_id="model.provider_id",
                        display_label=desc_p.display_name,
                        from_pid=from_pid,
                        to_pid=to_pid,
                        action="replaced" if to_pid else "deleted_to_inherit",
                    )
                )

            new_primary = str(cand_model.get("provider_id") or "").strip()
            exclude_primary = frozenset({new_primary}) if new_primary else frozenset()

            # 2. Fallbacks: fallback_provider_id + fallback_provider_ids synchronized via write_fallback_ids
            fb_single_hit = False
            raw_single = cand_model.get("fallback_provider_id")
            single_tokens: list[str] = []
            if isinstance(raw_single, str) and raw_single.strip():
                new_single, count, _ = _replace_provider_tokens(
                    raw_single, from_pid, to_pid, exclude=exclude_primary
                )
                if count:
                    fb_single_hit = True
                    changed = True
                    desc_s = DESCRIPTOR_BY_ID["plugin.model.fallback_provider_id"]
                    details.append(
                        _make_detail(
                            desc_s,
                            layer="global",
                            field_id="model.fallback_provider_id",
                            display_label=desc_s.display_name,
                            from_pid=from_pid,
                            to_pid=to_pid,
                            action="replaced" if to_pid else "deleted_to_inherit",
                        )
                    )
                single_tokens, _ = _split_provider_tokens(new_single if count else raw_single)

            fb_list_hit = False
            raw_list = cand_model.get("fallback_provider_ids")
            list_tokens: list[str] = []
            if isinstance(raw_list, list):
                for item in raw_list:
                    if not isinstance(item, str) or not item.strip():
                        continue
                    cleaned = item.strip()
                    if cleaned == from_pid:
                        fb_list_hit = True
                        if to_pid and to_pid not in exclude_primary and to_pid not in list_tokens:
                            list_tokens.append(to_pid)
                    elif cleaned not in exclude_primary and cleaned not in list_tokens:
                        list_tokens.append(cleaned)
                if fb_list_hit:
                    changed = True
                    desc_l = DESCRIPTOR_BY_ID["plugin.model.fallback_provider_ids"]
                    details.append(
                        _make_detail(
                            desc_l,
                            layer="global",
                            field_id="model.fallback_provider_ids",
                            display_label=desc_l.display_name,
                            from_pid=from_pid,
                            to_pid=to_pid,
                            action="replaced" if to_pid else "deleted_to_inherit",
                        )
                    )
            elif isinstance(raw_list, str) and raw_list.strip():
                new_str, list_hits, _ = _replace_provider_tokens(
                    raw_list, from_pid, to_pid, exclude=exclude_primary
                )
                if list_hits:
                    fb_list_hit = True
                    changed = True
                    desc_l = DESCRIPTOR_BY_ID["plugin.model.fallback_provider_ids"]
                    details.append(
                        _make_detail(
                            desc_l,
                            layer="global",
                            field_id="model.fallback_provider_ids",
                            display_label=desc_l.display_name,
                            from_pid=from_pid,
                            to_pid=to_pid,
                            action="replaced" if to_pid else "deleted_to_inherit",
                        )
                    )
                list_tokens, _ = _split_provider_tokens(new_str if list_hits else raw_list)

            # Deduplicate and synchronize fallback_provider_ids & fallback_provider_id
            if changed or fb_single_hit or fb_list_hit:
                merged_fallbacks: list[str] = []
                source_seq = list_tokens if (isinstance(raw_list, list) or fb_list_hit) else single_tokens
                for pid in (*source_seq, *single_tokens):
                    if pid and pid not in exclude_primary and pid not in merged_fallbacks:
                        merged_fallbacks.append(pid)
                if "fallback_provider_ids" in cand_model or fb_list_hit:
                    write_fallback_ids(cand_model, merged_fallbacks)
                else:
                    cand_model["fallback_provider_id"] = next(iter(merged_fallbacks), "")

            # 3. Global replacement_rules
            raw_rules = cand_model.get("replacement_rules")
            was_str_rules = isinstance(raw_rules, str)
            rules_obj = raw_rules
            if was_str_rules and raw_rules.strip():
                try:
                    rules_obj = json.loads(raw_rules)
                except Exception:
                    rules_obj = None
            was_single_dict = isinstance(rules_obj, dict)
            if was_single_dict:
                rules_obj = [rules_obj]
            if isinstance(rules_obj, list):
                mutated_rules = deepcopy(rules_obj)
                rule_hits = 0
                desc_gr = DESCRIPTOR_BY_ID["plugin.model.replacement_rules"]
                for idx, rule in enumerate(mutated_rules):
                    if not isinstance(rule, dict):
                        continue
                    rule_id = str(rule.get("id") or rule.get("name") or f"rule-{idx + 1}")
                    for key in RULE_PROVIDER_KEYS:
                        raw_rpid = rule.get(key)
                        if isinstance(raw_rpid, str) and raw_rpid.strip() == from_pid:
                            rule[key] = to_pid
                            if not to_pid:
                                rule["enabled"] = False
                            rule_hits += 1
                            details.append(
                                _make_detail(
                                    desc_gr,
                                    layer="global",
                                    field_id="model.replacement_rules",
                                    display_label=f"插件全局 · 替换规则({rule_id})",
                                    from_pid=from_pid,
                                    to_pid=to_pid,
                                    action="disabled_rule" if not to_pid else "replaced",
                                    extra={"rule_id": rule_id, "rule_key": key},
                                )
                            )
                if rule_hits:
                    stored_rules: Any = mutated_rules[0] if was_single_dict else mutated_rules
                    cand_model["replacement_rules"] = (
                        json.dumps(stored_rules, ensure_ascii=False) if was_str_rules else stored_rules
                    )
                    changed = True

            # 4. Global additional_providers
            raw_additional = cand_model.get("additional_providers")
            if isinstance(raw_additional, list):
                updated_additional: list[Any] = []
                seen_add_pids: set[str] = {new_primary} if new_primary else set()
                add_changed = False
                desc_add = DESCRIPTOR_BY_ID["plugin.model.additional_providers"]
                for idx, entry in enumerate(raw_additional):
                    if not isinstance(entry, dict):
                        updated_additional.append(entry)
                        continue
                    pid = str(entry.get("provider_id") or "").strip()
                    if pid == from_pid:
                        add_changed = True
                        if to_pid and to_pid not in seen_add_pids:
                            updated_entry = dict(entry)
                            updated_entry["provider_id"] = to_pid
                            updated_additional.append(updated_entry)
                            seen_add_pids.add(to_pid)
                            action = "replaced"
                        else:
                            action = "deleted_to_inherit" if not to_pid else "removed_duplicate"
                        details.append(
                            _make_detail(
                                desc_add,
                                layer="global",
                                field_id="model.additional_providers",
                                display_label=f"插件全局 · 附加提供方覆写 #{idx + 1}",
                                from_pid=from_pid,
                                to_pid=to_pid,
                                action=action,
                                extra={"entry_index": idx},
                            )
                        )
                    else:
                        if pid:
                            seen_add_pids.add(pid)
                        updated_additional.append(entry)
                if add_changed:
                    cand_model["additional_providers"] = updated_additional
                    changed = True

    if "dsh_tasks" in active_scopes:
        cand_dsh = candidate.get("dsh_tasks")
        if isinstance(cand_dsh, dict):
            raw_dsh = cand_dsh.get("summary_provider_id")
            if isinstance(raw_dsh, str) and raw_dsh.strip() == from_pid:
                cand_dsh["summary_provider_id"] = to_pid
                changed = True
                desc_dsh = DESCRIPTOR_BY_ID["plugin.dsh_tasks.summary_provider_id"]
                details.append(
                    _make_detail(
                        desc_dsh,
                        layer="global",
                        field_id="dsh_tasks.summary_provider_id",
                        display_label=desc_dsh.display_name,
                        from_pid=from_pid,
                        to_pid=to_pid,
                        action="replaced" if to_pid else "deleted_to_inherit",
                    )
                )

    if changed:
        save = getattr(base, "save_plugin_config", None)
        if callable(save):
            save(candidate)
        else:
            # Overwrite keys in place before popping removed keys to avoid an empty-dict window.
            for key, value in candidate.items():
                config[key] = value
            for stale_key in [k for k in tuple(config.keys()) if k not in candidate]:
                config.pop(stale_key, None)
        refresh = getattr(base, "refresh_settings", None)
        if callable(refresh):
            try:
                if defer_runtime_rebind:
                    try:
                        refresh(rebind_models=False)
                    except TypeError:
                        refresh()
                else:
                    refresh()
            except Exception:
                logger.debug("[CompanionV2] 替换插件全局配置后刷新 settings 跳过", exc_info=True)
    return details


def _replace_search_settings(
    data_root: Path,
    *,
    from_pid: str,
    to_pid: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    details: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    path = data_root / "search" / "settings.json"
    if not path.is_file():
        return details, skipped
    from companion_v2.proactive.search_settings import (
        PROVIDER_ID_PATTERN,
        SOURCE_PRIORITIES,
        SearchSettingsError,
        SearchSettingsStore,
        _SETTINGS_LOCK,
    )

    desc = DESCRIPTOR_BY_ID["search.deepseek_provider_id"]
    store = SearchSettingsStore(data_root)
    with _SETTINGS_LOCK:
        try:
            current = store.read()
        except SearchSettingsError:
            # Legacy search/settings.json may hold an older non-regex provider ID
            # (e.g. containing brackets "[AN]" or non-ASCII chars). Fall back to raw JSON
            # so scan <-> replace remain strictly symmetric and never silently drop errors.
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                skipped.append(
                    _make_skip(
                        desc,
                        layer="global",
                        field_id="search.deepseek_provider_id",
                        display_label=desc.display_name,
                        provider_id=from_pid,
                        reason="config_unreadable",
                        reason_label="搜索配置文件已损坏或无法解析，无法自动替换",
                    )
                )
                return details, skipped
            if not isinstance(raw, dict):
                skipped.append(
                    _make_skip(
                        desc,
                        layer="global",
                        field_id="search.deepseek_provider_id",
                        display_label=desc.display_name,
                        provider_id=from_pid,
                        reason="config_unreadable",
                        reason_label="搜索配置文件格式异常，无法自动替换",
                    )
                )
                return details, skipped
            if str(raw.get("deepseek_provider_id") or "").strip() != from_pid:
                return details, skipped
            if to_pid and (len(to_pid) > 80 or PROVIDER_ID_PATTERN.fullmatch(to_pid) is None):
                skipped.append(
                    _make_skip(
                        desc,
                        layer="global",
                        field_id="search.deepseek_provider_id",
                        display_label=desc.display_name,
                        provider_id=from_pid,
                        reason="invalid_provider_id_format",
                        reason_label="目标提供方标识包含搜索设置不支持的字符或超长（上限 80 字符）",
                    )
                )
                return details, skipped
            raw_priority = raw.get("source_priority", "auto")
            priority = raw_priority if raw_priority in SOURCE_PRIORITIES else "auto"
            repaired = {
                "deepseek_provider_id": to_pid,
                "source_priority": priority,
                "revision": uuid4().hex,
            }
            _atomic_write_json(path, repaired)
            details.append(
                _make_detail(
                    desc,
                    layer="global",
                    field_id="search.deepseek_provider_id",
                    display_label=desc.display_name,
                    from_pid=from_pid,
                    to_pid=to_pid,
                    action="replaced" if to_pid else "deleted_to_inherit",
                )
            )
            return details, skipped
        except Exception:
            skipped.append(
                _make_skip(
                    desc,
                    layer="global",
                    field_id="search.deepseek_provider_id",
                    display_label=desc.display_name,
                    provider_id=from_pid,
                    reason="config_unreadable",
                    reason_label="读取搜索配置时发生异常，无法自动替换",
                )
            )
            return details, skipped

        if str(current.get("deepseek_provider_id") or "").strip() != from_pid:
            return details, skipped
        if to_pid and (len(to_pid) > 80 or PROVIDER_ID_PATTERN.fullmatch(to_pid) is None):
            skipped.append(
                _make_skip(
                    desc,
                    layer="global",
                    field_id="search.deepseek_provider_id",
                    display_label=desc.display_name,
                    provider_id=from_pid,
                    reason="invalid_provider_id_format",
                    reason_label="目标提供方标识包含搜索设置不支持的字符或超长（上限 80 字符）",
                )
            )
            return details, skipped
        try:
            store.update(current["revision"], {"deepseek_provider_id": to_pid})
        except SearchSettingsError:
            skipped.append(
                _make_skip(
                    desc,
                    layer="global",
                    field_id="search.deepseek_provider_id",
                    display_label=desc.display_name,
                    provider_id=from_pid,
                    reason="config_write_conflict",
                    reason_label="搜索配置写入冲突或校验未通过，请刷新后重试",
                )
            )
            return details, skipped
        details.append(
            _make_detail(
                desc,
                layer="global",
                field_id="search.deepseek_provider_id",
                display_label=desc.display_name,
                from_pid=from_pid,
                to_pid=to_pid,
                action="replaced" if to_pid else "deleted_to_inherit",
            )
        )
        return details, skipped


def _replace_extensions(
    controller: Any,
    data_root: Path,
    catalog: LiveCatalogSnapshot,
    *,
    from_pid: str,
    to_pid: str,
    active_scopes: set[str],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    details: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    ext_root = data_root / "extensions"

    specs_by_ext: dict[str, list[tuple[str, str, tuple[str, ...], str]]] = {}
    for desc_id, ext_name, dotted_key, req_caps, display in _EXTENSION_FIELD_SPECS:
        specs_by_ext.setdefault(ext_name, []).append((desc_id, dotted_key, req_caps, display))

    for ext_name, field_specs in specs_by_ext.items():
        if ext_name not in active_scopes:
            continue
        cfg_path = ext_root / ext_name / "config.json"
        allowed_keys: list[str] = []
        if cfg_path.is_file():
            try:
                loaded = json.loads(cfg_path.read_text(encoding="utf-8"))
            except Exception:
                loaded = None
            if isinstance(loaded, dict):
                mutated = deepcopy(loaded)
                file_changed = False
                for desc_id, dotted_key, req_caps, display in field_specs:
                    desc = DESCRIPTOR_BY_ID[desc_id]
                    cur_val, mode = _read_ext_dotted(mutated, dotted_key)
                    ok, missing = catalog.supports_target(to_pid, req_caps)
                    if cur_val == from_pid:
                        if not ok:
                            skipped.append(
                                _make_skip(
                                    desc,
                                    layer="extension",
                                    field_id=f"{ext_name}.{dotted_key}",
                                    display_label=display,
                                    provider_id=from_pid,
                                    reason="capability_mismatch",
                                    reason_label=_capability_mismatch_label(missing),
                                    extra={"missing_capabilities": list(missing)},
                                )
                            )
                            continue
                        if _write_ext_dotted(mutated, dotted_key, to_pid, mode=mode):
                            file_changed = True
                            allowed_keys.append(dotted_key)
                            details.append(
                                _make_detail(
                                    desc,
                                    layer="extension",
                                    field_id=f"{ext_name}.{dotted_key}",
                                    display_label=display,
                                    from_pid=from_pid,
                                    to_pid=to_pid,
                                    action="replaced" if to_pid else "deleted_to_inherit",
                                )
                            )
                    elif ok:
                        allowed_keys.append(dotted_key)
                if file_changed:
                    _atomic_write_json(cfg_path, mutated)
        else:
            for _desc_id, dotted_key, req_caps, _display in field_specs:
                ok, _ = catalog.supports_target(to_pid, req_caps)
                if ok:
                    allowed_keys.append(dotted_key)

        # Unconditionally sync live extension service memory (even if disk was already clean)
        svc = _extension_service(controller, ext_name)
        if svc is not None:
            svc_cfg = getattr(svc, "config", None)
            if isinstance(svc_cfg, dict):
                for dotted_key in allowed_keys:
                    cur_val, mode = _read_ext_dotted(svc_cfg, dotted_key)
                    if cur_val == from_pid:
                        _write_ext_dotted(svc_cfg, dotted_key, to_pid, mode=mode)
            if ext_name == "together":
                if "conversation.chat_provider_id" in allowed_keys and getattr(svc, "chat_provider_id", None) == from_pid:
                    setattr(svc, "chat_provider_id", to_pid)
                if "conversation.vision_provider_id" in allowed_keys and getattr(svc, "vision_provider_id", None) == from_pid:
                    setattr(svc, "vision_provider_id", to_pid)
            elif ext_name == "reality":
                if "vision_provider_id" in allowed_keys and getattr(svc, "plugin_vision_provider_id", None) == from_pid:
                    setattr(svc, "plugin_vision_provider_id", to_pid)
            elif ext_name == "game":
                if "draw_guess.vision_provider_id" in allowed_keys and getattr(svc, "draw_guess_vision_provider_id", None) == from_pid:
                    setattr(svc, "draw_guess_vision_provider_id", to_pid)

    if "together" in active_scopes:
        together_svc = _extension_service(controller, "together")
        if together_svc is not None:
            desc_room = DESCRIPTOR_BY_ID["ext.together.live_rooms"]
            seen_rooms: set[int] = set()
            for bucket_name in ("rooms", "detached_rooms"):
                bucket = getattr(together_svc, bucket_name, None)
                if not isinstance(bucket, dict):
                    continue
                for room in tuple(bucket.values()):
                    if room is None or id(room) in seen_rooms:
                        continue
                    seen_rooms.add(id(room))
                    room_changed = False
                    room_id = str(getattr(room, "room_id", "") or getattr(room, "id", "") or "")
                    native_v2 = getattr(room, "native_v2", None)
                    if isinstance(native_v2, dict):
                        if str(native_v2.get("model_provider_id") or "").strip() == from_pid:
                            native_v2["model_provider_id"] = to_pid
                            room_changed = True
                    elif native_v2 is not None and str(getattr(native_v2, "model_provider_id", "") or "").strip() == from_pid:
                        setattr(native_v2, "model_provider_id", to_pid)
                        room_changed = True
                    if str(getattr(room, "model_provider_id", "") or "").strip() == from_pid:
                        setattr(room, "model_provider_id", to_pid)
                        room_changed = True
                    execution = getattr(room, "execution", None)
                    if isinstance(execution, dict) and str(execution.get("model_provider_id") or "").strip() == from_pid:
                        execution["model_provider_id"] = to_pid
                        room_changed = True
                    if room_changed:
                        details.append(
                            _make_detail(
                                desc_room,
                                layer="runtime",
                                field_id="together.room.model_provider_id",
                                display_label=f"一起房间 · 运行中房间({room_id or bucket_name})",
                                from_pid=from_pid,
                                to_pid=to_pid,
                                action="runtime_rebound",
                                extra={
                                    "location": f"extensions/together/{bucket_name}",
                                    "room_id": room_id,
                                },
                            )
                        )
    return details, skipped


def _call_with_supported_kwargs(fn: Any, *args: Any, **kwargs: Any) -> Any:
    """Call ``fn`` passing only keyword arguments it declares (keeps stub compatibility)."""
    try:
        sig = inspect.signature(fn)
        params = sig.parameters
        if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
            filtered = kwargs
        else:
            filtered = {k: v for k, v in kwargs.items() if k in params}
    except (TypeError, ValueError):
        filtered = kwargs
    return fn(*args, **filtered)


def _runtime_site_current_provider(
    controller: Any,
    session: Any,
    field_id: str,
    task_kind: str = "",
) -> str:
    base = _base_controller(controller)
    if field_id == "runtime.session.provider_id" and session is not None:
        sess_common = getattr(getattr(session, "settings", None), "common", None)
        return str(
            getattr(sess_common, "provider_id", "")
            or getattr(getattr(session, "profile", None), "provider_id", "")
            or ""
        ).strip()
    if field_id == "runtime.together_execution.model_provider_id":
        native_ext = getattr(base, "native_extensions", None)
        tog_exec = getattr(native_ext, "together_execution", None)
        if isinstance(tog_exec, Mapping):
            return str(tog_exec.get("model_provider_id") or "").strip()
        return ""
    if task_kind and session is not None:
        router = getattr(getattr(session, "application", None), "router", None)
        profiles = getattr(router, "profiles", None)
        profile = profiles.get(task_kind) if isinstance(profiles, Mapping) else None
        if profile is not None:
            if field_id.endswith(".default_fallback"):
                return str(getattr(profile, "default_fallback", "") or "").strip()
            return str(getattr(profile, "default_provider", "") or "").strip()
    return ""


def _rebind_runtime_memory(
    controller: Any,
    catalog: LiveCatalogSnapshot,
    *,
    from_pid: str,
    to_pid: str,
    session: Any = None,
    global_defaults_changed: bool = False,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Hot-rebind in-memory session defaults, router profiles, and together_execution."""
    details: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    base = _base_controller(controller)
    active_session = session or getattr(base, "session", None) or getattr(base, "last_session", None)
    desc = DESCRIPTOR_BY_ID["runtime.session_defaults"]

    # Snapshot stale in-memory sites matching from_pid BEFORE rebinding
    before_items = [
        item
        for item in _scan_runtime_memory(controller, catalog, session=active_session)
        if item["provider_id"] == from_pid
    ]
    if not before_items and not global_defaults_changed:
        return details, skipped

    # Resolve target primary for runtime rebind without hijacking blank global defaults
    config = getattr(base, "config", None)
    model_cfg = config.get("model") if isinstance(config, Mapping) else None
    configured_primary = str(model_cfg.get("provider_id") or "").strip() if isinstance(model_cfg, Mapping) else ""
    settings_common = getattr(getattr(base, "settings", None), "common", getattr(base, "settings", None))
    settings_primary = str(getattr(settings_common, "provider_id", "") or "").strip()
    bootstrap_primary = ""
    if not configured_primary and not settings_primary:
        context = getattr(base, "context", None)
        if context is not None:
            try:
                from .bootstrap_provider import resolve_bootstrap_provider, text_provider_predicate

                selection = resolve_bootstrap_provider(
                    context, text_provider_predicate(getattr(base, "native_types", None)), ""
                )
                if selection.provider_id:
                    bootstrap_primary = str(selection.provider_id).strip()
            except Exception:
                pass

    session_or_together_stale = any(
        item["field_id"] in ("runtime.session.provider_id", "runtime.together_execution.model_provider_id")
        for item in before_items
    )
    rebind_primary = ""
    primary_candidates: list[str] = [configured_primary, settings_primary, bootstrap_primary]
    if global_defaults_changed or session_or_together_stale:
        primary_candidates.append(to_pid)
    for candidate in primary_candidates:
        if candidate and candidate != from_pid and candidate in catalog.text_ids:
            rebind_primary = candidate
            break
    if not rebind_primary and (global_defaults_changed or session_or_together_stale) and catalog.text_ids:
        rebind_primary = sorted(catalog.text_ids)[0]

    rebind_fallback: tuple[str, ...] | None = None
    if (global_defaults_changed or session_or_together_stale) and isinstance(model_cfg, Mapping):
        from .model_settings import configured_fallback_ids

        rebind_fallback = tuple(
            pid for pid in configured_fallback_ids(model_cfg)
            if pid != from_pid and pid != rebind_primary and pid in catalog.text_ids
        )

    native_ext = getattr(base, "native_extensions", None)
    router = getattr(getattr(active_session, "application", None), "router", None)
    needs_full_session_rebind = global_defaults_changed or session_or_together_stale

    if (
        needs_full_session_rebind
        and active_session is not None
        and callable(getattr(active_session, "rebind_global_model_defaults", None))
    ):
        try:
            _call_with_supported_kwargs(
                active_session.rebind_global_model_defaults,
                getattr(base, "settings", None),
                primary_id=rebind_primary or None,
                fallback_provider_id=rebind_fallback,
                native_extensions=native_ext,
                preferred_target_id=to_pid,
                replace_from_id=from_pid,
            )
        except Exception:
            logger.debug("[CompanionV2] 替换后热重绑运行期会话模型默认失败", exc_info=True)
    elif router is not None and callable(getattr(router, "rebind_profile_defaults", None)):
        # Targeted profile-only rebind (e.g. multimodal profile frozen on from_pid while
        # global primary is healthy or blank): avoid rebuilding session.model or hijacking global default.
        try:
            _call_with_supported_kwargs(
                router.rebind_profile_defaults,
                rebind_primary,
                rebind_fallback,
                preferred_target_id=to_pid,
                replace_from_id=from_pid,
            )
        except Exception:
            logger.debug("[CompanionV2] 轻量热重绑 router 默认失败", exc_info=True)

    # Ensure native_extensions.together_execution is updated even when session is None
    tog_exec = getattr(native_ext, "together_execution", None)
    if isinstance(tog_exec, dict) and str(tog_exec.get("model_provider_id") or "").strip() == from_pid:
        target_tog = rebind_primary or to_pid
        if target_tog:
            tog_exec["model_provider_id"] = target_tog

    # Record every previously stale runtime site that is now clean, and transparently report any blocked site
    after_keys = {
        (item["field_id"], item["provider_id"])
        for item in _scan_runtime_memory(controller, catalog, session=active_session)
    }
    for item in before_items:
        task_kind = str(item.get("task_kind") or "")
        if (item["field_id"], from_pid) not in after_keys:
            actual_to = (
                _runtime_site_current_provider(controller, active_session, item["field_id"], task_kind)
                or rebind_primary
                or to_pid
            )
            details.append(
                _make_detail(
                    desc,
                    layer="runtime",
                    field_id=item["field_id"],
                    display_label=item["display_label"],
                    from_pid=from_pid,
                    to_pid=actual_to,
                    action="runtime_rebound",
                    extra={k: item[k] for k in ("task_kind",) if k in item},
                )
            )
        else:
            req_caps = tuple(item.get("required_capabilities") or ("text",))
            ok, missing = catalog.supports_target(to_pid, req_caps, task_kind=task_kind)
            if not ok:
                skipped.append(
                    _make_skip(
                        desc,
                        layer="runtime",
                        field_id=item["field_id"],
                        display_label=item["display_label"],
                        provider_id=from_pid,
                        reason="capability_mismatch",
                        reason_label=_capability_mismatch_label(missing),
                        extra={
                            **{k: item[k] for k in ("task_kind",) if k in item},
                            "missing_capabilities": list(missing),
                        },
                    )
                )
            else:
                skipped.append(
                    _make_skip(
                        desc,
                        layer="runtime",
                        field_id=item["field_id"],
                        display_label=item["display_label"],
                        provider_id=from_pid,
                        reason="runtime_rebind_blocked",
                        reason_label="运行内存默认重绑未生效（暂无可用兼容替补模型或热重绑受阻）",
                        extra={k: item[k] for k in ("task_kind",) if k in item},
                    )
                )
    return details, skipped


def _diagnose_zero_change(
    *,
    from_pid: str,
    skipped: list[dict[str, Any]],
    post_scan: dict[str, Any],
    active_scopes: set[str] | None = None,
) -> tuple[str, str]:
    if skipped:
        cap_skips = [item for item in skipped if item.get("reason") == "capability_mismatch"]
        if len(cap_skips) == len(skipped):
            labels = "、".join(item.get("display_label", item.get("field_id", "")) for item in cap_skips[:3])
            suffix = f" 等 {len(cap_skips)} 处" if len(cap_skips) > 3 else ""
            return (
                "capability_mismatch_all",
                f"未写入任何变更（更新 0 处）：目标模型不满足 {labels}{suffix} 所需的视觉/视频能力，已保护原配置不被破坏，请改选支持多模态能力的模型。",
            )
        runtime_skips = [item for item in skipped if item.get("reason") == "runtime_rebind_blocked"]
        if len(runtime_skips) == len(skipped):
            return (
                "runtime_rebind_blocked",
                f"未写入任何变更（更新 0 处）：「{from_pid}」滞留在运行内存中且暂无兼容替补模型或热重绑受阻，请检查可用模型后重试。",
            )
        return (
            "all_skipped",
            f"未写入任何变更（更新 0 处）：共 {len(skipped)} 处引用因约束条件被跳过，请查看下方明细。",
        )
    remaining_matching = [
        item for item in (post_scan.get("items") or ())
        if item.get("provider_id") == from_pid
    ]
    if remaining_matching:
        if active_scopes is not None and all(
            str(item.get("scope") or "") not in active_scopes for item in remaining_matching
        ):
            return (
                "scope_excluded",
                f"未写入任何变更（更新 0 处）：「{from_pid}」仍存在于本次未勾选的作用域中，请扩大替换范围后重试。",
            )
        if all(item.get("storage_kind") == "runtime_memory" for item in remaining_matching):
            return (
                "runtime_rebind_blocked",
                f"未写入任何变更（更新 0 处）：「{from_pid}」仍滞留在运行内存中（暂无兼容替补模型或热重绑受阻），请检查可用模型后重试。",
            )
        return (
            "replace_blocked",
            f"未写入任何变更（更新 0 处）：「{from_pid}」在当前作用域中仍存在残留引用，未能完成写入，请检查配置状态后重试。",
        )
    if any(adv.get("provider_id") == from_pid for adv in post_scan.get("astrbot_advisories") or ()):
        return (
            "host_advisory_only",
            f"未写入任何变更（更新 0 处）：「{from_pid}」仅存在于 AstrBot 宿主只读主配置中（插件不会越权改写 cmd_config.json），请在 AstrBot 仪表盘中手动修改。",
        )
    if any(adv.get("provider_id") == from_pid for adv in post_scan.get("metadata_advisories") or ()):
        return (
            "metadata_advisory_only",
            f"未写入任何变更（更新 0 处）：「{from_pid}」仅作为计价/额度/余额的历史站点元数据绑定存在，为避免跨站错绑未自动覆盖，请前往对应页签手动清理。",
        )
    if any(item.get("provider_id") == from_pid for item in post_scan.get("non_text_items") or ()):
        return (
            "non_text_domain_only",
            f"未写入任何变更（更新 0 处）：「{from_pid}」属于非文本能力域（语音/向量/重排/决策），不能用文本模型跨域替换，请到对应能力页签调整。",
        )
    return (
        "already_cleaned",
        f"未写入任何变更（更新 0 处）：当前插件配置与运行内存中已无「{from_pid}」引用（可能已被清理或更新），请点击「重新扫描」确认最新状态。",
    )


def replace_stale_provider(
    controller: Any,
    runtime: Any,
    *,
    from_provider_id: str,
    to_provider_id: str,
    scopes: Any = None,
    session: Any = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Atomically replace a stale provider ID across selected writable storage layers and hot-rebind memory."""
    if type(from_provider_id) is not str or not from_provider_id.strip() or len(from_provider_id.strip()) > 256:
        raise TaskError("stale_replace_invalid", "from_provider_id must be a non-empty bounded string")
    if type(to_provider_id) is not str or len(to_provider_id.strip()) > 256:
        raise TaskError("stale_replace_invalid", "to_provider_id must be a bounded string")

    from_pid = from_provider_id.strip()
    to_pid = to_provider_id.strip()
    if from_pid == to_pid:
        raise TaskError("stale_replace_same_provider", "replacement target must differ from the stale provider")

    active_scopes = _normalize_scopes(scopes)
    catalog = build_live_catalog(controller, session=session)
    if to_pid and to_pid not in catalog.text_ids:
        raise TaskError(
            "stale_replace_target_unavailable",
            f"目标 Provider「{to_pid}」当前未在 AstrBot 中加载，无法替换为该目标",
        )

    observed_at = now if isinstance(now, datetime) else datetime.now(timezone.utc)
    data_root = Path(
        getattr(runtime, "data_root", getattr(_base_controller(controller), "data_root", Path.cwd()))
    ).resolve()

    details: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []

    cfg_details, cfg_skipped = _replace_configuration_values(
        runtime,
        catalog,
        from_pid=from_pid,
        to_pid=to_pid,
        active_scopes=active_scopes,
        now=observed_at,
        session=session,
    )
    details.extend(cfg_details)
    skipped.extend(cfg_skipped)

    if "semantic_catalog" in active_scopes:
        sem_details, sem_skipped = _replace_semantic_catalog(
            data_root, catalog, from_pid=from_pid, to_pid=to_pid
        )
        details.extend(sem_details)
        skipped.extend(sem_skipped)

    global_defaults_changed = False
    will_rebind_runtime = bool(active_scopes & {"runtime_memory", "global_defaults"})
    if active_scopes & {"global_defaults", "dsh_tasks"}:
        plugin_details = _replace_plugin_config(
            controller,
            from_pid=from_pid,
            to_pid=to_pid,
            active_scopes=active_scopes,
            defer_runtime_rebind=will_rebind_runtime,
        )
        global_defaults_changed = any(
            item.get("scope") == "global_defaults" for item in plugin_details
        )
        details.extend(plugin_details)

    if "search" in active_scopes:
        search_details, search_skipped = _replace_search_settings(
            data_root, from_pid=from_pid, to_pid=to_pid
        )
        details.extend(search_details)
        skipped.extend(search_skipped)

    if active_scopes & {"together", "reality", "game"}:
        ext_details, ext_skipped = _replace_extensions(
            controller,
            data_root,
            catalog,
            from_pid=from_pid,
            to_pid=to_pid,
            active_scopes=active_scopes,
        )
        details.extend(ext_details)
        skipped.extend(ext_skipped)

    runtime_rebound_details: list[dict[str, Any]] = []
    if will_rebind_runtime:
        runtime_rebound_details, runtime_skipped = _rebind_runtime_memory(
            controller,
            catalog,
            from_pid=from_pid,
            to_pid=to_pid,
            session=session,
            global_defaults_changed=global_defaults_changed,
        )
        details.extend(runtime_rebound_details)
        skipped.extend(runtime_skipped)

    post_scan = scan_stale_providers(controller, runtime, session=session)
    updated_count = len(details)
    diagnostic_code = ""
    diagnostic_message = ""
    if updated_count == 0:
        diagnostic_code, diagnostic_message = _diagnose_zero_change(
            from_pid=from_pid,
            skipped=skipped,
            post_scan=post_scan,
            active_scopes=active_scopes,
        )
    elif skipped:
        diagnostic_code = "partial_skipped"
        diagnostic_message = (
            f"已更新 {updated_count} 处引用，另有 {len(skipped)} 处因能力不匹配或约束被跳过。"
        )

    return {
        "from_provider_id": from_pid,
        "to_provider_id": to_pid,
        "replaced_count": updated_count,
        "updated_count": updated_count,
        "details": details,
        "updated_details": details,
        "skipped": skipped,
        "skipped_details": skipped,
        "runtime_rebound_count": len(runtime_rebound_details),
        "diagnostic_code": diagnostic_code,
        "diagnostic_message": diagnostic_message,
        "remaining_stale": post_scan["items"],
        "remaining_stale_provider_ids": post_scan["stale_provider_ids"],
        "astrbot_advisories": post_scan["astrbot_advisories"],
        "metadata_advisories": post_scan["metadata_advisories"],
        "non_text_items": post_scan["non_text_items"],
        "live_providers": post_scan["live_providers"],
        "stale_report": post_scan,
    }


__all__ = [
    "DESCRIPTOR_BY_ID",
    "DESCRIPTORS_VERSION",
    "IMAGE_OUTPUT_ENRICHMENT_FIELD",
    "IMAGE_REVIEW_FIELDS",
    "LEGACY_INVALID_IMAGE_REVIEW_VALUES",
    "LiveCatalogSnapshot",
    "PROVIDER_REF_DESCRIPTORS",
    "ProviderRefDescriptor",
    "SEMANTIC_PROVIDER_FIELDS",
    "VALID_SCOPES",
    "build_live_catalog",
    "live_text_provider_ids",
    "replace_stale_provider",
    "scan_stale_providers",
]
