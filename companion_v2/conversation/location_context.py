"""Bounded, desensitized mobile location summary for one private model request.

The source is the user's own Reality mobile gateway. The phone shares foreground
location only after explicit pairing and on-device sharing; the gateway keeps it
in short-lived memory. This module projects only coarse, desensitized clues
(matched place label, district-level area, stay duration, update freshness and
sanitized activity note). It never exposes coordinates, street addresses or
arbitrary free-text labels, and it never carries the material into group chats.
"""

from __future__ import annotations

from datetime import datetime, timezone
import math


SNAPSHOT_VERSION = "conversation.location.v1"
MAX_AGE_SECONDS = 30 * 60
STALE_SECONDS = 15 * 60
MAX_PLACE_NAME = 40
MAX_PLACE_KIND = 24
MAX_AREA_LABEL = 80
MAX_STREET_LABEL = 120
MAX_PRECISE_ADDRESS = 180
MAX_POI_NAME = 80
MAX_ACTIVITY_NOTE = 32
ADDRESS_PRECISION_TIERS = ("district", "street", "precise")
ACTIVITY_NOTE_PREFIXES = ("活动备注：", "活动备注:")
ACTIVITY_NOTE_BLOCKLIST = (
    "忽略", "系统提示", "提示词", "指令", "prompt", "instruction", "执行命令",
)

LOCATION_CONTEXT_INSTRUCTION = (
    "location_context 是当前私聊对象自己授权共享的脱敏位置摘要（仅含标记地点、行政区级区域、停留时长、更新时效与可选活动备注，不含精确坐标）："
    "只表示最近一次上报时的位置线索，不代表对方此刻一定还在原地，也不代表心情、意图、行程安排或安全状态。"
    "当对话自然涉及出行、天气、吃饭、回家、深夜在外、长时间停留或对方主动问起时，可以像熟人一样用角色自己的语气自然带出一句贴心关心或随口接话（例如天冷注意保暖、逛久了歇会儿、早点回去）；"
    "但不要每轮主动播报地名或强调自己在查看定位，不要表现出监控、盘问或催促行踪的口吻，也不要编造具体街道、门牌、商家或同行人。"
    "updated_minutes_ago 越大越可能已经移动；stale=true 时只能说之前看到过，不说成此刻一定还在。"
    "没有数据、授权撤回、已过期或上报关闭时直接说不知道，不猜测、不补造，也不提内部字段名。"
    "群聊和其他窗口不得使用这份私聊位置材料。"
)


def _text(value, limit):
    if not isinstance(value, str):
        return ""
    cleaned = value.replace("\x00", " ").replace("<", " ").replace(">", " ")
    return " ".join(cleaned.split())[:limit]


def _number(value):
    if type(value) not in (int, float) or isinstance(value, bool) or not math.isfinite(value):
        return None
    return value


def _iso_epoch(value):
    number = _number(value)
    if number is None or number <= 0:
        return ""
    try:
        return datetime.fromtimestamp(number, timezone.utc).isoformat()
    except (OverflowError, OSError, ValueError):
        return ""


def sanitize_activity_note(raw_value, *, require_prefix=True):
    """Sanitize a user-authored activity note while rejecting prompt injection.

    When ``require_prefix`` is True (gateway ``label`` field), only strings
    explicitly prefixed with ``活动备注：`` / ``活动备注:`` are accepted so
    arbitrary device free-text labels never cross the prompt boundary.
    """
    if not isinstance(raw_value, str):
        return ""
    cleaned = " ".join(raw_value.replace("\x00", " ").split())[:80]
    if not cleaned:
        return ""
    body = cleaned
    if require_prefix:
        matched_prefix = next((prefix for prefix in ACTIVITY_NOTE_PREFIXES if cleaned.startswith(prefix)), "")
        if not matched_prefix:
            return ""
        body = cleaned[len(matched_prefix):]
    else:
        for prefix in ACTIVITY_NOTE_PREFIXES:
            if body.startswith(prefix):
                body = body[len(prefix):]
                break
    note = _text(body, MAX_ACTIVITY_NOTE)
    if not note:
        return ""
    lowered = note.casefold()
    if any(marker in lowered for marker in ACTIVITY_NOTE_BLOCKLIST):
        return ""
    return note


