# -*- coding: utf-8 -*-
"""OneBot v11 / QQ 消息气泡贴表情（set_msg_emoji_like）LLM 工具。

支持单条消息贴单个或多个**不同**表情（``emoji`` / ``emojis``），以及单次调用跨
同群最近最多 12 条已验证消息批量贴表情（``reactions``）。支持常用 QQ 原生表情
名/数字 ID（``emoji_type="1"``）与任意标准 Unicode Emoji（``emoji_type="2"``）。

边界约束：
- 仅在 OneBot / aiocqhttp 平台且存在 ``bot.call_action`` 时暴露，非 OneBot 平台完全隐藏；
- 默认仅在群聊启用（``allow_private=False``），避免多数 OneBot / NapCat 实现私聊不支持
  ``set_msg_emoji_like`` 触发 ``ActionFailed`` 告警；当适配器明确返回频道不支持错误时，
  记 ``INFO`` 日志、缓存频道不支持标记并返回结构化 ``unsupported_in_channel``，不再重试；
- 目标 ``message_id`` 严格校验属于当前消息、已验证引用或同群近期消息记录（支持负数，拒绝 0），也可通过 ``target_user_id`` 自动定位同群成员近期最新消息；
- 追踪粒度为 ``(message_id, emoji_id, emoji_type)``：同消息可贴多枚不同表情，重复贴完全相同表情
  或收到 QQ ``65002`` 时按幂等成功处理并给出清晰 ``status_summary``，彻底杜绝重复重试循环；
- 上限采用统一 ``0 = 不限制`` 语义（单轮/单消息/跨消息默认均为 ``0``），收到 QQ ``65001``
  （单消息表情位已满，约 20 枚）时立即提前收口同消息剩余项并汇总为紧凑的
  ``skipped_after_limit_count``，只要已有至少 1 枚成功即返回 ``ok=True``；
- 批量调用严格串行执行并插入自然点击抖动间隔（默认 220~450ms，长连贴 >=10 枚时温和退避），
  配合同群每分钟滑动窗口限频（默认 40/分，0 表示关闭限频）兼顾类真人体验与账号安全；
- 近期可贴表情消息 ID 白名单仅写入非缓存用户尾注（``extra_user_content_parts`` 临时片段），
  保持系统前缀 KV Cache 100% 稳定。
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict, deque
from collections.abc import Awaitable, Callable, Mapping
from copy import copy
from dataclasses import dataclass
import json
import logging
import random
import threading
import time
from typing import Any

try:  # 在 AstrBot 内使用原生 Tool 基类；纯 Python 离线测试退回轻量桩
    from astrbot.core.agent.tool import FunctionTool, ToolSet
    from .fast_toolset import build_fast_toolset, clone_json_value
except Exception:  # pragma: no cover - 仅在无 AstrBot 依赖的离线单元测试走这里
    class FunctionTool:  # type: ignore[no-redef]
        def __init__(self, *, name: str, description: str, parameters: dict[str, Any]):
            self.name = name
            self.description = description
            self.parameters = parameters

    class ToolSet:  # type: ignore[no-redef]
        def __init__(self, *, tools: list[Any]):
            self.tools = list(tools)

    def build_fast_toolset(tools: Any) -> ToolSet:  # type: ignore[no-redef]
        return ToolSet(tools=list(tools))

    def clone_json_value(value: Any) -> Any:  # type: ignore[no-redef]
        if type(value) is dict:
            return {k: clone_json_value(v) for k, v in value.items()}
        if type(value) is list:
            return [clone_json_value(item) for item in value]
        if type(value) is tuple:
            return tuple(clone_json_value(item) for item in value)
        return value

from companion_v2.execution.models import TaskError

from .core_reply import CORE_REPLY_CONTEXT_EXTRA, assert_core_reply_connection
from .qq_pre_reply_reaction import (
    ACTION as EMOJI_LIKE_ACTION,
    STATE_EXTRA as PRE_REPLY_REACTION_STATE_EXTRA,
    _detect_event_channel,
    _inbound_message_id,
    _onebot_bot,
    coordinate_tool_reaction,
)


try:  # 在 AstrBot 内用宿主 logger；离线试运行时退回标准 logging
    from astrbot.api import logger
except Exception:  # pragma: no cover - 仅在独立试运行时走这里
    logger = logging.getLogger(__name__)


TOOL_NAME = "qq_emoji_react"
REACT_STATE_EXTRA = "_companion_v2_qq_emoji_react_state"
_ACTION_TIMEOUT_SECONDS = 5.0
_MAX_SIGNED_INT64 = (1 << 63) - 1

# QQ / OneBot v11 set_msg_emoji_like protocol return codes.
QQ_RETCODE_EMOJI_LIMIT_REACHED = 65001
QQ_RETCODE_ALREADY_REACTED = 65002

# Configurable safety & anti-risk defaults (0 = unlimited for count/rate caps).
DEFAULT_MAX_PER_TURN = 0
MIN_MAX_PER_TURN = 0
MAX_MAX_PER_TURN = 200

DEFAULT_MAX_PER_MESSAGE = 0
MIN_MAX_PER_MESSAGE = 0
MAX_MAX_PER_MESSAGE = 50

DEFAULT_MAX_MESSAGES_PER_TURN = 0
MIN_MAX_MESSAGES_PER_TURN = 0
MAX_MAX_MESSAGES_PER_TURN = 20

DEFAULT_GROUP_RATE_LIMIT_PER_MIN = 40
MIN_GROUP_RATE_LIMIT_PER_MIN = 0
MAX_GROUP_RATE_LIMIT_PER_MIN = 240
GROUP_RATE_WINDOW_SECONDS = 60.0

DEFAULT_PACING_MIN_MS = 220
DEFAULT_PACING_MAX_MS = 450
MIN_PACING_MS = 0
MAX_PACING_MS = 2000
LONG_BURST_BACKOFF_THRESHOLD = 10

DEFAULT_JITTER_MIN_SECONDS = DEFAULT_PACING_MIN_MS / 1000.0
DEFAULT_JITTER_MAX_SECONDS = DEFAULT_PACING_MAX_MS / 1000.0

DEFAULT_ALLOW_PRIVATE = False
CHANNEL_UNSUPPORTED_TTL_SECONDS = 6 * 3600.0
CHANNEL_UNSUPPORTED_MAX_ENTRIES = 256

RECENT_GROUP_HISTORY_MAX = 96
RECENT_GROUP_EXPOSED_MAX = 24
RECENT_GROUP_PER_SENDER_MAX = 3
RECENT_GROUP_MAX_SENDERS_PER_GROUP = 64
RECENT_GROUP_MAX_GROUPS = 256
_RECENT_SNIPPET_MAX_CHARS = 24
_RECENT_NOTE_PREFIX = "[近期可贴表情消息ID]"

TOOL_DESCRIPTION = (
    "给当前 QQ 会话里的消息气泡贴（或取消）一个或多个 QQ/Unicode 表情回应（OneBot set_msg_emoji_like，与发送表情包图片不同）。"
    "随你此刻的情绪与聊天氛围自由决定：平淡或正经聊事时可以不贴，顺手应和贴 1 个、遇到热闹起哄或开心激动时一次连贴几个乃至贴满都很正常。"
    "可在 emoji 传单个，在 emojis 数组一次传入任意多个互不相同的表情（工具会串行自然逐个贴上直至 QQ 单条消息真实上限约 20 枚 65001 并优雅收口）；"
    "若想给某位群友最近发的消息贴表情但对方未引用具体消息，可直接传 target_user_id（对方 QQ 号）自动定位其同群近期最新气泡；"
    "也可通过 reactions 数组一次给多条同群近期消息分别贴表情。"
    "除内置常用 QQ 表情名与数字 ID 外，可直接传任意单个标准 Unicode Emoji（如 ❤️、💖、💗、✨、🔥、🎉、👍、😂、🌸、🌟）。"
    "同条消息不能重复贴完全相同的表情，想要多颗心时请组合不同表情（如 '爱心' + '比心' 或 '💖'）。"
    "若平台返回达上限（65001）、频道不支持、或暂未找到该成员近期可回应的消息气泡，请用角色自己的口吻自然回应，不要假装已贴上，也不要提及内部限制或重复重试。"
)

TOOL_INSTRUCTION = (
    "【QQ 消息贴表情】随当下情绪与聊天氛围自然使用 qq_emoji_react 给消息气泡贴表情："
    "平淡时可以不贴，投缘时随手贴 1 个，热闹、起哄、开心或对方求多贴时一次连贴几个乃至贴满都很正常"
    "（支持 emoji 单个、emojis 多枚不同表情、target_user_id 按成员自动定位近期最新消息、或 reactions 批量跨消息回应；"
    "除常用 QQ 表情名/数字 ID 外可直接传任意标准 Unicode Emoji 如 ❤️、💖、✨、🔥，直至 QQ 单条消息真实上限约 20 枚 65001 自动优雅收口）。"
    "省略 message_id 与 target_user_id 默认贴在当前触发消息上；给指定群友贴表情但对方没引用时可传 target_user_id，或使用本轮近期消息记录里的 message_id。"
    "收到成功、already_applied 或已达 QQ 单条消息上限（65001）的回执后不要重复调用，直接自然回复；"
    "若定位不到可回应的消息气泡或平台不支持，直接用角色口吻自然带过或请对方引用/再发一条，不要提及内部机制或工具限制。"
)

TOOL_PARAMETERS: dict[str, Any] = {
    "type": "object",
    "properties": {
        "emoji": {
            "type": "string",
            "description": (
                "可选（单表情写法）：表情名称、QQ 数字 emoji_id 或任意单个标准 Unicode Emoji"
                "（如：赞、点赞、爱心、比心、笑哭、微笑、可爱、思考、ok、打勾、庆祝、鼓掌、玫瑰、拥抱、狗头、星星眼，"
                "或数字 76/66/212，或 ❤️/💖/✨/🔥/🎉）。"
            ),
        },
        "emojis": {
            "type": "array",
            "items": {"type": "string"},
            "description": (
                "可选（同消息多表情写法）：给同一条目标消息贴多个互不相同的表情，"
                "例如 ['爱心', '比心', '💖']。"
            ),
        },
        "message_id": {
            "type": "string",
            "description": "可选：目标 OneBot 消息 ID（支持负数，须为当前消息、引用消息或同群近期消息）；省略时若传了 target_user_id 则自动定位该成员近期最新消息，否则默认当前消息。",
        },
        "target_user_id": {
            "type": "string",
            "description": "可选：目标群成员 QQ 号/用户 ID；未传 message_id 时自动定位该成员同群近期最新一条可回应的消息气泡。",
        },
        "reactions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "message_id": {
                        "type": "string",
                        "description": "可选：目标消息 ID（省略时可由 target_user_id 定位，或默认当前触发消息）。",
                    },
                    "target_user_id": {
                        "type": "string",
                        "description": "可选：目标群成员 QQ 号/用户 ID（省略 message_id 时自动定位该成员同群近期最新消息）。",
                    },
                    "emoji": {
                        "type": "string",
                        "description": "必填：表情名、QQ 数字 ID 或单个标准 Unicode Emoji。",
                    },
                    "set": {
                        "type": "boolean",
                        "description": "可选：true 贴表情（默认），false 取消。",
                    },
                },
                "required": ["emoji"],
                "additionalProperties": False,
            },
            "description": "可选（跨消息批量写法）：一次给多条同群近期消息分别贴表情的列表。",
        },
        "set": {
            "type": "boolean",
            "description": "可选：true 表示贴表情（默认），false 表示取消贴表情。",
        },
    },
    "additionalProperties": False,
}

# OneBot v11 / NapCat / QQNT 官方校验常用表情映射：(emoji_id, emoji_type, aliases)。
# emoji_type="1" 为 QQ 系统表情（EmojiType=1 / NapCat QSid），emoji_type="2" 为标准 Unicode 码点。
# 注：保留标准 Unicode 心形（❤/💖/💗 等）作为独立 Unicode emoji_type="2"，
# 以便 ['爱心', '💖'] 或 ['爱心', '❤️'] 在同一气泡上自然组合为多颗不同的心。
_EMOJI_ALIAS_GROUPS: tuple[tuple[int, str, tuple[str, ...]], ...] = (
    (76, "1", ("赞", "点赞", "强", "棒", "好棒", "厉害", "666", "牛", "thumbs_up", "thumbsup", "like", "good", "👍")),
    (66, "1", ("爱心", "心", "红心", "喜欢", "heart", "love")),
    (319, "1", ("比心", "finger_heart", "🫰")),
    (182, "1", ("笑哭", "破涕为笑", "哈哈", "哈哈哈", "大笑", "joy", "laugh", "lol", "😂", "🤣")),
    (21, "1", ("微笑", "笑", "开心", "可爱", "smile", "happy", "cute", "blush", "😊", "🙂")),
    (14, "1", ("死亡微笑", "假笑", "经典微笑", "classic_smile")),
    (212, "1", ("思考", "想想", "托腮", "沉思", "think", "thinking", "hmm", "🤔")),
    (124, "1", ("ok", "收到", "好的", "没问题", "👌")),
    (9989, "2", ("打勾", "勾", "完成", "对勾", "check", "done", "✅")),
    (32, "1", ("疑问", "问号", "困惑", "question", "❓", "❔")),
    (320, "1", ("庆祝", "撒花", "礼花", "干杯", "party", "celebrate", "tada", "🎉")),
    (144, "1", ("喝彩", "欢呼", "cheers")),
    (324, "1", ("吃糖", "糖", "candy", "🍬")),
    (351, "1", ("敲敲", "敲", "knock", "🔨")),
    (99, "1", ("鼓掌", "拍手", "掌声", "clap", "👏")),
    (63, "1", ("玫瑰", "花", "送花", "鲜花", "rose", "flower", "🌹")),
    (0, "1", ("惊讶", "吃惊", "震惊", "哇", "surprised", "wow", "😲", "😮")),
    (5, "1", ("流泪", "哭", "难过", "伤心", "cry", "sad", "😢")),
    (9, "1", ("大哭", "泪奔", "呜呜", "sob", "😭")),
    (20, "1", ("偷笑", "捂嘴笑", "憋笑", "chuckle", "giggle", "🤭")),
    (28, "1", ("憨笑", "傻笑", "grin", "😁")),
    (10, "1", ("尴尬", "汗", "流汗", "无语", "sweat", "awkward", "😅")),
    (30, "1", ("加油", "奋斗", "冲", "fight", "💪")),
    (49, "1", ("拥抱", "抱抱", "贴贴", "hug", "🤗")),
    (109, "1", ("亲亲", "么么哒", "飞吻", "kiss", "😘")),
    (175, "1", ("卖萌", "调皮", "眨眼", "wink", "😉")),
    (179, "1", ("狗头", "doge", "🐶")),
    (318, "1", ("崇拜", "星星眼", "期待", "star", "🤩")),
    (128064, "2", ("围观", "在看", "已读", "eyes", "👀")),
    (9203, "2", ("等待", "处理中", "沙漏", "hourglass", "⏳")),
    (128293, "2", ("fire", "火", "热", "燃", "🔥")),
    # 扩展 QQNT / NapCat 常用系统表情（EmojiType=1）与高频 Unicode 表情（EmojiType=2），
    # 方便一次凑齐 20+ 种生动且互不重复的表达。
    (1, "1", ("撇嘴", "委屈嘴", "pout")),
    (2, "1", ("色", "花痴", "heart_eyes", "😍")),
    (4, "1", ("得意", "骄傲", "smug", "😎")),
    (6, "1", ("害羞", "脸红", "shy", "😳")),
    (12, "1", ("调皮吐舌", "吐舌", "tongue", "😜")),
    (13, "1", ("呲牙", "露齿笑", "tooth_grin")),
    (16, "1", ("酷", "墨镜", "cool")),
    (26, "1", ("惊恐", "吓到", "scared", "😱")),
    (29, "1", ("悠闲", "摸鱼", "chill")),
    (36, "1", ("衰", "倒霉", "unlucky")),
    (37, "1", ("骷髅", "社死", "skull", "💀")),
    (39, "1", ("再见", "拜拜", "挥手", "bye", "wave", "👋")),
    (46, "1", ("猪头", "小猪", "pig", "🐷")),
    (53, "1", ("蛋糕", "生日", "cake", "🎂")),
    (60, "1", ("咖啡", "喝咖啡", "coffee", "☕")),
    (64, "1", ("凋谢", "枯萎", "wilted_flower", "🥀")),
    (67, "1", ("心碎", "碎了", "broken_heart", "💔")),
    (74, "1", ("太阳", "晴天", "sun", "☀")),
    (75, "1", ("月亮", "晚安", "moon", "🌙")),
    (77, "1", ("踩", "弱", "thumbs_down", "👎")),
    (78, "1", ("握手", "合作", "handshake", "🤝")),
    (79, "1", ("胜利", "耶", "剪刀手", "victory", "✌")),
    (89, "1", ("西瓜", "吃瓜", "watermelon", "🍉")),
    (118, "1", ("抱拳", "感谢", "谢谢", "thanks", "🙏")),
    (176, "1", ("小纠结", "纠结", "tangled")),
    (277, "1", ("汪汪", "小狗", "puppy")),
    (281, "1", ("无眼笑", "眯眼笑", "squint_laugh")),
    (297, "1", ("拜谢", "膜拜", "bow")),
    (307, "1", ("喵喵", "猫咪", "cat", "🐱")),
    (311, "1", ("打call", "应援", "cheer_stick")),
    (314, "1", ("仔细分析", "分析", "analyze")),
    (337, "1", ("花朵脸", "开心花", "flower_face")),
    (10024, "2", ("闪闪", "星星", "闪亮", "sparkles", "✨")),
    (127775, "2", ("闪耀", "星光", "glowing_star", "🌟")),
    (127925, "2", ("音符", "音乐", "music", "🎵")),
    (127808, "2", ("四叶草", "幸运", "clover", "🍀")),
    (127752, "2", ("彩虹", "rainbow", "🌈")),
    (127919, "2", ("命中", "靶心", "精准", "bullseye", "🎯")),
    (128161, "2", ("灵感", "灯泡", "idea", "💡")),
    (128081, "2", ("皇冠", "王者", "crown", "👑")),
    (128175, "2", ("满分", "100分", "hundred", "💯")),
    (127872, "2", ("蝴蝶结", "ribbon", "🎀")),
    (127800, "2", ("樱花", "sakura", "🌸")),
    (127827, "2", ("草莓", "strawberry", "🍓")),
    (129483, "2", ("奶茶", "boba", "🧋")),
    (129782, "2", ("双手比心", "heart_hands", "🫶")),
)

_EMOJI_ALIASES: dict[str, tuple[int, str]] = {
    alias.casefold(): (emoji_id, emoji_type)
    for emoji_id, emoji_type, aliases in _EMOJI_ALIAS_GROUPS
    for alias in aliases
}


def _strip_emoji_modifiers(raw: str) -> str:
    """Strip variation selectors and Fitzpatrick skin-tone modifiers for single-codepoint lookup."""
    out = []
    for ch in raw:
        cp = ord(ch)
        if cp in (0xFE0E, 0xFE0F, 0x200D):
            continue
        if 0x1F3FB <= cp <= 0x1F3FF:
            continue
        out.append(ch)
    return "".join(out)


def _is_standard_unicode_emoji_codepoint(codepoint: int) -> bool:
    """Allow standard Unicode emoji/pictograph codepoints while rejecting CJK/punctuation."""
    if codepoint < 0x2000 or codepoint > 0x10FFFF:
        return False
    # Exclude CJK Unified Ideographs, extensions, punctuation, kana, hangul, fullwidth forms.
    if (
        0x2E80 <= codepoint <= 0x33FF
        or 0x3400 <= codepoint <= 0x4DBF
        or 0x4E00 <= codepoint <= 0x9FFF
        or 0xAC00 <= codepoint <= 0xD7AF
        or 0xF900 <= codepoint <= 0xFAFF
        or 0xFE30 <= codepoint <= 0xFE6F
        or 0xFF00 <= codepoint <= 0xFFEF
        or 0x20000 <= codepoint <= 0x3FFFF
    ):
        return False
    return True


def resolve_qq_emoji(raw_emoji: Any) -> tuple[int, str] | None:
    """Resolve a friendly emoji name, standard Unicode emoji, or numeric QQ emoji_id."""
    if isinstance(raw_emoji, bool) or raw_emoji is None:
        return None
    if isinstance(raw_emoji, int):
        if 0 <= raw_emoji <= 0x10FFFF:
            return raw_emoji, ("1" if raw_emoji < 1000 else "2")
        return None
    if not isinstance(raw_emoji, str):
        return None
    cleaned = raw_emoji.strip().replace("\ufe0f", "").replace("\ufe0e", "")
    if not cleaned:
        return None
    alias_hit = _EMOJI_ALIASES.get(cleaned.casefold())
    if alias_hit is not None:
        return alias_hit
    if cleaned.isascii() and cleaned.isdecimal():
        emoji_id = int(cleaned)
        if 0 <= emoji_id <= 0x10FFFF:
            return emoji_id, ("1" if emoji_id < 1000 else "2")
        return None
    if len(cleaned) == 1:
        codepoint = ord(cleaned)
        if _is_standard_unicode_emoji_codepoint(codepoint):
            return codepoint, "2"
    stripped = _strip_emoji_modifiers(cleaned)
    if len(stripped) == 1:
        alias_mod = _EMOJI_ALIASES.get(stripped.casefold())
        if alias_mod is not None:
            return alias_mod
        codepoint = ord(stripped)
        if _is_standard_unicode_emoji_codepoint(codepoint):
            return codepoint, "2"
    return None


def parse_onebot_message_id(value: Any) -> int | None:
    """Parse a valid signed non-zero OneBot message_id (negative IDs allowed, 0 rejected)."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value != 0 and abs(value) <= _MAX_SIGNED_INT64 else None
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return None
        digits = stripped[1:] if stripped.startswith("-") else stripped
        if not digits or not digits.isascii() or not digits.isdecimal():
            return None
        parsed = int(stripped)
        if parsed == 0 or abs(parsed) > _MAX_SIGNED_INT64:
            return None
        return parsed
    return None


