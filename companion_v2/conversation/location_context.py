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
TRAVEL_MILESTONE_MAX_AGE_SECONDS = 2 * 60 * 60
TRAVEL_VALID_PHASES = frozenset({"departed", "commuting", "airport", "in_flight", "arrived"})
TRAVEL_MODE_LABELS = {
    "walk": "步行",
    "bike": "骑行",
    "car": "驾车",
    "transit": "公共交通",
    "rail": "高铁/火车",
    "flight": "航班",
    "unknown": "出行",
}
TRAVEL_PHASE_LABELS = {
    "departed": "刚出发",
    "commuting": "通勤/在途",
    "airport": "已到机场",
    "in_flight": "飞行中（离线免打扰）",
    "arrived": "已抵达",
}
TRAVEL_MILESTONE_LABELS = {
    "departed": "出发",
    "arrived_airport": "抵达机场",
    "flight_offline": "航班起飞离线",
    "landed_flight": "航班已落地",
    "arrived_home": "已到家",
    "arrived_destination": "抵达目的地",
}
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


def _safe_travel_text(value, limit=40):
    cleaned = _text(value, limit)
    if not cleaned:
        return ""
    if any(marker in cleaned.casefold() for marker in ACTIVITY_NOTE_BLOCKLIST):
        return ""
    return cleaned


def _active_life_signal_cards_cover_trip_plan(snapshot, raw_plan, *, now_ts):
    """Return True when an active 12306/flight/navigation life-signal card already covers ``raw_plan``.

    Suppressing the redundant ``active_trip_plan`` payload inside ``location_context``
    prevents the same ticket or navigation route from being injected twice (once inside
    ``location_context`` and again in the trailing ephemeral phone signal block).
    """
    if not isinstance(snapshot, dict) or not isinstance(raw_plan, dict):
        return False
    life_signals = snapshot.get("life_signals")
    if not isinstance(life_signals, dict) or life_signals.get("available") is not True:
        return False
    cards = life_signals.get("cards")
    if not isinstance(cards, list) or not cards:
        return False

    plan_source = str(raw_plan.get("source") or "").strip().lower()
    plan_no = _text(raw_plan.get("flight_no") or raw_plan.get("train_no"), 24).upper()
    plan_title = _text(raw_plan.get("title"), 60).casefold()
    plan_origin = _text(raw_plan.get("origin_city") or raw_plan.get("origin_name") or raw_plan.get("origin"), 40).casefold()
    plan_dest = _text(raw_plan.get("dest_city") or raw_plan.get("destination_name") or raw_plan.get("destination"), 40).casefold()

    for card in cards:
        if not isinstance(card, dict):
            continue
        category = str(card.get("category") or "").strip().lower()
        kind = str(card.get("kind") or "").strip().lower()
        if category not in {"travel_tickets", "navigation"}:
            if kind in {"train", "train_ticket", "flight", "flight_ticket", "travel_tickets"}:
                category = "travel_tickets"
            elif kind == "navigation":
                category = "navigation"
            else:
                continue
        stage = str(card.get("stage") or "").strip().lower()
        if stage in {"cleared", "cancelled", "completed", "ended"}:
            continue
        expires_at = _number(card.get("expires_at"))
        if expires_at is not None and expires_at > 0 and expires_at <= now_ts:
            continue

        card_no = _text(card.get("train_or_flight_no") or card.get("train_no") or card.get("flight_no"), 24).upper()
        card_title = _text(card.get("title"), 80).casefold()
        card_subtitle = _text(card.get("subtitle"), 120).casefold()
        card_origin = _text(card.get("origin"), 40).casefold()
        card_dest = _text(card.get("destination"), 60).casefold()
        card_haystack = f"{card_title} {card_subtitle} {card_origin} {card_dest}"

        if category == "travel_tickets":
            if plan_source == "life_signal_auto":
                return True
            if plan_no and (plan_no == card_no or plan_no.casefold() in card_haystack):
                return True
            if plan_dest and card_dest and (plan_dest in card_dest or card_dest in plan_dest):
                if not plan_origin or not card_origin or plan_origin in card_origin or card_origin in plan_origin:
                    return True
        elif category == "navigation":
            if card_dest and (
                (plan_dest and (plan_dest in card_dest or card_dest in plan_dest))
                or (plan_title and (card_dest in plan_title or plan_title in card_dest))
            ):
                return True
    return False


