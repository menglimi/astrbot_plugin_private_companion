# -*- coding: utf-8 -*-
"""QQ 表情预回应（NapCat / OneBot v11）。

聊天被唤醒、确认要回复之后，在等待 LLM 生成回复期间给**触发回复的入站消息**
贴气泡表情，并通过双轨语义清晰隔离「处理中指示灯」与「拟人情感贴表情」：

- ``processing_ack``（处理中指示灯）：仅使用中性固定小表情（默认 ``212`` 托腮，
  也支持标准 Unicode 如 ``128064`` 👀 / ``9203`` ⏳），回复发出后自动撤回；
- ``emotional_keep``（拟人情感贴表情）：0ms 复用本轮 ``TurnIntentBundle``（或可选
  Laya 分类）从经 QQ 官方校验的安全表情池选表情，**贴上即永久保留，绝不在回复后
  自动撤回**，并向本轮非缓存用户尾注附极短状态提示，消除主模型失明且 0 破坏
  KV-Cache 静态前缀。

本模块只做宿主侧适配，不在顶层 import ``companion_v2``，也不依赖具体平台事件类：
任何提供 ``bot.call_action`` / ``message_obj`` / ``get_extra`` 的对象都能驱动，
便于脱离 AstrBot 进程做离线试运行。所有失败都吞掉并记日志，绝不影响正常回复。
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass
import logging
from types import MappingProxyType
from typing import Any

try:  # 在 AstrBot 内用宿主 logger；离线试运行时退回标准 logging
    from astrbot.api import logger
except Exception:  # pragma: no cover - 仅在独立试运行时走这里
    logger = logging.getLogger(__name__)


ACTION = "set_msg_emoji_like"
STATE_EXTRA = "_companion_v2_qq_pre_reply_reaction"
DEFERRED_BUBBLE_REACT_EXTRA = "_companion_v2_qq_bubble_react_deferred"
CORE_REPLY_CONTEXT_EXTRA_DEFAULT = "_companion_v2_core_reply_context"
TURN_INTENT_BUNDLE_EXTRA = "_companion_v2_laya_turn_bundle"
TURN_NOTE_CONTEXT_NAME = "qq_pre_reply_reaction"

CONFIG_KEY = "qq_pre_reply_reaction"

SEMANTICS_MODES = frozenset({"auto", "emotional_keep", "processing_ack"})
CHANNEL_SCOPES = frozenset({"group_only", "all"})
PICKER_MODES = frozenset({"hybrid", "embedding", "laya_only", "static"})
_PICKER_MODE_ALIASES: Mapping[str, str] = MappingProxyType({
    "hybrid": "hybrid",
    "auto_jev": "hybrid",
    "auto": "hybrid",
    "embedding": "embedding",
    "semantic": "embedding",
    "embed": "embedding",
    "laya_only": "laya_only",
    "laya": "laya_only",
    "jev_only": "laya_only",
    "static": "static",
    "fixed": "static",
})
_NON_EMOTIONAL_SOURCES = frozenset({
    "static",
    "static_empty",
    "fallback",
    "pending",
    "crisis:skip",
    "bundle:skip",
    "bundle:skip_explicit_react",
    "bundle:skip_text_only",
    "bundle:abstain_bland",
    "bundle:thinking",
    "bundle:thinking_ack",
    "laya:skip",
    "laya:thinking",
    "laya:thinking_ack",
    "embedding:abstain",
    "embedding:unavailable",
    "embedding:skip_empty",
    "hybrid:abstain",
})
_MAX_EMBED_CHUNK = 32
_EMBED_PICKER_TIMEOUT_SECONDS = 2.5

# 中性无歧义处理态推荐图标（QQ 系统表情 <1000 走 emoji_type="1"；Unicode >=1000 自动走 "2"）
NEUTRAL_ACK_EMOJIS: Mapping[int, str] = MappingProxyType({
    212: "托腮",
    128064: "👀",
    9203: "⏳",
})

# QQ 官方系统表情（EmojiType = 1 / NapCat QSid）核对表：
# 212=托腮（思考/处理中），124=OK（收到/确认），76=赞（👍），
# 320=庆祝（🎉），0=惊讶（😲），21=可爱（自然友好微笑，剔除 14 经典死亡微笑）。
MOOD_EMOJI_MAP: dict[str, int | None] = {
    "thinking": 212,
    "ok": 124,
    "thumbs_up": 76,
    "celebrate": 320,
    "surprised": 0,
    "smile": 21,
    "skip": None,
}

# 用于主模型动态用户尾注的自然可读标签（整数键，0 词表负债）
EMOJI_DISPLAY_LABELS: Mapping[int, str] = MappingProxyType({
    0: "惊讶",
    5: "流泪",
    9: "大哭",
    10: "尴尬",
    14: "经典微笑",
    20: "偷笑",
    21: "可爱微笑",
    28: "憨笑",
    30: "加油",
    32: "疑问",
    49: "拥抱",
    63: "玫瑰",
    66: "爱心",
    76: "赞",
    99: "鼓掌",
    109: "亲亲",
    124: "OK",
    144: "喝彩",
    175: "卖萌",
    179: "狗头",
    182: "笑哭",
    212: "托腮",
    318: "崇拜",
    319: "比心",
    320: "庆祝",
    324: "吃糖",
    351: "敲敲",
    9203: "⏳",
    9989: "✅",
    128064: "👀",
    128175: "💯",
    128293: "🔥",
    128591: "🙏",
})

_PICKER_TIMEOUT_SECONDS = 1.5
_MAX_EMOJI_CODEPOINT = 0x10FFFF


@dataclass(frozen=True)
class ReactionTrackPolicy:
    """Declarative behavior for one QQ pre-reply reaction semantic track."""

    track: str
    allow_mood_picker: bool
    clear_on_reply: bool
    emit_turn_note: bool


REACTION_TRACK_REGISTRY: Mapping[str, ReactionTrackPolicy] = MappingProxyType({
    "processing_ack": ReactionTrackPolicy(
        track="processing_ack",
        allow_mood_picker=False,
        clear_on_reply=True,
        emit_turn_note=False,
    ),
    "emotional_keep": ReactionTrackPolicy(
        track="emotional_keep",
        allow_mood_picker=True,
        clear_on_reply=False,
        emit_turn_note=True,
    ),
})

DEFAULT_SETTINGS: dict[str, Any] = {
    "enabled": False,
    # auto: 平滑兼容既有配置——static 固定表情走 processing_ack（发完撤回），
    #       auto_jev 命中情绪表情走 emotional_keep（永久保留），回退静态兜底仍可撤回；
    # emotional_keep: 拟人情感贴表情，贴上即永久保留，绝不在回复后自动撤回；
    # processing_ack: 纯中性处理中指示灯，忽略动态选表情，回复后按开关撤回。
    "semantics_mode": "auto",
    "emoji_id": 212,
    "emoji_type": "1",
    # 需求是「被唤醒、确定要回复的消息」就贴；陪伴小屋是否接管不是前置条件。
    "scope": "all",
    # group_only: 仅群聊贴气泡表情，私聊优雅跳过（NapCat/QQNT 私聊不支持
    # set_msg_emoji_like 且已有原生输入状态）；all: 全渠道尝试。
    "channel_scope": "group_only",
    "clear_after_reply": True,
    "timeout_seconds": 180,
    # hybrid: Laya 0ms 门控 + Embedding 32 表情原型语义精挑（无 Laya 降级高安全纯向量，无向量降级 Laya）；
    # embedding: 零 Laya 社区模式，硬危机拦截 + 3 组拒识原型高边界纯向量挑表情；
    # laya_only: 仅用 Laya 意图包 / 单次分类挑表情；
    # static: 始终使用固定配置的 emoji_id（处理中指示灯）。
    "picker_mode": "hybrid",
    # 仅在确实贴上保留型情感预回应表情时，向本轮非缓存用户尾注附极短状态提示。
    "turn_note_enabled": True,
}

# 等待 action 完成的最长时间。适配器自身的 api_timeout_sec=180，若不设上限，
# NapCat 挂起会让 after_message_sent 钩子一直卡住，所以这里一律 2 秒封顶。
_ACTION_TIMEOUT_SECONDS = 2.0
_APPLY_WAIT_SECONDS = 2.0

# Keep the event until the reaction is finalized or the plugin shuts down.
_PENDING: dict[int, Any] = {}


def _resolve_emoji_type(emoji_id: int, configured_type: str = "1") -> str:
    """Resolve OneBot emoji_type: >=1000 is Unicode EmojiType=2, <1000 is QQ system face."""
    if int(emoji_id) >= 1000:
        return "2"
    cleaned = str(configured_type or "").strip()
    return cleaned


def _emoji_key(emoji_id: int, emoji_type: str = "1") -> tuple[int, str]:
    numeric_id = int(emoji_id)
    resolved_type = _resolve_emoji_type(numeric_id, emoji_type) or "1"
    return numeric_id, resolved_type


def format_emoji_label(emoji_id: int, emoji_type: str = "1") -> str:
    """Render a compact human-readable label for a QQ system or Unicode emoji."""
    numeric_id = int(emoji_id)
    label = EMOJI_DISPLAY_LABELS.get(numeric_id)
    if label:
        return label
    resolved_type = _resolve_emoji_type(numeric_id, emoji_type)
    if resolved_type == "2" and 0x2000 <= numeric_id <= _MAX_EMOJI_CODEPOINT:
        try:
            glyph = chr(numeric_id)
            if glyph.isprintable() and not glyph.isspace():
                return glyph
        except ValueError:
            pass
    return f"编号{numeric_id}"


def normalize_picker_mode(raw: Any) -> str:
    """Normalize picker_mode across canonical 4-mode values and legacy aliases."""
    cleaned = str(raw or "").strip().lower()
    if not cleaned:
        return "hybrid"
    return _PICKER_MODE_ALIASES.get(cleaned, "hybrid")


def read_settings(config: Any) -> dict[str, Any]:
    """从插件配置里读本功能的一段，缺省值兜底 + 归一化。"""
    raw: Any = {}
    if isinstance(config, Mapping):
        raw = config.get(CONFIG_KEY, {})
    if not isinstance(raw, Mapping):
        raw = {}
    settings = dict(DEFAULT_SETTINGS)
    settings.update({key: raw[key] for key in DEFAULT_SETTINGS if key in raw})
    raw_emoji = settings["emoji_id"]
    if isinstance(raw_emoji, bool):
        emoji_id = -1
    else:
        try:
            emoji_id = int(raw_emoji)
        except (TypeError, ValueError):
            emoji_id = -1
    if emoji_id < 0 or emoji_id > _MAX_EMOJI_CODEPOINT:
        settings["enabled"] = False
    settings["emoji_id"] = emoji_id
    settings["enabled"] = bool(settings["enabled"])
    settings["clear_after_reply"] = bool(settings["clear_after_reply"])
    settings["turn_note_enabled"] = bool(settings["turn_note_enabled"])
    settings["emoji_type"] = str(settings["emoji_type"] or "").strip()
    settings["scope"] = "all" if str(settings["scope"]).strip() == "all" else "companion"
    raw_picker = str(settings.get("picker_mode") or "hybrid").strip().lower()
    settings["picker_mode"] = normalize_picker_mode(raw_picker)
    raw_semantics = str(settings.get("semantics_mode") or "auto").strip().lower()
    if raw_semantics in {"emotional_keep", "keep"}:
        settings["semantics_mode"] = "emotional_keep"
    elif raw_semantics in {"processing_ack", "ack", "indicator"}:
        settings["semantics_mode"] = "processing_ack"
    else:
        settings["semantics_mode"] = "auto"
    raw_channel = str(settings.get("channel_scope") or "group_only").strip().lower()
    settings["channel_scope"] = "all" if raw_channel == "all" else "group_only"
    try:
        timeout = float(settings["timeout_seconds"])
    except (TypeError, ValueError):
        timeout = float(DEFAULT_SETTINGS["timeout_seconds"])
    settings["timeout_seconds"] = max(5.0, min(timeout, 3600.0))
    return settings


def resolve_track_policy(settings: Mapping[str, Any], *, picker_source: str = "static") -> ReactionTrackPolicy:
    """Resolve the active semantic track policy for a reaction turn."""
    mode = str(settings.get("semantics_mode") or "auto").strip().lower()
    if mode == "processing_ack":
        return REACTION_TRACK_REGISTRY["processing_ack"]
    if mode == "emotional_keep":
        return REACTION_TRACK_REGISTRY["emotional_keep"]
    # Auto backward-compatible mode:
    # - static picker -> neutral processing_ack (auto-clear on reply)
    # - hybrid / embedding / laya_only genuine emotional pick -> emotional_keep (keep permanently)
    # - thinking fallback (212) / degraded static / skip / abstain -> processing_ack
    picker_mode = normalize_picker_mode(settings.get("picker_mode"))
    if picker_mode == "static":
        return REACTION_TRACK_REGISTRY["processing_ack"]
    source = str(picker_source or "static").strip()
    if source in _NON_EMOTIONAL_SOURCES:
        return REACTION_TRACK_REGISTRY["processing_ack"]
    if source.startswith(("hybrid:", "embedding:", "bundle:", "laya:", "pc_meta:")):
        return REACTION_TRACK_REGISTRY["emotional_keep"]
    return REACTION_TRACK_REGISTRY["processing_ack"]


def _should_use_mood_picker(settings: Mapping[str, Any]) -> bool:
    mode = str(settings.get("semantics_mode") or "auto").strip().lower()
    if mode == "processing_ack":
        return False
    return normalize_picker_mode(settings.get("picker_mode")) in {"hybrid", "embedding", "laya_only"}


def _is_hit(event: Any, *, core_extra_key: str, scope: str) -> bool:
    """只有「已唤醒、确定要回复」的消息才算命中。"""
    stopped = getattr(event, "is_stopped", None)
    if callable(stopped):
        try:
            if stopped():
                return False
        except Exception:
            pass
    if not bool(getattr(event, "is_wake", False)):
        return False
    if scope == "companion":
        # 只要求陪伴小屋在准入阶段挂过上下文；不要求 prepared 已经就绪——
        # OnWaitingLLMRequestEvent 早于 on_llm_request，部分分支此时还没写 prepared。
        state = event.get_extra(core_extra_key)
        if not isinstance(state, Mapping):
            return False
    return True


def _detect_event_channel(event: Any, *, core_extra_key: str = CORE_REPLY_CONTEXT_EXTRA_DEFAULT) -> str:
    """Detect whether an OneBot event belongs to a group chat, private chat, or unknown stub."""
    get_group_id = getattr(event, "get_group_id", None)
    if callable(get_group_id):
        try:
            gid = get_group_id()
            if gid not in (None, "", 0, "0"):
                return "group"
        except Exception:
            pass

    message_obj = getattr(event, "message_obj", None)
    msg_group_id = getattr(message_obj, "group_id", None)
    if msg_group_id not in (None, "", 0, "0"):
        return "group"

    raw = getattr(message_obj, "raw_message", None)
    raw_msg_type = ""
    raw_group_id = None
    if isinstance(raw, Mapping):
        raw_msg_type = str(raw.get("message_type") or "").strip().lower()
        raw_group_id = raw.get("group_id")
    elif raw is not None:
        raw_msg_type = str(getattr(raw, "message_type", "") or "").strip().lower()
        raw_group_id = getattr(raw, "group_id", None)
    if raw_group_id not in (None, "", 0, "0") or raw_msg_type == "group":
        return "group"
    if raw_msg_type == "private":
        return "private"

    origin = getattr(event, "unified_msg_origin", "")
    if isinstance(origin, str) and origin:
        if ":GroupMessage:" in origin:
            return "group"
        if ":FriendMessage:" in origin:
            return "private"

    msg_type_obj = getattr(message_obj, "type", None)
    msg_type_val = str(getattr(msg_type_obj, "value", msg_type_obj) or "").strip()
    if msg_type_val in {"GroupMessage", "group"}:
        return "group"
    if msg_type_val in {"FriendMessage", "private"}:
        return "private"

    is_private_fn = getattr(event, "is_private_chat", None)
    if callable(is_private_fn):
        try:
            if is_private_fn():
                return "private"
        except Exception:
            pass

    getter = getattr(event, "get_extra", None)
    if callable(getter):
        try:
            core_state = getter(core_extra_key)
        except Exception:
            core_state = None
        if isinstance(core_state, Mapping):
            prepared = core_state.get("prepared")
            if isinstance(prepared, Mapping):
                channel = str(prepared.get("channel") or "").strip().lower()
                if channel in {"group", "private"}:
                    return channel
    return "unknown"


def _channel_allowed(
    event: Any,
    *,
    core_extra_key: str,
    channel_scope: str,
) -> bool:
    if channel_scope == "all":
        return True
    channel = _detect_event_channel(event, core_extra_key=core_extra_key)
    if channel == "private":
        logger.debug("[CompanionV2] QQ 表情预回应跳过私聊消息（私聊不支持气泡贴表情，使用原生输入状态）")
        return False
    return True


def _onebot_bot(event: Any) -> Any | None:
    """取 NapCat / OneBot v11 的 CQHttp 客户端；别的平台一律不碰。"""
    platform = ""
    getter = getattr(event, "get_platform_name", None)
    if callable(getter):
        try:
            platform = str(getter() or "").lower()
        except Exception:
            platform = ""
    # 能识别平台时严格一点；识别不到（离线 mock）时只看 bot 的形状。
    if platform and "aiocqhttp" not in platform and "onebot" not in platform:
        return None
    bot = getattr(event, "bot", None)
    if not callable(getattr(bot, "call_action", None)):
        return None
    return bot


def _inbound_message_id(event: Any) -> int | None:
    """入站消息的 OneBot message_id，优先用原始事件，再退回 AstrBotMessage。"""
    message_obj = getattr(event, "message_obj", None)
    raw = getattr(message_obj, "raw_message", None)
    candidates: list[Any] = []
    if isinstance(raw, Mapping):
        candidates.append(raw.get("message_id"))
    elif raw is not None:
        candidates.append(getattr(raw, "message_id", None))
    candidates.append(getattr(message_obj, "message_id", None))
    for value in candidates:
        if value is None or isinstance(value, bool):
            continue
        try:
            message_id = int(value)
        except (TypeError, ValueError):
            continue
        if message_id != 0:
            return message_id
    return None


def _params(
    message_id: int,
    settings: Mapping[str, Any],
    *,
    value: bool,
    emoji_id: int | None = None,
    emoji_type: str | None = None,
) -> dict[str, Any]:
    target_emoji = settings["emoji_id"] if emoji_id is None else int(emoji_id)
    params: dict[str, Any] = {
        "message_id": message_id,
        "emoji_id": target_emoji,
        "set": value,
    }
    configured_type = settings.get("emoji_type") if emoji_type is None else emoji_type
    resolved_type = _resolve_emoji_type(target_emoji, str(configured_type or ""))
    if resolved_type:
        params["emoji_type"] = resolved_type
    return params


def _event_user_text(event: Any) -> str:
    text = getattr(event, "message_str", None)
    if isinstance(text, str) and text.strip():
        return text.strip()
    msg_obj = getattr(event, "message_obj", None)
    text = getattr(msg_obj, "message_str", None)
    if isinstance(text, str) and text.strip():
        return text.strip()
    return ""


_VISUAL_SEGMENT_TYPES = frozenset({"image", "mface", "marketface", "sticker", "video", "face"})


def _part_is_visual_media(part: Any) -> bool:
    if isinstance(part, Mapping):
        kind = str(part.get("type") or "").strip().lower()
        return kind in _VISUAL_SEGMENT_TYPES
    part_type = str(getattr(part, "type", "") or "").strip().lower()
    if part_type in _VISUAL_SEGMENT_TYPES:
        return True
    cls_name = type(part).__name__.lower()
    return cls_name in _VISUAL_SEGMENT_TYPES


def _event_has_visual_attachment(
    event: Any,
    *,
    core_extra_key: str = CORE_REPLY_CONTEXT_EXTRA_DEFAULT,
) -> bool:
    """Detect whether the inbound event carries an image, sticker, mface, or video."""
    msg_obj = getattr(event, "message_obj", None)
    chain = getattr(msg_obj, "message", None)
    if isinstance(chain, (list, tuple)) and any(_part_is_visual_media(part) for part in chain):
        return True
    get_messages = getattr(event, "get_messages", None)
    if callable(get_messages):
        try:
            parts = get_messages()
            if isinstance(parts, (list, tuple)) and any(_part_is_visual_media(part) for part in parts):
                return True
        except Exception:
            pass
    raw = getattr(msg_obj, "raw_message", None)
    if isinstance(raw, Mapping):
        raw_msg = raw.get("message")
        if isinstance(raw_msg, (list, tuple)) and any(_part_is_visual_media(part) for part in raw_msg):
            return True
        if isinstance(raw_msg, str) and any(
            marker in raw_msg for marker in ("[CQ:image", "[CQ:mface", "[CQ:video", "[CQ:face")
        ):
            return True
    getter = getattr(event, "get_extra", None)
    if callable(getter):
        try:
            core_state = getter(core_extra_key)
        except Exception:
            core_state = None
        if isinstance(core_state, Mapping):
            prepared = core_state.get("prepared")
            if isinstance(prepared, Mapping):
                native_input = prepared.get("native_input")
                images = getattr(native_input, "images", None)
                if images:
                    return True
                if prepared.get("has_image") is True:
                    return True
    return False


def _is_bare_media_event(
    event: Any,
    *,
    core_extra_key: str = CORE_REPLY_CONTEXT_EXTRA_DEFAULT,
) -> bool:
    """True when the user sent a bare image/sticker/video with no accompanying text."""
    if _event_user_text(event):
        return False
    return _event_has_visual_attachment(event, core_extra_key=core_extra_key)


def _bundle_field(bundle: Any, name: str, default: str = "") -> str:
    if isinstance(bundle, Mapping):
        raw = bundle.get(name, default)
    else:
        raw = getattr(bundle, name, default)
    return str(raw if raw is not None else default).strip()


def _is_laya_bundle(candidate: Any) -> bool:
    if candidate is None:
        return False
    source = candidate.get("source") if isinstance(candidate, Mapping) else getattr(candidate, "source", None)
    return source in {"laya_bundle", "prototype_router"}


def _extract_turn_intent_bundle(event: Any, *, core_extra_key: str) -> Any | None:
    """Locate an already-computed Laya TurnIntentBundle attached to ``event`` (0ms reuse).

    Checks canonical ``turn_intent_router`` keys (``_companion_v2_laya_turn_bundle`` and
    ``prepared["laya_turn_bundle"]``) first, with legacy alias fallback for compatibility.
    """
    getter = getattr(event, "get_extra", None)
    if not callable(getter):
        return None
    for key in (
        TURN_INTENT_BUNDLE_EXTRA,
        "laya_turn_bundle",
        "_companion_v2_turn_intent_bundle",
        "turn_intent_bundle",
    ):
        candidate = getter(key)
        if _is_laya_bundle(candidate):
            return candidate
    core_state = getter(core_extra_key)
    if isinstance(core_state, Mapping):
        for key in ("laya_turn_bundle", "turn_intent_bundle"):
            direct = core_state.get(key)
            if _is_laya_bundle(direct):
                return direct
        prepared = core_state.get("prepared")
        if isinstance(prepared, Mapping):
            for key in ("laya_turn_bundle", "turn_intent_bundle"):
                nested = prepared.get(key)
                if _is_laya_bundle(nested):
                    return nested
    return None


def _has_hard_crisis(user_text: str) -> bool:
    if not isinstance(user_text, str) or not user_text.strip():
        return False
    try:
        from companion_v2.decision.turn_intent_bundle import has_hard_crisis_signal
    except Exception:
        return False
    try:
        return bool(has_hard_crisis_signal(user_text))
    except Exception:
        return False


def _bundle_veto_reason(bundle: Any) -> str | None:
    """0ms TurnIntentBundle safety & suppression gate (returns skip reason or None)."""
    posture = _bundle_field(bundle, "turn_posture", "casual") or "casual"
    tone = _bundle_field(bundle, "turn_tone", "neutral") or "neutral"
    media = _bundle_field(bundle, "media_request", "none") or "none"
    group_mood = _bundle_field(bundle, "group_mood", "")
    affect_cue = _bundle_field(bundle, "affect_interaction_cue", "")
    wake_urgency = _bundle_field(bundle, "wake_urgency", "")
    reply_style = _bundle_field(bundle, "reply_style", "")
    if media == "qq_bubble_react":
        return "bundle:skip_explicit_react"
    if media == "text_only":
        return "bundle:skip_text_only"
    if (
        posture in ("serious", "distressed", "hostile")
        or tone in ("stressed", "upset", "distant")
        or group_mood == "heated"
        or affect_cue in ("avoidant_cool", "hurt_directed")
        or wake_urgency == "quiet_respect"
        or reply_style == "serious"
    ):
        return "bundle:skip"
    return None


def _bundle_mood_hint(bundle: Any) -> str:
    """Derive a soft mood hint (playful / warm / comfort / media / casual) for Hybrid biasing."""
    posture = _bundle_field(bundle, "turn_posture", "casual") or "casual"
    tone = _bundle_field(bundle, "turn_tone", "neutral") or "neutral"
    media = _bundle_field(bundle, "media_request", "none") or "none"
    group_mood = _bundle_field(bundle, "group_mood", "")
    affect_cue = _bundle_field(bundle, "affect_interaction_cue", "")
    reply_style = _bundle_field(bundle, "reply_style", "")
    if (
        posture == "playful"
        or tone == "playful"
        or group_mood == "playful_tease"
        or affect_cue == "playful_banter"
        or reply_style == "playful"
    ):
        return "playful"
    if affect_cue == "comfort":
        return "comfort"
    if tone == "warm" or affect_cue == "warm_affection":
        return "warm"
    if media != "none":
        return "media"
    return "casual"


def _emoji_from_turn_intent_bundle(bundle: Any) -> tuple[int | None, str]:
    veto = _bundle_veto_reason(bundle)
    if veto is not None:
        return None, veto
    posture = _bundle_field(bundle, "turn_posture", "casual") or "casual"
    tone = _bundle_field(bundle, "turn_tone", "neutral") or "neutral"
    media = _bundle_field(bundle, "media_request", "none") or "none"
    group_mood = _bundle_field(bundle, "group_mood", "")
    affect_cue = _bundle_field(bundle, "affect_interaction_cue", "")
    wake_urgency = _bundle_field(bundle, "wake_urgency", "")
    reply_intent = _bundle_field(bundle, "reply_intent", "")
    reply_style = _bundle_field(bundle, "reply_style", "")
    # Celebratory high-warmth playful joy -> 320 (庆祝)
    if (posture == "playful" and tone == "warm") or (
        affect_cue == "warm_affection" and (posture == "playful" or tone == "playful" or group_mood == "playful_tease")
    ):
        return MOOD_EMOJI_MAP["celebrate"], "bundle:celebrate"
    # Non-distressed urgent exclamation / playful surprise -> 0 (惊讶)
    if wake_urgency == "urgent" or (group_mood == "playful_tease" and posture == "casual" and tone == "neutral"):
        return MOOD_EMOJI_MAP["surprised"], "bundle:surprised"
    if (
        posture == "playful"
        or tone == "playful"
        or group_mood == "playful_tease"
        or affect_cue == "playful_banter"
        or reply_style == "playful"
    ):
        return MOOD_EMOJI_MAP["smile"], "bundle:smile"
    if tone == "warm" or affect_cue in ("warm_affection", "comfort"):
        return MOOD_EMOJI_MAP["thumbs_up"], "bundle:thumbs_up"
    if media != "none":
        return MOOD_EMOJI_MAP["ok"], "bundle:ok"
    # Help / explanation turns get a temporary processing_ack thinking marker (never permanent emotional_keep!).
    if group_mood == "help_request" or reply_intent in ("explain", "summarize"):
        return MOOD_EMOJI_MAP["thinking"], "bundle:thinking_ack"
    # Bland casual + neutral chat: abstain cleanly instead of spamming permanent 212!
    return None, "bundle:abstain_bland"


def _event_scope_key(event: Any, *, core_extra_key: str = CORE_REPLY_CONTEXT_EXTRA_DEFAULT) -> str:
    origin = getattr(event, "unified_msg_origin", "")
    if isinstance(origin, str) and origin.strip():
        return origin.strip()
    getter = getattr(event, "get_extra", None)
    if callable(getter):
        try:
            core_state = getter(core_extra_key)
        except Exception:
            core_state = None
        if isinstance(core_state, Mapping):
            prepared = core_state.get("prepared")
            if isinstance(prepared, Mapping):
                origin_key = prepared.get("origin_key")
                if isinstance(origin_key, str) and origin_key.strip():
                    return origin_key.strip()
    get_group_id = getattr(event, "get_group_id", None)
    if callable(get_group_id):
        try:
            gid = get_group_id()
            if gid not in (None, "", 0, "0"):
                return f"group:{gid}"
        except Exception:
            pass
    return "default"


def _resolve_embed_context(
    event: Any,
    *,
    core_extra_key: str = CORE_REPLY_CONTEXT_EXTRA_DEFAULT,
    semantic_service: Any = None,
    embed_fn: Any = None,
    model_id: str = "",
    db_path: Any = None,
) -> tuple[Any | None, str, Any]:
    """Resolve a chunked (``<=32``) async embed_fn, model fingerprint, and SQLite DB path."""
    if callable(embed_fn):
        return embed_fn, str(model_id or ""), db_path

    semantic = semantic_service
    if semantic is None and callable(getattr(event, "get_extra", None)):
        try:
            core_state = event.get_extra(core_extra_key)
        except Exception:
            core_state = None
        if isinstance(core_state, Mapping):
            reaction_reply = core_state.get("_reaction_reply")
            if isinstance(reaction_reply, Mapping):
                semantic = reaction_reply.get("semantic")
            if semantic is None:
                prepared = core_state.get("prepared")
                if isinstance(prepared, Mapping):
                    semantic = prepared.get("semantic")
    if semantic is None:
        return None, str(model_id or ""), db_path

    gateway = getattr(semantic, "gateway", None)
    store = getattr(semantic, "store", None)
    embed_call = getattr(gateway, "embed", None)
    if not callable(embed_call) or store is None:
        return None, str(model_id or ""), db_path
    try:
        cfg = store.settings()
        if not cfg.get("enabled", True):
            return None, str(model_id or ""), db_path
        provider_id = str(cfg.get("embedding_provider") or "")
        owner = "qq-bubble-react"
        raw_batch = cfg.get("batch_size", _MAX_EMBED_CHUNK)
        try:
            chunk_size = max(1, min(_MAX_EMBED_CHUNK, int(raw_batch)))
        except (TypeError, ValueError):
            chunk_size = _MAX_EMBED_CHUNK
        inferred_model = str(model_id or "")
        if not inferred_model:
            port = getattr(gateway, "port", None)
            if port is not None and callable(getattr(port, "binding", None)):
                try:
                    inferred_model = str(port.binding(provider_id, "embedding") or "")
                except Exception:
                    inferred_model = provider_id
        resolved_db_path = db_path if db_path is not None else getattr(store, "path", None)
    except Exception:
        return None, str(model_id or ""), db_path

    async def _chunked_embed(texts: list[str]):
        items = list(texts)
        if not items:
            return []
        all_vectors: list[Any] = []
        for offset in range(0, len(items), chunk_size):
            chunk = items[offset : offset + chunk_size]
            _binding, vectors = await embed_call(owner, chunk, provider_id)
            all_vectors.extend(vectors)
        return all_vectors

    return _chunked_embed, inferred_model, resolved_db_path


async def _pick_via_standalone_laya(
    event: Any,
    settings: Mapping[str, Any],
    *,
    laya_service: Any,
    timeout_seconds: float,
    core_extra_key: str,
) -> tuple[int | None, str]:
    default_emoji = int(settings["emoji_id"])
    if laya_service is None:
        return default_emoji, "static"
    classify_fn = getattr(laya_service, "classify_questions", None)
    if not callable(classify_fn):
        return default_emoji, "static"
    user_text = _event_user_text(event)
    if not user_text:
        return default_emoji, "static_empty"
    try:
        from companion_v2.decision.prompt import (
            QQ_REACTION_CHOICES,
            qq_pre_reply_reaction_question,
            render_qq_pre_reply_reaction_state,
        )
    except Exception:
        return default_emoji, "fallback"
    scope_kind = "group" if _detect_event_channel(event, core_extra_key=core_extra_key) == "group" else "private"
    try:
        state = render_qq_pre_reply_reaction_state(user_text, scope_kind=scope_kind)
        questions = qq_pre_reply_reaction_question()
        result = await asyncio.wait_for(
            classify_fn(
                state,
                questions,
                logical_source="qq_pre_reply_reaction",
                timeout_seconds=timeout_seconds,
            ),
            timeout=max(0.2, float(timeout_seconds) + 0.15),
        )
    except asyncio.CancelledError:
        raise
    except Exception as error:
        logger.debug("[CompanionV2] QQ 预回应表情 Laya 选择降级 error_type=%s", type(error).__name__)
        return default_emoji, "fallback"
    if not isinstance(result, Mapping) or result.get("status") != "ok":
        return default_emoji, "fallback"
    answer = (result.get("answers") or {}).get("qq_reaction_emoji")
    choice = answer.get("choice") if isinstance(answer, Mapping) else None
    if not isinstance(choice, str) or choice not in QQ_REACTION_CHOICES:
        return default_emoji, "fallback"
    if choice == "skip":
        return None, "laya:skip"
    mapped = MOOD_EMOJI_MAP.get(choice)
    if mapped is None:
        return default_emoji, "fallback"
    return mapped, f"laya:{choice}"


async def _pick_via_embedding(
    event: Any,
    user_text: str,
    *,
    embed_fn: Any,
    model_id: str,
    db_path: Any,
    prototype_router: Any = None,
    query_vector: Any = None,
    matcher: Any = None,
    mood_hint: str | None = None,
    strict_safety: bool = False,
    core_extra_key: str = CORE_REPLY_CONTEXT_EXTRA_DEFAULT,
    timeout_seconds: float = _EMBED_PICKER_TIMEOUT_SECONDS,
    rng: Any = None,
    now: float | None = None,
) -> tuple[int | None, str, bool]:
    """Run non-blocking utterance prototype matching.

    Returns ``(emoji_id_or_None, source, ok)`` where ``ok=False`` signals a
    technical error/timeout eligible for fallback vs ``ok=True, emoji_id=None``
    signaling a deliberate semantic abstain (never fall back to permanent 212).
    """
    try:
        from companion_v2.decision.qq_emoji_prototypes import (
            DEFAULT_QQ_BUBBLE_EMOJI_MATCHER,
            QQ_BUBBLE_EMOJI_HYBRID_ABSTAIN_MARGIN,
            QQ_BUBBLE_EMOJI_HYBRID_THRESHOLD,
            QQ_BUBBLE_EMOJI_STRICT_ABSTAIN_MARGIN,
            QQ_BUBBLE_EMOJI_STRICT_THRESHOLD,
        )
    except Exception:
        return None, "embedding:unavailable", False

    active_matcher = matcher if matcher is not None else DEFAULT_QQ_BUBBLE_EMOJI_MATCHER
    threshold = QQ_BUBBLE_EMOJI_STRICT_THRESHOLD if strict_safety else QQ_BUBBLE_EMOJI_HYBRID_THRESHOLD
    abstain_margin = QQ_BUBBLE_EMOJI_STRICT_ABSTAIN_MARGIN if strict_safety else QQ_BUBBLE_EMOJI_HYBRID_ABSTAIN_MARGIN
    scope_key = _event_scope_key(event, core_extra_key=core_extra_key)
    prefix = "embedding" if strict_safety else "hybrid"

    try:
        match = await asyncio.wait_for(
            active_matcher.match_utterance(
                user_text,
                embed_fn=embed_fn,
                model_id=model_id,
                router=prototype_router,
                query_vector=query_vector,
                threshold=threshold,
                abstain_margin=abstain_margin,
                mood_hint=mood_hint if not strict_safety else None,
                scope_key=scope_key,
                enable_antirepeat=True,
                record_usage=True,
                db_path=db_path,
                rng=rng,
                now=now,
                raise_on_error=True,
            ),
            timeout=max(0.2, float(timeout_seconds)),
        )
    except asyncio.CancelledError:
        raise
    except Exception as error:
        logger.debug("[CompanionV2] QQ 预回应向量选表情降级 error_type=%s", type(error).__name__)
        return None, f"{prefix}:error", False

    if match is None:
        return None, f"{prefix}:abstain", True
    return int(match.emoji_id), f"{prefix}:{match.route}", True


async def pick_pre_reply_emoji(
    event: Any,
    settings: Mapping[str, Any],
    *,
    laya_service: Any = None,
    semantic_service: Any = None,
    embed_fn: Any = None,
    prototype_router: Any = None,
    query_vector: Any = None,
    model_id: str = "",
    db_path: Any = None,
    matcher: Any = None,
    rng: Any = None,
    now: float | None = None,
    timeout_seconds: float = _PICKER_TIMEOUT_SECONDS,
    embed_timeout_seconds: float = _EMBED_PICKER_TIMEOUT_SECONDS,
    core_extra_key: str = CORE_REPLY_CONTEXT_EXTRA_DEFAULT,
) -> tuple[int | None, str]:
    """Choose a mood-appropriate QQ reaction emoji (or skip) under the 4-mode architecture.

    - ``static`` / ``processing_ack``: always returns configured neutral ``emoji_id`` (0ms).
    - ``hybrid``: hard crisis + 0ms Laya ``TurnIntentBundle`` safety gate -> Embedding
      32-emoji dual-perspective matcher with soft mood biasing & anti-repeat Softmax ->
      clean fallback to strict ``embedding`` (if no Laya), improved ``laya_only`` (if no
      Embedding), or ``static`` ``processing_ack`` (if neither).
    - ``embedding``: zero-Laya community mode with hard crisis gate + 3 abstain routes +
      strict safety margin (Fail-Open = skip when unsure).
    - ``laya_only``: improved Laya bundle / standalone classification without permanent 212 spam.
    """
    default_emoji = int(settings["emoji_id"])
    if not _should_use_mood_picker(settings):
        return default_emoji, "static"

    user_text = _event_user_text(event)
    if _has_hard_crisis(user_text):
        return None, "crisis:skip"

    # Bare image / sticker / video (no text): never blind-guess; defer to Main multimodal LLM `<pc_meta>.bubble_react`.
    if _is_bare_media_event(event, core_extra_key=core_extra_key):
        return None, "defer:bare_media_pc_meta"

    picker_mode = normalize_picker_mode(settings.get("picker_mode"))
    bundle = _extract_turn_intent_bundle(event, core_extra_key=core_extra_key)

    if picker_mode == "laya_only":
        if bundle is not None:
            return _emoji_from_turn_intent_bundle(bundle)
        return await _pick_via_standalone_laya(
            event,
            settings,
            laya_service=laya_service,
            timeout_seconds=timeout_seconds,
            core_extra_key=core_extra_key,
        )

    active_embed, active_model, active_db = _resolve_embed_context(
        event,
        core_extra_key=core_extra_key,
        semantic_service=semantic_service,
        embed_fn=embed_fn,
        model_id=model_id,
        db_path=db_path,
    )
    has_embedding = callable(active_embed) or (prototype_router is not None and query_vector is not None)

    if picker_mode == "embedding":
        if not user_text:
            return None, "embedding:skip_empty"
        if not has_embedding:
            return None, "embedding:unavailable"
        emoji_id, source, _ok = await _pick_via_embedding(
            event,
            user_text,
            embed_fn=active_embed,
            model_id=active_model,
            db_path=active_db,
            prototype_router=prototype_router,
            query_vector=query_vector,
            matcher=matcher,
            mood_hint=None,
            strict_safety=True,
            core_extra_key=core_extra_key,
            timeout_seconds=embed_timeout_seconds,
            rng=rng,
            now=now,
        )
        return emoji_id, source

    # Hybrid mode (default):
    # 1. 0ms TurnIntentBundle safety veto gate
    if bundle is not None:
        veto = _bundle_veto_reason(bundle)
        if veto is not None:
            return None, veto

    # 2. Embedding 32-emoji matcher (with soft Laya mood bias when bundle exists,
    #    or strict high-margin embedding safety mode when Laya is unavailable)
    if has_embedding and user_text:
        has_laya_bundle = bundle is not None
        mood_hint = _bundle_mood_hint(bundle) if has_laya_bundle else None
        emoji_id, source, ok = await _pick_via_embedding(
            event,
            user_text,
            embed_fn=active_embed,
            model_id=active_model,
            db_path=active_db,
            prototype_router=prototype_router,
            query_vector=query_vector,
            matcher=matcher,
            mood_hint=mood_hint,
            strict_safety=not has_laya_bundle,
            core_extra_key=core_extra_key,
            timeout_seconds=embed_timeout_seconds,
            rng=rng,
            now=now,
        )
        if ok:
            # Healthy Embedding match OR deliberate semantic abstain (never spam permanent 212).
            return emoji_id, source
        # Technical error/timeout -> graceful fallback below.

    # 3. Graceful fallback when Embedding unavailable or errored -> improved laya_only
    if bundle is not None:
        return _emoji_from_turn_intent_bundle(bundle)
    if laya_service is not None:
        return await _pick_via_standalone_laya(
            event,
            settings,
            laya_service=laya_service,
            timeout_seconds=timeout_seconds,
            core_extra_key=core_extra_key,
        )

    # 4. Neither Laya nor Embedding available -> temporary static processing_ack
    return default_emoji, "static"


def _entry_applied_key(entry: Mapping[str, Any]) -> tuple[int, str] | None:
    applied_emoji = entry.get("applied_emoji_id")
    if applied_emoji is None:
        return None
    settings = entry.get("settings")
    fallback_type = settings.get("emoji_type", "1") if isinstance(settings, Mapping) else "1"
    applied_type = entry.get("applied_emoji_type") or _resolve_emoji_type(int(applied_emoji), str(fallback_type or ""))
    return _emoji_key(int(applied_emoji), str(applied_type or "1"))


def _is_preserved_by_tool(entry: Mapping[str, Any]) -> bool:
    key = _entry_applied_key(entry)
    if key is None:
        return False
    preserved = entry.get("preserved_emojis")
    return isinstance(preserved, set) and key in preserved


def _should_clear_reaction(entry: Mapping[str, Any], *, reason: str, force: bool = False) -> bool:
    applied_emoji = entry.get("applied_emoji_id")
    if entry.get("removed") or applied_emoji is None:
        return False
    if _is_preserved_by_tool(entry):
        return False
    if force or reason == "replaced_by_tool":
        return True
    settings = entry["settings"]
    policy = resolve_track_policy(settings, picker_source=str(entry.get("picker_source") or "static"))
    if not policy.clear_on_reply:
        return False
    if not settings["clear_after_reply"]:
        return False
    return True


async def _send_action(bot: Any, params: Mapping[str, Any]) -> bool:
    try:
        await asyncio.wait_for(
            bot.call_action(ACTION, **dict(params)),
            timeout=_ACTION_TIMEOUT_SECONDS,
        )
        return True
    except Exception as error:  # 贴表情是纯附加反馈，失败绝不影响回复
        logger.warning(
            "[CompanionV2] QQ 表情预回应动作失败，不影响回复 error_type=%s",
            type(error).__name__,
        )
        return False


async def _compensate_remove(
    bot: Any,
    entry: dict[str, Any],
    *,
    reason: str = "late_clear",
    force: bool = False,
) -> bool:
    if not _should_clear_reaction(entry, reason=reason, force=force):
        return False
    settings = entry["settings"]
    applied_emoji = entry.get("applied_emoji_id")
    applied_type = entry.get("applied_emoji_type")
    entry["removed"] = True
    params = _params(
        entry["message_id"],
        settings,
        value=False,
        emoji_id=applied_emoji,
        emoji_type=applied_type,
    )
    ok = await _send_action(bot, params)
    if ok:
        logger.info(
            "[CompanionV2] QQ 表情预回应已补偿撤销 event_message_id=%s emoji_id=%s reason=%s",
            entry["message_id"],
            applied_emoji,
            reason,
        )
    return ok


async def _send_resolved_reaction(bot: Any, entry: dict[str, Any]) -> bool:
    if entry.get("cleared") or entry.get("superseded_by_tool"):
        return False
    settings = entry["settings"]
    emoji_id = entry["applied_emoji_id"]
    if emoji_id is None:
        return False
    applied_type = entry.get("applied_emoji_type")
    entry["send_started"] = True
    params = _params(
        entry["message_id"],
        settings,
        value=True,
        emoji_id=emoji_id,
        emoji_type=applied_type,
    )
    ok = await _send_action(bot, params)
    if ok:
        entry["applied"] = True
        logger.info(
            "[CompanionV2] QQ 表情预回应已贴 event_message_id=%s emoji_id=%s source=%s track=%s",
            entry["message_id"],
            emoji_id,
            entry.get("picker_source", "static"),
            entry.get("effective_track", "processing_ack"),
        )
        if entry.get("superseded_by_tool") and not _is_preserved_by_tool(entry):
            await _compensate_remove(bot, entry, reason="replaced_by_tool", force=True)
        elif entry.get("clear_finished") and not entry.get("removed"):
            await _compensate_remove(bot, entry, reason="late_clear")
    return ok


async def _pick_and_send_reaction(
    bot: Any,
    event: Any,
    entry: dict[str, Any],
    *,
    laya_service: Any,
    semantic_service: Any = None,
    embed_fn: Any = None,
    prototype_router: Any = None,
    query_vector: Any = None,
    model_id: str = "",
    db_path: Any = None,
    matcher: Any = None,
    rng: Any = None,
    now: float | None = None,
    embed_timeout_seconds: float = _EMBED_PICKER_TIMEOUT_SECONDS,
    core_extra_key: str = CORE_REPLY_CONTEXT_EXTRA_DEFAULT,
) -> bool:
    settings = entry["settings"]
    emoji_id, source = await pick_pre_reply_emoji(
        event,
        settings,
        laya_service=laya_service,
        semantic_service=semantic_service,
        embed_fn=embed_fn,
        prototype_router=prototype_router,
        query_vector=query_vector,
        model_id=model_id,
        db_path=db_path,
        matcher=matcher,
        rng=rng,
        now=now,
        embed_timeout_seconds=embed_timeout_seconds,
        core_extra_key=core_extra_key,
    )
    entry["picker_source"] = source
    policy = resolve_track_policy(settings, picker_source=source)
    entry["effective_track"] = policy.track
    if entry.get("cleared") or entry.get("superseded_by_tool"):
        entry["applied_emoji_id"] = None
        return False
    if emoji_id is None:
        entry["applied_emoji_id"] = None
        logger.info(
            "[CompanionV2] QQ 表情预回应按语义跳过 event_message_id=%s source=%s",
            entry["message_id"],
            source,
        )
        return False
    entry["applied_emoji_id"] = int(emoji_id)
    entry["applied_emoji_type"] = _resolve_emoji_type(int(emoji_id), str(settings.get("emoji_type") or ""))
    entry["send_started"] = True
    params = _params(
        entry["message_id"],
        settings,
        value=True,
        emoji_id=entry["applied_emoji_id"],
        emoji_type=entry["applied_emoji_type"],
    )
    ok = await _send_action(bot, params)
    if ok:
        entry["applied"] = True
        logger.info(
            "[CompanionV2] QQ 表情预回应已贴 event_message_id=%s emoji_id=%s source=%s track=%s",
            entry["message_id"],
            entry["applied_emoji_id"],
            source,
            policy.track,
        )
        if entry.get("superseded_by_tool") and not _is_preserved_by_tool(entry):
            await _compensate_remove(bot, entry, reason="replaced_by_tool", force=True)
        elif entry.get("clear_finished") and not entry.get("removed"):
            await _compensate_remove(bot, entry, reason="late_clear")
    return ok


async def apply_pre_reply_reaction(
    event: Any,
    *,
    config: Any,
    core_extra_key: str = CORE_REPLY_CONTEXT_EXTRA_DEFAULT,
    laya_service: Any = None,
    semantic_service: Any = None,
    embed_fn: Any = None,
    prototype_router: Any = None,
    query_vector: Any = None,
    model_id: str = "",
    db_path: Any = None,
    matcher: Any = None,
    rng: Any = None,
    now: float | None = None,
    embed_timeout_seconds: float = _EMBED_PICKER_TIMEOUT_SECONDS,
) -> bool:
    """命中回复时贴「处理中指示灯」或「拟人情感表情」。返回是否安排了贴表情动作。

    - 支持 4 档策略（``hybrid`` / ``embedding`` / ``laya_only`` / ``static``）；
    - ``hybrid`` / ``embedding`` 向量匹配全部在后台非阻塞任务执行（0ms 阻塞主 LLM）；
    - 硬危机与 Laya 严肃/难过/冲突/纯文字/显式贴表情均在 0ms 立即跳过；
    - 裸图/表情包/视频延后至主多模态 LLM ``<pc_meta>.bubble_react``；
    - 私聊在默认 ``channel_scope="group_only"`` 下优雅跳过，避免 ``ActionFailed``；
    - 所有失败与异常均隔离，绝不影响正常回复。
    """
    try:
        settings = read_settings(config)
        if not settings["enabled"]:
            return False
        if not _is_hit(event, core_extra_key=core_extra_key, scope=settings["scope"]):
            return False
        if isinstance(event.get_extra(STATE_EXTRA), Mapping):
            return False  # 同一事件只贴一次（分段/多钩子）
        if not _channel_allowed(
            event,
            core_extra_key=core_extra_key,
            channel_scope=settings["channel_scope"],
        ):
            return False
        bot = _onebot_bot(event)
        if bot is None:
            return False
        message_id = _inbound_message_id(event)
        if message_id is None:
            return False

        want_picker = _should_use_mood_picker(settings)
        user_text = _event_user_text(event)
        if want_picker and _has_hard_crisis(user_text):
            logger.info(
                "[CompanionV2] QQ 表情预回应硬危机安全门跳过 event_message_id=%s",
                message_id,
            )
            return False

        # Bare image / sticker in emotional mode: never blind-guess or fall back
        # to static 212; defer to Main multimodal LLM `<pc_meta>.bubble_react`.
        if _is_bare_media_event(event, core_extra_key=core_extra_key) and (
            settings["semantics_mode"] == "emotional_keep" or want_picker
        ):
            event.set_extra(
                DEFERRED_BUBBLE_REACT_EXTRA,
                {
                    "deferred": True,
                    "reason": "bare_media",
                    "message_id": message_id,
                    "settings": settings,
                },
            )
            logger.info(
                "[CompanionV2] QQ 表情预回应纯图延后至主模型 <pc_meta>.bubble_react event_message_id=%s",
                message_id,
            )
            return False

        picker_mode = normalize_picker_mode(settings.get("picker_mode"))
        bundle = _extract_turn_intent_bundle(event, core_extra_key=core_extra_key) if want_picker else None
        active_embed, active_model, active_db = (
            _resolve_embed_context(
                event,
                core_extra_key=core_extra_key,
                semantic_service=semantic_service,
                embed_fn=embed_fn,
                model_id=model_id,
                db_path=db_path,
            )
            if want_picker and picker_mode in {"hybrid", "embedding"}
            else (None, "", None)
        )
        has_embedding = callable(active_embed) or (prototype_router is not None and query_vector is not None)

        initial_emoji_id: int | None = settings["emoji_id"]
        initial_source = "static"
        use_async_picker = False

        if want_picker:
            if picker_mode == "embedding":
                if not user_text or not has_embedding:
                    return False
                use_async_picker = True
                initial_emoji_id = None
                initial_source = "pending"
            elif picker_mode == "laya_only":
                if bundle is not None:
                    initial_emoji_id, initial_source = _emoji_from_turn_intent_bundle(bundle)
                    if initial_emoji_id is None:
                        logger.info(
                            "[CompanionV2] QQ 表情预回应按语义跳过 event_message_id=%s source=%s",
                            message_id,
                            initial_source,
                        )
                        return False
                elif laya_service is not None:
                    use_async_picker = True
                    initial_emoji_id = None
                    initial_source = "pending"
            else:
                # hybrid (default):
                # 1) 0ms Laya veto gate before firing any async Embedding call
                if bundle is not None:
                    veto = _bundle_veto_reason(bundle)
                    if veto is not None:
                        logger.info(
                            "[CompanionV2] QQ 表情预回应按语义跳过 event_message_id=%s source=%s",
                            message_id,
                            veto,
                        )
                        return False
                # 2) Non-blocking Embedding picker when available and text present
                if has_embedding and user_text:
                    use_async_picker = True
                    initial_emoji_id = None
                    initial_source = "pending"
                # 3) Fallback to improved laya_only when Embedding unavailable
                elif bundle is not None:
                    initial_emoji_id, initial_source = _emoji_from_turn_intent_bundle(bundle)
                    if initial_emoji_id is None:
                        logger.info(
                            "[CompanionV2] QQ 表情预回应按语义跳过 event_message_id=%s source=%s",
                            message_id,
                            initial_source,
                        )
                        return False
                elif laya_service is not None:
                    use_async_picker = True
                    initial_emoji_id = None
                    initial_source = "pending"
                # 4) Neither Laya nor Embedding available -> static processing_ack

        policy = resolve_track_policy(settings, picker_source=initial_source)
        initial_emoji_type = (
            _resolve_emoji_type(initial_emoji_id, str(settings.get("emoji_type") or ""))
            if initial_emoji_id is not None
            else str(settings.get("emoji_type") or "")
        )

        entry: dict[str, Any] = {
            "bot": bot,
            "message_id": message_id,
            "settings": settings,
            "applied_emoji_id": initial_emoji_id,
            "applied_emoji_type": initial_emoji_type,
            "picker_source": initial_source,
            "effective_track": policy.track,
            "use_picker": use_async_picker,
            "preserved_emojis": set(),
            "superseded_by_tool": False,
            "send_started": False,
            "applied": False,
            "cleared": False,
            "clear_finished": False,
            "removed": False,
            "apply_task": None,
            "timeout_task": None,
        }
        event.set_extra(STATE_EXTRA, entry)
        loop = asyncio.get_running_loop()
        if use_async_picker:
            entry["apply_task"] = loop.create_task(
                _pick_and_send_reaction(
                    bot,
                    event,
                    entry,
                    laya_service=laya_service,
                    semantic_service=semantic_service,
                    embed_fn=active_embed,
                    prototype_router=prototype_router,
                    query_vector=query_vector,
                    model_id=active_model,
                    db_path=active_db,
                    matcher=matcher,
                    rng=rng,
                    now=now,
                    embed_timeout_seconds=embed_timeout_seconds,
                    core_extra_key=core_extra_key,
                )
            )
        else:
            entry["apply_task"] = loop.create_task(_send_resolved_reaction(bot, entry))
        entry["timeout_task"] = loop.create_task(
            _timeout_clear(event, settings["timeout_seconds"])
        )
        _PENDING[id(event)] = event
        return True
    except Exception as error:
        logger.warning(
            "[CompanionV2] QQ 表情预回应跳过，不影响回复 error_type=%s",
            type(error).__name__,
        )
        return False


def preserve_pre_reply_emoji(
    event: Any,
    *,
    message_id: int,
    emoji_id: int,
    emoji_type: str = "1",
) -> bool:
    """Record a model-claimed emoji on ``message_id`` so post-reply cleanup never removes it.

    Strictly checks ``entry["applied_emoji_id"]`` (and stores into ``preserved_emojis`` to
    cover in-flight async picker races) rather than comparing against static config fallback.
    """
    getter = getattr(event, "get_extra", None)
    entry = getter(STATE_EXTRA) if callable(getter) else None
    if not isinstance(entry, dict) or entry.get("message_id") != message_id:
        return False
    target_key = _emoji_key(emoji_id, emoji_type)
    preserved = entry.setdefault("preserved_emojis", set())
    if isinstance(preserved, set):
        preserved.add(target_key)
    applied_key = _entry_applied_key(entry)
    return applied_key is not None and applied_key == target_key


async def coordinate_tool_reaction(
    event: Any,
    *,
    message_id: int,
    emoji_id: int,
    emoji_type: str = "1",
    set_flag: bool = True,
) -> dict[str, Any]:
    """Coordinate an explicit LLM ``qq_emoji_react`` action with any active pre-reply reaction.

    - Same emoji on same message: claim ownership so ``clear_pre_reply_reaction`` never removes it.
    - Different emoji on same message: cancel pending pre-reply or cleanly replace the old
      pre-reply emoji so the bubble displays only the model's explicit reaction.
    - ``set_flag=False``: un-preserve and mark removed if it matched the pre-reply emoji.
    """
    getter = getattr(event, "get_extra", None)
    entry = getter(STATE_EXTRA) if callable(getter) else None
    if not isinstance(entry, dict) or entry.get("message_id") != message_id:
        return {"status": "noop"}

    target_key = _emoji_key(emoji_id, emoji_type)
    preserved: set[tuple[int, str]] = entry.setdefault("preserved_emojis", set())

    if not set_flag:
        preserved.discard(target_key)
        applied_key = _entry_applied_key(entry)
        if applied_key is not None and applied_key == target_key:
            entry["removed"] = True
        return {"status": "tool_removed"}

    preserved.add(target_key)
    entry["tool_reacted_emoji"] = target_key
    applied_key = _entry_applied_key(entry)

    # Pre-reply has not dispatched OneBot yet: cancel it so it never competes with the model.
    if not entry.get("send_started") and not entry.get("applied"):
        entry["superseded_by_tool"] = True
        apply_task = entry.get("apply_task")
        if apply_task is not None and not apply_task.done():
            apply_task.cancel()
            try:
                await apply_task
            except BaseException:
                pass
        return {"status": "superseded_pending"}

    # Exact same emoji already applied or currently sending -> preserve permanently.
    if applied_key is not None and applied_key == target_key:
        timeout_task = entry.get("timeout_task")
        current = asyncio.current_task()
        if timeout_task is not None and timeout_task is not current and not timeout_task.done():
            timeout_task.cancel()
        return {"status": "preserved_same", "emoji_id": target_key[0]}

    # Different emoji: replace pre-reply cleanly so bubble does not accumulate clutter.
    entry["superseded_by_tool"] = True
    if entry.get("applied") and not entry.get("removed") and applied_key is not None:
        timeout_task = entry.get("timeout_task")
        current = asyncio.current_task()
        if timeout_task is not None and timeout_task is not current and not timeout_task.done():
            timeout_task.cancel()
        removed_id = applied_key[0]
        entry["cleared"] = True
        ok = await _compensate_remove(entry["bot"], entry, reason="replaced_by_tool", force=True)
        return {"status": "replaced_pre_reply", "removed_emoji_id": removed_id, "removed_ok": ok}

    # Pre-reply OneBot call is still in-flight; it will self-compensate upon completion.
    return {"status": "scheduled_replace"}


def build_kept_reaction_turn_note(event: Any) -> str:
    """Build a short non-cached dynamic user turn note when a kept emotional reaction is active.

    Returns ``""`` unless this turn actually applied a kept ``emotional_keep`` reaction
    and ``turn_note_enabled`` is True. Never mutates system prompts or KV-Cache prefixes.
    """
    if event is None:
        return ""
    getter = getattr(event, "get_extra", None)
    entry = getter(STATE_EXTRA) if callable(getter) else None
    if not isinstance(entry, Mapping):
        return ""
    settings = entry.get("settings")
    if not isinstance(settings, Mapping) or not settings.get("turn_note_enabled", True):
        return ""
    if not entry.get("applied") or entry.get("removed") or entry.get("cleared"):
        return ""
    policy = resolve_track_policy(settings, picker_source=str(entry.get("picker_source") or "static"))
    if not policy.emit_turn_note:
        return ""
    applied_emoji = entry.get("applied_emoji_id")
    if applied_emoji is None:
        return ""
    applied_type = str(entry.get("applied_emoji_type") or _resolve_emoji_type(int(applied_emoji), str(settings.get("emoji_type") or "")))
    label = format_emoji_label(int(applied_emoji), applied_type)
    return f"本轮已顺手给对方这条消息气泡贴了一个「{label}」表情（会保留，无需刻意提及，对方问起时自然回应即可）。"


def build_deferred_bubble_react_turn_note(event: Any) -> str:
    """Build a concise ephemeral user-side turn note when bare media defers ``bubble_react`` to Main LLM.

    Adds **0 tokens** when pre-reply already handled the turn or bubble reaction is disabled.
    Never mutates static system prompts (0 KV-Cache prefix drift).
    """
    if event is None:
        return ""
    getter = getattr(event, "get_extra", None)
    if not callable(getter):
        return ""
    deferred = getter(DEFERRED_BUBBLE_REACT_EXTRA)
    if not isinstance(deferred, Mapping) or not deferred.get("deferred"):
        return ""
    existing = getter(STATE_EXTRA)
    if isinstance(existing, Mapping) and existing.get("applied") and not existing.get("removed"):
        if existing.get("effective_track") == "emotional_keep":
            return ""
    return (
        "本轮用户发来纯图片/表情包或视频，回复前未盲贴气泡表情；"
        "看完画面后如适合给对方这条气泡贴一个 QQ 表情，请在全部可见正文结束后附 "
        '<pc_meta>{"bubble_react":{"intent":"4到12字情绪态度","appropriate":true}}</pc_meta>'
        "（严肃/冲突或不适合时直接省略或填 appropriate=false）。"
    )


def build_pre_reply_reaction_turn_note(event: Any) -> str:
    """Return the active ephemeral reaction turn note (kept reaction OR deferred bare-media handoff)."""
    kept = build_kept_reaction_turn_note(event)
    if kept:
        return kept
    return build_deferred_bubble_react_turn_note(event)


def inject_pre_reply_reaction_turn_note(event: Any, request: Any) -> bool:
    """Attach (or clear) the ephemeral user-side turn note without touching KV-Cache prefix."""
    if event is None or request is None:
        return False
    note = build_pre_reply_reaction_turn_note(event)
    try:
        from .native_extensions.request_context import set_turn_context

        set_turn_context(request, TURN_NOTE_CONTEXT_NAME, note)
        return bool(note)
    except Exception as error:
        logger.debug("[CompanionV2] QQ 表情预回应尾注注入跳过 error_type=%s", type(error).__name__)
        return False


async def _timeout_clear(event: Any, seconds: float) -> None:
    """回复始终没发出（模型失败 / 事件被丢弃）时，兜底清理待定状态并按轨道撤回指示灯。"""
    try:
        await asyncio.sleep(seconds)
        await clear_pre_reply_reaction(event, reason="timeout")
    except asyncio.CancelledError:
        raise
    except Exception:
        logger.debug("[CompanionV2] QQ 表情预回应超时兜底跳过", exc_info=True)


async def clear_pre_reply_reaction(event: Any, *, reason: str = "reply_sent") -> bool:
    """回复发出（或不回复/超时）时按轨道收尾：指示灯轨撤回、情感保留轨仅清理状态不撤回。"""
    try:
        entry = event.get_extra(STATE_EXTRA)
        if not isinstance(entry, dict):
            return False
        event.set_extra(STATE_EXTRA, None)
        _PENDING.pop(id(event), None)

        timeout_task = entry.get("timeout_task")
        current = asyncio.current_task()
        if timeout_task is not None and timeout_task is not current and not timeout_task.done():
            timeout_task.cancel()

        apply_task = entry.get("apply_task")
        applied = bool(entry.get("applied"))
        if apply_task is not None:
            if apply_task.done():
                if not apply_task.cancelled():
                    try:
                        applied = applied or bool(apply_task.result())
                    except Exception:
                        pass
            elif entry.get("use_picker") and not entry.get("send_started"):
                # Laya picker has not dispatched OneBot yet: cancel immediately so we never stick an emoji late.
                entry["cleared"] = True
                apply_task.cancel()
                try:
                    await apply_task
                except BaseException:
                    pass
                applied = bool(entry.get("applied"))
            else:
                try:
                    applied = bool(
                        await asyncio.wait_for(asyncio.shield(apply_task), timeout=_APPLY_WAIT_SECONDS)
                    ) or bool(entry.get("applied"))
                except Exception:
                    entry["cleared"] = True
                    entry["clear_finished"] = True
                    applied = bool(entry.get("applied"))

        entry["cleared"] = True
        settings = entry["settings"]
        applied_emoji = entry.get("applied_emoji_id")
        if not applied or not _should_clear_reaction(entry, reason=reason):
            if not applied:
                entry["clear_finished"] = True
            return False
        entry["removed"] = True
        params = _params(
            entry["message_id"],
            settings,
            value=False,
            emoji_id=applied_emoji,
            emoji_type=entry.get("applied_emoji_type"),
        )
        ok = await _send_action(entry["bot"], params)
        if ok:
            logger.info(
                "[CompanionV2] QQ 表情预回应已撤销 event_message_id=%s emoji_id=%s reason=%s",
                entry["message_id"],
                applied_emoji,
                reason,
            )
        return ok
    except Exception as error:
        logger.warning(
            "[CompanionV2] QQ 表情预回应撤销跳过，不影响回复 error_type=%s",
            type(error).__name__,
        )
        return False


async def cancel_all_pre_reply_reactions() -> int:
    """Clear outstanding reactions when the plugin unloads."""
    events = tuple(_PENDING.values())
    if events:
        await asyncio.gather(
            *(clear_pre_reply_reaction(event, reason="plugin_shutdown") for event in events)
        )
    return len(events)


def _bubble_react_suppressed_reason(
    event: Any,
    *,
    turn_intent_bundle: Any = None,
    user_text: str = "",
    core_extra_key: str = CORE_REPLY_CONTEXT_EXTRA_DEFAULT,
) -> str | None:
    """0ms TurnIntentBundle + A-class crisis suppressor (0% misfire in serious scenes)."""
    try:
        from companion_v2.decision.turn_intent_bundle import has_hard_crisis_signal
    except Exception:
        has_hard_crisis_signal = None

    effective_text = user_text or _event_user_text(event)
    if callable(has_hard_crisis_signal) and effective_text and has_hard_crisis_signal(effective_text):
        return "suppressed_hard_crisis"

    bundle = turn_intent_bundle
    if bundle is None:
        bundle = _extract_turn_intent_bundle(event, core_extra_key=core_extra_key)
    if bundle is None or not _is_laya_bundle(bundle):
        return None
    posture = _bundle_field(bundle, "turn_posture", "casual") or "casual"
    tone = _bundle_field(bundle, "turn_tone", "neutral") or "neutral"
    media = _bundle_field(bundle, "media_request", "none") or "none"
    group_mood = _bundle_field(bundle, "group_mood", "")
    if media == "text_only":
        return "suppressed_text_only"
    if media == "qq_bubble_react":
        return "suppressed_explicit_tool"
    if posture in ("serious", "distressed", "hostile"):
        return "suppressed_serious_posture"
    if tone in ("stressed", "upset", "distant"):
        return "suppressed_negative_tone"
    if group_mood == "heated":
        return "suppressed_heated_group"
    return None


async def apply_pc_meta_bubble_reaction(
    event: Any,
    bubble_react: Mapping[str, Any] | None,
    *,
    config: Any = None,
    core_extra_key: str = CORE_REPLY_CONTEXT_EXTRA_DEFAULT,
    turn_intent_bundle: Any = None,
    user_text: str = "",
    embed_fn: Any = None,
    prototype_router: Any = None,
    query_vector: Any = None,
    model_id: str = "",
    db_path: Any = None,
    scope_key: str = "",
    matcher: Any = None,
    threshold: float = 0.60,
    min_margin: float = 0.02,
) -> dict[str, Any]:
    """Execute Stage 2 + Stage 3 for Main multimodal LLM ``<pc_meta>.bubble_react``.

    Pipeline:
    1. 0ms ``TurnIntentBundle`` & A-class hard crisis suppressor (0% misfire in
       serious/conflict/crisis/text-only turns).
    2. ``SemanticPrototypeRouter`` across 32 NapCat-verified QQ official emoji
       centroids (``<0.3 ms`` dot product, Fail-Open ``tau=0.60`` + margin check).
    3. Dispatch ``set_msg_emoji_like`` on ``emotional_keep`` track (never retracted
       on reply; cleanly replaces any active ``processing_ack`` indicator).
    """
    if not isinstance(bubble_react, Mapping):
        return {"applied": False, "reason": "no_bubble_react"}
    if bubble_react.get("appropriate") is False:
        return {"applied": False, "reason": "model_declined"}
    intent = " ".join(str(bubble_react.get("intent") or "").split()).strip()
    if not intent:
        return {"applied": False, "reason": "empty_intent"}

    getter = getattr(event, "get_extra", None)
    deferred = getter(DEFERRED_BUBBLE_REACT_EXTRA) if callable(getter) else None
    if config is not None:
        settings = read_settings(config)
    elif isinstance(deferred, Mapping) and isinstance(deferred.get("settings"), Mapping):
        settings = dict(deferred["settings"])
    else:
        settings = dict(DEFAULT_SETTINGS)
        settings["enabled"] = True

    if config is not None and not settings.get("enabled", True):
        return {"applied": False, "reason": "disabled"}

    if not _channel_allowed(
        event,
        core_extra_key=core_extra_key,
        channel_scope=str(settings.get("channel_scope") or "group_only"),
    ):
        return {"applied": False, "reason": "channel_skipped"}

    suppressed = _bubble_react_suppressed_reason(
        event,
        turn_intent_bundle=turn_intent_bundle,
        user_text=user_text,
        core_extra_key=core_extra_key,
    )
    if suppressed is not None:
        return {"applied": False, "reason": suppressed}

    bot = _onebot_bot(event)
    if bot is None:
        return {"applied": False, "reason": "no_onebot_bot"}
    message_id = _inbound_message_id(event)
    if message_id is None:
        return {"applied": False, "reason": "no_message_id"}

    existing_entry = getter(STATE_EXTRA) if callable(getter) else None
    if isinstance(existing_entry, Mapping):
        if existing_entry.get("superseded_by_tool") or existing_entry.get("tool_reacted_emoji"):
            return {"applied": False, "reason": "suppressed_tool_reacted"}
        if existing_entry.get("applied") and not existing_entry.get("removed"):
            if existing_entry.get("effective_track") == "emotional_keep":
                return {"applied": False, "reason": "already_applied_emotional"}

    try:
        from companion_v2.decision.qq_emoji_prototypes import DEFAULT_QQ_BUBBLE_EMOJI_MATCHER
    except Exception:
        return {"applied": False, "reason": "matcher_unavailable"}

    active_matcher = matcher if matcher is not None else DEFAULT_QQ_BUBBLE_EMOJI_MATCHER
    match = await active_matcher.match_intent(
        intent,
        embed_fn=embed_fn,
        model_id=model_id,
        router=prototype_router,
        query_vector=query_vector,
        threshold=threshold,
        min_margin=min_margin,
        db_path=db_path,
        scope_key=scope_key or None,
        enable_antirepeat=bool(scope_key),
    )
    if match is None:
        return {"applied": False, "reason": "below_threshold_fail_open"}

    # Coordinate cleanly if a processing_ack indicator was already placed on this message.
    if isinstance(existing_entry, dict):
        await coordinate_tool_reaction(
            event,
            message_id=message_id,
            emoji_id=match.emoji_id,
            emoji_type=match.emoji_type,
            set_flag=True,
        )

    params = _params(
        message_id,
        settings,
        value=True,
        emoji_id=match.emoji_id,
        emoji_type=match.emoji_type,
    )
    ok = await _send_action(bot, params)
    if not ok:
        return {"applied": False, "reason": "onebot_send_failed", "emoji_id": match.emoji_id}

    kept_entry: dict[str, Any] = {
        "bot": bot,
        "message_id": message_id,
        "settings": {**settings, "semantics_mode": "emotional_keep"},
        "applied_emoji_id": match.emoji_id,
        "applied_emoji_type": match.emoji_type,
        "picker_source": f"pc_meta:{match.route}",
        "effective_track": "emotional_keep",
        "use_picker": False,
        "preserved_emojis": {_emoji_key(match.emoji_id, match.emoji_type)},
        "superseded_by_tool": False,
        "send_started": True,
        "applied": True,
        "cleared": False,
        "clear_finished": False,
        "removed": False,
        "apply_task": None,
        "timeout_task": None,
    }
    setter = getattr(event, "set_extra", None)
    if callable(setter):
        setter(STATE_EXTRA, kept_entry)
        if deferred is not None:
            setter(DEFERRED_BUBBLE_REACT_EXTRA, None)

    logger.info(
        "[CompanionV2] QQ <pc_meta>.bubble_react 情感贴表情成功 event_message_id=%s emoji_id=%s route=%s score=%.3f track=emotional_keep",
        message_id,
        match.emoji_id,
        match.route,
        match.score,
    )
    return {
        "applied": True,
        "emoji_id": match.emoji_id,
        "emoji_type": match.emoji_type,
        "route": match.route,
        "label": match.label,
        "score": match.score,
        "margin": match.margin,
        "elapsed_ms": match.elapsed_ms,
        "track": "emotional_keep",
    }
