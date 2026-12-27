"""通用语音扩展接入层（A 侧）。只支持 v1 受控协议，不包含任何专用词表或业务规则。"""
from __future__ import annotations

import asyncio
from typing import Any

from astrbot.api import logger

PLUGIN_NAME = "astrbot_plugin_companion_voice_nsfw"
TIMEOUT_SECONDS = 0.05


def _star_registry() -> list[Any]:
    try:
        from astrbot.core.star.star import star_registry
    except Exception:
        return []
    return list(star_registry)


def find_extension(context) -> Any | None:
    """Return the live plugin instance when loaded, activated and not terminated."""
    lookup = getattr(context, "get_registered_star", None)
    meta = lookup(PLUGIN_NAME) if callable(lookup) else None
    if meta is None:
        for item in _star_registry():
            if getattr(item, "name", None) == PLUGIN_NAME:
                meta = item
                break
    if meta is None or getattr(meta, "activated", True) is not True:
        return None
    instance = getattr(meta, "star_cls", None)
    if instance is None or getattr(instance, "_terminated", False):
        return None
    if not callable(getattr(instance, "suggest_v1", None)):
        return None
    return instance


def scope_ref(umo: str) -> str:
    """Opaque per-window reference. Both sides hash the same unified_msg_origin."""
    import hashlib
    return hashlib.sha256(str(umo or "").encode("utf-8", "ignore")).hexdigest()[:24]


async def request_suggestion(context, umo: str, *, segment_ref: str, language: str,
                             speech_text: str, provider_model: str,
                             local_rate: bool = False,
                             asmr: bool = False, singing: bool = False,
                             kind: str = "") -> dict | None:
    """Ask the extension once. Any failure, timeout or invalid reply means "no suggestion"."""
    instance = find_extension(context)
    if instance is None:
        logger.info("[CompanionV2][ext] skip reason=no_extension")
        return None
    ref = scope_ref(umo)
    try:
        eligible = getattr(instance, "eligible_v1", None)
        if callable(eligible):
            try:
                call = eligible(ref, 1, str(kind or ""))
            except TypeError:
                call = eligible(ref, 1)
            ok = await asyncio.wait_for(call, timeout=TIMEOUT_SECONDS)
            if not ok:
                logger.info("[CompanionV2][ext] skip reason=not_eligible")
                return None
        suggest = getattr(instance, "suggest_v1", None)
        if not callable(suggest):
            logger.info("[CompanionV2][ext] skip reason=no_method")
            return None
        result = await asyncio.wait_for(
            suggest({
                "v": 1, "scope_ref": ref, "segment_ref": segment_ref,
                "lang": language, "speech_text": speech_text,
                "provider_model": provider_model,
                "local_rate": bool(local_rate), "asmr": bool(asmr), "singing": bool(singing),
                "kind": str(kind or ""),
            }),
            timeout=TIMEOUT_SECONDS,
        )
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        logger.info("[CompanionV2][ext] skip reason=%s detail=%s", type(exc).__name__, str(exc)[:120])
        return None
    if find_extension(context) is not instance:
        logger.info("[CompanionV2][ext] skip reason=instance_changed")
        return None
    if not isinstance(result, dict):
        logger.info("[CompanionV2][ext] skip reason=no_result")
        return None
    return result