def _project_travel_state(snapshot, location, *, now_ts):
    """Project coordinate-free travel clues (phase, mode, cities, plan, <=2h milestone)."""
    travel = snapshot.get("travel") if isinstance(snapshot.get("travel"), dict) else {}
    travel_available = travel.get("available") is True
    raw_phase = str(
        (travel.get("current_phase") if travel_available else "")
        or (location.get("travel_phase") if isinstance(location, dict) else "")
        or ""
    ).strip().lower()
    phase = raw_phase if raw_phase in TRAVEL_VALID_PHASES else ""

    raw_mode = str(
        (travel.get("mode") if travel_available else "")
        or (location.get("travel_mode") if isinstance(location, dict) else "")
        or ""
    ).strip().lower()
    mode = raw_mode if raw_mode in TRAVEL_MODE_LABELS else ""

    in_flight = bool(travel_available and (travel.get("in_flight") is True or phase == "in_flight"))
    if in_flight:
        phase = "in_flight"
        if not mode or mode == "unknown":
            mode = "flight"

    # Active trip plan (strictly coordinate-free; suppressed when an active life-signal card covers it).
    active_plan = None
    raw_plan = travel.get("trip_plan") if (travel_available and isinstance(travel.get("trip_plan"), dict)) else None
    if raw_plan is not None and not _active_life_signal_cards_cover_trip_plan(snapshot, raw_plan, now_ts=now_ts):
        plan_status = str(raw_plan.get("status") or "planned").strip().lower()
        if plan_status not in {"completed", "cancelled"}:
            plan_out = {}
            title = _safe_travel_text(raw_plan.get("title"), 60)
            plan_mode = str(raw_plan.get("mode") or "").strip().lower()
            flight_no = _safe_travel_text(raw_plan.get("flight_no"), 24)
            origin_city = _safe_travel_text(raw_plan.get("origin_city"), 40)
            dest_city = _safe_travel_text(raw_plan.get("dest_city"), 40)
            if title:
                plan_out["title"] = title
            if plan_mode in TRAVEL_MODE_LABELS:
                plan_out["mode"] = plan_mode
                plan_out["mode_label"] = TRAVEL_MODE_LABELS[plan_mode]
            if flight_no:
                plan_out["flight_no"] = flight_no
            if origin_city:
                plan_out["origin_city"] = origin_city
            if dest_city:
                plan_out["dest_city"] = dest_city
            if plan_status:
                plan_out["status"] = plan_status
            dep_iso = _iso_epoch(raw_plan.get("departure_at"))
            eta_iso = _iso_epoch(raw_plan.get("eta_at"))
            if dep_iso:
                plan_out["departure_at"] = dep_iso
            if eta_iso:
                plan_out["eta_at"] = eta_iso
            if plan_out:
                active_plan = plan_out

    # Last milestone strictly within 2 hours of observation.
    last_milestone = None
    raw_ms = travel.get("last_milestone") if (travel_available and isinstance(travel.get("last_milestone"), dict)) else None
    if raw_ms is not None:
        ms_type = str(raw_ms.get("event_type") or raw_ms.get("type") or "").strip().lower()
        ms_at = _number(raw_ms.get("occurred_at"))
        if ms_type and ms_type != "commuting" and ms_at is not None and ms_at > 0:
            age_s = max(0.0, now_ts - ms_at)
            if age_s <= TRAVEL_MILESTONE_MAX_AGE_SECONDS:
                ms_from = raw_ms.get("from_place") if isinstance(raw_ms.get("from_place"), dict) else {}
                ms_to = raw_ms.get("to_place") if isinstance(raw_ms.get("to_place"), dict) else {}
                ms_mode = str(raw_ms.get("mode") or mode or "unknown").strip().lower()
                ms_out = {
                    "event_type": ms_type,
                    "label": TRAVEL_MILESTONE_LABELS.get(ms_type, ms_type),
                    "mode": ms_mode if ms_mode in TRAVEL_MODE_LABELS else "unknown",
                    "minutes_ago": max(0, int(age_s // 60)),
                }
                from_city = _safe_travel_text(ms_from.get("city"), 40)
                from_name = _safe_travel_text(ms_from.get("name"), 40)
                to_city = _safe_travel_text(ms_to.get("city"), 40)
                to_name = _safe_travel_text(ms_to.get("name"), 40)
                if from_city:
                    ms_out["from_city"] = from_city
                if from_name:
                    ms_out["from_place"] = from_name
                if to_city:
                    ms_out["to_city"] = to_city
                if to_name:
                    ms_out["to_place"] = to_name
                dur = _number(raw_ms.get("duration_min"))
                if dur is not None and dur > 0:
                    ms_out["duration_min"] = int(round(dur))
                dist = _number(raw_ms.get("distance_km"))
                if dist is not None and dist > 0:
                    ms_out["distance_km"] = round(float(dist), 1)
                last_milestone = ms_out

    from_city = ""
    to_city = ""
    duration_min = None
    if last_milestone:
        from_city = last_milestone.get("from_city") or last_milestone.get("from_place") or ""
        to_city = last_milestone.get("to_city") or last_milestone.get("to_place") or ""
        duration_min = last_milestone.get("duration_min")
    if travel_available and (not from_city or not to_city or duration_min is None):
        recent = travel.get("recent_events") if isinstance(travel.get("recent_events"), list) else []
        if recent and isinstance(recent[0], dict):
            ev0 = recent[0]
            ev0_at = _number(ev0.get("occurred_at"))
            if ev0_at is None or max(0.0, now_ts - ev0_at) <= TRAVEL_MILESTONE_MAX_AGE_SECONDS:
                ev_from = ev0.get("from_place") if isinstance(ev0.get("from_place"), dict) else {}
                ev_to = ev0.get("to_place") if isinstance(ev0.get("to_place"), dict) else {}
                if not from_city:
                    from_city = _safe_travel_text(ev_from.get("city") or ev_from.get("name"), 40)
                if not to_city:
                    to_city = _safe_travel_text(ev_to.get("city") or ev_to.get("name"), 40)
                if duration_min is None:
                    d0 = _number(ev0.get("duration_min"))
                    if d0 is not None and d0 > 0:
                        duration_min = int(round(d0))
    if active_plan:
        if not from_city and active_plan.get("origin_city"):
            from_city = active_plan["origin_city"]
        if not to_city and active_plan.get("dest_city"):
            to_city = active_plan["dest_city"]

    if not phase and not active_plan and not last_milestone:
        return None
    if phase == "arrived" and not last_milestone and not active_plan:
        return None

    out = {
        "phase": phase or ("in_flight" if in_flight else "planned"),
        "phase_label": TRAVEL_PHASE_LABELS.get(phase, "行程计划" if active_plan else "出行中"),
        "in_flight": in_flight,
    }
    if mode:
        out["mode"] = mode
        out["mode_label"] = TRAVEL_MODE_LABELS.get(mode, "出行")
    elif active_plan and active_plan.get("mode"):
        out["mode"] = active_plan["mode"]
        out["mode_label"] = active_plan.get("mode_label", TRAVEL_MODE_LABELS.get(active_plan["mode"], "出行"))
    if from_city:
        out["from_city"] = from_city
    if to_city:
        out["to_city"] = to_city
    if duration_min is not None:
        out["duration_min"] = duration_min
    if active_plan:
        out["active_trip_plan"] = active_plan
    if last_milestone:
        out["last_milestone"] = last_milestone
    return out


def _travel_summary_clause(travel_state):
    if not isinstance(travel_state, dict):
        return ""
    bits = []
    phase_label = travel_state.get("phase_label") or ""
    mode_label = travel_state.get("mode_label") or ""
    if mode_label and phase_label:
        bits.append(f"出行状态：{mode_label}·{phase_label}")
    elif phase_label:
        bits.append(f"出行状态：{phase_label}")
    from_city = travel_state.get("from_city") or ""
    to_city = travel_state.get("to_city") or ""
    if from_city and to_city and from_city != to_city:
        bits.append(f"{from_city}→{to_city}")
    elif to_city:
        bits.append(f"前往/抵达：{to_city}")
    dur = travel_state.get("duration_min")
    if isinstance(dur, int) and dur > 0:
        bits.append(f"历时约 {dur} 分钟")
    plan = travel_state.get("active_trip_plan")
    if isinstance(plan, dict):
        plan_bits = [part for part in (plan.get("flight_no"), plan.get("title")) if part]
        if plan_bits:
            bits.append("行程计划：" + " ".join(plan_bits))
    ms = travel_state.get("last_milestone")
    if isinstance(ms, dict) and ms.get("label"):
        mins = ms.get("minutes_ago")
        ago = "刚刚" if mins == 0 else f"约 {mins} 分钟前"
        bits.append(f"最近节点：{ms['label']}（{ago}）")
    return "，".join(bits)


def project_location_context(
    snapshot,
    *,
    observed_at,
    max_age_seconds=MAX_AGE_SECONDS,
    scope_kind="private",
):
    """Project one bounded, coordinate-free location summary; ``None`` when unusable.

    The caller owns the private-window consent decision; this function also enforces
    private-only scope stripping, TTL freshness, coordinate removal, and strict
    precision-tier filtering (default ``"district"`` strips all street/POI details).
    """
    if not isinstance(observed_at, datetime) or observed_at.tzinfo is None:
        raise ValueError("location context requires a timezone-aware observation time")
    if str(scope_kind or "private").strip().casefold() != "private":
        return None
    if type(snapshot) is not dict:
        return None
    now_ts = observed_at.timestamp()
    location = snapshot.get("location")
    travel_state = _project_travel_state(snapshot, location if isinstance(location, dict) else {}, now_ts=now_ts)

    has_fresh_location = False
    updated_ts = None
    updated_age = None
    if type(location) is dict and location.get("available") is True:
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

        ttl_limit = max(60, int(max_age_seconds))
        if updated_age is not None and updated_age <= ttl_limit:
            has_fresh_location = True

    if not has_fresh_location:
        if travel_state is None:
            return None
        travel_raw = snapshot.get("travel") if isinstance(snapshot.get("travel"), dict) else {}
        travel_updated = _number(travel_raw.get("updated_at")) or updated_ts
        travel_age = max(0.0, now_ts - travel_updated) if (travel_updated is not None and travel_updated > 0) else 0.0
        updated_minutes_ago = max(0, int(travel_age // 60))
        result = {
            "version": SNAPSHOT_VERSION,
            "basis": "user_authorized_foreground_location",
            "privacy": "private_only",
            "source": "android_foreground_location",
            "address_precision": "district",
            "updated_minutes_ago": updated_minutes_ago,
            "stale": True,
            "travel_state": travel_state,
            "summary": _travel_summary_clause(travel_state),
        }
        updated_at = _iso_epoch(travel_updated)
        if updated_at:
            result["updated_at"] = updated_at
        return result

    captured_at = _number(location.get("captured_at"))

    precision = str(location.get("address_precision") or "district").strip().lower()
    if precision not in ADDRESS_PRECISION_TIERS:
        precision = "district"

    place = location.get("place") if isinstance(location.get("place"), dict) else {}
    matched = place.get("matched") is True
    place_name = _text(place.get("name"), MAX_PLACE_NAME) if matched else ""
    place_kind = _text(place.get("kind"), MAX_PLACE_KIND) if matched else ""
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

    if not place_name and not area_label and not street_label and not precise_address and not activity_note and travel_state is None:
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
    if travel_state is not None:
        result["travel_state"] = travel_state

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
    if stay_minutes is not None and stay_minutes > 0:
        parts.append(f"已停留约 {stay_minutes} 分钟")
    if updated_minutes_ago == 0:
        parts.append("刚刚更新")
    else:
        parts.append(f"约 {updated_minutes_ago} 分钟前更新")
    if activity_note:
        parts.append("活动备注：" + activity_note)
    if travel_state is not None:
        travel_clause = _travel_summary_clause(travel_state)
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
