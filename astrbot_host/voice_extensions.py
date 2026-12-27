"""中文 Drama 3 语音扩展。仅向配置指定且同意处理当前窗口的实例提交台词。"""

from __future__ import annotations

import asyncio
import hashlib
import inspect
import logging

from companion_v2.conversation.voice_prosody import PITCH_MAX, PITCH_MIN

from .fish_audio import fish_model_family

logger = logging.getLogger(__name__)
TIMEOUT_SECONDS = 0.05
DRAMA_CUES = {
    "soft_breath": "[soft breath]",
    "breathy": "[breathy]",
    "shaky_breath": "[shaky breath]",
    "breathing": "[breathing]",
    "gasp": "[gasp]",
    "panting": "[panting]",
    "pause": "[pause]",
}


def find_extension(context, plugin_id: str):
    lookup = getattr(context, "get_registered_star", None)
    if not plugin_id or not callable(lookup):
        return None
    meta = lookup(plugin_id)
    if getattr(meta, "activated", False) is not True:
        return None
    instance = getattr(meta, "star_cls", None)
    if instance is None or getattr(instance, "_terminated", False):
        return None
    if not all(inspect.iscoroutinefunction(getattr(instance, name, None))
               for name in ("eligible_v1", "suggest_v1")):
        return None
    return instance


def scope_ref(umo: str) -> str:
    """Window reference shared with a v1 extension without passing the raw origin."""
    return hashlib.sha256(umo.encode("utf-8")).hexdigest()[:24]


def _validated_suggestion(result, segment_ref: str, allow_pitch: bool) -> dict | None:
    if not isinstance(result, dict) or type(result.get("v")) is not int or result["v"] != 1:
        return None
    if result.get("segment_ref") != segment_ref:
        return None
    level = result.get("level", 0)
    cues = result.get("drama_cues", [])
    pitch = result.get("pitch_factor", 1.0)
    if type(level) is not int or not 0 <= level <= 2:
        return None
    if not isinstance(cues, list) or len(cues) > 2:
        return None
    if any(not isinstance(cue, str) or cue not in DRAMA_CUES for cue in cues):
        return None
    if type(pitch) not in (int, float) or not PITCH_MIN <= pitch <= PITCH_MAX:
        return None
    return {
        "level": level,
        "drama_cues": list(cues),
        "pitch_factor": round(pitch, 4) if allow_pitch else 1.0,
    }


async def request_suggestion(context, umo: str, *, plugin_id: str, segment_ref: str,
                             language: str, speech_text: str, provider_model: str,
                             local_rate: bool = False, asmr: bool = False, singing: bool = False,
                             kind: str = "", allow_pitch: bool = False) -> dict | None:
    """Use a single deadline for eligibility and the suggestion, including on reload."""
    if not plugin_id or not umo or not speech_text or language != "zh" or asmr or singing:
        return None
    if fish_model_family(provider_model) != "drama_3":
        return None

    async def query():
        instance = find_extension(context, plugin_id)
        if instance is None:
            return None
        ref = scope_ref(umo)
        eligible = instance.eligible_v1
        try:
            inspect.signature(eligible).bind(ref, 1, kind)
        except TypeError:
            allowed = await eligible(ref, 1)
        else:
            allowed = await eligible(ref, 1, kind)
        if allowed is not True or find_extension(context, plugin_id) is not instance:
            return None
        result = await instance.suggest_v1({
            "v": 1, "scope_ref": ref, "segment_ref": segment_ref,
            "lang": language, "speech_text": speech_text, "provider_model": provider_model,
            "local_rate": local_rate, "asmr": False, "singing": False, "kind": kind,
        })
        if find_extension(context, plugin_id) is not instance:
            return None
        return _validated_suggestion(result, segment_ref, allow_pitch)

    try:
        return await asyncio.wait_for(query(), timeout=TIMEOUT_SECONDS)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        logger.debug("[CompanionV2] 语音扩展回退 error_type=%s", type(exc).__name__)
        return None
