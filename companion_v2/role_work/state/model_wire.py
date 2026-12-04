"""Structured wire enums and defensive sanitizers for role state & calendar JSON.

Piggybacks optional lightweight ``room_category`` and ``outing_kind`` enums into
existing role state and calendar planning JSON outputs so downstream world
consumers (such as ``map_companion``) can read authoritative enums directly
instead of guessing via brittle keyword lexicons.

Pure ``companion_v2`` module (zero host imports).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from companion_v2.execution.models import TaskError


ROOM_CATEGORIES = frozenset({
    "bedroom",
    "study",
    "living",
    "kitchen",
    "balcony",
    "studio",
    "cafe",
    "outdoor",
    "transit",
    "other",
})

OUTING_KINDS = frozenset({
    "stay_in",
    "errand",
    "walk",
    "cafe",
    "dining",
    "transit",
    "travel",
    "social",
})

LOCATION_ENUMS = {
    "room_category": ROOM_CATEGORIES,
    "outing_kind": OUTING_KINDS,
}

ROOM_CATEGORY_ALIASES = {
    "bedroom": "bedroom", "bed": "bedroom", "卧室": "bedroom", "睡房": "bedroom", "床边": "bedroom",
    "study": "study", "desk": "study", "office": "study", "library": "study", "书房": "study", "书桌": "study", "办公室": "study", "图书馆": "study",
    "living": "living", "living_room": "living", "lounge": "living", "sofa": "living", "客厅": "living", "起居室": "living",
    "kitchen": "kitchen", "dining_room": "kitchen", "厨房": "kitchen", "餐厅": "kitchen",
    "balcony": "balcony", "terrace": "balcony", "window": "balcony", "阳台": "balcony", "露台": "balcony",
    "studio": "studio", "atelier": "studio", "workshop": "studio", "工作室": "studio", "画室": "studio", "琴房": "studio",
    "cafe": "cafe", "coffee_shop": "cafe", "coffeeshop": "cafe", "teahouse": "cafe", "咖啡馆": "cafe", "咖啡厅": "cafe", "咖啡店": "cafe",
    "outdoor": "outdoor", "outside": "outdoor", "park": "outdoor", "street": "outdoor", "户外": "outdoor", "室外": "outdoor", "公园": "outdoor", "街头": "outdoor",
    "transit": "transit", "commute": "transit", "subway": "transit", "bus": "transit", "car": "transit", "train": "transit", "通勤": "transit", "路上": "transit", "地铁": "transit", "车上": "transit",
    "other": "other", "其他": "other", "未知": "other",
}

OUTING_KIND_ALIASES = {
    "stay_in": "stay_in", "stayin": "stay_in", "home": "stay_in", "indoor": "stay_in", "at_home": "stay_in", "居家": "stay_in", "在家": "stay_in", "宅家": "stay_in",
    "errand": "errand", "shopping": "errand", "chores": "errand", "办事": "errand", "采购": "errand", "买东西": "errand", "跑腿": "errand",
    "walk": "walk", "stroll": "walk", "jog": "walk", "散步": "walk", "溜达": "walk", "逛街": "walk", "遛弯": "walk",
    "cafe": "cafe", "coffee": "cafe", "咖啡馆": "cafe", "咖啡厅": "cafe", "喝咖啡": "cafe",
    "dining": "dining", "eat_out": "dining", "restaurant": "dining", "meal": "dining", "外出用餐": "dining", "下馆子": "dining", "聚餐": "dining", "吃饭": "dining",
    "transit": "transit", "commute": "transit", "on_the_way": "transit", "通勤": "transit", "在路上": "transit", "赶路": "transit",
    "travel": "travel", "trip": "travel", "outing": "travel", "旅行": "travel", "出游": "travel", "远行": "travel",
    "social": "social", "hangout": "social", "meetup": "social", "date": "social", "社交": "social", "聚会": "social", "约会": "social", "见朋友": "social",
}

_LOCATION_ENUM_ALIASES = {
    "room_category": ROOM_CATEGORY_ALIASES,
    "outing_kind": OUTING_KIND_ALIASES,
}

LOCATION_ENUM_FORMAT_HINT = (
    "可选附带结构化空间/出行枚举（无明确场景时可省略或填 null）："
    "room_category（bedroom/study/living/kitchen/balcony/studio/cafe/outdoor/transit/other）、"
    "outing_kind（stay_in/errand/walk/cafe/dining/transit/travel/social）。"
)


def normalize_room_category(raw: Any) -> str | None:
    """Normalize one optional ``room_category`` value, or ``None`` if empty/unrecognized."""
    if raw is None or type(raw) is not str:
        return None
    cleaned = raw.strip().lower().replace("-", "_").replace(" ", "_")
    if not cleaned:
        return None
    return ROOM_CATEGORY_ALIASES.get(cleaned) or ROOM_CATEGORY_ALIASES.get(raw.strip())


def normalize_outing_kind(raw: Any) -> str | None:
    """Normalize one optional ``outing_kind`` value, or ``None`` if empty/unrecognized."""
    if raw is None or type(raw) is not str:
        return None
    cleaned = raw.strip().lower().replace("-", "_").replace(" ", "_")
    if not cleaned:
        return None
    return OUTING_KIND_ALIASES.get(cleaned) or OUTING_KIND_ALIASES.get(raw.strip())


def sanitize_location_enums(data: dict[str, Any]) -> dict[str, Any]:
    """Normalize optional ``room_category``/``outing_kind`` in-place and drop malformed entries."""
    if type(data) is not dict:
        return data
    for key, aliases in _LOCATION_ENUM_ALIASES.items():
        if key not in data:
            continue
        raw = data.get(key)
        if raw is None:
            data.pop(key, None)
            continue
        if type(raw) is str:
            cleaned = raw.strip().lower().replace("-", "_").replace(" ", "_")
            normalized = aliases.get(cleaned) or aliases.get(raw.strip())
            if normalized is not None:
                data[key] = normalized
                continue
        data.pop(key, None)
    return data


def validate_location_enums(data: dict[str, Any]) -> None:
    """Strict contract check called by ``validate_state`` for ``room_category``/``outing_kind``."""
    for key, allowed in LOCATION_ENUMS.items():
        if key not in data:
            continue
        value = data[key]
        if value is None:
            data.pop(key, None)
            continue
        if type(value) is not str or value not in allowed:
            raise TaskError("role_state_contract", f"{key} must be a declared location enum or null")


def extract_location_enums(record_or_values: Mapping[str, Any] | None) -> dict[str, str | None]:
    """Read structured ``room_category`` and ``outing_kind`` from a role state record or values dict."""
    if not isinstance(record_or_values, Mapping):
        return {"room_category": None, "outing_kind": None}
    values = record_or_values.get("values") if isinstance(record_or_values.get("values"), Mapping) else record_or_values
    room_raw = values.get("room_category")
    outing_raw = values.get("outing_kind")
    return {
        "room_category": room_raw if isinstance(room_raw, str) and room_raw in ROOM_CATEGORIES else None,
        "outing_kind": outing_raw if isinstance(outing_raw, str) and outing_raw in OUTING_KINDS else None,
    }


__all__ = [
    "LOCATION_ENUMS",
    "LOCATION_ENUM_FORMAT_HINT",
    "OUTING_KINDS",
    "OUTING_KIND_ALIASES",
    "ROOM_CATEGORIES",
    "ROOM_CATEGORY_ALIASES",
    "extract_location_enums",
    "normalize_outing_kind",
    "normalize_room_category",
    "sanitize_location_enums",
    "validate_location_enums",
]
