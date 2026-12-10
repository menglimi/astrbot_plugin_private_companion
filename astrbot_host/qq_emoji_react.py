# -*- coding: utf-8 -*-
"""OneBot v11 / QQ 消息气泡贴表情（set_msg_emoji_like）LLM 工具。

当用户明确提出「给这条消息贴个表情」时，让模型可以直接调用 OneBot v11 的
``set_msg_emoji_like`` 动作给目标消息气泡贴 QQ 表情（区别于发送图库表情包图片）。

边界约束：
- 仅在 OneBot / aiocqhttp 平台且存在 ``bot.call_action`` 时暴露，非 OneBot 平台完全隐藏；
- 目标 ``message_id`` 接受有符号非零整数（兼容 OneBot v11 / NapCat / QQNT 的负数 ID），严格拒绝 0；
- 单轮每条目标消息最多贴 1 次；调用未确认或异常时不重试，返回结构化反馈，绝不中断回复。
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
import json
import logging
from typing import Any

from astrbot.core.agent.tool import FunctionTool, ToolSet

from companion_v2.execution.models import TaskError

from .core_reply import CORE_REPLY_CONTEXT_EXTRA, assert_core_reply_connection
from .qq_pre_reply_reaction import (
    ACTION as EMOJI_LIKE_ACTION,
    STATE_EXTRA as PRE_REPLY_REACTION_STATE_EXTRA,
    _inbound_message_id,
    _onebot_bot,
    coordinate_tool_reaction,
    preserve_pre_reply_emoji,
)


try:  # 在 AstrBot 内用宿主 logger；离线试运行时退回标准 logging
    from astrbot.api import logger
except Exception:  # pragma: no cover - 仅在独立试运行时走这里
    logger = logging.getLogger(__name__)


TOOL_NAME = "qq_emoji_react"
REACT_STATE_EXTRA = "_companion_v2_qq_emoji_react_state"
_ACTION_TIMEOUT_SECONDS = 5.0
_MAX_SIGNED_INT64 = (1 << 63) - 1

TOOL_DESCRIPTION = (
    "给当前 QQ 会话里的消息气泡贴（或取消）一个 QQ 表情回应（OneBot set_msg_emoji_like）。"
    "当对方明确要求「给这条消息贴个表情」「给消息贴个赞/爱心」等气泡回应时调用；"
    "这与发送表情包图片不同。默认贴在触发本轮回复的那条消息上，每条消息本轮最多贴一次。"
    "若平台返回失败或不支持，请如实说明，不要假装已经贴上，也不要重复重试。"
)

TOOL_INSTRUCTION = (
    "【QQ 消息贴表情】对方明确要求给消息气泡贴表情（如「给这条消息贴个表情」「贴个赞」）时，"
    "可调用 qq_emoji_react（支持常用表情名或 QQ 数字 emoji_id，省略 message_id 即贴在当前触发消息上）。"
    "若工具返回失败或平台不支持，如实说明，不编造已贴成功。"
)

TOOL_PARAMETERS: dict[str, Any] = {
    "type": "object",
    "properties": {
        "emoji": {
            "type": "string",
            "description": (
                "表情名称或 QQ 数字 emoji_id（如：赞、点赞、爱心、比心、笑哭、微笑、可爱、思考、"
                "ok、收到、打勾、庆祝、鼓掌、玫瑰、惊讶、拥抱、加油、狗头、星星眼、吃糖、敲敲，或数字如 76、66、124、212）。"
            ),
        },
        "message_id": {
            "type": "string",
            "description": "可选：本轮触发消息或已验证引用的 OneBot 消息 ID（支持负数）；省略时默认当前触发消息。",
        },
        "set": {
            "type": "boolean",
            "description": "可选：true 表示贴表情（默认），false 表示取消贴表情。",
        },
    },
    "required": ["emoji"],
    "additionalProperties": False,
}

# OneBot v11 / NapCat / QQNT 官方校验常用表情映射：(emoji_id, emoji_type, aliases)。
# emoji_type="1" 为 QQ 系统表情（EmojiType=1 / NapCat QSid），emoji_type="2" 为标准 Unicode 码点。
_EMOJI_ALIAS_GROUPS: tuple[tuple[int, str, tuple[str, ...]], ...] = (
    (76, "1", ("赞", "点赞", "强", "棒", "好棒", "厉害", "666", "牛", "thumbs_up", "thumbsup", "like", "good", "👍")),
    (66, "1", ("爱心", "心", "红心", "喜欢", "heart", "love", "❤", "♥", "💖", "💗")),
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
    (318, "1", ("崇拜", "星星眼", "期待", "star", "🤩", "✨")),
    (128064, "2", ("围观", "在看", "已读", "eyes", "👀")),
    (9203, "2", ("等待", "处理中", "沙漏", "hourglass", "⏳")),
    (128293, "2", ("fire", "🔥")),
)

_EMOJI_ALIASES: dict[str, tuple[int, str]] = {
    alias.casefold(): (emoji_id, emoji_type)
    for emoji_id, emoji_type, aliases in _EMOJI_ALIAS_GROUPS
    for alias in aliases
}


def resolve_qq_emoji(raw_emoji: Any) -> tuple[int, str] | None:
    """Resolve a friendly emoji name, Unicode emoji, or numeric QQ emoji_id."""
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
        if codepoint >= 0x2000 and not (0x4E00 <= codepoint <= 0x9FFF):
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


def _preserve_pre_reply_if_same_emoji(
    event: Any,
    message_id: int,
    emoji_id: int,
    emoji_type: str = "1",
) -> bool:
    """Avoid having after_message_sent clear the exact emoji the model just stuck."""
    return preserve_pre_reply_emoji(
        event,
        message_id=message_id,
        emoji_id=emoji_id,
        emoji_type=emoji_type,
    )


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


class QQEmojiReactTool(FunctionTool):
    """Event-scoped OneBot v11 tool for sticking a QQ bubble emoji reaction."""

    def __init__(self, event: Any):
        super().__init__(
            name=TOOL_NAME,
            description=TOOL_DESCRIPTION,
            parameters=TOOL_PARAMETERS,
        )
        self._event = event
        self._state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        self._prepared = self._state.get("prepared") if isinstance(self._state, Mapping) else None

    def _assert_current(self):
        current = self._event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        if (not isinstance(current, Mapping) or current is not self._state
                or current.get("prepared") is not self._prepared
                or current.get("silent_suppressed") or current.get("reply_interrupted")
                or (current.get("group_participation") or {}).get("mode") == "skip"
                or self._event.is_stopped()):
            raise TaskError("core_tool_context_changed", "this reaction requires an active reply")
        assert_core_reply_connection(self._event)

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

        resolved = resolve_qq_emoji(kwargs.get("emoji"))
        if resolved is None:
            return json.dumps(
                {
                    "ok": False,
                    "code": "invalid_emoji",
                    "error": "无法识别该表情。请提供常用表情名（如 赞、爱心、笑哭、思考、ok、庆祝）或非负数字 emoji_id。",
                },
                ensure_ascii=False,
            )
        emoji_id, emoji_type = resolved

        raw_set = kwargs.get("set", True)
        if not isinstance(raw_set, bool):
            return json.dumps(
                {"ok": False, "code": "invalid_set", "error": "set 参数必须是布尔值 true 或 false。"},
                ensure_ascii=False,
            )
        set_flag = raw_set

        raw_mid = kwargs.get("message_id")
        if raw_mid is None or (isinstance(raw_mid, str) and not raw_mid.strip()):
            target_mid = _inbound_message_id(self._event)
            if target_mid is None:
                return json.dumps(
                    {"ok": False, "code": "missing_message_id", "error": "当前触发消息缺少有效的 OneBot message_id，无法贴表情。"},
                    ensure_ascii=False,
                )
        else:
            target_mid = parse_onebot_message_id(raw_mid)
            if target_mid is None:
                return json.dumps(
                    {"ok": False, "code": "invalid_message_id", "error": "message_id 必须是非零整数（支持负数，不可为 0）。"},
                    ensure_ascii=False,
                )

        captured = self._prepared.get("native_input") if isinstance(self._prepared, Mapping) else None
        quoted = {parse_onebot_message_id(quote.message_id) for quote in getattr(captured, "quotes", ())}
        if target_mid != _inbound_message_id(self._event) and target_mid not in quoted:
            return json.dumps(
                {"ok": False, "code": "message_out_of_scope", "error": "只能给本轮消息或已验证的引用消息贴表情。"},
                ensure_ascii=False,
            )
        try:
            self._assert_current()
            result = await self._state["authorize"](self._prepared)
            self._state["_require_authorization_result"](result)
            self._assert_current()
        except (TaskError, KeyError):
            return json.dumps(
                {"ok": False, "code": "reaction_unavailable", "error": "当前回复已无法执行贴表情操作。"},
                ensure_ascii=False,
            )

        getter = getattr(self._event, "get_extra", None)
        setter = getattr(self._event, "set_extra", None)
        react_state = getter(REACT_STATE_EXTRA) if callable(getter) else None
        if not isinstance(react_state, dict):
            react_state = {"reacted": {}, "unconfirmed": set()}
            if callable(setter):
                setter(REACT_STATE_EXTRA, react_state)
        reacted: dict[int, int] = react_state.setdefault("reacted", {})
        unconfirmed: set[int] = react_state.setdefault("unconfirmed", set())
        pending = react_state.setdefault("pending", set())
        if target_mid in pending:
            return json.dumps(
                {"ok": False, "code": "reaction_in_progress", "error": "正在等待该消息的贴表情回执。"},
                ensure_ascii=False,
            )
        if target_mid in unconfirmed:
            return json.dumps(
                {
                    "ok": False,
                    "code": "reaction_unconfirmed",
                    "message_id": target_mid,
                    "error": "上一次贴表情操作未获平台确认，本轮不再重试。",
                },
                ensure_ascii=False,
            )

        if set_flag and target_mid in reacted:
            return json.dumps(
                {
                    "ok": False,
                    "code": "already_reacted",
                    "message_id": target_mid,
                    "emoji_id": reacted[target_mid],
                    "error": "本轮已经给这条消息贴过表情，每条消息每轮最多贴一次。",
                },
                ensure_ascii=False,
            )

        params: dict[str, Any] = {
            "message_id": target_mid,
            "emoji_id": emoji_id,
            "set": set_flag,
            "emoji_type": emoji_type,
        }
        pending.add(target_mid)
        self._state["_business_tools_started"] = True
        try:
            response = await asyncio.wait_for(
                bot.call_action(EMOJI_LIKE_ACTION, **params),
                timeout=_ACTION_TIMEOUT_SECONDS,
            )
        except asyncio.CancelledError:
            unconfirmed.add(target_mid)
            raise
        except Exception as error:
            unconfirmed.add(target_mid)
            logger.warning(
                "[CompanionV2] QQ 消息贴表情失败 message_id=%s emoji_id=%s set=%s error_type=%s",
                target_mid, emoji_id, set_flag, type(error).__name__,
            )
            return json.dumps(
                {
                    "ok": False,
                    "code": "platform_error",
                    "error_type": type(error).__name__,
                    "message_id": target_mid,
                    "emoji_id": emoji_id,
                    "error": f"OneBot 适配器调用 {EMOJI_LIKE_ACTION} 失败（{type(error).__name__}）。",
                },
                ensure_ascii=False,
            )
        finally:
            pending.discard(target_mid)

        ok, retcode, detail = _check_onebot_response(response)
        if not ok:
            logger.warning(
                "[CompanionV2] QQ 消息贴表情被平台拒绝 message_id=%s emoji_id=%s retcode=%s",
                target_mid, emoji_id, retcode,
            )
            return json.dumps(
                {
                    "ok": False,
                    "code": "platform_rejected",
                    "retcode": retcode,
                    "message_id": target_mid,
                    "emoji_id": emoji_id,
                    "error": f"平台拒绝贴表情：{detail}",
                },
                ensure_ascii=False,
            )

        if set_flag:
            reacted[target_mid] = emoji_id
        else:
            reacted.pop(target_mid, None)
        try:
            await coordinate_tool_reaction(
                self._event,
                message_id=target_mid,
                emoji_id=emoji_id,
                emoji_type=emoji_type,
                set_flag=set_flag,
            )
        except Exception as coord_error:
            logger.debug(
                "[CompanionV2] QQ 贴表情预回应协调跳过 message_id=%s error_type=%s",
                target_mid, type(coord_error).__name__,
            )
        logger.info(
            "[CompanionV2] QQ 消息贴表情成功 message_id=%s emoji_id=%s emoji_type=%s set=%s",
            target_mid, emoji_id, emoji_type, set_flag,
        )
        return json.dumps(
            {
                "ok": True,
                "action": EMOJI_LIKE_ACTION,
                "message_id": target_mid,
                "emoji_id": emoji_id,
                "emoji_type": emoji_type,
                "set": set_flag,
            },
            ensure_ascii=False,
        )


def inject_qq_emoji_react_tool(event: Any, request: Any) -> bool:
    """Attach ``qq_emoji_react`` on OneBot turns only; clean no-op elsewhere."""
    if event is None or request is None or _onebot_bot(event) is None:
        return False
    getter = getattr(event, "get_extra", None)
    state = getter(CORE_REPLY_CONTEXT_EXTRA) if callable(getter) else None
    prepared = state.get("prepared") if isinstance(state, Mapping) else None
    if not isinstance(prepared, Mapping):
        return False
    if prepared.get("channel") == "private":
        profile = prepared.get("private_tool_profile")
        if profile == "none" or (profile == "custom" and "interaction" not in prepared.get("private_tool_groups", ())):
            return False
    elif prepared.get("group_tool_profile") in ("lean", "standard"):
        return False
    existing = list(getattr(getattr(request, "func_tool", None), "tools", ()))
    existing = [
        tool for tool in existing
        if not isinstance(tool, QQEmojiReactTool) and getattr(tool, "name", None) != TOOL_NAME
    ]
    existing.append(QQEmojiReactTool(event))
    request.func_tool = ToolSet(tools=sorted(existing, key=lambda tool: getattr(tool, "name", "")))
    current_prompt = getattr(request, "system_prompt", "") or ""
    if TOOL_INSTRUCTION not in current_prompt:
        request.system_prompt = (
            f"{current_prompt.rstrip()}\n\n{TOOL_INSTRUCTION}"
            if current_prompt.strip()
            else TOOL_INSTRUCTION
        )
    return True