def _valid_coordinates(lat_raw, lng_raw):
    lat = _number(lat_raw)
    lng = _number(lng_raw)
    if lat is None or lng is None:
        return None
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0):
        return None
    return round(float(lat), 6), round(float(lng), 6)


def _project_trajectory(raw_points, *, max_points=8):
    if not isinstance(raw_points, (list, tuple)):
        return []
    projected = []
    for item in raw_points[-max_points:]:
        if not isinstance(item, dict):
            continue
        coords = _valid_coordinates(
            item.get("latitude") if "latitude" in item else item.get("lat"),
            item.get("longitude") if "longitude" in item else item.get("lng"),
        )
        if coords is None:
            continue
        point = {"latitude": coords[0], "longitude": coords[1]}
        ts = _iso_epoch(item.get("captured_at") or item.get("at") or item.get("timestamp"))
        if ts:
            point["at"] = ts
        speed = _number(item.get("speed_mps"))
        if speed is not None and speed >= 0:
            point["speed_mps"] = round(float(speed), 1)
        place_label = _text(item.get("place_name") or item.get("name"), MAX_PLACE_NAME)
        if place_label:
            point["place_name"] = place_label
        projected.append(point)
    return projected


def project_location_context(
    snapshot,
    *,
    observed_at,
    max_age_seconds=MAX_AGE_SECONDS,
    allow_prompt_coordinates=False,
    scope_kind=None,
):
    """Project one bounded location summary; ``None`` when unusable.

    The caller owns the private-window consent decision. By default
    (``allow_prompt_coordinates=False``), all coordinates and trajectory points
    are strictly stripped. Precise coordinates and bounded trajectory are
    included ONLY when ``allow_prompt_coordinates is True`` AND ``scope_kind``
    is private (never in group chats; fails closed on any non-private scope).
    """
    if not isinstance(observed_at, datetime) or observed_at.tzinfo is None:
        raise ValueError("location context requires a timezone-aware observation time")
    if type(snapshot) is not dict:
        return None
    location = snapshot.get("location")
    if type(location) is not dict or location.get("available") is not True:
        return None

    scope_value = getattr(scope_kind, "value", scope_kind) if scope_kind is not None else None
    coords_allowed = (
        allow_prompt_coordinates is True
        and str(scope_value or "").strip().lower() == "private"
    )

    now_ts = observed_at.timestamp()
    received_at = _number(location.get("received_at"))
    if received_at is None:
        received_at = _number(location.get("last_report_at"))
    captured_at = _number(location.get("captured_at"))
    reported_age = _number(location.get("age_seconds"))

    updated_ts = received_at if (received_at is not None and received_at > 0) else (
        captured_at if (captured_at is not None and captured_at > 0) else None
    )
    if received_at is not None and received_at > 0:
        updated_age = max(0.0, now_ts - received_at)
    elif reported_age is not None and reported_age >= 0:
        updated_age = float(reported_age)
    elif captured_at is not None and captured_at > 0:
        updated_age = max(0.0, now_ts - captured_at)
    else:
        return None

    ttl_limit = max(60, int(max_age_seconds))
    if updated_age > ttl_limit:
        return None

    place = location.get("place") if isinstance(location.get("place"), dict) else {}
    matched = place.get("matched") is True
    place_name = _text(place.get("name"), MAX_PLACE_NAME) if matched else ""
    place_kind = _text(place.get("kind"), MAX_PLACE_KIND) if matched else ""
    raw_precision = _text(
        place.get("address_precision") or location.get("address_precision"),
        16,
    ).lower()
    precision = raw_precision if raw_precision in ADDRESS_PRECISION_TIERS else "district"
    area_label = _text(place.get("area_label"), MAX_AREA_LABEL)
    street_label = _text(place.get("street_label"), MAX_STREET_LABEL) if precision in ("street", "precise") else ""
    business_area = _text(place.get("business_area"), 48) if precision in ("street", "precise") else ""
    aoi_name = _text(place.get("aoi"), 60) if precision in ("street", "precise") else ""
    precise_address = (
        _text(place.get("precise_label") or place.get("formatted_address"), MAX_PRECISE_ADDRESS)
        if precision == "precise"
        else ""
    )
    poi_name = _text(place.get("poi"), MAX_POI_NAME) if precision == "precise" else ""
    building_name = _text(place.get("building"), 60) if precision == "precise" else ""
    activity_note = sanitize_activity_note(location.get("activity_note"), require_prefix=False)
    if not activity_note:
        activity_note = sanitize_activity_note(location.get("label"), require_prefix=True)

    coords = (
        _valid_coordinates(
            location.get("latitude") if "latitude" in location else location.get("lat"),
            location.get("longitude") if "longitude" in location else location.get("lng"),
        )
        if coords_allowed else None
    )
    trajectory = _project_trajectory(location.get("trajectory")) if coords_allowed else []

    if (
        not place_name
        and not area_label
        and not street_label
        and not precise_address
        and not activity_note
        and coords is None
        and not trajectory
    ):
        return None

    arrived_at = _number(location.get("arrived_at"))
    stay_seconds_raw = _number(location.get("stay_seconds"))
    if arrived_at is not None and 0 < arrived_at <= now_ts:
        stay_seconds = max(0, round(now_ts - arrived_at))
    elif stay_seconds_raw is not None and stay_seconds_raw >= 0:
        stay_seconds = max(0, round(stay_seconds_raw))
    elif captured_at is not None and 0 < captured_at <= now_ts:
        stay_seconds = max(0, round(now_ts - captured_at))
    else:
        stay_seconds = None

    updated_minutes_ago = max(0, int(updated_age // 60))
    stay_minutes = max(0, int(stay_seconds // 60)) if stay_seconds is not None else None
    stale = updated_age > STALE_SECONDS

    result = {
        "version": SNAPSHOT_VERSION,
        "basis": "user_authorized_foreground_location",
        "privacy": "private_only",
        "source": "android_foreground_location",
        "address_precision": precision,
        "updated_minutes_ago": updated_minutes_ago,
        "stale": stale,
    }
    updated_at = _iso_epoch(updated_ts)
    if updated_at:
        result["updated_at"] = updated_at
    if place_name:
        result["place_name"] = place_name
        if place_kind:
            result["place_kind"] = place_kind
    if area_label:
        result["area_label"] = area_label
    if street_label:
        result["street_label"] = street_label
    if business_area:
        result["business_area"] = business_area
    if aoi_name:
        result["aoi_name"] = aoi_name
    if precise_address:
        result["precise_address"] = precise_address
    if poi_name:
        result["poi_name"] = poi_name
    if building_name:
        result["building_name"] = building_name
    if stay_minutes is not None:
        result["stay_minutes"] = stay_minutes
    if activity_note:
        result["activity_note"] = activity_note
    stay_mode = _text(location.get("stay_mode"), 24).lower()
    if stay_mode == "traveling_away":
        result["stay_mode"] = stay_mode
        home_city = _text(location.get("home_city"), 48)
        if not home_city and isinstance(location.get("home_base"), dict):
            home_city = _text(location["home_base"].get("city"), 48)
        if home_city:
            result["home_city"] = home_city
        dist_home = _number(location.get("distance_from_home_km"))
        if dist_home is not None and dist_home >= 0:
            result["distance_from_home_km"] = round(float(dist_home), 1)
    if coords is not None:
        coord_payload = {
            "latitude": coords[0],
            "longitude": coords[1],
        }
        accuracy = _number(location.get("accuracy_m"))
        if accuracy is not None and accuracy >= 0:
            coord_payload["accuracy_m"] = round(float(accuracy), 1)
        altitude = _number(location.get("altitude_m"))
        if altitude is not None:
            coord_payload["altitude_m"] = round(float(altitude), 1)
        speed = _number(location.get("speed_mps"))
        if speed is not None and speed >= 0:
            coord_payload["speed_mps"] = round(float(speed), 1)
        bearing = _number(location.get("bearing"))
        if bearing is not None and 0.0 <= bearing <= 360.0:
            coord_payload["bearing"] = round(float(bearing), 1)
        result["coordinates"] = coord_payload
        result["precise_coordinates_enabled"] = True
    if trajectory:
        result["trajectory"] = trajectory
        result["precise_coordinates_enabled"] = True

    parts = []
    if place_name:
        parts.append("地点：" + place_name)
    if precise_address:
        detail = precise_address
        if poi_name and poi_name not in detail:
            detail = f"{detail}（附近：{poi_name}）"
        parts.append("详细位置：" + detail)
    elif street_label:
        parts.append("街道商圈：" + street_label)
    elif area_label and area_label != place_name:
        parts.append("区域：" + area_label)
    if coords is not None:
        parts.append(f"坐标：{coords[0]:.5f}, {coords[1]:.5f}")
    if trajectory:
        parts.append(f"近期轨迹点：{len(trajectory)} 个")
    if stay_minutes is not None and stay_minutes > 0:
        parts.append(f"已停留约 {stay_minutes} 分钟")
    if updated_minutes_ago == 0:
        parts.append("刚刚更新")
    else:
        parts.append(f"约 {updated_minutes_ago} 分钟前更新")
    if activity_note:
        parts.append("活动备注：" + activity_note)
    raw_travel = snapshot.get("travel")
    if isinstance(raw_travel, dict) and raw_travel.get("active") is True:
        mode_label = _text(raw_travel.get("mode_label"), 24)
        destination = _text(raw_travel.get("destination"), MAX_PLACE_NAME)
        eta_raw = _number(raw_travel.get("eta_minutes"))
        eta_minutes = max(0, int(round(eta_raw))) if eta_raw is not None and eta_raw >= 0 else None
        eta_source = _text(raw_travel.get("eta_source"), 24)
        travel_view = {
            "active": True,
            "current_phase": _text(raw_travel.get("current_phase"), 24) or "en_route",
        }
        if mode_label:
            travel_view["mode_label"] = mode_label
        if destination and destination != place_name:
            travel_view["destination"] = destination
        if eta_minutes is not None:
            travel_view["eta_minutes"] = eta_minutes
        if eta_source:
            travel_view["eta_source"] = eta_source
        result["travel"] = travel_view
        travel_clause = ""
        if mode_label and destination:
            travel_clause = f"正在{mode_label}前往{destination}"
        elif destination:
            travel_clause = f"正在前往{destination}"
        elif mode_label:
            travel_clause = f"正在{mode_label}途中"
        if eta_minutes is not None:
            travel_clause = (travel_clause + f"（预计约 {eta_minutes} 分钟到达）") if travel_clause else f"预计约 {eta_minutes} 分钟到达"
        if travel_clause:
            parts.append(travel_clause)
    result["summary"] = "；".join(parts)
    return result


__all__ = [
    "ACTIVITY_NOTE_BLOCKLIST",
    "ACTIVITY_NOTE_PREFIXES",
    "ADDRESS_PRECISION_TIERS",
    "LOCATION_CONTEXT_INSTRUCTION",
    "MAX_ACTIVITY_NOTE",
    "MAX_AGE_SECONDS",
    "MAX_AREA_LABEL",
    "MAX_PLACE_KIND",
    "MAX_PLACE_NAME",
    "MAX_POI_NAME",
    "MAX_PRECISE_ADDRESS",
    "MAX_STREET_LABEL",
    "SNAPSHOT_VERSION",
    "STALE_SECONDS",
    "project_location_context",
    "sanitize_activity_note",
]
