"""Unified zero-extra-call trailing ``<pc_meta>{...}</pc_meta>`` protocol.

One optional invisible JSON block emitted AFTER all visible assistant prose
carries structured turn signals without hurting streaming TTFB and without
spending extra classifier round-trips. Full backward compatibility is preserved
for legacy ``<pc_reaction_expression>``, ``<pc_closing/>``, and
``<pc_boundary_flag/>`` tags.

This module is pure ``companion_v2`` code and never imports host packages.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import html
import json
import re
from typing import Any

from companion_v2.execution.sap_json_repair import parse_json_dict_tolerant
from companion_v2.sources.privacy import redact_text
from .text_processing import (
    REACTION_EXPRESSION_TAG_NAME,
    TRAILING_META_TAG_NAME,
    _CLOSING_PROTOCOL_TAG,
    _mask_control_code_spans,
    extract_boundary_flag,
    strip_internal_expression_protocol,
)
from .voice_markup import VOICE_PROTOCOL_GT, VOICE_PROTOCOL_LT


BOUNDARY_LEVELS = frozenset({"push", "harassment"})
USER_FEEDBACK_TARGETS = frozenset({"sticker", "style", "address"})
USER_FEEDBACK_POLARITIES = frozenset({"pos", "neg"})
USER_FEEDBACK_PREFERENCES = frozenset({"opt_out", "opt_in"})
_POLARITY_ALIASES = {
    "pos": "pos",
    "positive": "pos",
    "neg": "neg",
    "negative": "neg",
}
_PREFERENCE_ALIASES = {
    "opt_out": "opt_out",
    "disable": "opt_out",
    "pause": "opt_out",
    "off": "opt_out",
    "opt_in": "opt_in",
    "enable": "opt_in",
    "resume": "opt_in",
    "on": "opt_in",
}

TRAILING_META_STATIC_INSTRUCTION = (
    "【末尾不可见元信息协议】如本轮有结构化信号需要回传宿主，可在全部可见正文彻底结束后附一个不可见 JSON 块 "
    "<pc_meta>{...}</pc_meta>（发送前自动剥离，严禁放正文前面或正文中，严禁在可见正文提及该标签）；"
    "所有键均可选，无变化或为 null 的键直接省略，全无信号时整个块省略以省 token。"
    "可用键："
    "bubble_react（{\"intent\":\"4到12字情绪态度\",\"appropriate\":true/false}，可选：觉得值得给对方本条消息气泡贴一个 QQ 表情时填写，尤其适合看完对方图片或表情包后顺手贴表情；严肃/冲突/不适合时省略或 appropriate=false）、"
    "reaction（{\"intent\":\"简短交流意图\",\"appropriate\":true/false}，仅在本轮图库表情开启时填写，不适合时 appropriate=false）、"
    "closing（true/false，仅私聊自然收尾且不追问时填 true）、"
    "boundary（\"push\"或\"harassment\"，仅对方持续试探/越界骚扰时填写，普通玩笑不填）、"
    "state_delta（{\"needs_maintain\":true/false,\"mood_shift\":\"简短变化\",\"activity\":\"简短活动\"}，普通闲聊/谐音/冷笑话/热搜等非真实状态变化可标 needs_maintain=false）、"
    "user_feedback（{\"target\":\"sticker|style|address\",\"polarity\":\"pos|neg\",\"preference\":\"opt_out|opt_in\"}，仅用户认真评价本角色表情/说话风格/称呼或开关自动表情时填写，preference 可选，玩笑打趣如“你闭嘴啦哈哈”或评述他人不填）、"
    "room_hint（{\"room\":\"房间或地点\",\"mood\":\"氛围\",\"surprise\":\"小意外\"}，可选轻提示）、"
    "life_lease（{\"activity\":\"简短活动\",\"minutes\":5到240整数}或结束时{\"done\":true}，仅当本轮明确说明自己正在/正准备进行有自然持续时间的活动时填写，普通闲聊省略）。"
)

_META_BLOCK = re.compile(
    rf"(?is){VOICE_PROTOCOL_LT}\s*{TRAILING_META_TAG_NAME}\b[^<>]*?(?<!/){VOICE_PROTOCOL_GT}"
    rf"(?P<body>.*?)"
    rf"{VOICE_PROTOCOL_LT}\s*/\s*{TRAILING_META_TAG_NAME}\s*{VOICE_PROTOCOL_GT}"
)
_LEGACY_REACTION_BLOCK = re.compile(
    rf"(?is){VOICE_PROTOCOL_LT}\s*{REACTION_EXPRESSION_TAG_NAME}\b[^>]*?{VOICE_PROTOCOL_GT}"
    rf"(?P<body>.*?)"
    rf"{VOICE_PROTOCOL_LT}\s*/\s*{REACTION_EXPRESSION_TAG_NAME}\s*{VOICE_PROTOCOL_GT}"
)


def _clean_text(value: Any, *, limit: int = 160, redact: bool = False) -> str:
    if not isinstance(value, str):
        return ""
    cleaned = redact_text(value) if redact else value
    return " ".join(cleaned.split())[:limit]


def _decode_json_dict(raw_body: str) -> dict[str, Any] | None:
    if not isinstance(raw_body, str):
        return None
    text = html.unescape(raw_body).strip()
    if not text:
        return None
    if text.startswith("```") and text.endswith("```") and "\n" in text:
        text = text.split("\n", 1)[1].rsplit("```", 1)[0].strip()
    try:
        value = json.loads(text)
    except (TypeError, ValueError, RecursionError):
        value = None
    if isinstance(value, dict):
        return value
    sap = parse_json_dict_tolerant(
        text,
        allow_truncation_repair=True,
        reject_duplicate_keys=True,
        reject_nonfinite=True,
    )
    if sap.ok and type(sap.value) is dict:
        return sap.value
    return None


def _normalize_bubble_react(raw: Any) -> dict[str, Any] | None:
    if isinstance(raw, str):
        cleaned = _clean_text(raw, limit=160)
        if not cleaned:
            return None
        return {"intent": cleaned, "appropriate": True}
    if not isinstance(raw, Mapping):
        return None
    appropriate = raw.get("appropriate") if type(raw.get("appropriate")) is bool else None
    parts = [raw.get(key, "") for key in ("intent", "emotion", "attitude", "mood", "query")]
    has_intent_key = any(isinstance(raw.get(key), str) for key in ("intent", "emotion", "attitude", "mood", "query"))
    intent = "；".join(_clean_text(part, limit=120) for part in parts if isinstance(part, str) and _clean_text(part, limit=120))[:160]
    if appropriate is None and not has_intent_key:
        return None
    if appropriate is False:
        intent = ""
    elif not intent and appropriate is None:
        return None
    elif appropriate is None and intent:
        appropriate = True
    return {"intent": intent, "appropriate": appropriate}


def _normalize_reaction(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, Mapping):
        return None
    appropriate = raw.get("appropriate") if type(raw.get("appropriate")) is bool else None
    parts = [raw.get(key, "") for key in ("intent", "purpose", "emotion", "query", "context")]
    has_intent_key = any(isinstance(raw.get(key), str) for key in ("intent", "purpose", "emotion", "query", "context"))
    intent = "；".join(part.strip() for part in parts if isinstance(part, str) and part.strip())[:1500]
    if appropriate is None and not has_intent_key:
        return None
    if appropriate is False:
        intent = ""
    return {"intent": intent, "appropriate": appropriate}


def _normalize_boundary(raw: Any, raw_reason: Any = "") -> tuple[str | None, str]:
    level: str | None = None
    reason_source = raw_reason
    if isinstance(raw, str):
        candidate = raw.strip().lower()
        if candidate in BOUNDARY_LEVELS:
            level = candidate
    elif isinstance(raw, Mapping):
        candidate = str(raw.get("level") or raw.get("kind") or raw.get("type") or "").strip().lower()
        if candidate in BOUNDARY_LEVELS:
            level = candidate
        if raw.get("reason") is not None:
            reason_source = raw.get("reason")
    if level is None:
        return None, ""
    return level, _clean_text(reason_source, limit=120, redact=True)


def _normalize_state_delta(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, Mapping):
        return None
    needs_maintain = raw.get("needs_maintain") if type(raw.get("needs_maintain")) is bool else None
    mood_shift = _clean_text(raw.get("mood_shift"), limit=160)
    activity = _clean_text(raw.get("activity"), limit=160)
    if needs_maintain is None and not mood_shift and not activity:
        return None
    return {
        "needs_maintain": needs_maintain,
        "mood_shift": mood_shift,
        "activity": activity,
    }


def _normalize_user_feedback(raw: Any) -> dict[str, str] | None:
    if not isinstance(raw, Mapping):
        return None
    target = str(raw.get("target") or "").strip().lower()
    if target not in USER_FEEDBACK_TARGETS:
        return None
    polarity = _POLARITY_ALIASES.get(str(raw.get("polarity") or "").strip().lower(), "")
    pref_raw = raw.get("preference") if raw.get("preference") is not None else raw.get("action")
    preference = _PREFERENCE_ALIASES.get(str(pref_raw or "").strip().lower(), "")
    if polarity not in USER_FEEDBACK_POLARITIES:
        if target == "sticker" and preference in USER_FEEDBACK_PREFERENCES:
            polarity = "neg" if preference == "opt_out" else "pos"
        else:
            return None
    normalized = {"target": target, "polarity": polarity}
    if target == "sticker" and preference in USER_FEEDBACK_PREFERENCES:
        normalized["preference"] = preference
    return normalized


def _normalize_room_hint(raw: Any) -> dict[str, str] | None:
    if not isinstance(raw, Mapping):
        return None
    room = _clean_text(raw.get("room"), limit=120, redact=True)
    mood = _clean_text(raw.get("mood"), limit=120, redact=True)
    surprise = _clean_text(raw.get("surprise"), limit=120, redact=True)
    if not (room or mood or surprise):
        return None
    return {"room": room, "mood": mood, "surprise": surprise}


def _normalize_life_lease(raw: Any) -> dict[str, Any] | None:
    from companion_v2.role_work.state.continuity import normalize_life_lease
    return normalize_life_lease(raw)


@dataclass(frozen=True)
class TrailingMeta:
    """Validated structured signals extracted from trailing ``<pc_meta>`` or legacy tags."""

    bubble_react: dict[str, Any] | None = None
    reaction: dict[str, Any] | None = None
    closing: bool | None = None
    boundary: str | None = None
    boundary_reason: str = ""
    state_delta: dict[str, Any] | None = None
    user_feedback: dict[str, str] | None = None
    room_hint: dict[str, str] | None = None
    life_lease: dict[str, Any] | None = None
    present: bool = False
    source: str = "none"
    has_pc_meta_block: bool = False
    user_feedback_explicitly_null: bool = False

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {}
        if self.bubble_react is not None:
            payload["bubble_react"] = dict(self.bubble_react)
        if self.reaction is not None:
            payload["reaction"] = dict(self.reaction)
        if self.closing is not None:
            payload["closing"] = self.closing
        if self.boundary is not None:
            payload["boundary"] = self.boundary
            if self.boundary_reason:
                payload["boundary_reason"] = self.boundary_reason
        if self.state_delta is not None:
            payload["state_delta"] = dict(self.state_delta)
        if self.user_feedback is not None:
            payload["user_feedback"] = dict(self.user_feedback)
        elif self.user_feedback_explicitly_null:
            payload["user_feedback"] = None
        if self.room_hint is not None:
            payload["room_hint"] = dict(self.room_hint)
        if self.life_lease is not None:
            payload["life_lease"] = dict(self.life_lease)
        if self.present:
            payload["source"] = self.source
        return payload


EMPTY_TRAILING_META = TrailingMeta()


def _extract_legacy_reaction(masked_text: str) -> dict[str, Any] | None:
    for match in _LEGACY_REACTION_BLOCK.finditer(masked_text):
        parsed = _decode_json_dict(match.group("body"))
        if parsed is None:
            continue
        normalized = _normalize_reaction(parsed)
        if normalized is not None:
            return normalized
    return None


def extract_trailing_meta(text: str) -> tuple[str, TrailingMeta]:
    """Extract unified ``<pc_meta>`` (plus legacy tags) and return ``(clean_text, meta)``.

    Malformed or truncated JSON inside ``<pc_meta>`` never raises and is still
    stripped cleanly from the returned visible text so raw tags never reach users.
    Markdown code spans are preserved verbatim and never parsed as live protocol.
    """
    if type(text) is not str or not text:
        return text, EMPTY_TRAILING_META

    masked, _restore = _mask_control_code_spans(text)
    bubble_react: dict[str, Any] | None = None
    reaction: dict[str, Any] | None = None
    closing: bool | None = None
    boundary: str | None = None
    boundary_reason = ""
    state_delta: dict[str, Any] | None = None
    user_feedback: dict[str, str] | None = None
    user_feedback_explicitly_null = False
    room_hint: dict[str, str] | None = None
    life_lease: dict[str, Any] | None = None
    from_pc_meta = False
    from_legacy = False

    for match in _META_BLOCK.finditer(masked):
        parsed = _decode_json_dict(match.group("body"))
        if parsed is None:
            continue
        from_pc_meta = True
        if "bubble_react" in parsed and parsed["bubble_react"] is not None:
            norm_bubble = _normalize_bubble_react(parsed["bubble_react"])
            if norm_bubble is not None:
                bubble_react = norm_bubble
        if "reaction" in parsed and parsed["reaction"] is not None:
            norm_reaction = _normalize_reaction(parsed["reaction"])
            if norm_reaction is not None:
                reaction = norm_reaction
        if "closing" in parsed and type(parsed["closing"]) is bool:
            closing = parsed["closing"]
        if "boundary" in parsed and parsed["boundary"] is not None:
            norm_boundary, norm_reason = _normalize_boundary(
                parsed["boundary"], parsed.get("boundary_reason", ""),
            )
            if norm_boundary is not None:
                boundary, boundary_reason = norm_boundary, norm_reason
        if "state_delta" in parsed and parsed["state_delta"] is not None:
            norm_delta = _normalize_state_delta(parsed["state_delta"])
            if norm_delta is not None:
                state_delta = norm_delta
        if "user_feedback" in parsed:
            if parsed["user_feedback"] is None:
                user_feedback = None
                user_feedback_explicitly_null = True
            else:
                norm_fb = _normalize_user_feedback(parsed["user_feedback"])
                if norm_fb is not None:
                    user_feedback = norm_fb
                    user_feedback_explicitly_null = False
        if "room_hint" in parsed and parsed["room_hint"] is not None:
            norm_room = _normalize_room_hint(parsed["room_hint"])
            if norm_room is not None:
                room_hint = norm_room
        if "life_lease" in parsed and parsed["life_lease"] is not None:
            norm_lease = _normalize_life_lease(parsed["life_lease"])
            if norm_lease is not None:
                life_lease = norm_lease

    # Backward compatibility with legacy fragmented trailing tags.
    if reaction is None:
        legacy_reaction = _extract_legacy_reaction(masked)
        if legacy_reaction is not None:
            reaction = legacy_reaction
            from_legacy = True
    if closing is None and _CLOSING_PROTOCOL_TAG.search(masked) is not None:
        closing = True
        from_legacy = True
    if boundary is None:
        _, legacy_flag = extract_boundary_flag(text)
        if legacy_flag is not None:
            boundary = "harassment"
            boundary_reason = _clean_text(legacy_flag.get("reason", ""), limit=120, redact=True)
            from_legacy = True

    clean_text = strip_internal_expression_protocol(text)
    present = from_pc_meta or from_legacy
    source = (
        "mixed" if (from_pc_meta and from_legacy)
        else "pc_meta" if from_pc_meta
        else "legacy" if from_legacy
        else "none"
    )
    meta = TrailingMeta(
        bubble_react=bubble_react,
        reaction=reaction,
        closing=closing,
        boundary=boundary,
        boundary_reason=boundary_reason,
        state_delta=state_delta,
        user_feedback=user_feedback,
        room_hint=room_hint,
        life_lease=life_lease,
        present=present,
        source=source,
        has_pc_meta_block=from_pc_meta,
        user_feedback_explicitly_null=user_feedback_explicitly_null,
    )
    return clean_text, meta


__all__ = [
    "BOUNDARY_LEVELS",
    "EMPTY_TRAILING_META",
    "TRAILING_META_STATIC_INSTRUCTION",
    "TRAILING_META_TAG_NAME",
    "USER_FEEDBACK_POLARITIES",
    "USER_FEEDBACK_PREFERENCES",
    "USER_FEEDBACK_TARGETS",
    "TrailingMeta",
    "extract_trailing_meta",
]