def _clamp_int(value: Any, default: int, low: int, high: int) -> int:
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return max(low, min(high, value))
    if isinstance(value, str) and value.strip().isascii() and value.strip().isdecimal():
        return max(low, min(high, int(value.strip())))
    return default


def _clamp_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "1", "yes", "on"}:
            return True
        if lowered in {"false", "0", "no", "off"}:
            return False
    return default


def read_settings(config: Any = None, prepared: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Read configurable QQ emoji react settings with unlimited (0) defaults & safe bounds."""
    merged: dict[str, Any] = {}
    legacy_keys = (
        "qq_emoji_react_max_per_message",
        "qq_emoji_react_max_per_turn",
        "qq_emoji_react_max_messages_per_turn",
        "qq_emoji_react_group_rate_limit_per_min",
        "qq_emoji_react_pacing_min_ms",
        "qq_emoji_react_pacing_max_ms",
        "qq_emoji_react_allow_private",
    )
    if isinstance(config, Mapping):
        section = config.get("qq_emoji_react")
        if isinstance(section, Mapping):
            merged.update(section)
        pre_section = config.get("qq_pre_reply_reaction")
        if isinstance(pre_section, Mapping):
            for key in legacy_keys:
                if key in pre_section and key not in merged:
                    merged[key] = pre_section[key]
        for key in legacy_keys:
            if key in config and key not in merged:
                merged[key] = config[key]
    if isinstance(prepared, Mapping):
        for container_key in ("outbound_settings", "emoji_react_settings"):
            sub = prepared.get(container_key)
            if isinstance(sub, Mapping):
                merged.update(sub)
        for key in legacy_keys:
            if key in prepared:
                merged[key] = prepared[key]

    pacing_min_ms = _clamp_int(
        merged.get("qq_emoji_react_pacing_min_ms", merged.get("pacing_min_ms")),
        DEFAULT_PACING_MIN_MS,
        MIN_PACING_MS,
        MAX_PACING_MS,
    )
    pacing_max_ms = _clamp_int(
        merged.get("qq_emoji_react_pacing_max_ms", merged.get("pacing_max_ms")),
        DEFAULT_PACING_MAX_MS,
        MIN_PACING_MS,
        MAX_PACING_MS,
    )
    if pacing_max_ms < pacing_min_ms:
        pacing_max_ms = pacing_min_ms

    return {
        "max_per_message": _clamp_int(
            merged.get("qq_emoji_react_max_per_message", merged.get("max_per_message")),
            DEFAULT_MAX_PER_MESSAGE,
            MIN_MAX_PER_MESSAGE,
            MAX_MAX_PER_MESSAGE,
        ),
        "max_per_turn": _clamp_int(
            merged.get("qq_emoji_react_max_per_turn", merged.get("max_per_turn")),
            DEFAULT_MAX_PER_TURN,
            MIN_MAX_PER_TURN,
            MAX_MAX_PER_TURN,
        ),
        "max_messages_per_turn": _clamp_int(
            merged.get("qq_emoji_react_max_messages_per_turn", merged.get("max_messages_per_turn")),
            DEFAULT_MAX_MESSAGES_PER_TURN,
            MIN_MAX_MESSAGES_PER_TURN,
            MAX_MAX_MESSAGES_PER_TURN,
        ),
        "group_rate_limit_per_min": _clamp_int(
            merged.get("qq_emoji_react_group_rate_limit_per_min", merged.get("group_rate_limit_per_min")),
            DEFAULT_GROUP_RATE_LIMIT_PER_MIN,
            MIN_GROUP_RATE_LIMIT_PER_MIN,
            MAX_GROUP_RATE_LIMIT_PER_MIN,
        ),
        "pacing_min_ms": pacing_min_ms,
        "pacing_max_ms": pacing_max_ms,
        "allow_private": _clamp_bool(
            merged.get("qq_emoji_react_allow_private", merged.get("allow_private")),
            DEFAULT_ALLOW_PRIVATE,
        ),
    }


def read_emoji_react_limits(config: Any = None, prepared: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Backward-compatible alias returning parsed QQ emoji react settings & limits."""
    return read_settings(config, prepared)


def _nonempty_id_str(value: Any) -> str:
    if value is None or isinstance(value, bool):
        return ""
    cleaned = str(value).strip()
    return "" if cleaned in ("", "0") else cleaned


def _event_group_key(event: Any) -> str:
    """Resolve canonical group identifier invariant across pre- and post-context stages."""
    if event is None:
        return ""
    getter = getattr(event, "get_extra", None)
    state = getter(CORE_REPLY_CONTEXT_EXTRA) if callable(getter) else None
    prepared = state.get("prepared") if isinstance(state, Mapping) else None
    scope = None
    if isinstance(prepared, Mapping):
        if str(prepared.get("channel") or "").strip().lower() == "private":
            return ""
        context = prepared.get("context")
        scope = getattr(context, "scope", None)
        if scope is not None:
            scope_kind = getattr(getattr(scope, "kind", None), "value", getattr(scope, "kind", None))
            if str(scope_kind or "").strip().lower() == "private":
                return ""
    msg_obj = getattr(event, "message_obj", None)
    msg_type = getattr(getattr(msg_obj, "type", None), "value", getattr(msg_obj, "type", None))
    if isinstance(msg_type, str) and msg_type.lower() == "friendmessage":
        return ""
    is_priv = getattr(event, "is_private_chat", None)
    if callable(is_priv):
        try:
            if is_priv():
                return ""
        except Exception:
            pass
    raw = getattr(msg_obj, "raw_message", None)
    if isinstance(raw, Mapping) and str(raw.get("message_type") or "").strip().lower() == "private":
        return ""

    group_id = ""
    self_id = ""
    if scope is not None:
        scope_kind = getattr(getattr(scope, "kind", None), "value", getattr(scope, "kind", None))
        if str(scope_kind or "").strip().lower() == "group":
            group_id = _nonempty_id_str(getattr(scope, "native_scope_id", None))
            self_id = _nonempty_id_str(getattr(scope, "account_id", None))

    if not group_id and isinstance(raw, Mapping):
        group_id = _nonempty_id_str(raw.get("group_id"))
    if not group_id:
        get_gid = getattr(event, "get_group_id", None)
        if callable(get_gid):
            try:
                group_id = _nonempty_id_str(get_gid())
            except Exception:
                group_id = ""
    if not group_id:
        group_id = _nonempty_id_str(getattr(msg_obj, "group_id", None))

    if not self_id and isinstance(raw, Mapping):
        self_id = _nonempty_id_str(raw.get("self_id"))
    if not self_id:
        self_id = _nonempty_id_str(getattr(msg_obj, "self_id", None))
    if not self_id:
        get_sid = getattr(event, "get_self_id", None)
        if callable(get_sid):
            try:
                self_id = _nonempty_id_str(get_sid())
            except Exception:
                self_id = ""

    if group_id:
        return f"group:onebot:{self_id}:{group_id}"
    umo = str(getattr(event, "unified_msg_origin", "") or "").strip()
    if "GroupMessage" in umo:
        return umo
    return ""


def _multitarget_slots_raw(event: Any) -> tuple[Mapping[str, Any], ...]:
    if event is None:
        return ()
    getter = getattr(event, "get_extra", None)
    if not callable(getter):
        return ()
    try:
        from .core_reply_followup_guard import GROUP_MULTITARGET_EXTRA
        bundle = getter(GROUP_MULTITARGET_EXTRA)
    except Exception:
        return ()
    if not isinstance(bundle, Mapping):
        return ()
    raw_slots = bundle.get("slots")
    if not isinstance(raw_slots, (list, tuple)):
        return ()
    return tuple(slot for slot in raw_slots if isinstance(slot, Mapping))


def _active_multitarget_slots(event: Any) -> tuple[Mapping[str, Any], ...]:
    """Return active (non-recalled) multi-target batch slots attached to ``event``."""
    return tuple(slot for slot in _multitarget_slots_raw(event) if not slot.get("recalled"))


def _recalled_multitarget_message_ids(event: Any) -> set[int]:
    """Return all OneBot message IDs belonging to recalled batch slots on ``event``."""
    recalled: set[int] = set()
    for slot in _multitarget_slots_raw(event):
        if not slot.get("recalled"):
            continue
        for candidate in (slot.get("quote_msg_id"), *(slot.get("message_ids") or ())):
            mid = parse_onebot_message_id(candidate)
            if mid is not None:
                recalled.add(mid)
    return recalled


def _slot_message_ids(slot: Mapping[str, Any]) -> tuple[int, ...]:
    """Return deduplicated valid OneBot message IDs for a batch slot (primary first)."""
    mids: list[int] = []
    primary = parse_onebot_message_id(slot.get("quote_msg_id"))
    if primary is not None:
        mids.append(primary)
    for raw_mid in slot.get("message_ids") or ():
        mid = parse_onebot_message_id(raw_mid)
        if mid is not None and mid not in mids:
            mids.append(mid)
    return tuple(mids)


def _slot_quoted_message_ids(slot: Mapping[str, Any]) -> tuple[int, ...]:
    """Return deduplicated valid OneBot quoted message IDs captured for a batch slot."""
    mids: list[int] = []
    for raw_mid in slot.get("quoted_message_ids") or ():
        mid = parse_onebot_message_id(raw_mid)
        if mid is not None and mid not in mids:
            mids.append(mid)
    return tuple(mids)


def _slot_primary_message_id(slot: Mapping[str, Any]) -> int | None:
    mids = _slot_message_ids(slot)
    return mids[0] if mids else None


def _slot_clean_name(slot: Mapping[str, Any]) -> str:
    raw = slot.get("display_name") or slot.get("sender_id") or ""
    cleaned = " ".join(str(raw).split()).strip()[:16]
    if cleaned:
        return cleaned
    slot_num = str(slot.get("slot") or "").strip()
    return f"成员{slot_num}" if slot_num else "成员"


def _slot_clean_snippet(raw_text: Any) -> str:
    clean = " ".join(str(raw_text or "").split()).replace("|", " ").replace("[", "(").replace("]", ")")
    return clean[:_RECENT_SNIPPET_MAX_CHARS]


def _event_sender_display(event: Any) -> tuple[str, str]:
    msg_obj = getattr(event, "message_obj", None)
    sender = getattr(msg_obj, "sender", None)
    sender_id = str(getattr(sender, "user_id", "") or "").strip()
    if not sender_id:
        getter = getattr(event, "get_sender_id", None)
        if callable(getter):
            try:
                sender_id = str(getter() or "").strip()
            except Exception:
                sender_id = ""
    name = ""
    for attr in ("card", "nickname", "name"):
        raw = getattr(sender, attr, None)
        if isinstance(raw, str) and raw.strip():
            name = " ".join(raw.split()).strip()[:16]
            break
    if not name and sender_id:
        name = f"*{sender_id[-4:]}" if len(sender_id) > 4 else sender_id
    return sender_id, name or "成员"


def _event_snippet(event: Any) -> str:
    raw = str(getattr(event, "message_str", "") or "").strip()
    if not raw:
        msg_obj = getattr(event, "message_obj", None)
        raw = str(getattr(msg_obj, "message_str", "") or "").strip()
    clean = " ".join(raw.split()).replace("|", " ").replace("[", "(").replace("]", ")")
    return clean[:_RECENT_SNIPPET_MAX_CHARS]


@dataclass(frozen=True)
class RecentGroupMessage:
    """Verified inbound group message eligible for cross-message emoji reactions."""

    message_id: int
    sender_id: str
    sender_name: str
    snippet: str
    recorded_at: float


class RecentGroupMessageRegistry:
    """Bounded per-group ring buffer + per-sender index for verified group message IDs."""

    def __init__(
        self,
        *,
        max_per_group: int = RECENT_GROUP_HISTORY_MAX,
        max_groups: int = RECENT_GROUP_MAX_GROUPS,
        max_per_sender: int = RECENT_GROUP_PER_SENDER_MAX,
        max_senders_per_group: int = RECENT_GROUP_MAX_SENDERS_PER_GROUP,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._max_per_group = max(1, int(max_per_group))
        self._max_groups = max(8, int(max_groups))
        self._max_per_sender = max(1, int(max_per_sender))
        self._max_senders_per_group = max(8, int(max_senders_per_group))
        self._clock = clock
        self._groups: OrderedDict[str, deque[RecentGroupMessage]] = OrderedDict()
        self._per_sender: OrderedDict[str, OrderedDict[str, deque[RecentGroupMessage]]] = OrderedDict()

    def record(
        self,
        group_key: str,
        *,
        message_id: Any,
        sender_id: str = "",
        sender_name: str = "",
        snippet: str = "",
        now: float | None = None,
    ) -> bool:
        key = str(group_key or "").strip()
        mid = parse_onebot_message_id(message_id)
        if not key or mid is None:
            return False
        bucket = self._groups.get(key)
        if bucket is None:
            while len(self._groups) >= self._max_groups:
                evicted_key, _ = self._groups.popitem(last=False)
                self._per_sender.pop(evicted_key, None)
            bucket = deque(maxlen=self._max_per_group)
            self._groups[key] = bucket
        else:
            self._groups.move_to_end(key)
        if any(item.message_id == mid for item in bucket):
            return False
        sid = str(sender_id or "").strip()
        senders_map = self._per_sender.get(key)
        if sid and senders_map is not None:
            existing_sender_bucket = senders_map.get(sid)
            if existing_sender_bucket is not None and any(item.message_id == mid for item in existing_sender_bucket):
                return False
        ts = self._clock() if now is None else float(now)
        entry = RecentGroupMessage(
            message_id=mid,
            sender_id=sid,
            sender_name=" ".join(str(sender_name or "").split()).strip()[:16] or "成员",
            snippet=" ".join(str(snippet or "").split()).strip()[:_RECENT_SNIPPET_MAX_CHARS],
            recorded_at=ts,
        )
        bucket.append(entry)
        if sid:
            if senders_map is None:
                while len(self._per_sender) >= self._max_groups:
                    self._per_sender.popitem(last=False)
                senders_map = OrderedDict()
                self._per_sender[key] = senders_map
            else:
                self._per_sender.move_to_end(key)
            sender_bucket = senders_map.get(sid)
            if sender_bucket is None:
                while len(senders_map) >= self._max_senders_per_group:
                    senders_map.popitem(last=False)
                sender_bucket = deque(maxlen=self._max_per_sender)
                senders_map[sid] = sender_bucket
            else:
                senders_map.move_to_end(sid)
            sender_bucket.append(entry)
        return True

    def evict_message(self, message_id: Any, *, group_key: str | None = None) -> int:
        mid = parse_onebot_message_id(message_id)
        if mid is None:
            return 0
        key_filter = str(group_key or "").strip()
        removed = 0
        all_keys = tuple(dict.fromkeys((*self._groups.keys(), *self._per_sender.keys())))
        for key in all_keys:
            if key_filter and key != key_filter:
                continue
            removed_in_group = False
            bucket = self._groups.get(key)
            if bucket is not None:
                kept = deque(
                    (item for item in bucket if item.message_id != mid),
                    maxlen=self._max_per_group,
                )
                if len(kept) != len(bucket):
                    removed_in_group = True
                    if kept:
                        self._groups[key] = kept
                    else:
                        self._groups.pop(key, None)
            senders_map = self._per_sender.get(key)
            if senders_map is not None:
                for sid in tuple(senders_map):
                    s_bucket = senders_map.get(sid)
                    if s_bucket is None:
                        continue
                    s_kept = deque(
                        (item for item in s_bucket if item.message_id != mid),
                        maxlen=self._max_per_sender,
                    )
                    if len(s_kept) != len(s_bucket):
                        removed_in_group = True
                        if s_kept:
                            senders_map[sid] = s_kept
                        else:
                            senders_map.pop(sid, None)
                if not senders_map:
                    self._per_sender.pop(key, None)
            if removed_in_group:
                removed += 1
        return removed

    def recent_for_group(
        self,
        group_key: str,
        *,
        limit: int = RECENT_GROUP_EXPOSED_MAX,
    ) -> tuple[RecentGroupMessage, ...]:
        key = str(group_key or "").strip()
        if not key:
            return ()
        bucket = self._groups.get(key)
        if not bucket:
            return ()
        cap = max(1, min(self._max_per_group, int(limit)))
        # Return newest first so the LLM sees the most recent context first.
        items = list(bucket)[-cap:]
        items.reverse()
        return tuple(items)

    def recent_for_sender(
        self,
        group_key: str,
        sender_id: Any,
        *,
        exclude: set[int] | frozenset[int] | tuple[int, ...] = (),
    ) -> tuple[RecentGroupMessage, ...]:
        """Return newest-first verified messages from ``sender_id`` in ``group_key``."""
        key = str(group_key or "").strip()
        sid = _nonempty_id_str(sender_id)
        if not key or not sid:
            return ()
        excluded = set(exclude) if exclude else set()
        seen: set[int] = set()
        out: list[RecentGroupMessage] = []
        senders_map = self._per_sender.get(key)
        if senders_map is not None:
            s_bucket = senders_map.get(sid)
            if s_bucket:
                for item in reversed(s_bucket):
                    if item.message_id in excluded or item.message_id in seen:
                        continue
                    seen.add(item.message_id)
                    out.append(item)
        bucket = self._groups.get(key)
        if bucket:
            for item in reversed(bucket):
                if item.sender_id != sid or item.message_id in excluded or item.message_id in seen:
                    continue
                seen.add(item.message_id)
                out.append(item)
        return tuple(out)

    def latest_for_sender(
        self,
        group_key: str,
        sender_id: Any,
        *,
        exclude: set[int] | frozenset[int] | tuple[int, ...] = (),
    ) -> RecentGroupMessage | None:
        items = self.recent_for_sender(group_key, sender_id, exclude=exclude)
        return items[0] if items else None

    def allowed_message_ids(
        self,
        group_key: str,
        *,
        limit: int = RECENT_GROUP_HISTORY_MAX,
    ) -> set[int]:
        key = str(group_key or "").strip()
        if not key:
            return set()
        ids = {item.message_id for item in self.recent_for_group(key, limit=limit)}
        senders_map = self._per_sender.get(key)
        if senders_map is not None:
            for s_bucket in senders_map.values():
                for item in s_bucket:
                    ids.add(item.message_id)
        return ids

    def format_turn_note(
        self,
        event: Any,
        *,
        group_key: str | None = None,
        limit: int = RECENT_GROUP_EXPOSED_MAX,
    ) -> str:
        """Build a compact non-cached user-tail whitelist line for group turns."""
        key = str(group_key if group_key is not None else _event_group_key(event)).strip()
        if not key:
            return ""
        current_mid = _inbound_message_id(event)
        raw_mt_slots = _multitarget_slots_raw(event)
        active_slots = _active_multitarget_slots(event)
        recalled_mids = _recalled_multitarget_message_ids(event)
        entries = self.recent_for_group(key, limit=limit)
        if not entries and current_mid is None and not active_slots:
            return ""
        entry_by_mid = {item.message_id: item for item in entries}
        tokens: list[str] = []
        seen: set[int] = set()
        is_multitarget_multi = len(active_slots) >= 2
        if raw_mt_slots:
            for slot in active_slots:
                slot_num = str(slot.get("slot") or "").strip()
                sname = _slot_clean_name(slot)
                slot_mids = _slot_message_ids(slot)
                slot_fallback_snippet = _slot_clean_snippet(slot.get("text"))
                for mid_idx, mid in enumerate(slot_mids):
                    if mid in seen or mid in recalled_mids:
                        continue
                    seen.add(mid)
                    entry = entry_by_mid.get(mid)
                    snippet = entry.snippet if entry and entry.snippet else (slot_fallback_snippet if mid_idx == 0 else "")
                    prefix = f"slot{slot_num}:" if slot_num else ""
                    if snippet:
                        tokens.append(f"{prefix}{mid}({sname}:{snippet})")
                    else:
                        tokens.append(f"{prefix}{mid}({sname})")
            effective_limit = max(limit, len(tokens) + 4) if is_multitarget_multi else limit
        else:
            effective_limit = limit
            if current_mid is not None and current_mid not in recalled_mids:
                _sid, sname = _event_sender_display(event)
                tokens.append(f"当前:{current_mid}({sname})")
                seen.add(current_mid)
        for item in entries:
            if item.message_id in seen or item.message_id in recalled_mids:
                continue
            seen.add(item.message_id)
            if item.snippet:
                tokens.append(f"{item.message_id}({item.sender_name}:{item.snippet})")
            else:
                tokens.append(f"{item.message_id}({item.sender_name})")
            if len(tokens) >= effective_limit:
                break
        if not tokens:
            return ""
        note = f"{_RECENT_NOTE_PREFIX} " + " | ".join(tokens)
        if is_multitarget_multi:
            note += " (多目标批次请显式传入目标 slot 对应的 message_id)"
        return note

    def clear(self) -> None:
        self._groups.clear()
        self._per_sender.clear()


class GroupEmojiRateLimiter:
    """Per-group 60s sliding-window rate limiter to protect against QQ interaction risk control."""

    def __init__(
        self,
        *,
        window_seconds: float = GROUP_RATE_WINDOW_SECONDS,
        max_groups: int = RECENT_GROUP_MAX_GROUPS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._window = max(1.0, float(window_seconds))
        self._max_groups = max(8, int(max_groups))
        self._clock = clock
        self._events: OrderedDict[str, deque[float]] = OrderedDict()

    def _prune(self, key: str, now: float) -> deque[float] | None:
        bucket = self._events.get(key)
        if bucket is None:
            return None
        cutoff = now - self._window
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if not bucket:
            self._events.pop(key, None)
            return None
        return bucket

    def remaining(self, group_key: str, *, limit: int, now: float | None = None) -> int:
        key = str(group_key or "").strip()
        if not key:
            return max(0, int(limit))
        ts = self._clock() if now is None else float(now)
        bucket = self._prune(key, ts)
        used = len(bucket) if bucket is not None else 0
        return max(0, int(limit) - used)

    def try_consume(self, group_key: str, *, limit: int, now: float | None = None) -> bool:
        if int(limit) <= 0:
            return True
        key = str(group_key or "").strip()
        if not key:
            return True
        ts = self._clock() if now is None else float(now)
        bucket = self._prune(key, ts)
        if bucket is None:
            while len(self._events) >= self._max_groups:
                self._events.popitem(last=False)
            bucket = deque()
            self._events[key] = bucket
        else:
            self._events.move_to_end(key)
        if len(bucket) >= int(limit):
            return False
        bucket.append(ts)
        return True

    def clear(self) -> None:
        self._events.clear()


class ChannelUnsupportedCache:
    """Bounded TTL cache remembering adapter/channel pairs that reject set_msg_emoji_like."""

    def __init__(
        self,
        *,
        ttl_seconds: float = CHANNEL_UNSUPPORTED_TTL_SECONDS,
        max_entries: int = CHANNEL_UNSUPPORTED_MAX_ENTRIES,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._ttl = max(1.0, float(ttl_seconds))
        self._max_entries = max(8, int(max_entries))
        self._clock = clock
        self._entries: OrderedDict[str, float] = OrderedDict()

    def is_unsupported(self, key: str, *, now: float | None = None) -> bool:
        cleaned = str(key or "").strip()
        if not cleaned:
            return False
        expires_at = self._entries.get(cleaned)
        if expires_at is None:
            return False
        ts = self._clock() if now is None else float(now)
        if ts >= expires_at:
            self._entries.pop(cleaned, None)
            return False
        self._entries.move_to_end(cleaned)
        return True

    def mark_unsupported(self, key: str, *, now: float | None = None) -> None:
        cleaned = str(key or "").strip()
        if not cleaned:
            return
        ts = self._clock() if now is None else float(now)
        while len(self._entries) >= self._max_entries:
            self._entries.popitem(last=False)
        self._entries[cleaned] = ts + self._ttl
        self._entries.move_to_end(cleaned)

    def clear(self) -> None:
        self._entries.clear()


_RECENT_GROUP_MESSAGES = RecentGroupMessageRegistry()
_GROUP_RATE_LIMITER = GroupEmojiRateLimiter()
_CHANNEL_UNSUPPORTED_CACHE = ChannelUnsupportedCache()


def recent_group_message_registry() -> RecentGroupMessageRegistry:
    return _RECENT_GROUP_MESSAGES


def group_emoji_rate_limiter() -> GroupEmojiRateLimiter:
    return _GROUP_RATE_LIMITER


def channel_unsupported_cache() -> ChannelUnsupportedCache:
    return _CHANNEL_UNSUPPORTED_CACHE


def _is_private_channel(event: Any, prepared: Mapping[str, Any] | None = None) -> bool:
    """Authoritative private-chat check (prepared.channel takes precedence, then event inspection)."""
    if isinstance(prepared, Mapping):
        channel = str(prepared.get("channel") or "").strip().lower()
        if channel == "private":
            return True
        if channel == "group":
            return False
    return _detect_event_channel(event) == "private"


def _channel_capability_key(event: Any, prepared: Mapping[str, Any] | None = None) -> str:
    """Build an adapter-instance-scoped capability key for channel-unsupported caching."""
    channel = "private" if _is_private_channel(event, prepared) else "group"
    platform = ""
    getter = getattr(event, "get_platform_name", None)
    if callable(getter):
        try:
            platform = str(getter() or "").strip().lower()
        except Exception:
            platform = ""
    platform = platform or "onebot"
    self_id = ""
    msg_obj = getattr(event, "message_obj", None)
    raw = getattr(msg_obj, "raw_message", None)
    if isinstance(raw, Mapping):
        self_id = str(raw.get("self_id") or "").strip()
    bot = getattr(event, "bot", None)
    bot_ident = str(id(bot)) if bot is not None else "nobot"
    return f"{platform}:{self_id}:{bot_ident}:{channel}"


def _extract_error_detail(error: Exception) -> str:
    parts: list[str] = []
    text = str(error or "").strip()
    if text:
        parts.append(text)
    for attr in ("info", "wording", "message", "msg"):
        val = getattr(error, attr, None)
        if isinstance(val, Mapping):
            for key in ("wording", "message", "msg", "error"):
                sub = str(val.get(key) or "").strip()
                if sub:
                    parts.append(sub)
        elif isinstance(val, str) and val.strip():
            parts.append(val.strip())
    return " | ".join(parts)


def _is_unsupported_channel_error(
    detail: str,
    *,
    is_private: bool,
    error: Exception | None = None,
) -> bool:
    """Detect OneBot/NapCat/SnowLuma errors indicating channel does not support emoji likes."""
    combined = detail
    if error is not None:
        err_detail = _extract_error_detail(error)
        if err_detail:
            combined = f"{combined} {err_detail}" if combined else err_detail
    lower = str(combined or "").casefold()
    explicit_markers = (
        "not supported on private",
        "not support private",
        "unsupported on private",
        "unsupported in private",
        "does not support private",
        "only supported in group",
        "only available in group",
        "group only",
        "not supported in this channel",
        "channel not supported",
        "unsupported_in_channel",
        "私聊不支持",
        "不支持私聊",
        "不支持在私聊",
        "仅支持群",
        "只支持群",
    )
    if any(marker in lower for marker in explicit_markers):
        return True
    if ("private message" in lower or "private chat" in lower or "私聊" in lower) and (
        "not support" in lower or "unsupported" in lower or "不支持" in lower or "disabled" in lower
    ):
        return True
    if is_private and error is not None and type(error).__name__ == "ActionFailed":
        if any(tok in lower for tok in ("not support", "unsupported", "不支持", "private", "私聊")):
            return True
    return False


def record_recent_group_message(event: Any) -> bool:
    """Record an inbound OneBot group message into the verified recent whitelist."""
    key = _event_group_key(event)
    if not key:
        return False
    mid = _inbound_message_id(event)
    if mid is None:
        return False
    sender_id, sender_name = _event_sender_display(event)
    snippet = _event_snippet(event)
    return _RECENT_GROUP_MESSAGES.record(
        key,
        message_id=mid,
        sender_id=sender_id,
        sender_name=sender_name,
        snippet=snippet,
    )


def evict_recalled_recent_group_message(event: Any) -> int:
    """Evict a recalled message ID from the recent emoji-reaction whitelist."""
    getter = getattr(event, "get_extra", None)
    record = getter("_companion_v2_authenticated_recall") if callable(getter) else None
    if record is None:
        return 0
    return _RECENT_GROUP_MESSAGES.evict_message(getattr(record, "message_id", None))


def _check_onebot_response(response: Any) -> tuple[bool, Any, str]:
    """Detect explicit OneBot failure responses while treating None/empty dicts as ok."""
    if not isinstance(response, Mapping):
        return True, 0, ""
    status = str(response.get("status") or "").strip().lower()
    retcode = response.get("retcode")
    if status in {"failed", "error"} or (isinstance(retcode, int) and not isinstance(retcode, bool) and retcode != 0):
        detail = str(response.get("wording") or response.get("message") or response.get("msg") or "OneBot rejected set_msg_emoji_like")
        return False, retcode, detail
    return True, retcode if retcode is not None else 0, ""


def _extract_error_retcode(error: Exception) -> Any:
    """Extract numeric/raw retcode from aiocqhttp ActionFailed or similar adapter exceptions."""
    retcode = getattr(error, "retcode", None)
    if retcode is not None:
        return retcode
    info = getattr(error, "info", None)
    if isinstance(info, Mapping) and "retcode" in info:
        return info.get("retcode")
    return None


def _extract_protocol_error_code(retcode: Any, detail: str) -> int | None:
    """Detect QQ protocol codes 65001 / 65002 from either retcode or detail text."""
    if isinstance(retcode, int) and not isinstance(retcode, bool):
        if retcode in (QQ_RETCODE_EMOJI_LIMIT_REACHED, QQ_RETCODE_ALREADY_REACTED):
            return retcode
    text = str(detail or "")
    if "65002" in text:
        return QQ_RETCODE_ALREADY_REACTED
    if "65001" in text or "表情已达上限" in text:
        return QQ_RETCODE_EMOJI_LIMIT_REACHED
    return None


@dataclass(frozen=True)
class _PlannedReaction:
    message_id: int
    emoji_id: int
    emoji_type: str
    set_flag: bool
    raw_emoji: Any


_QQ_EMOJI_TOOL_PROTOTYPE_LOCK = threading.Lock()
_QQ_EMOJI_TOOL_PROTOTYPES: dict[tuple[Any, ...], "QQEmojiReactTool"] = {}
_QQ_EMOJI_TOOL_PROTOTYPES_MAX = 16


def clear_qq_emoji_react_tool_cache() -> None:
    """Clear cached QQEmojiReactTool prototypes (primarily for test isolation)."""
    with _QQ_EMOJI_TOOL_PROTOTYPE_LOCK:
        _QQ_EMOJI_TOOL_PROTOTYPES.clear()


class QQEmojiReactTool(FunctionTool):
    """Event-scoped OneBot v11 tool for single, multi-emoji, and batch QQ reactions."""

    def __init__(
        self,
        event: Any,
        *,
        config: Any = None,
        recent_registry: RecentGroupMessageRegistry | None = None,
        rate_limiter: GroupEmojiRateLimiter | None = None,
        unsupported_cache: ChannelUnsupportedCache | None = None,
        jitter_range: tuple[float, float] | None = None,
        sleep_fn: Callable[[float], Awaitable[Any]] = asyncio.sleep,
    ):
        super().__init__(
            name=TOOL_NAME,
            description=TOOL_DESCRIPTION,
            parameters=TOOL_PARAMETERS,
        )
        self._bind_event_state(
            event,
            config=config,
            recent_registry=recent_registry,
            rate_limiter=rate_limiter,
            unsupported_cache=unsupported_cache,
            jitter_range=jitter_range,
            sleep_fn=sleep_fn,
        )

    def _bind_event_state(
        self,
        event: Any,
        *,
        config: Any = None,
        recent_registry: RecentGroupMessageRegistry | None = None,
        rate_limiter: GroupEmojiRateLimiter | None = None,
        unsupported_cache: ChannelUnsupportedCache | None = None,
        jitter_range: tuple[float, float] | None = None,
        sleep_fn: Callable[[float], Awaitable[Any]] = asyncio.sleep,
    ) -> None:
        self._event = event
        self._config = config
        self._state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA) if event is not None else None
        self._prepared = self._state.get("prepared") if isinstance(self._state, Mapping) else None
        self._recent_registry = recent_registry if recent_registry is not None else _RECENT_GROUP_MESSAGES
        self._rate_limiter = rate_limiter if rate_limiter is not None else _GROUP_RATE_LIMITER
        self._unsupported_cache = unsupported_cache if unsupported_cache is not None else _CHANNEL_UNSUPPORTED_CACHE
        if jitter_range is not None:
            low = max(0.0, float(jitter_range[0]))
            high = max(low, float(jitter_range[1]))
            self._explicit_jitter_range: tuple[float, float] | None = (low, high)
        else:
            self._explicit_jitter_range = None
        self._sleep_fn = sleep_fn

    @classmethod
    def bind_cached(
        cls,
        event: Any,
        *,
        config: Any = None,
        recent_registry: RecentGroupMessageRegistry | None = None,
        rate_limiter: GroupEmojiRateLimiter | None = None,
        unsupported_cache: ChannelUnsupportedCache | None = None,
        jitter_range: tuple[float, float] | None = None,
        sleep_fn: Callable[[float], Awaitable[Any]] = asyncio.sleep,
    ) -> "QQEmojiReactTool":
        """Clone a cached Pydantic-validated QQEmojiReactTool prototype and bind per-event state."""
        try:
            params_key = json.dumps(TOOL_PARAMETERS, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        except (TypeError, ValueError):
            params_key = id(TOOL_PARAMETERS)
        cache_key = (cls, TOOL_NAME, TOOL_DESCRIPTION, params_key)
        with _QQ_EMOJI_TOOL_PROTOTYPE_LOCK:
            prototype = _QQ_EMOJI_TOOL_PROTOTYPES.get(cache_key)
        if prototype is None:
            constructed = cls(
                event,
                config=config,
                recent_registry=recent_registry,
                rate_limiter=rate_limiter,
                unsupported_cache=unsupported_cache,
                jitter_range=jitter_range,
                sleep_fn=sleep_fn,
            )
            cached_proto = copy(constructed)
            cached_proto.parameters = clone_json_value(constructed.parameters)
            cached_proto._event = cached_proto._config = cached_proto._state = cached_proto._prepared = None
            cached_proto._recent_registry = cached_proto._rate_limiter = cached_proto._unsupported_cache = None
            cached_proto._explicit_jitter_range = None
            cached_proto._sleep_fn = asyncio.sleep
            with _QQ_EMOJI_TOOL_PROTOTYPE_LOCK:
                if len(_QQ_EMOJI_TOOL_PROTOTYPES) >= _QQ_EMOJI_TOOL_PROTOTYPES_MAX:
                    oldest = next(iter(_QQ_EMOJI_TOOL_PROTOTYPES))
                    _QQ_EMOJI_TOOL_PROTOTYPES.pop(oldest, None)
                _QQ_EMOJI_TOOL_PROTOTYPES[cache_key] = cached_proto
            return constructed
        bound = copy(prototype)
        bound.parameters = clone_json_value(prototype.parameters)
        bound._bind_event_state(
            event,
            config=config,
            recent_registry=recent_registry,
            rate_limiter=rate_limiter,
            unsupported_cache=unsupported_cache,
            jitter_range=jitter_range,
            sleep_fn=sleep_fn,
        )
        return bound

    def _compute_pacing_delay(
        self,
        *,
        network_calls_made: int,
        settings: Mapping[str, Any],
    ) -> float:
        """Compute natural human-like pacing delay with gentle adaptive backoff on long bursts >= 10."""
        if self._explicit_jitter_range is not None:
            low, high = self._explicit_jitter_range
        else:
            low = max(0.0, float(settings.get("pacing_min_ms", DEFAULT_PACING_MIN_MS)) / 1000.0)
            high = max(low, float(settings.get("pacing_max_ms", DEFAULT_PACING_MAX_MS)) / 1000.0)
        if high <= 0.0:
            return 0.0
        if network_calls_made >= LONG_BURST_BACKOFF_THRESHOLD:
            # Adaptive slight backoff on long bursts (>=10) for QQ account safety.
            extra_ms = min(150.0, 60.0 + (network_calls_made - LONG_BURST_BACKOFF_THRESHOLD) * 10.0)
            cap_s = MAX_PACING_MS / 1000.0
            low = min(cap_s, low + extra_ms / 1000.0)
            high = min(cap_s, max(low, high + extra_ms / 1000.0))
        return random.uniform(low, high)

    def _assert_current(self):
        current = self._event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        if (not isinstance(current, Mapping) or current is not self._state
                or current.get("prepared") is not self._prepared
                or current.get("silent_suppressed") or current.get("reply_interrupted")
                or (current.get("group_participation") or {}).get("mode") == "skip"
                or self._event.is_stopped()):
            raise TaskError("core_tool_context_changed", "this reaction requires an active reply")
        assert_core_reply_connection(self._event)

    def _allowed_message_ids(self) -> tuple[int | None, set[int]]:
        current_mid = _inbound_message_id(self._event)
        recalled_mids = _recalled_multitarget_message_ids(self._event)
        allowed: set[int] = set()
        if current_mid is not None and current_mid not in recalled_mids:
            allowed.add(current_mid)
        if isinstance(self._prepared, Mapping):
            captured = self._prepared.get("native_input")
            for quote in getattr(captured, "quotes", ()):
                q_mid = parse_onebot_message_id(getattr(quote, "message_id", None))
                if q_mid is not None:
                    allowed.add(q_mid)
            surviving = self._prepared.get("surviving_event_ids")
            if isinstance(surviving, (list, tuple)) and surviving:
                extra_event_ids = surviving
            else:
                merged = self._prepared.get("merged_event_ids")
                extra_event_ids = merged if isinstance(merged, (list, tuple)) else ()
            for raw_eid in extra_event_ids:
                e_mid = parse_onebot_message_id(raw_eid)
                if e_mid is not None:
                    allowed.add(e_mid)
        for slot in _active_multitarget_slots(self._event):
            for s_mid in _slot_message_ids(slot):
                allowed.add(s_mid)
            for q_mid in _slot_quoted_message_ids(slot):
                allowed.add(q_mid)
        group_key = _event_group_key(self._event)
        if group_key:
            allowed.update(self._recent_registry.allowed_message_ids(group_key, limit=RECENT_GROUP_HISTORY_MAX))
        if recalled_mids:
            allowed.difference_update(recalled_mids)
        return current_mid, allowed

    def _resolve_target_user_message_id(
        self,
        raw_target_uid: Any,
        *,
        group_key: str,
        current_mid: int | None,
        active_slots: tuple[Mapping[str, Any], ...],
        recalled_mids: set[int],
    ) -> int | None:
        """Resolve ``target_user_id`` to the member's latest valid non-recalled message ID."""
        target_uid = _nonempty_id_str(raw_target_uid)
        if not target_uid:
            return None
        for slot in reversed(active_slots):
            if _nonempty_id_str(slot.get("sender_id")) != target_uid:
                continue
            for mid in _slot_message_ids(slot):
                if mid not in recalled_mids:
                    return mid
        cur_sid, _ = _event_sender_display(self._event)
        if cur_sid == target_uid and current_mid is not None and current_mid not in recalled_mids:
            return current_mid
        if group_key:
            latest = self._recent_registry.latest_for_sender(group_key, target_uid, exclude=recalled_mids)
            if latest is not None:
                return latest.message_id
        return None

    def _parse_batch_requests(
        self,
        kwargs: Mapping[str, Any],
    ) -> tuple[list[tuple[Any, Any, Any, bool]] | None, dict[str, Any] | None, bool]:
        """Parse single (`emoji`), multi (`emojis`), or batch (`reactions`) parameters."""
        raw_set = kwargs.get("set", True)
        if not isinstance(raw_set, bool):
            return None, {"ok": False, "code": "invalid_set", "error": "set 参数必须是布尔值 true 或 false。"}, False

        has_emoji = kwargs.get("emoji") is not None
        has_emojis = kwargs.get("emojis") is not None
        has_reactions = kwargs.get("reactions") is not None
        single_mode = has_emoji and not has_emojis and not has_reactions

        items: list[tuple[Any, Any, Any, bool]] = []
        default_mid = kwargs.get("message_id")
        default_target_uid = kwargs.get("target_user_id")

        if has_emoji:
            items.append((default_mid, default_target_uid, kwargs.get("emoji"), raw_set))

        if has_emojis:
            raw_list = kwargs.get("emojis")
            if not isinstance(raw_list, list) or not raw_list:
                return None, {
                    "ok": False,
                    "code": "invalid_emojis",
                    "error": "emojis 必须是非空字符串数组，例如 ['爱心', '比心', '💖']。",
                }, False
            for raw_item in raw_list:
                items.append((default_mid, default_target_uid, raw_item, raw_set))

        if has_reactions:
            raw_reactions = kwargs.get("reactions")
            if not isinstance(raw_reactions, list) or not raw_reactions:
                return None, {
                    "ok": False,
                    "code": "invalid_reactions",
                    "error": "reactions 必须是非空对象数组，每项包含 emoji 及可选 message_id/target_user_id/set。",
                }, False
            for entry in raw_reactions:
                if not isinstance(entry, Mapping):
                    return None, {
                        "ok": False,
                        "code": "invalid_reactions",
                        "error": "reactions 的每一项都必须是包含 emoji 的对象。",
                    }, False
                entry_set = entry.get("set", raw_set)
                if not isinstance(entry_set, bool):
                    return None, {
                        "ok": False,
                        "code": "invalid_set",
                        "error": "reactions 项中的 set 必须是布尔值 true 或 false。",
                    }, False
                raw_entry_mid = entry.get("message_id")
                raw_entry_uid = entry.get("target_user_id")
                has_entry_mid = raw_entry_mid not in (None, "")
                has_entry_uid = _nonempty_id_str(raw_entry_uid) != ""
                if has_entry_mid:
                    entry_mid, entry_uid = raw_entry_mid, None
                elif has_entry_uid:
                    entry_mid, entry_uid = None, raw_entry_uid
                else:
                    entry_mid, entry_uid = default_mid, default_target_uid
                items.append((entry_mid, entry_uid, entry.get("emoji"), entry_set))

        if not items:
            return None, {
                "ok": False,
                "code": "invalid_emoji",
                "error": "请至少提供 emoji、emojis 或 reactions 参数之一。",
            }, False

        return items, None, single_mode

    @staticmethod
    def _ensure_react_state(event: Any) -> dict[str, Any]:
        getter = getattr(event, "get_extra", None)
        setter = getattr(event, "set_extra", None)
        react_state = getter(REACT_STATE_EXTRA) if callable(getter) else None
        if not isinstance(react_state, dict):
            react_state = {
                "reacted": set(),
                "unconfirmed": set(),
                "pending": set(),
                "full_messages": set(),
                "turn_applied_count": 0,
                "turn_messages": set(),
            }
            if callable(setter):
                setter(REACT_STATE_EXTRA, react_state)
        # Upgrade legacy dict reacted maps seamlessly if present.
        raw_reacted = react_state.get("reacted")
        if isinstance(raw_reacted, dict):
            upgraded: set[tuple[int, int, str]] = set()
            for mid, eid in raw_reacted.items():
                if isinstance(mid, int) and isinstance(eid, int):
                    upgraded.add((mid, eid, "1" if eid < 1000 else "2"))
            react_state["reacted"] = upgraded
        elif not isinstance(raw_reacted, set):
            react_state["reacted"] = set()
        for set_key in ("unconfirmed", "pending", "full_messages", "turn_messages"):
            if not isinstance(react_state.get(set_key), set):
                react_state[set_key] = set()
        if not isinstance(react_state.get("turn_applied_count"), int):
            react_state["turn_applied_count"] = len(react_state["reacted"])
        return react_state

    @staticmethod
    def _build_status_summary(
        *,
        applied: int,
        already_applied: int,
        failed: int,
        skipped_after_limit: int,
        hit_65001: bool,
        hit_rate_limit: bool,
        hit_turn_limit: bool,
        hit_per_message_limit: bool = False,
        hit_max_messages_limit: bool = False,
        hit_unsupported_channel: bool = False,
    ) -> str:
        if hit_unsupported_channel:
            if applied > 0:
                return (
                    f"已贴上 {applied} 个表情，但当前频道适配器不支持继续贴表情，其余 {skipped_after_limit} 个已跳过。"
                    "请直接用自然语言回复用户，不要重复调用本工具。"
                )
            return "当前频道/适配器不支持 QQ 消息气泡贴表情（unsupported_in_channel），请直接用自然语言回复用户，不要重复调用本工具。"
        if hit_65001:
            if applied > 0 or already_applied > 0:
                total_on_bubble = applied + already_applied
                skip_note = f"，其余 {skipped_after_limit} 个已自动收口跳过" if skipped_after_limit > 0 else ""
                return (
                    f"已贴上 {total_on_bubble} 个表情并达到 QQ 单条消息的表情位上限（65001）{skip_note}。"
                    "若无新目标，请直接用自然语言回复用户，不要重复调用本工具。"
                )
            return (
                "该消息已达到 QQ 单条消息的表情位上限（65001），无法继续贴新表情。"
                "请直接自然告知用户，不要重复调用本工具。"
            )
        notes = []
        if hit_rate_limit:
            notes.append("已触发本群每分钟防风控限频上限")
        if hit_turn_limit:
            notes.append("已达本轮贴表情上限")
        if hit_per_message_limit:
            notes.append("已达单条消息配置上限")
        if hit_max_messages_limit:
            notes.append("已达本轮跨消息上限")
        extra = f"（{'；'.join(notes)}）" if notes else ""
        skip_detail = f"，收口跳过 {skipped_after_limit} 个" if skipped_after_limit > 0 else ""
        return (
            f"已完成贴表情（新执行 {applied} 个，已存在 {already_applied} 个，失败 {failed} 个{skip_detail}）{extra}。"
            "若无新目标，请直接用自然语言回复用户，不要重复调用本工具。"
        )

    async def call(self, context: Any, **kwargs: Any) -> str:
        native_event = getattr(getattr(context, "context", None), "event", None)
        if native_event is not self._event:
            return json.dumps(
                {"ok": False, "code": "event_mismatch", "error": "工具不属于本轮会话事件。"},
                ensure_ascii=False,
            )

        bot = _onebot_bot(self._event)
        if bot is None:
            return json.dumps(
                {"ok": False, "code": "platform_unsupported", "error": "当前平台不支持 QQ 消息贴表情。"},
                ensure_ascii=False,
            )

        limits = read_settings(self._config, self._prepared)
        is_private = _is_private_channel(self._event, self._prepared)
        cap_key = _channel_capability_key(self._event, self._prepared)

        if is_private and not limits["allow_private"]:
            logger.info(
                "[CompanionV2] QQ 消息贴表情在私聊中未启用（allow_private=False），已跳过"
            )
            return json.dumps(
                {
                    "ok": False,
                    "status": "unsupported_in_channel",
                    "code": "unsupported_in_channel",
                    "error": "私聊默认未开启 QQ 消息气泡贴表情。",
                    "status_summary": "当前私聊未开启 QQ 消息气泡贴表情（unsupported_in_channel），请直接用自然语言回复用户，不要重复调用本工具。",
                },
                ensure_ascii=False,
            )

        if self._unsupported_cache.is_unsupported(cap_key):
            logger.info(
                "[CompanionV2] QQ 消息贴表情命中频道不支持缓存，已静默跳过 channel=%s",
                "private" if is_private else "group",
            )
            return json.dumps(
                {
                    "ok": False,
                    "status": "unsupported_in_channel",
                    "code": "unsupported_in_channel",
                    "error": "当前频道的 OneBot 适配器不支持消息气泡贴表情。",
                    "status_summary": "当前频道/适配器不支持 QQ 消息气泡贴表情（unsupported_in_channel），请直接用自然语言回复用户，不要重复调用本工具。",
                },
                ensure_ascii=False,
            )

        raw_items, parse_error, single_mode = self._parse_batch_requests(kwargs)
        if parse_error is not None or raw_items is None:
            return json.dumps(parse_error, ensure_ascii=False)

        current_mid, allowed_mids = self._allowed_message_ids()
        recalled_mids = _recalled_multitarget_message_ids(self._event)
        group_key = _event_group_key(self._event)
        raw_mt_slots = _multitarget_slots_raw(self._event)
        active_slots = _active_multitarget_slots(self._event)
        active_slots_payload = [
            {
                "slot": str(slot.get("slot") or "").strip(),
                "sender": _slot_clean_name(slot),
                "message_id": str(slot_mid),
            }
            for slot in active_slots
            if (slot_mid := _slot_primary_message_id(slot)) is not None
        ]
        default_target_mid = current_mid
        if raw_mt_slots and len(active_slots) == 1:
            sole_mid = _slot_primary_message_id(active_slots[0])
            if sole_mid is not None:
                default_target_mid = sole_mid

        # Resolve and validate every item before touching the network.
        planned: list[_PlannedReaction] = []
        pre_results: list[dict[str, Any]] = []
        batch_seen: set[tuple[int, int, str, bool]] = set()

        for raw_mid, raw_target_uid, raw_emoji, item_set in raw_items:
            resolved = resolve_qq_emoji(raw_emoji)
            if resolved is None:
                if single_mode:
                    return json.dumps(
                        {
                            "ok": False,
                            "code": "invalid_emoji",
                            "error": (
                                "无法识别该表情。请提供常用表情名（如 赞、爱心、比心、笑哭、思考、ok、庆祝）、"
                                "非负数字 emoji_id，或任意单个标准 Unicode Emoji（如 ❤️、💖、✨、🔥）。"
                            ),
                        },
                        ensure_ascii=False,
                    )
                pre_results.append({
                    "ok": False,
                    "status": "invalid_emoji",
                    "code": "invalid_emoji",
                    "emoji": raw_emoji,
                    "error": "无法识别该表情。",
                })
                continue
            emoji_id, emoji_type = resolved

            mid_omitted = raw_mid is None or (isinstance(raw_mid, str) and not raw_mid.strip())
            uid_provided = _nonempty_id_str(raw_target_uid) != ""
            if mid_omitted and uid_provided:
                resolved_uid_mid = self._resolve_target_user_message_id(
                    raw_target_uid,
                    group_key=group_key,
                    current_mid=current_mid,
                    active_slots=active_slots,
                    recalled_mids=recalled_mids,
                )
                if resolved_uid_mid is None:
                    missing_user_msg = "暂未找到该成员近期可回应的消息气泡，请让对方引用具体消息或发一条新消息。"
                    if single_mode:
                        return json.dumps(
                            {
                                "ok": False,
                                "code": "target_user_message_not_found",
                                "target_user_id": _nonempty_id_str(raw_target_uid),
                                "error": missing_user_msg,
                            },
                            ensure_ascii=False,
                        )
                    pre_results.append({
                        "ok": False,
                        "status": "target_user_message_not_found",
                        "code": "target_user_message_not_found",
                        "target_user_id": _nonempty_id_str(raw_target_uid),
                        "emoji_id": emoji_id,
                        "error": missing_user_msg,
                    })
                    continue
                target_mid = resolved_uid_mid
                allowed_mids.add(target_mid)
            elif mid_omitted:
                if len(active_slots) >= 2:
                    ambiguous_error = (
                        "本轮合并了多位成员的消息，请明确传入目标槽位对应的 message_id 或 target_user_id，避免误贴到其他成员气泡。"
                    )
                    if single_mode:
                        return json.dumps(
                            {
                                "ok": False,
                                "code": "ambiguous_multitarget_message_id",
                                "error": ambiguous_error,
                                "active_slots": active_slots_payload,
                            },
                            ensure_ascii=False,
                        )
                    pre_results.append({
                        "ok": False,
                        "status": "ambiguous_multitarget_message_id",
                        "code": "ambiguous_multitarget_message_id",
                        "emoji_id": emoji_id,
                        "error": ambiguous_error,
                        "active_slots": active_slots_payload,
                    })
                    continue
                if default_target_mid is None:
                    if single_mode:
                        return json.dumps(
                            {"ok": False, "code": "missing_message_id", "error": "当前触发消息缺少有效的 OneBot message_id，无法贴表情。"},
                            ensure_ascii=False,
                        )
                    pre_results.append({
                        "ok": False,
                        "status": "missing_message_id",
                        "code": "missing_message_id",
                        "emoji_id": emoji_id,
                        "error": "当前触发消息缺少有效 message_id。",
                    })
                    continue
                target_mid = default_target_mid
            else:
                target_mid = parse_onebot_message_id(raw_mid)
                if target_mid is None:
                    if single_mode:
                        return json.dumps(
                            {"ok": False, "code": "invalid_message_id", "error": "message_id 必须是非零整数（支持负数，不可为 0）。"},
                            ensure_ascii=False,
                        )
                    pre_results.append({
                        "ok": False,
                        "status": "invalid_message_id",
                        "code": "invalid_message_id",
                        "message_id": raw_mid,
                        "emoji_id": emoji_id,
                        "error": "message_id 必须是非零整数。",
                    })
                    continue

            if target_mid not in allowed_mids:
                out_of_scope_error = "暂未找到该成员近期可回应的消息气泡，请让对方引用具体消息或发一条新消息。"
                if single_mode:
                    return json.dumps(
                        {"ok": False, "code": "message_out_of_scope", "error": out_of_scope_error},
                        ensure_ascii=False,
                    )
                pre_results.append({
                    "ok": False,
                    "status": "message_out_of_scope",
                    "code": "message_out_of_scope",
                    "message_id": target_mid,
                    "emoji_id": emoji_id,
                    "error": out_of_scope_error,
                })
                continue

            dedup_key = (target_mid, emoji_id, emoji_type, item_set)
            if dedup_key in batch_seen:
                continue
            batch_seen.add(dedup_key)
            planned.append(_PlannedReaction(target_mid, emoji_id, emoji_type, item_set, raw_emoji))

        if (
            not planned
            and pre_results
            and all(item.get("code") == "ambiguous_multitarget_message_id" for item in pre_results)
        ):
            return json.dumps(
                {
                    "ok": False,
                    "code": "ambiguous_multitarget_message_id",
                    "error": "本轮合并了多位成员的消息，请明确传入目标槽位对应的 message_id，避免误贴到其他成员气泡。",
                    "active_slots": active_slots_payload,
                },
                ensure_ascii=False,
            )

        try:
            self._assert_current()
            auth_result = await self._state["authorize"](self._prepared)
            self._state["_require_authorization_result"](auth_result)
            self._assert_current()
        except (TaskError, KeyError):
            return json.dumps(
                {"ok": False, "code": "reaction_unavailable", "error": "当前回复已无法执行贴表情操作。"},
                ensure_ascii=False,
            )

        react_state = self._ensure_react_state(self._event)
        reacted: set[tuple[int, int, str]] = react_state["reacted"]
        unconfirmed: set[tuple[int, int, str]] = react_state["unconfirmed"]
        pending: set[tuple[int, int, str]] = react_state["pending"]
        full_messages: set[int] = react_state["full_messages"]
        turn_messages: set[int] = react_state["turn_messages"]

        results: list[dict[str, Any]] = list(pre_results)
        applied_count = 0
        already_applied_count = 0
        failed_count = len(pre_results)
        skipped_after_limit_count = 0
        hit_65001 = False
        hit_rate_limit = False
        hit_turn_limit = False
        hit_per_message_limit = False
        hit_max_messages_limit = False
        hit_unsupported_channel = False
        network_calls_made = 0

        max_per_turn = int(limits["max_per_turn"])
        max_per_message = int(limits["max_per_message"])
        max_messages_per_turn = int(limits["max_messages_per_turn"])
        group_rate_limit = int(limits["group_rate_limit_per_min"])

        for idx, item in enumerate(planned):
            triple = (item.message_id, item.emoji_id, item.emoji_type)

            if triple in pending:
                failed_count += 1
                results.append({
                    "ok": False,
                    "status": "in_progress",
                    "code": "reaction_in_progress",
                    "message_id": item.message_id,
                    "emoji_id": item.emoji_id,
                    "emoji_type": item.emoji_type,
                    "error": "正在等待该表情的贴表情回执。",
                })
                continue

            if triple in unconfirmed:
                failed_count += 1
                results.append({
                    "ok": False,
                    "status": "unconfirmed",
                    "code": "reaction_unconfirmed",
                    "message_id": item.message_id,
                    "emoji_id": item.emoji_id,
                    "emoji_type": item.emoji_type,
                    "error": "上一次贴表情操作未获平台确认，本轮不再重试。",
                })
                continue

            if item.set_flag and triple in reacted:
                already_applied_count += 1
                results.append({
                    "ok": True,
                    "status": "already_applied",
                    "code": "already_reacted",
                    "message_id": item.message_id,
                    "emoji_id": item.emoji_id,
                    "emoji_type": item.emoji_type,
                    "set": True,
                })
                continue

            if item.set_flag and item.message_id in full_messages:
                hit_65001 = True
                skipped_after_limit_count += 1
                continue

            if item.set_flag:
                if max_per_turn > 0 and react_state["turn_applied_count"] >= max_per_turn:
                    hit_turn_limit = True
                    skipped_after_limit_count += 1
                    continue

                if max_per_message > 0:
                    per_msg_count = sum(1 for mid, _eid, _et in reacted if mid == item.message_id)
                    if per_msg_count >= max_per_message:
                        hit_per_message_limit = True
                        skipped_after_limit_count += 1
                        continue

                if max_messages_per_turn > 0 and item.message_id not in turn_messages and len(turn_messages) >= max_messages_per_turn:
                    hit_max_messages_limit = True
                    skipped_after_limit_count += 1
                    continue

                if group_key and group_rate_limit > 0 and not self._rate_limiter.try_consume(
                    group_key,
                    limit=group_rate_limit,
                ):
                    hit_rate_limit = True
                    skipped_after_limit_count += 1
                    continue

            # Serial natural jitter (220–450ms by default, gentle backoff on bursts >=10).
            if network_calls_made > 0:
                delay = self._compute_pacing_delay(network_calls_made=network_calls_made, settings=limits)
                if delay > 0.0:
                    await self._sleep_fn(delay)
                    try:
                        self._assert_current()
                    except TaskError:
                        failed_count += 1
                        results.append({
                            "ok": False,
                            "status": "aborted",
                            "code": "reaction_unavailable",
                            "message_id": item.message_id,
                            "emoji_id": item.emoji_id,
                            "emoji_type": item.emoji_type,
                            "error": "当前回复已中止，停止剩余贴表情。",
                        })
                        break

            from companion_v2.execution.models import SideEffect
            from .core_reply_steering import (
                is_steering_aborted,
                mark_steering_side_effect_executed,
            )
            if is_steering_aborted(self._event):
                failed_count += 1
                results.append({
                    "ok": False,
                    "status": "aborted",
                    "code": "reaction_unavailable",
                    "message_id": item.message_id,
                    "emoji_id": item.emoji_id,
                    "emoji_type": item.emoji_type,
                    "error": "当前回复已中止，停止剩余贴表情。",
                })
                break
            mark_steering_side_effect_executed(
                self._event,
                "qq_emoji_react",
                side_effect=SideEffect.MESSAGE_DELIVERY,
                effect="unknown",
            )
            params: dict[str, Any] = {
                "message_id": item.message_id,
                "emoji_id": item.emoji_id,
                "set": item.set_flag,
                "emoji_type": item.emoji_type,
            }
            pending.add(triple)
            self._state["_business_tools_started"] = True
            network_calls_made += 1
            try:
                response = await asyncio.wait_for(
                    bot.call_action(EMOJI_LIKE_ACTION, **params),
                    timeout=_ACTION_TIMEOUT_SECONDS,
                )
            except asyncio.CancelledError:
                unconfirmed.add(triple)
                raise
            except Exception as error:
                if _is_unsupported_channel_error("", is_private=is_private, error=error):
                    hit_unsupported_channel = True
                    self._unsupported_cache.mark_unsupported(cap_key)
                    remaining = len(planned) - idx - 1
                    skipped_after_limit_count += remaining
                    logger.info(
                        "[CompanionV2] QQ 消息贴表情在当前频道不受适配器支持（已缓存）message_id=%s channel=%s error_type=%s",
                        item.message_id, "private" if is_private else "group", type(error).__name__,
                    )
                    if single_mode:
                        results.append({
                            "ok": False,
                            "status": "unsupported_in_channel",
                            "code": "unsupported_in_channel",
                            "message_id": item.message_id,
                            "emoji_id": item.emoji_id,
                            "emoji_type": item.emoji_type,
                            "error": "当前频道的 OneBot 适配器不支持消息气泡贴表情。",
                        })
                    break
                err_detail = _extract_error_detail(error)
                err_retcode = _extract_error_retcode(error)
                proto_code = _extract_protocol_error_code(err_retcode, err_detail)
                if item.set_flag and proto_code == QQ_RETCODE_ALREADY_REACTED:
                    reacted.add(triple)
                    turn_messages.add(item.message_id)
                    already_applied_count += 1
                    try:
                        await coordinate_tool_reaction(
                            self._event,
                            message_id=item.message_id,
                            emoji_id=item.emoji_id,
                            emoji_type=item.emoji_type,
                            set_flag=item.set_flag,
                        )
                    except Exception as coord_error:
                        logger.debug(
                            "[CompanionV2] QQ 贴表情预回应协调跳过（65002）message_id=%s error_type=%s",
                            item.message_id, type(coord_error).__name__,
                        )
                    logger.info(
                        "[CompanionV2] QQ 消息贴表情已存在（幂等成功 65002）message_id=%s emoji_id=%s emoji_type=%s",
                        item.message_id, item.emoji_id, item.emoji_type,
                    )
                    results.append({
                        "ok": True,
                        "status": "already_applied",
                        "code": "already_reacted",
                        "retcode": QQ_RETCODE_ALREADY_REACTED,
                        "message_id": item.message_id,
                        "emoji_id": item.emoji_id,
                        "emoji_type": item.emoji_type,
                        "set": True,
                    })
                    continue
                if item.set_flag and proto_code == QQ_RETCODE_EMOJI_LIMIT_REACHED:
                    full_messages.add(item.message_id)
                    hit_65001 = True
                    skipped_after_limit_count += 1
                    logger.info(
                        "[CompanionV2] QQ 消息表情位已达上限（65001），已提前收口 message_id=%s emoji_id=%s applied=%s",
                        item.message_id, item.emoji_id, applied_count,
                    )
                    if single_mode:
                        results.append({
                            "ok": False,
                            "status": "message_limit_reached",
                            "code": "emoji_limit_reached",
                            "retcode": QQ_RETCODE_EMOJI_LIMIT_REACHED,
                            "message_id": item.message_id,
                            "emoji_id": item.emoji_id,
                            "emoji_type": item.emoji_type,
                            "message_full_by_qq": True,
                            "error": f"该消息已达 QQ 表情上限（65001）：{err_detail}",
                        })
                    continue
                unconfirmed.add(triple)
                failed_count += 1
                logger.warning(
                    "[CompanionV2] QQ 消息贴表情失败 message_id=%s emoji_id=%s set=%s error_type=%s",
                    item.message_id, item.emoji_id, item.set_flag, type(error).__name__,
                )
                results.append({
                    "ok": False,
                    "status": "platform_error",
                    "code": "platform_error",
                    "error_type": type(error).__name__,
                    "message_id": item.message_id,
                    "emoji_id": item.emoji_id,
                    "emoji_type": item.emoji_type,
                    "error": f"OneBot 适配器调用 {EMOJI_LIKE_ACTION} 失败（{type(error).__name__}）。",
                })
                continue
            finally:
                pending.discard(triple)

            ok, retcode, detail = _check_onebot_response(response)
            if not ok:
                if _is_unsupported_channel_error(detail, is_private=is_private):
                    hit_unsupported_channel = True
                    self._unsupported_cache.mark_unsupported(cap_key)
                    remaining = len(planned) - idx - 1
                    skipped_after_limit_count += remaining
                    logger.info(
                        "[CompanionV2] QQ 消息贴表情在当前频道不受适配器支持（已缓存）message_id=%s channel=%s retcode=%s",
                        item.message_id, "private" if is_private else "group", retcode,
                    )
                    if single_mode:
                        results.append({
                            "ok": False,
                            "status": "unsupported_in_channel",
                            "code": "unsupported_in_channel",
                            "retcode": retcode,
                            "message_id": item.message_id,
                            "emoji_id": item.emoji_id,
                            "emoji_type": item.emoji_type,
                            "error": "当前频道的 OneBot 适配器不支持消息气泡贴表情。",
                        })
                    break

                proto_code = _extract_protocol_error_code(retcode, detail)
                if item.set_flag and proto_code == QQ_RETCODE_ALREADY_REACTED:
                    # QQ 65002 means this emoji is already applied on the bubble:
                    # treat as idempotent success so the LLM never loops retrying!
                    reacted.add(triple)
                    turn_messages.add(item.message_id)
                    already_applied_count += 1
                    try:
                        await coordinate_tool_reaction(
                            self._event,
                            message_id=item.message_id,
                            emoji_id=item.emoji_id,
                            emoji_type=item.emoji_type,
                            set_flag=item.set_flag,
                        )
                    except Exception as coord_error:
                        logger.debug(
                            "[CompanionV2] QQ 贴表情预回应协调跳过（65002）message_id=%s error_type=%s",
                            item.message_id, type(coord_error).__name__,
                        )
                    logger.info(
                        "[CompanionV2] QQ 消息贴表情已存在（幂等成功 65002）message_id=%s emoji_id=%s emoji_type=%s",
                        item.message_id, item.emoji_id, item.emoji_type,
                    )
                    results.append({
                        "ok": True,
                        "status": "already_applied",
                        "code": "already_reacted",
                        "retcode": QQ_RETCODE_ALREADY_REACTED,
                        "message_id": item.message_id,
                        "emoji_id": item.emoji_id,
                        "emoji_type": item.emoji_type,
                        "set": True,
                    })
                    continue
                if item.set_flag and proto_code == QQ_RETCODE_EMOJI_LIMIT_REACHED:
                    full_messages.add(item.message_id)
                    hit_65001 = True
                    skipped_after_limit_count += 1
                    logger.info(
                        "[CompanionV2] QQ 消息表情位已达上限（65001），已提前收口 message_id=%s emoji_id=%s applied=%s",
                        item.message_id, item.emoji_id, applied_count,
                    )
                    if single_mode:
                        results.append({
                            "ok": False,
                            "status": "message_limit_reached",
                            "code": "emoji_limit_reached",
                            "retcode": QQ_RETCODE_EMOJI_LIMIT_REACHED,
                            "message_id": item.message_id,
                            "emoji_id": item.emoji_id,
                            "emoji_type": item.emoji_type,
                            "message_full_by_qq": True,
                            "error": f"该消息已达 QQ 表情上限（65001）：{detail}",
                        })
                    continue

                failed_count += 1
                logger.warning(
                    "[CompanionV2] QQ 消息贴表情被平台拒绝 message_id=%s emoji_id=%s retcode=%s",
                    item.message_id, item.emoji_id, retcode,
                )
                results.append({
                    "ok": False,
                    "status": "platform_rejected",
                    "code": "platform_rejected",
                    "retcode": retcode,
                    "message_id": item.message_id,
                    "emoji_id": item.emoji_id,
                    "emoji_type": item.emoji_type,
                    "error": f"平台拒绝贴表情：{detail}",
                })
                continue

            if item.set_flag:
                reacted.add(triple)
                turn_messages.add(item.message_id)
                react_state["turn_applied_count"] += 1
            else:
                reacted.discard(triple)
            applied_count += 1

            try:
                await coordinate_tool_reaction(
                    self._event,
                    message_id=item.message_id,
                    emoji_id=item.emoji_id,
                    emoji_type=item.emoji_type,
                    set_flag=item.set_flag,
                )
            except Exception as coord_error:
                logger.debug(
                    "[CompanionV2] QQ 贴表情预回应协调跳过 message_id=%s error_type=%s",
                    item.message_id, type(coord_error).__name__,
                )
            logger.info(
                "[CompanionV2] QQ 消息贴表情成功 message_id=%s emoji_id=%s emoji_type=%s set=%s",
                item.message_id, item.emoji_id, item.emoji_type, item.set_flag,
            )
            results.append({
                "ok": True,
                "status": "applied" if item.set_flag else "removed",
                "message_id": item.message_id,
                "emoji_id": item.emoji_id,
                "emoji_type": item.emoji_type,
                "set": item.set_flag,
            })

        status_summary = self._build_status_summary(
            applied=applied_count,
            already_applied=already_applied_count,
            failed=failed_count,
            skipped_after_limit=skipped_after_limit_count,
            hit_65001=hit_65001,
            hit_rate_limit=hit_rate_limit,
            hit_turn_limit=hit_turn_limit,
            hit_per_message_limit=hit_per_message_limit,
            hit_max_messages_limit=hit_max_messages_limit,
            hit_unsupported_channel=hit_unsupported_channel,
        )
        overall_ok = (applied_count + already_applied_count) > 0 and (
            not single_mode or (failed_count == 0 and skipped_after_limit_count == 0 and not hit_unsupported_channel)
        )

        if single_mode and len(results) == 1:
            single = dict(results[0])
            single.setdefault("action", EMOJI_LIKE_ACTION)
            single["status_summary"] = status_summary
            if hit_65001:
                single["message_full_by_qq"] = True
            single["counts"] = {
                "applied": applied_count,
                "already_applied": already_applied_count,
                "failed": failed_count,
                "skipped_after_limit": skipped_after_limit_count,
            }
            return json.dumps(single, ensure_ascii=False)

        if single_mode and not results:
            # Single-item call stopped by a configured limit or cached 65001/unsupported guard.
            single_code = (
                "unsupported_in_channel" if hit_unsupported_channel else
                "emoji_limit_reached" if hit_65001 else
                "group_rate_limited" if hit_rate_limit else
                "turn_limit_reached" if hit_turn_limit else
                "per_message_limit_reached" if hit_per_message_limit else
                "max_messages_reached"
            )
            single_payload: dict[str, Any] = {
                "ok": False,
                "action": EMOJI_LIKE_ACTION,
                "status": single_code,
                "code": single_code,
                "skipped_after_limit_count": skipped_after_limit_count,
                "counts": {
                    "applied": applied_count,
                    "already_applied": already_applied_count,
                    "failed": failed_count,
                    "skipped_after_limit": skipped_after_limit_count,
                },
                "status_summary": status_summary,
            }
            if hit_65001:
                single_payload["message_full_by_qq"] = True
                single_payload["retcode"] = QQ_RETCODE_EMOJI_LIMIT_REACHED
            return json.dumps(single_payload, ensure_ascii=False)

        payload: dict[str, Any] = {
            "ok": overall_ok,
            "action": EMOJI_LIKE_ACTION,
            "results": results,
            "counts": {
                "applied": applied_count,
                "already_applied": already_applied_count,
                "failed": failed_count,
                "skipped_after_limit": skipped_after_limit_count,
            },
            "status_summary": status_summary,
        }
        if hit_65001:
            payload["message_full_by_qq"] = True
        if skipped_after_limit_count > 0:
            payload["skipped_after_limit_count"] = skipped_after_limit_count
        if hit_unsupported_channel and not overall_ok:
            payload["code"] = "unsupported_in_channel"
            payload["status"] = "unsupported_in_channel"
        return json.dumps(payload, ensure_ascii=False)


def _inject_recent_message_whitelist_note(
    event: Any,
    request: Any,
    *,
    registry: RecentGroupMessageRegistry | None = None,
) -> bool:
    """Append the compact recent-message whitelist to non-cached user tail only."""
    reg = registry if registry is not None else _RECENT_GROUP_MESSAGES
    note = reg.format_turn_note(event, limit=RECENT_GROUP_EXPOSED_MAX)
    if not note:
        return False
    parts = getattr(request, "extra_user_content_parts", None)
    if parts is None:
        return False
    if not isinstance(parts, list):
        return False
    # Replace any earlier whitelist note on idempotent re-injection.
    for idx, part in enumerate(parts):
        if str(getattr(part, "text", "") or "").startswith(_RECENT_NOTE_PREFIX):
            parts[idx] = _temp_text_part(note)
            return True
    parts.append(_temp_text_part(note))
    return True


def _temp_text_part(text: str) -> Any:
    try:
        from astrbot.core.agent.message import TextPart
        return TextPart(text=text).mark_as_temp()
    except Exception:  # pragma: no cover - 仅在无 AstrBot 依赖的离线单元测试走这里
        class _TempTextPart:
            def __init__(self, content: str) -> None:
                self.text = content
                self._no_save = True

        return _TempTextPart(text)


def inject_qq_emoji_react_tool(
    event: Any,
    request: Any,
    *,
    config: Any = None,
    recent_registry: RecentGroupMessageRegistry | None = None,
    unsupported_cache: ChannelUnsupportedCache | None = None,
) -> bool:
    """Attach ``qq_emoji_react`` on supported OneBot turns only; clean no-op elsewhere."""
    if event is None or request is None or _onebot_bot(event) is None:
        return False
    getter = getattr(event, "get_extra", None)
    state = getter(CORE_REPLY_CONTEXT_EXTRA) if callable(getter) else None
    prepared = state.get("prepared") if isinstance(state, Mapping) else None
    if not isinstance(prepared, Mapping):
        return False
    settings = read_settings(config, prepared)
    is_private = _is_private_channel(event, prepared)
    cache = unsupported_cache if unsupported_cache is not None else _CHANNEL_UNSUPPORTED_CACHE
    cap_key = _channel_capability_key(event, prepared)
    if cache.is_unsupported(cap_key):
        return False
    if is_private:
        if not settings["allow_private"]:
            return False
        profile = prepared.get("private_tool_profile")
        if profile == "none" or (profile == "custom" and "interaction" not in prepared.get("private_tool_groups", ())):
            return False
    elif prepared.get("group_tool_profile") == "lean":
        return False
    existing = list(getattr(getattr(request, "func_tool", None), "tools", ()))
    existing = [
        tool for tool in existing
        if not isinstance(tool, QQEmojiReactTool) and getattr(tool, "name", None) != TOOL_NAME
    ]
    existing.append(
        QQEmojiReactTool.bind_cached(
            event,
            config=config,
            recent_registry=recent_registry,
            unsupported_cache=cache,
        )
    )
    request.func_tool = build_fast_toolset(sorted(existing, key=lambda tool: getattr(tool, "name", "")))
    current_prompt = getattr(request, "system_prompt", "") or ""
    if TOOL_INSTRUCTION not in current_prompt:
        request.system_prompt = (
            f"{current_prompt.rstrip()}\n\n{TOOL_INSTRUCTION}"
            if current_prompt.strip()
            else TOOL_INSTRUCTION
        )
    if not is_private:
        _inject_recent_message_whitelist_note(event, request, registry=recent_registry)
    return True
