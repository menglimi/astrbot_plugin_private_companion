"""Unified private-chat bridge for indoor/scene whispers.

Routes owner-private scene whispers (e.g. Android ``POST /map/api/scene/chat``
or Map Companion's optional callback) through the user's real companion persona
LLM, unified AstrBot private conversation (``{platform}:FriendMessage:{uid}``),
and V2 private companion memory/observations — instead of an isolated template
bot. Falls back cleanly to ``None`` when no active private binding or chat
provider is available so callers can gracefully degrade to standalone behavior.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import inspect
import json
import logging
from typing import Any
import uuid

from companion_v2.together.models import NativeRoomBinding, RoomSession

logger = logging.getLogger(__name__)

_SCENE_WHISPER_PROMPT = (
    "你正与用户在你们的专属室内/陪伴空间里轻声聊天。"
    "沿用当前人格、关系距离与自然口语，用一到三句简短温暖的日常回应接住对方的话，"
    "结合所在房间与天气氛围自然作答，不播报系统字段、不加舞台动作、不输出 <pc_tts> 或 Markdown。"
)


def _clean(value: Any, limit: int = 240) -> str:
    return " ".join(str(value or "").split()).strip()[:limit]


async def handle_unified_scene_chat(
    *,
    together_service: Any,
    user_id: str,
    text: str,
    scene_snapshot: dict[str, Any] | None = None,
    reality_api: Any = None,
    timeout_seconds: float = 45.0,
) -> dict[str, Any] | None:
    """Generate a real persona reply synced to the user's unified private QQ session.

    Returns ``{"reply_text", "role_name", "synced_conversation", "unified_msg_origin",
    "conversation_id"}`` on success, or ``None`` if unified chat is unavailable.
    """
    uid = _clean(user_id, 80)
    whisper = str(text or "").strip()[:1200]
    if not uid or not whisper or together_service is None:
        return None

    binding_dict: dict[str, Any] | None = None
    resolver = getattr(together_service, "_resolve_native_v2_binding", None)
    if callable(resolver):
        try:
            binding_dict = await resolver(uid)
        except Exception as exc:
            logger.debug("[TogetherCompanion] 室内轻语解析 V2 绑定失败: %s", _clean(exc, 160))
            binding_dict = None

    binding = NativeRoomBinding(**binding_dict) if isinstance(binding_dict, dict) else None
    room = RoomSession(
        room_id=f"scene-{uuid.uuid4().hex[:12]}",
        ticket_token="",
        mode="call",
        user_id=uid,
        websocket=None,
        native_v2=binding,
    )

    chat_provider = None
    provider_getter = getattr(together_service, "_room_chat_provider", None)
    if callable(provider_getter):
        chat_provider = provider_getter(room)
    if chat_provider is None or not callable(getattr(chat_provider, "text_chat", None)):
        return None

    # Prime recent unified private QQ conversation turns so indoor whispers share exact context.
    primer = getattr(together_service, "_prime_astrbot_room_history", None)
    if callable(primer):
        try:
            await asyncio.wait_for(primer(room), timeout=3.0)
        except Exception:
            pass

    persona_prompt = ""
    if binding is not None and binding.prompt:
        persona_prompt = binding.prompt
    else:
        persona_getter = getattr(together_service, "_persona_prompt_cached", None)
        if callable(persona_getter):
            try:
                persona_prompt = str(await persona_getter() or "")
            except Exception:
                persona_prompt = ""

    scene_parts: list[str] = []
    if isinstance(scene_snapshot, dict):
        place_obj = scene_snapshot.get("place") if isinstance(scene_snapshot.get("place"), dict) else {}
        presence_obj = scene_snapshot.get("presence") if isinstance(scene_snapshot.get("presence"), dict) else {}
        world_obj = scene_snapshot.get("world") if isinstance(scene_snapshot.get("world"), dict) else {}
        weather = scene_snapshot.get("weather") if isinstance(scene_snapshot.get("weather"), dict) else {}
        place_name = _clean(
            scene_snapshot.get("place_name")
            or scene_snapshot.get("location_name")
            or place_obj.get("name")
            or world_obj.get("name"),
            60,
        )
        room_name = _clean(
            scene_snapshot.get("room_name")
            or presence_obj.get("room_name")
            or presence_obj.get("room_id"),
            60,
        )
        w_cond = _clean(weather.get("condition") or weather.get("label"), 40)
        w_temp = weather.get("temperature_c")
        if place_name:
            scene_parts.append(f"地点：{place_name}")
        if room_name:
            scene_parts.append(f"当前房间：{room_name}")
        if w_cond:
            temp_str = f" {round(float(w_temp))}°C" if isinstance(w_temp, (int, float)) else ""
            scene_parts.append(f"天气：{w_cond}{temp_str}")

    prompt_sections = [persona_prompt, _SCENE_WHISPER_PROMPT]
    if scene_parts:
        prompt_sections.append("当前室内陪伴场景：" + "；".join(scene_parts))

    if binding is not None:
        try:
            from .native_context import room_background
            bg = await asyncio.wait_for(room_background(together_service, room, whisper), timeout=3.0)
            if bg:
                prompt_sections.append(bg)
        except Exception:
            pass

    system_prompt = "\n\n".join(part for part in prompt_sections if str(part or "").strip())
    contexts = [dict(item) for item in room.history]

    tracked = getattr(together_service, "_tracked_text_chat", None)
    try:
        if callable(tracked):
            response = await tracked(
                chat_provider,
                task="together_scene_whisper",
                prompt=whisper,
                system_prompt=system_prompt,
                contexts=contexts,
                timeout=timeout_seconds,
            )
        else:
            response = await asyncio.wait_for(
                chat_provider.text_chat(prompt=whisper, system_prompt=system_prompt, contexts=contexts),
                timeout=timeout_seconds,
            )
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        logger.warning("[TogetherCompanion] 室内轻语统一对话调用失败: %s", _clean(exc, 180))
        return None

    raw_reply = str(getattr(response, "completion_text", "") or "").strip()
    cleaner = getattr(together_service, "_clean_model_text", None)
    if callable(cleaner):
        raw_reply = cleaner(raw_reply)
    splitter = getattr(together_service, "_split_tts_payload", None)
    if callable(splitter):
        _spoken, visible = splitter(raw_reply)
        reply_text = (visible or raw_reply).strip()
    else:
        reply_text = raw_reply
    if not reply_text:
        return None

    # Sync back to the exact unified AstrBot private conversation!
    synced_conversation = False
    unified_msg_origin = ""
    conversation_id = ""
    resolver_conv = getattr(together_service, "_resolve_astrbot_conversation", None)
    if callable(resolver_conv):
        try:
            manager, umo, cid = await resolver_conv(room, create=False)
            unified_msg_origin = str(umo or "")
            conversation_id = str(cid or "")
            add_pair = getattr(manager, "add_message_pair", None) if manager is not None else None
            if unified_msg_origin and conversation_id and callable(add_pair):
                prefix = "【室内空间轻语】\n"
                await add_pair(
                    conversation_id,
                    {"role": "user", "content": prefix + whisper},
                    {"role": "assistant", "content": prefix + reply_text},
                )
                synced_conversation = True
                logger.info(
                    "[TogetherCompanion] 室内轻语已同步至统一私聊会话: conversation=%s user=%s",
                    conversation_id[:10],
                    uid,
                )
        except Exception as exc:
            logger.debug("[TogetherCompanion] 室内轻语同步 AstrBot 会话失败: %s", _clean(exc, 160))

    # Also record into V2 private companion observations when host API is available.
    if reality_api is not None:
        recorder = getattr(reality_api, "record_reality_touch_output", None)
        if callable(recorder):
            try:
                now_ts = datetime.now(timezone.utc).timestamp()
                summary = f"[室内空间轻语] 用户：{whisper} / 回复：{reply_text}"
                res = recorder(
                    uid,
                    summary[:600],
                    source="mobile_scene_whisper",
                    delivered_at=now_ts,
                    operation_key=f"scene-whisper-{uuid.uuid4().hex[:12]}",
                )
                if inspect.isawaitable(res):
                    await res
            except Exception as exc:
                logger.debug("[TogetherCompanion] 室内轻语写入 V2 观察降级: %s", _clean(exc, 160))

    bot_name_getter = getattr(together_service, "_room_bot_name", None)
    role_name = bot_name_getter(room) if callable(bot_name_getter) else "伙伴"

    return {
        "reply_text": reply_text,
        "role_name": _clean(role_name, 60) or "伙伴",
        "synced_conversation": synced_conversation,
        "unified_msg_origin": unified_msg_origin,
        "conversation_id": conversation_id,
    }


def _find_map_companion_registrar(context: Any) -> Any | None:
    """Locate ``map_companion``'s ``register_scene_chat_handler`` without importing it."""
    if context is None:
        return None
    getter = getattr(context, "get_all_stars", None)
    if not callable(getter):
        return None
    try:
        stars = getter()
    except Exception:
        return None
    for star in stars or ():
        ident = getattr(star, "root_dir_name", None) or getattr(star, "name", None)
        if ident != "astrbot_plugin_map_companion":
            continue
        if getattr(star, "activated", True) is False:
            continue
        plugin_obj = getattr(star, "star_cls", None)
        if plugin_obj is None:
            continue
        for candidate in (
            getattr(plugin_obj, "api", None),
            getattr(plugin_obj, "service", None),
            plugin_obj,
        ):
            registrar = getattr(candidate, "register_scene_chat_handler", None)
            if callable(registrar):
                return registrar
    return None


