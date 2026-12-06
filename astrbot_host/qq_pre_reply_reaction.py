# -*- coding: utf-8 -*-
"""QQ 表情预回应（NapCat / OneBot v11）。

聊天被唤醒、确认要回复之后，在等待 LLM 生成回复的这段时间里，给**触发回复的
那条入站消息**贴一个「处理中 / 等待」表情；回复发出后（或超时兜底）撤销。

设计依据（AstrBot 4.29.3 实测）：
- ``OnWaitingLLMRequestEvent`` 的官方语义是「消息确定要调用 LLM、尚未排队等锁」，
  只在真正要回复时触发，天然满足「未命中回复的不需要」。
- 陪伴小屋在 ``main.py`` 的「交由 AstrBot 核心回复管线」之前设置
  ``event.is_wake = True``；所有不回复的分支都在更早处 return。因此命中判据是
  ``is_wake`` + 核心回复上下文存在。
- 动作走 NapCat OneBot v11 扩展 ``set_msg_emoji_like``，用适配器自带的
  ``event.bot.call_action``；本机已装的 astrbot_plugin_parser 也是这么调的。

本模块只做宿主侧适配，不 import companion_v2，也不 import 具体平台事件类：
任何提供 ``bot.call_action`` / ``message_obj`` / ``get_extra`` 的对象都能驱动，
便于脱离 AstrBot 进程做离线试运行。所有失败都吞掉并记日志，绝不影响正常回复。
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from typing import Any

try:  # 在 AstrBot 内用宿主 logger；离线试运行时退回标准 logging
    from astrbot.api import logger
except Exception:  # pragma: no cover - 仅在独立试运行时走这里
    logger = logging.getLogger(__name__)


ACTION = "set_msg_emoji_like"
STATE_EXTRA = "_companion_v2_qq_pre_reply_reaction"
CORE_REPLY_CONTEXT_EXTRA_DEFAULT = "_companion_v2_core_reply_context"

CONFIG_KEY = "qq_pre_reply_reaction"

# 212=🤔 思考/处理中，324=👌 收到/等待，32=✅，351=👍，319=🎉，0=😲，14=🙂
MOOD_EMOJI_MAP: dict[str, int | None] = {
    "thinking": 212,
    "ok": 324,
    "thumbs_up": 351,
    "celebrate": 319,
    "surprised": 0,
    "smile": 14,
    "skip": None,
}
_PICKER_TIMEOUT_SECONDS = 1.5

DEFAULT_SETTINGS: dict[str, Any] = {
    "enabled": False,
    "emoji_id": 212,
    "emoji_type": "1",
    # 需求是「被唤醒、确定要回复的消息」就贴；陪伴小屋是否接管不是前置条件。
    # 真机实测：core_reply_context 在 OnWaitingLLMRequestEvent 时可能尚未写好
    # （陪伴小屋未接管的私聊尤其如此），默认 companion 会让功能几乎不生效。
    "scope": "all",
    "clear_after_reply": True,
    "timeout_seconds": 180,
    # auto_jev: 当 Laya 启用且可用时按语气动态挑选表情或跳过，不可用时无缝回落 emoji_id；
    # static: 始终使用固定配置的 emoji_id。
    "picker_mode": "auto_jev",
}

# 等待 action 完成的最长时间。适配器自身的 api_timeout_sec=180，若不设上限，
# NapCat 挂起会让 after_message_sent 钩子一直卡住，所以这里一律 2 秒封顶。
_ACTION_TIMEOUT_SECONDS = 2.0
_APPLY_WAIT_SECONDS = 2.0

# Keep the event until the reaction is cleared or the plugin shuts down.
_PENDING: dict[int, Any] = {}


def read_settings(config: Any) -> dict[str, Any]:
    """从插件配置里读本功能的一段，缺省值兜底 + 归一化。"""
    raw: Any = {}
    if isinstance(config, Mapping):
        raw = config.get(CONFIG_KEY, {})
    if not isinstance(raw, Mapping):
        raw = {}
    settings = dict(DEFAULT_SETTINGS)
    settings.update({key: raw[key] for key in DEFAULT_SETTINGS if key in raw})
    try:
        emoji_id = int(settings["emoji_id"])
    except (TypeError, ValueError):
        emoji_id = -1
    if emoji_id < 0:
        settings["enabled"] = False
    settings["emoji_id"] = emoji_id
    settings["enabled"] = bool(settings["enabled"])
    settings["clear_after_reply"] = bool(settings["clear_after_reply"])
    settings["emoji_type"] = str(settings["emoji_type"] or "").strip()
    settings["scope"] = "all" if str(settings["scope"]).strip() == "all" else "companion"
    raw_picker = str(settings.get("picker_mode") or "auto_jev").strip().lower()
    settings["picker_mode"] = "static" if raw_picker in {"static", "fixed"} else "auto_jev"
    try:
        timeout = float(settings["timeout_seconds"])
    except (TypeError, ValueError):
        timeout = float(DEFAULT_SETTINGS["timeout_seconds"])
    settings["timeout_seconds"] = max(5.0, min(timeout, 3600.0))
    return settings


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
) -> dict[str, Any]:
    params: dict[str, Any] = {
        "message_id": message_id,
        "emoji_id": settings["emoji_id"] if emoji_id is None else int(emoji_id),
        "set": value,
    }
    # 官方最小参数只有上面三个；emoji_type 与本机 parser 插件的既有调用保持一致。
    if settings.get("emoji_type"):
        params["emoji_type"] = settings["emoji_type"]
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


def _extract_turn_intent_bundle(event: Any, *, core_extra_key: str) -> Any | None:
    """Locate an already-computed TurnIntentBundle attached to ``event`` if present."""
    getter = getattr(event, "get_extra", None)
    if not callable(getter):
        return None
    for key in ("_companion_v2_turn_intent_bundle", "turn_intent_bundle"):
        candidate = getter(key)
        if candidate is not None and getattr(candidate, "source", None) == "laya_bundle":
            return candidate
    core_state = getter(core_extra_key)
    if isinstance(core_state, Mapping):
        direct = core_state.get("turn_intent_bundle")
        if direct is not None and getattr(direct, "source", None) == "laya_bundle":
            return direct
        prepared = core_state.get("prepared")
        if isinstance(prepared, Mapping):
            nested = prepared.get("turn_intent_bundle")
            if nested is not None and getattr(nested, "source", None) == "laya_bundle":
                return nested
    return None


def _emoji_from_turn_intent_bundle(bundle: Any) -> tuple[int | None, str]:
    posture = str(getattr(bundle, "turn_posture", "casual") or "casual").strip()
    tone = str(getattr(bundle, "turn_tone", "neutral") or "neutral").strip()
    media = str(getattr(bundle, "media_request", "none") or "none").strip()
    if posture in ("serious", "distressed", "hostile") or tone in ("stressed", "upset", "distant"):
        return None, "bundle:skip"
    if posture == "playful" or tone == "playful":
        return MOOD_EMOJI_MAP["smile"], "bundle:smile"
    if tone == "warm":
        return MOOD_EMOJI_MAP["thumbs_up"], "bundle:thumbs_up"
    if media != "none":
        return MOOD_EMOJI_MAP["ok"], "bundle:ok"
    return MOOD_EMOJI_MAP["thinking"], "bundle:thinking"


async def pick_pre_reply_emoji(
    event: Any,
    settings: Mapping[str, Any],
    *,
    laya_service: Any = None,
    timeout_seconds: float = _PICKER_TIMEOUT_SECONDS,
    core_extra_key: str = CORE_REPLY_CONTEXT_EXTRA_DEFAULT,
) -> tuple[int | None, str]:
    """Choose a mood-appropriate QQ reaction emoji (or skip) via TurnIntentBundle or optional Laya service.

    Reuses an existing ``TurnIntentBundle`` (0 extra RTT) when attached to the event,
    and silently falls back to ``settings["emoji_id"]`` whenever Laya is disabled,
    unavailable, times out, or returns an invalid answer.
    """
    default_emoji = int(settings["emoji_id"])
    if settings.get("picker_mode") != "auto_jev":
        return default_emoji, "static"
    bundle = _extract_turn_intent_bundle(event, core_extra_key=core_extra_key)
    if bundle is not None:
        return _emoji_from_turn_intent_bundle(bundle)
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
    scope_kind = "group" if getattr(getattr(event, "message_obj", None), "group_id", None) else "private"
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


async def _send_action(bot: Any, params: Mapping[str, Any]) -> bool:
    try:
        await asyncio.wait_for(
            bot.call_action(ACTION, **dict(params)),
            timeout=_ACTION_TIMEOUT_SECONDS)
        return True
    except Exception as error:  # 贴表情是纯附加反馈，失败绝不影响回复
        logger.warning("[CompanionV2] QQ 表情预回应动作失败，不影响回复 error_type=%s",
                       type(error).__name__)
        return False


async def _compensate_remove(bot: Any, entry: dict[str, Any], *, reason: str = "late_clear") -> bool:
    settings = entry["settings"]
    applied_emoji = entry.get("applied_emoji_id", settings["emoji_id"])
    if entry.get("removed") or not settings["clear_after_reply"] or applied_emoji is None:
        return False
    entry["removed"] = True
    params = _params(entry["message_id"], settings, value=False, emoji_id=applied_emoji)
    ok = await _send_action(bot, params)
    if ok:
        logger.info("[CompanionV2] QQ 表情预回应已补偿撤销 event_message_id=%s reason=%s",
                    entry["message_id"], reason)
    return ok


async def _send_static_reaction(bot: Any, entry: dict[str, Any]) -> bool:
    if entry.get("cleared"):
        return False
    settings = entry["settings"]
    emoji_id = entry["applied_emoji_id"]
    entry["send_started"] = True
    params = _params(entry["message_id"], settings, value=True, emoji_id=emoji_id)
    ok = await _send_action(bot, params)
    if ok:
        entry["applied"] = True
        if entry.get("clear_finished") and not entry.get("removed"):
            await _compensate_remove(bot, entry, reason="late_clear")
    return ok


async def _pick_and_send_reaction(
    bot: Any,
    event: Any,
    entry: dict[str, Any],
    *,
    laya_service: Any,
    core_extra_key: str = CORE_REPLY_CONTEXT_EXTRA_DEFAULT,
) -> bool:
    settings = entry["settings"]
    emoji_id, source = await pick_pre_reply_emoji(
        event, settings, laya_service=laya_service, core_extra_key=core_extra_key,
    )
    entry["picker_source"] = source
    if entry.get("cleared"):
        entry["applied_emoji_id"] = None
        return False
    if emoji_id is None:
        entry["applied_emoji_id"] = None
        logger.info("[CompanionV2] QQ 表情预回应按语义跳过 event_message_id=%s source=%s",
                    entry["message_id"], source)
        return False
    entry["applied_emoji_id"] = emoji_id
    entry["send_started"] = True
    params = _params(entry["message_id"], settings, value=True, emoji_id=emoji_id)
    ok = await _send_action(bot, params)
    if ok:
        entry["applied"] = True
        logger.info("[CompanionV2] QQ 表情预回应已贴 event_message_id=%s emoji_id=%s source=%s",
                    entry["message_id"], emoji_id, source)
        if entry.get("clear_finished") and not entry.get("removed"):
            await _compensate_remove(bot, entry, reason="late_clear")
    return ok


async def apply_pre_reply_reaction(
    event: Any,
    *,
    config: Any,
    core_extra_key: str = CORE_REPLY_CONTEXT_EXTRA_DEFAULT,
    laya_service: Any = None,
) -> bool:
    """命中回复时贴「处理中」或语气匹配表情。返回是否安排了贴表情动作。

    真正的 OneBot 调用（以及可选的 Laya 选表情）放在后台 task 里，避免在 LLM 请求前
    增加额外往返。收尾时 ``clear_pre_reply_reaction`` 会通过 ``cleared`` 标记与补偿撤销
    保证绝不会「先撤后贴」或残留卡死表情。
    """
    try:
        settings = read_settings(config)
        if not settings["enabled"]:
            return False
        if not _is_hit(event, core_extra_key=core_extra_key, scope=settings["scope"]):
            return False
        if isinstance(event.get_extra(STATE_EXTRA), Mapping):
            return False  # 同一事件只贴一次（分段/多钩子）
        bot = _onebot_bot(event)
        if bot is None:
            return False
        message_id = _inbound_message_id(event)
        if message_id is None:
            return False
        has_bundle = _extract_turn_intent_bundle(event, core_extra_key=core_extra_key) is not None
        use_picker = settings["picker_mode"] == "auto_jev" and (laya_service is not None or has_bundle)
        entry: dict[str, Any] = {
            "bot": bot,
            "message_id": message_id,
            "settings": settings,
            "applied_emoji_id": settings["emoji_id"],
            "picker_source": "static",
            "use_picker": use_picker,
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
        if use_picker:
            entry["apply_task"] = loop.create_task(
                _pick_and_send_reaction(
                    bot, event, entry, laya_service=laya_service, core_extra_key=core_extra_key,
                ))
        else:
            entry["apply_task"] = loop.create_task(_send_static_reaction(bot, entry))
            logger.info("[CompanionV2] QQ 表情预回应已贴 event_message_id=%s emoji_id=%s",
                        message_id, settings["emoji_id"])
        entry["timeout_task"] = loop.create_task(
            _timeout_clear(event, settings["timeout_seconds"]))
        _PENDING[id(event)] = event
        return True
    except Exception as error:
        logger.warning("[CompanionV2] QQ 表情预回应跳过，不影响回复 error_type=%s",
                       type(error).__name__)
        return False


async def _timeout_clear(event: Any, seconds: float) -> None:
    """回复始终没发出（模型失败 / 事件被丢弃）时，兜底把表情撤掉。"""
    try:
        await asyncio.sleep(seconds)
        await clear_pre_reply_reaction(event, reason="timeout")
    except asyncio.CancelledError:
        raise
    except Exception:
        logger.debug("[CompanionV2] QQ 表情预回应超时兜底跳过", exc_info=True)


async def clear_pre_reply_reaction(event: Any, *, reason: str = "reply_sent") -> bool:
    """回复发出（或不回复/超时）时撤销表情；幂等、异常隔离、零残留。"""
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
                    applied = bool(await asyncio.wait_for(
                        asyncio.shield(apply_task), timeout=_APPLY_WAIT_SECONDS)) or bool(entry.get("applied"))
                except Exception:
                    entry["cleared"] = True
                    entry["clear_finished"] = True
                    applied = bool(entry.get("applied"))

        entry["cleared"] = True
        settings = entry["settings"]
        applied_emoji = entry.get("applied_emoji_id", settings["emoji_id"])
        if not applied or entry.get("removed") or not settings["clear_after_reply"] or applied_emoji is None:
            if not applied:
                entry["clear_finished"] = True
            return False
        entry["removed"] = True
        params = _params(entry["message_id"], settings, value=False, emoji_id=applied_emoji)
        ok = await _send_action(entry["bot"], params)
        if ok:
            logger.info("[CompanionV2] QQ 表情预回应已撤销 event_message_id=%s reason=%s",
                        entry["message_id"], reason)
        return ok
    except Exception as error:
        logger.warning("[CompanionV2] QQ 表情预回应撤销跳过，不影响回复 error_type=%s",
                       type(error).__name__)
        return False


async def cancel_all_pre_reply_reactions() -> int:
    """Clear outstanding reactions when the plugin unloads."""
    events = tuple(_PENDING.values())
    if events:
        await asyncio.gather(*(clear_pre_reply_reaction(event, reason="plugin_shutdown")
                               for event in events))
    return len(events)