def _resolve_default_private_user_id(together_service: Any, payload: dict[str, Any]) -> str:
    explicit = _clean(payload.get("user_id") or payload.get("target_user_id"), 80)
    if explicit:
        return explicit
    primary = _clean(getattr(together_service, "primary_user_id", ""), 80)
    if primary:
        return primary
    controller = getattr(together_service, "controller", None)
    cfg = getattr(controller, "config", None) if controller is not None else None
    if isinstance(cfg, dict):
        for key in ("primary_user_id", "owner_user_id"):
            val = _clean(cfg.get(key), 80)
            if val:
                return val
    return ""


def register_map_companion_scene_chat_bridge(
    together_service: Any,
    *,
    reality_api: Any = None,
) -> bool:
    """Attach the unified private-chat bridge to ``map_companion`` if installed."""
    context = getattr(together_service, "context", None)
    registrar = _find_map_companion_registrar(context)
    if registrar is None:
        return False

    async def _scene_chat_bridge(
        payload: dict[str, Any],
        scene_snapshot: dict[str, Any],
    ) -> dict[str, Any] | None:
        if not isinstance(payload, dict):
            return None
        if str(payload.get("reply_text_override") or "").strip():
            return None
        text = str(payload.get("text") or payload.get("message") or "").strip()
        if not text:
            return None
        uid = _resolve_default_private_user_id(together_service, payload)
        if not uid:
            return None
        api = reality_api
        if api is None:
            getter = getattr(together_service, "v2_host_api", None)
            if callable(getter):
                try:
                    api = getter()
                except Exception:
                    api = None
        result = await handle_unified_scene_chat(
            together_service=together_service,
            user_id=uid,
            text=text,
            scene_snapshot=scene_snapshot if isinstance(scene_snapshot, dict) else None,
            reality_api=api,
        )
        if not result or not str(result.get("reply_text") or "").strip():
            return None
        return {"reply": str(result["reply_text"]).strip()}

    try:
        registrar(_scene_chat_bridge)
        logger.info("[TogetherCompanion] 已向陪伴地图挂载统一私聊室内轻语桥接")
        return True
    except Exception as exc:
        logger.debug("[TogetherCompanion] 挂载陪伴地图室内轻语桥接失败: %s", _clean(exc, 160))
        return False


def unregister_map_companion_scene_chat_bridge(together_service: Any) -> bool:
    """Best-effort detach of the unified scene-chat hook on runtime shutdown."""
    context = getattr(together_service, "context", None)
    registrar = _find_map_companion_registrar(context)
    if registrar is None:
        return False
    try:
        registrar(None)
        return True
    except Exception:
        return False


__all__ = [
    "handle_unified_scene_chat",
    "register_map_companion_scene_chat_bridge",
    "unregister_map_companion_scene_chat_bridge",
]
