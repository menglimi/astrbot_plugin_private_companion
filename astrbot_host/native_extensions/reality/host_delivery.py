"""Real device output and chat delivery owned by the current V2 runtime."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
import json
import math
from uuid import uuid4
from zoneinfo import ZoneInfo

from astrbot.api.message_components import Plain
from astrbot.core.message.message_event_result import MessageChain

from companion_v2.capabilities.memory_push import (
    PUSH_SHARED_EXPERIENCE,
    MemoryPushRecord,
    push_memory,
    push_memory_id,
    resolve_push_user_name,
    sanitize_memory_push_id,
)
from companion_v2.conversation.location_context import sanitize_activity_note
from companion_v2.conversation.text_processing import strip_internal_expression_protocol
from companion_v2.execution.models import TaskError, digest, encode, require, stamp
from companion_v2.foundation.refs import OperationRef, ScopeKind, SourceRef, VersionRef
from companion_v2.proactive.service import (
    FLIGHT_SHIELD_MAX_HOURS,
    flight_quiet_shield_state,
    set_flight_quiet_shield,
)
from companion_v2.sources.models import SourceRecord
from companion_v2.storage.models import OperationState
from companion_v2.storage.repositories import OperationRepository

TRAVEL_PHASE_COOLDOWN_MINUTES = {
    "departed": 120,
    "arrived_airport": 180,
    "landed_flight": 120,
    "arrived_home": 120,
    "arrived_destination": 90,
}
TRAVEL_MODE_LABELS = {
    "walk": "步行",
    "bike": "骑行",
    "car": "驾车",
    "transit": "公共交通",
    "rail": "高铁/火车",
    "flight": "航班",
    "unknown": "出行",
}
_TRAVEL_MOVING_TYPES = frozenset({"departed", "commuting", "flight_offline"})
DEPARTURE_PLAN_TIME_WINDOW_SECONDS = 2 * 60 * 60
DEPARTURE_PLAN_MIN_DISTANCE_KM = 5.0
LOCATION_FALLBACK_DWELL_SECONDS = 180.0
LOCATION_FALLBACK_MIN_DISPLACEMENT_M = 500.0
LOCATION_FALLBACK_DRIFT_MARGIN_M = 150.0
LOCATION_FALLBACK_MAX_ACCURACY_ALLOWANCE_M = 1000.0
LOCATION_FALLBACK_PENDING_MAX_GAP_SECONDS = 900.0


def _finite_float(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    numeric = float(value)
    return numeric if math.isfinite(numeric) else None


def _safe_travel_num(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _safe_place_dict(value):
    if not isinstance(value, Mapping):
        return {}
    out = {}
    for key, limit in (("name", 60), ("kind", 24), ("city", 40)):
        raw = value.get(key)
        if isinstance(raw, str):
            cleaned = " ".join(raw.replace("\x00", " ").replace("<", " ").replace(">", " ").split())[:limit]
            if cleaned:
                out[key] = cleaned
    return out


def _is_cross_city_travel(event, from_place, to_place):
    from_city = from_place.get("city", "")
    to_city = to_place.get("city", "")
    if from_city and to_city and from_city.casefold() != to_city.casefold():
        return True
    dist = _safe_travel_num(event.get("distance_km"))
    if dist is not None and dist >= 20.0:
        return True
    mode = str(event.get("mode") or "").strip().lower()
    return mode in {"flight", "rail"}


def _parse_epoch_seconds(value):
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, datetime):
        dt = value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    numeric = _safe_travel_num(value)
    if numeric is not None and numeric > 0:
        return numeric / 1000.0 if numeric > 10_000_000_000 else numeric
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.timestamp()
        except ValueError:
            return None
    return None


def _resolve_trip_plan_departure_ts(event, runtime, user_id, trip_plan_id):
    """Resolve scheduled departure timestamp (epoch seconds) for a trip-plan departure gate."""
    for key in ("departure_at", "trip_departure_at", "scheduled_departure_at"):
        ts = _parse_epoch_seconds(event.get(key))
        if ts is not None:
            return ts
    getter = getattr(runtime, "mobile_active_trip_plan", None)
    if callable(getter):
        try:
            plan = getter(user_id)
        except Exception:
            plan = None
        if isinstance(plan, Mapping):
            plan_id = str(plan.get("trip_plan_id") or plan.get("id") or "").strip()
            if not trip_plan_id or not plan_id or plan_id == trip_plan_id:
                ts = _parse_epoch_seconds(plan.get("departure_at"))
                if ts is not None:
                    return ts
    return None


def _travel_memory_content(event_type, mode, from_place, to_place, event):
    """Compose one concise, coordinate-free factual travel memory line."""
    mode_label = TRAVEL_MODE_LABELS.get(mode, "出行")
    origin_label = from_place.get("city") or from_place.get("name") or ""
    dest_label = to_place.get("city") or to_place.get("name") or ""
    flight_no = str(event.get("flight_no") or "").strip()[:24]
    dur = _safe_travel_num(event.get("duration_min"))
    dist = _safe_travel_num(event.get("distance_km"))

    if event_type == "landed_flight":
        if origin_label and dest_label and origin_label != dest_label:
            base = f"用户乘航班从{origin_label}抵达{dest_label}"
        elif dest_label:
            base = f"用户乘航班抵达{dest_label}"
        else:
            base = "用户完成了一次航班飞行并顺利落地"
    elif event_type == "arrived_home":
        if origin_label and origin_label != dest_label:
            base = f"用户结束从{origin_label}出发的行程顺利到家"
        else:
            base = "用户结束行程顺利到家"
    else:
        if origin_label and dest_label and origin_label != dest_label:
            base = f"用户{mode_label}从{origin_label}抵达{dest_label}"
        elif dest_label:
            base = f"用户{mode_label}抵达{dest_label}"
        else:
            base = f"用户完成了一次跨城{mode_label}行程"

    details = []
    if flight_no:
        details.append(f"班次 {flight_no}")
    if dur is not None and dur > 0:
        details.append(f"历时约 {int(round(dur))} 分钟")
    if dist is not None and dist >= 1.0:
        details.append(f"行程约 {round(dist, 1)} 公里")
    if details:
        return f"{base}（{'，'.join(details)}）。"
    return f"{base}。"


def _within_phase_cooldown(runtime, key, *, at, cooldown_minutes):
    row = runtime.read_one("SELECT value FROM runtime_metadata WHERE key = ?", (key,))
    if row is None or not row["value"]:
        return False
    try:
        last_at = datetime.fromisoformat(row["value"])
        if last_at.tzinfo is None:
            last_at = last_at.replace(tzinfo=timezone.utc)
        return (at - last_at) < timedelta(minutes=cooldown_minutes)
    except (TypeError, ValueError):
        return False


def _finite_coord(value, low, high):
    numeric = _finite_float(value)
    if numeric is None or not (low <= numeric <= high):
        return None
    return numeric


def _nonneg_float(value):
    numeric = _finite_float(value)
    if numeric is None or numeric < 0.0:
        return None
    return numeric


def _haversine_meters(lat1, lon1, lat2, lon2):
    earth_radius_m = 6371000.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)
    half_chord_sq = (
        math.sin(delta_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2.0) ** 2
    )
    return 2.0 * earth_radius_m * math.asin(min(1.0, math.sqrt(half_chord_sq)))


def _parse_pending_fallback(raw):
    if not isinstance(raw, dict):
        return None
    started_at = _finite_float(raw.get("started_at"))
    last_seen_at = _finite_float(raw.get("last_seen_at"))
    if started_at is None or last_seen_at is None:
        return None
    return {
        "fingerprint": str(raw.get("fingerprint") or "").strip(),
        "label": str(raw.get("label") or "").strip()[:120],
        "started_at": started_at,
        "last_seen_at": last_seen_at,
    }


def _parse_location_state(raw):
    """Parse structured location state while staying compatible with legacy fingerprint strings."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip()
    if text.startswith("{"):
        try:
            parsed = json.loads(text)
        except (TypeError, ValueError):
            parsed = None
        if isinstance(parsed, dict):
            fingerprint = parsed.get("fingerprint")
            if not isinstance(fingerprint, str) or not fingerprint.strip():
                return None
            latitude = _finite_coord(parsed.get("latitude"), -90.0, 90.0)
            longitude = _finite_coord(parsed.get("longitude"), -180.0, 180.0)
            if latitude is None or longitude is None:
                latitude = None
                longitude = None
            return {
                "version": 1,
                "legacy": False,
                "fingerprint": fingerprint.strip(),
                "label": str(parsed.get("label") or "").strip()[:120],
                "matched": bool(parsed.get("matched")),
                "latitude": latitude,
                "longitude": longitude,
                "radius_m": _nonneg_float(parsed.get("radius_m")),
                "accuracy_m": _nonneg_float(parsed.get("accuracy_m")),
                "confirmed_at": _finite_float(parsed.get("confirmed_at")),
                "pending_fallback": _parse_pending_fallback(parsed.get("pending_fallback")),
            }
    return {
        "version": 0,
        "legacy": True,
        "fingerprint": text,
        "label": "",
        "matched": None,
        "latitude": None,
        "longitude": None,
        "radius_m": None,
        "accuracy_m": None,
        "confirmed_at": None,
        "pending_fallback": None,
    }


def _build_location_state(*, fingerprint, label, matched, location, place, confirmed_at, pending_fallback=None):
    state = {
        "version": 1,
        "fingerprint": fingerprint,
        "label": label,
        "matched": bool(matched),
        "confirmed_at": confirmed_at,
    }
    latitude = _finite_coord(location.get("latitude"), -90.0, 90.0)
    longitude = _finite_coord(location.get("longitude"), -180.0, 180.0)
    if latitude is not None and longitude is not None:
        state["latitude"] = latitude
        state["longitude"] = longitude
    radius_m = _nonneg_float(place.get("radius_m"))
    if radius_m is not None:
        state["radius_m"] = radius_m
    accuracy_m = _nonneg_float(location.get("accuracy_m"))
    if accuracy_m is not None:
        state["accuracy_m"] = accuracy_m
    if isinstance(pending_fallback, dict):
        state["pending_fallback"] = pending_fallback
    return state


def _with_pending_fallback(state, pending_fallback):
    updated = {
        "version": 1,
        "fingerprint": state["fingerprint"],
        "label": state.get("label", ""),
        "matched": bool(state.get("matched")),
    }
    if state.get("confirmed_at") is not None:
        updated["confirmed_at"] = state["confirmed_at"]
    if state.get("latitude") is not None and state.get("longitude") is not None:
        updated["latitude"] = state["latitude"]
        updated["longitude"] = state["longitude"]
    if state.get("radius_m") is not None:
        updated["radius_m"] = state["radius_m"]
    if state.get("accuracy_m") is not None:
        updated["accuracy_m"] = state["accuracy_m"]
    if isinstance(pending_fallback, dict):
        updated["pending_fallback"] = pending_fallback
    return updated


def _fallback_displacement_threshold_m(prior_state, location):
    prior_radius = prior_state.get("radius_m") or 0.0
    prior_accuracy = prior_state.get("accuracy_m") or 0.0
    current_accuracy = _nonneg_float(location.get("accuracy_m")) or 0.0
    accuracy_allowance = min(
        max(prior_accuracy, current_accuracy),
        LOCATION_FALLBACK_MAX_ACCURACY_ALLOWANCE_M,
    )
    return max(
        LOCATION_FALLBACK_MIN_DISPLACEMENT_M,
        prior_radius + accuracy_allowance + LOCATION_FALLBACK_DRIFT_MARGIN_M,
    )


def _evaluate_fallback_hysteresis(prior_state, *, fingerprint, label, matched, location, observed_ts):
    """Suppress brief geofence-to-coarse-area fallbacks caused by indoor GPS drift."""
    if not isinstance(prior_state, dict) or prior_state.get("matched") is not True or matched:
        return False, None
    prior_lat = prior_state.get("latitude")
    prior_lon = prior_state.get("longitude")
    cur_lat = _finite_coord(location.get("latitude"), -90.0, 90.0)
    cur_lon = _finite_coord(location.get("longitude"), -180.0, 180.0)
    if prior_lat is not None and prior_lon is not None and cur_lat is not None and cur_lon is not None:
        distance_m = _haversine_meters(prior_lat, prior_lon, cur_lat, cur_lon)
        if distance_m >= _fallback_displacement_threshold_m(prior_state, location):
            return False, None
    pending = prior_state.get("pending_fallback")
    continuous = (
        isinstance(pending, dict)
        and pending.get("started_at") is not None
        and pending.get("last_seen_at") is not None
        and pending["started_at"] <= pending["last_seen_at"] <= observed_ts
        and (observed_ts - pending["last_seen_at"]) <= LOCATION_FALLBACK_PENDING_MAX_GAP_SECONDS
    )
    if continuous and (observed_ts - pending["started_at"]) >= LOCATION_FALLBACK_DWELL_SECONDS:
        return False, None
    started_at = pending["started_at"] if continuous else observed_ts
    next_pending = {
        "fingerprint": fingerprint,
        "label": label,
        "started_at": started_at,
        "last_seen_at": observed_ts,
    }
    return True, _with_pending_fallback(prior_state, next_pending)


def _write_location_state(runtime, key, value):
    with runtime.transaction() as connection:
        connection.execute(
            "INSERT INTO runtime_metadata(key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )


def _location_place_changed(before, after):
    """Return True only when a previously known place substantively changed.

    In-flight AMap reverse geocoding may populate ``area_label`` on the exact
    same GPS sample while persona/context checks await. Filling an originally
    empty area label enriches the same location rather than moving it.
    """
    before_place = before if isinstance(before, dict) else {}
    after_place = after if isinstance(after, dict) else {}
    if bool(before_place.get("matched")) != bool(after_place.get("matched")):
        return True
    for field in ("name", "kind", "parent_name"):
        if str(before_place.get(field) or "").strip() != str(after_place.get(field) or "").strip():
            return True
    before_area = str(before_place.get("area_label") or "").strip()
    after_area = str(after_place.get("area_label") or "").strip()
    if before_area and before_area != after_area:
        return True
    return False


def _location_changed(before, after):
    if not isinstance(before, dict) or not isinstance(after, dict):
        return True
    if not after.get("available"):
        return True
    if any(after.get(key) != before.get(key) for key in ("captured_at", "latitude", "longitude")):
        return True
    return _location_place_changed(before.get("place"), after.get("place"))


class RealityHostDelivery:
    def __init__(self, contexts):
        self.contexts = contexts

    async def send(self, umo, text, *, user_id, operation_key):
        if isinstance(text, str):
            # This path calls the host context directly rather than event.send,
            # so the core presentation boundary may not have seen its text.
            text = strip_internal_expression_protocol(text)
        if not isinstance(text, str) or not text.strip() or not isinstance(operation_key, str) or not operation_key:
            raise TaskError("reality_delivery_invalid", "Reality delivery needs its original operation key and text")
        original = self.contexts.target(user_id, umo=umo)
        await self.contexts.verified_persona(original, user_id, umo=umo)
        application, context = original[1:3]
        token = digest([context.key, operation_key])
        operation = OperationRef("reality-chat-" + token, "reality.chat", context.scope,
            VersionRef(token, 1), token)
        ledger = OperationRepository(application.runtime)
        accepted = require(ledger.reserve(operation, parameter_hash=digest([umo, text]),
                                           observed_at=self.contexts.controller.now()))
        if accepted.replayed:
            # A send that raised or was interrupted remains unknown and is never replayed.
            return accepted.state is OperationState.COMPLETED
        self.contexts.recheck(original, user_id, umo=umo)
        try:
            returned = await self.contexts.controller.context.send_message(umo, MessageChain(chain=[Plain(text)]))
        except BaseException:
            require(ledger.transition(operation.operation_id, expected_state=OperationState.ACCEPTED,
                next_state=OperationState.UNKNOWN, observed_at=self.contexts.controller.now()))
            raise
        require(ledger.transition(operation.operation_id, expected_state=OperationState.ACCEPTED,
            next_state=OperationState.COMPLETED if returned is True else OperationState.UNKNOWN,
            observed_at=self.contexts.controller.now()))
        if returned is True:
            await self.record(user_id, text, source="reality_chat", operation_key=operation_key)
        return returned is True

    async def record(self, user_id, text, *, source="reality_touch_audio", delivered_at=None, operation_key=None):
        original = self.contexts.target(user_id)
        await self.contexts.verified_persona(original, user_id)
        session, application, context, runtime = original
        at = (datetime.fromtimestamp(float(delivered_at), timezone.utc) if delivered_at is not None
              else self.contexts.controller.now())
        identifier = "reality-output-" + digest([context.key, source, operation_key or [at.isoformat(), text]])
        queue = getattr(session, "core_reply_observations", None)
        if queue is None:
            return {"recorded": False, "reason": "reality_history_unavailable"}
        local = source != "reality_chat"

        def observe():
            self.contexts.recheck(original, user_id)
            return queue.owner.capture_reality(context, observation_id=identifier,
                event_id=("reality-local:" if local else "reality-chat:") + identifier,
                text=text, at=at)

        pending = queue.submit(observe)
        if pending is None:
            return {"recorded": False, "reason": "reality_history_unavailable"}
        reference = await asyncio.shield(pending)
        if reference is None:
            return {"recorded": False, "reason": "reality_history_unavailable"}
        self.contexts.recheck(original, user_id)
        result = await runtime.extension_api.record_reality_touch_output(user_id, text,
            source=source, delivered_at=at.timestamp())
        application.notify()
        return {**result, "source_id": reference.source_id, "platform_confirmed": False}

    async def location_candidate(self, user_id, *, diagnostic_origin=None, test_id=None):
        """Build the production location opportunity, optionally for a one-shot diagnostic."""
        from companion_v2.proactive.contact_models import ContactIntent
        from companion_v2.proactive.models import EvidenceSnapshot, Opportunity, Thought, ThoughtKind

        diagnostic = diagnostic_origin is not None
        if diagnostic != (isinstance(test_id, str) and bool(test_id.strip())):
            raise TaskError("proactive_test_confirmation_required", "location diagnostics require their test receipt")
        original = self.contexts.target(user_id)
        _session, application, context, runtime = original
        if not diagnostic:
            application.contact_schedule.bind_context(context)
            application.notify()
        catalog = application.external.catalog_for(context) if application.external is not None else ()
        if "reality.snapshot.read" not in {tool.action for tool in catalog}:
            return {"accepted": False, "reason": "reality_location_not_authorized"}
        if application.proactive.proactive_denied(context):
            return {"accepted": False, "reason": "proactive_contact_not_authorized"}
        observed = runtime.mobile_context(user_id)
        location = observed.get("location") if isinstance(observed.get("location"), dict) else {}
        if not observed.get("available") or not location.get("available"):
            return {"accepted": False, "reason": "reality_location_unavailable"}
        observed_at = application.now()
        preferences = require(application.proactive.preferences.read(context, observed_at=observed_at))
        if diagnostic:
            preferences = application.contact_schedule._diagnostic_preferences(preferences)
        elif preferences.reason("environment"):
            return {"accepted": False, "reason": preferences.reason("environment")}
        else:
            values = getattr(preferences, "values", None)
            if isinstance(values, Mapping) and values.get("automatic_enabled") is False:
                return {"accepted": False, "reason": "contact_automatic_disabled"}
        place = location.get("place") if isinstance(location.get("place"), dict) else {}
        matched = bool(place.get("matched"))
        label = str((place.get("name") if matched else None)
                    or place.get("area_label") or location.get("label") or "").strip()[:120]
        if not label:
            return {"accepted": False, "reason": "reality_location_label_unavailable"}
        fingerprint = digest([label, matched])
        key = "reality.location.last:" + context.key
        prior = application.runtime.read_one("SELECT value FROM runtime_metadata WHERE key = ?", (key,))
        prior_state = _parse_location_state(prior["value"] if prior is not None else None)
        if not diagnostic and prior_state is not None:
            observed_ts = observed_at.timestamp()
            if prior_state["fingerprint"] == fingerprint:
                if prior_state.get("legacy"):
                    upgraded = _build_location_state(
                        fingerprint=fingerprint, label=label, matched=matched,
                        location=location, place=place, confirmed_at=observed_ts)
                    _write_location_state(application.runtime, key, encode(upgraded))
                elif prior_state.get("pending_fallback") is not None:
                    cleared = _with_pending_fallback(prior_state, None)
                    _write_location_state(application.runtime, key, encode(cleared))
                return {"accepted": False, "reason": "reality_location_unchanged"}
            suppress, pending_state = _evaluate_fallback_hysteresis(
                prior_state, fingerprint=fingerprint, label=label, matched=matched,
                location=location, observed_ts=observed_ts)
            if suppress:
                _write_location_state(application.runtime, key, encode(pending_state))
                return {"accepted": False, "reason": "reality_location_fallback_unstable"}
        if diagnostic:
            background = await self.contexts.realtime(user_id, purpose="手机前台上报位置变化")
            role_instruction = background["prompt"]
        else:
            await self.contexts.verified_persona(original, user_id)
            role_instruction = ""
        self.contexts.recheck(original, user_id)
        if "reality.snapshot.read" not in {tool.action for tool in application.external.catalog_for(context)}:
            return {"accepted": False, "reason": "reality_location_not_authorized"}
        current = runtime.mobile_context(user_id)
        current_location = current.get("location") if isinstance(current.get("location"), dict) else {}
        if not current.get("available") or _location_changed(location, current_location):
            return {"accepted": False, "reason": "reality_location_changed"}
        current_place = current_location.get("place") if isinstance(current_location.get("place"), dict) else place
        at = application.now()
        reference = SourceRef("reality-location-" + uuid4().hex, "reality.location", context.scope,
            VersionRef("location-" + uuid4().hex, 1), at, at + timedelta(minutes=5))
        automatic_origin = None
        if not diagnostic:
            schedule = getattr(application, "contact_schedule", None)
            if schedule is None:
                return {"accepted": False, "reason": "contact_schedule_unavailable"}
            try:
                automatic_origin, batch, _event = schedule.reality_location_origin(
                    context, at, captured_at=location.get("captured_at"),
                    source_id=reference.source_id, place_fingerprint=fingerprint)
            except TaskError as error:
                return {"accepted": False, "reason": error.code}
            role_instruction = batch["role_instruction"]
        payload_data = {
            "event": "authorized_mobile_place_changed",
            "place": label,
            "place_matched": matched,
            "captured_at": location.get("captured_at"),
            "source": "android_foreground_location",
            "meaning": (
                "手机经授权上报的位置标签，仅供自然关心的参考；不是用户行为、心情或安全状态的证明。"
                if matched else
                "手机经授权上报的未匹配围栏或粗粒度行政区兜底标签，可能受室内定位漂移或围栏边缘回退影响，"
                "单独出现并不能证明用户已离开家、正在通勤或已到达公司/上班地点；"
                "仅供自然关心的参考，不是用户行为、心情或安全状态的证明。"
            ),
        }
        prior_label = prior_state["label"] if isinstance(prior_state, dict) else ""
        if prior_label and prior_label != label:
            payload_data["previous_place"] = prior_label
        activity_note = sanitize_activity_note(
            current_location.get("activity_note") or location.get("activity_note"), require_prefix=False)
        if activity_note:
            payload_data["activity_note"] = activity_note
        payload = encode(payload_data)
        require(application.proactive.sources.publish(SourceRecord(reference, context.audience,
            digest(payload), payload), observed_at=at))
        opportunity = Opportunity("reality-location-" + digest([context.key, reference.source_id]),
            context.scope, at, at + timedelta(minutes=5))
        thought = Thought("reality-location-thought-" + digest(reference), opportunity,
            ThoughtKind.CONVERSATION, "手机陪伴终端本次上报了一条经授权的当前地点标签，判断是否值得自然提起；不把地点变化解释成用户行为、情绪或安全状态，没有合适的话就继续陪伴。",
            EvidenceSnapshot(context.scope, at, (reference,)), 1.0)
        if not diagnostic:
            # 这里只把指纹交给调用方；真正记为"已经用掉这个地点"要等
            # proactive.contact 接受之后（见 location()）。先记后发会让一次
            # 被额度/静默时段挡下的到达永久丢失：下次同一个地点会被当成没变。
            candidate_fingerprint = fingerprint
            candidate_place_state = _build_location_state(
                fingerprint=fingerprint, label=label, matched=matched,
                location=current_location, place=current_place, confirmed_at=at.timestamp())
        else:
            candidate_fingerprint = ""
            candidate_place_state = None
        candidate = {"accepted": True, "opportunity": opportunity,
            "intents": (ContactIntent("environment", thought),), "role_instruction": role_instruction,
            "route": {"id": "reality_location_event", "label": "手机陪伴终端地点来源",
                      "variant": "mobile_location"},
            "stages": [{"stage": "mobile_location_fetch", "state": "passed"}]}
        if candidate_fingerprint:
            candidate["place_fingerprint"] = candidate_fingerprint
        if candidate_place_state is not None:
            candidate["place_state"] = candidate_place_state
        if diagnostic:
            candidate["diagnostic_origin"] = {**diagnostic_origin,
                "reality_location_event": {"test_id": test_id,
                    "captured_at": location.get("captured_at"), "source_id": reference.source_id,
                    "place_fingerprint": fingerprint}}
        else:
            candidate["automatic_origin"] = automatic_origin
            candidate["application"] = application
            candidate["context"] = context
        return candidate

    async def location_diagnostic_candidate(self, user_id, *, test_id, diagnostic_origin):
        return await self.location_candidate(user_id, diagnostic_origin=diagnostic_origin, test_id=test_id)

    async def location(self, user_id):
        """Submit a changed, authorized place to V2's ordinary contact worker."""
        candidate = await self.location_candidate(user_id)
        if not candidate.get("accepted"):
            return candidate
        application, context = candidate.pop("application"), candidate.pop("context")
        fingerprint = candidate.pop("place_fingerprint", "")
        place_state = candidate.pop("place_state", None)
        automatic_origin = candidate.pop("automatic_origin")
        result = await application.proactive.contact(
            context, candidate["opportunity"], candidate["intents"],
            role_instruction=candidate["role_instruction"],
            selection_seed=candidate["opportunity"].opportunity_id,
            automatic_origin=automatic_origin,
        )
        if result.is_success and fingerprint:
            # 只有这里真的把这次到达交给主动联系之后才记指纹：被额度、静默
            # 时段或去重挡下时，下一次同一个地点还要能重新尝试。
            stored_value = encode(place_state) if isinstance(place_state, dict) else fingerprint
            _write_location_state(application.runtime, "reality.location.last:" + context.key, stored_value)
        return {"accepted": result.is_success,
                "reason": None if result.is_success else result.failure.code}

    async def _record_travel_memory(
        self,
        application,
        context,
        event,
        *,
        event_id,
        event_type,
        mode,
        from_place,
        to_place,
        at,
        post_trip=False,
        cooldown_min=120,
    ):
        """Emit 1 concise, coordinate-free factual travel memory after cooldown checks."""
        eligible = (
            event_type == "landed_flight"
            or (event_type == "arrived_destination" and _is_cross_city_travel(event, from_place, to_place))
            or (event_type == "arrived_home" and post_trip)
        )
        if not eligible:
            return False
        mem_key = f"reality.travel.memory:{context.key}:{event_id}"
        existing = application.runtime.read_one("SELECT value FROM runtime_metadata WHERE key = ?", (mem_key,))
        if existing is not None:
            return False
        mem_phase_key = f"reality.travel.memory_phase_last:{context.key}:{event_type}"
        if _within_phase_cooldown(application.runtime, mem_phase_key, at=at, cooldown_minutes=cooldown_min):
            return False
        memory_port = getattr(application, "memory_push", None)
        if memory_port is None:
            return False
        content = _travel_memory_content(event_type, mode, from_place, to_place, event)
        scope = context.scope
        if scope.kind is not ScopeKind.PRIVATE:
            return False
        user_id = sanitize_memory_push_id(scope.native_scope_id)
        owner_bot_id = sanitize_memory_push_id(scope.account_id or scope.bot_id)
        bot_id = sanitize_memory_push_id(scope.bot_id)
        role_id = sanitize_memory_push_id(getattr(getattr(context.role_binding, "role", None), "subject_id", None))
        user_name = resolve_push_user_name(application.runtime, context, at=at)
        metadata = [
            ("event_type", "travel_milestone"),
            ("travel_event_type", event_type),
            ("travel_event_id", event_id),
            ("travel_mode", mode),
            ("memory_type", "travel_milestone"),
            ("source", "reality_travel"),
            ("visibility", "private_owner"),
        ]
        if owner_bot_id:
            metadata.append(("owner_bot_id", owner_bot_id))
        if bot_id:
            metadata.append(("bot_id", bot_id))
        if role_id:
            metadata.append(("role_id", role_id))
        if user_id:
            metadata.append(("user_id", user_id))
        if user_name:
            metadata.append(("user_name", user_name))
        if from_place.get("city"):
            metadata.append(("from_city", from_place["city"]))
        if to_place.get("city"):
            metadata.append(("to_city", to_place["city"]))
        if event.get("flight_no"):
            metadata.append(("flight_no", str(event["flight_no"])[:24]))

        record = MemoryPushRecord(
            memory_id=push_memory_id(PUSH_SHARED_EXPERIENCE, "travel", context.key, event_id),
            content=content,
            kind=PUSH_SHARED_EXPERIENCE,
            scope="private",
            session_id="private_companion_v2:travel:" + (scope.native_scope_id or scope.conversation_id or "private"),
            platform=sanitize_memory_push_id(scope.platform, limit=80),
            occurred_at=stamp(at),
            tags=("travel", event_type, mode),
            metadata=tuple(metadata),
            confidence=0.9,
            importance=0.75 if event_type == "landed_flight" else 0.65,
            context=context,
            visibility="private_pair",
        )
        await push_memory(memory_port, record)
        with application.runtime.transaction() as connection:
            connection.execute(
                "INSERT INTO runtime_metadata(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (mem_key, stamp(at)),
            )
            connection.execute(
                "INSERT INTO runtime_metadata(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (mem_phase_key, stamp(at)),
            )
        return True

    async def travel_event(self, user_id, event):
        """Process one mobile travel event through flight shield, cooldown dedup, memory bridge, and proactive gate."""
        from companion_v2.proactive.contact_models import ContactIntent
        from companion_v2.proactive.models import EvidenceSnapshot, Opportunity, Thought, ThoughtKind

        if not isinstance(event, Mapping):
            return {"accepted": False, "reason": "travel_event_invalid"}
        event_id = str(event.get("event_id") or "").strip()[:80]
        event_type = str(event.get("event_type") or event.get("type") or "").strip().lower()
        mode = str(event.get("mode") or "unknown").strip().lower() or "unknown"
        reaction_mode = str(event.get("reaction_mode") or "milestones").strip().lower() or "milestones"
        if not event_id or not event_type:
            return {"accepted": False, "reason": "travel_event_invalid"}

        original = self.contexts.target(user_id)
        _session, application, context, _runtime = original
        if context.scope.kind is not ScopeKind.PRIVATE:
            return {"accepted": False, "reason": "reality_location_not_authorized"}
        catalog = application.external.catalog_for(context) if application.external is not None else ()
        if "reality.snapshot.read" not in {tool.action for tool in catalog}:
            return {"accepted": False, "reason": "reality_location_not_authorized"}

        at = application.now()
        occurred_ts = _safe_travel_num(event.get("occurred_at"))
        occurred_dt = (
            datetime.fromtimestamp(occurred_ts, timezone.utc)
            if occurred_ts is not None and occurred_ts > 0
            else at
        )
        from_place = _safe_place_dict(event.get("from_place"))
        to_place = _safe_place_dict(event.get("to_place"))

        # 1. Automatic Flight Quiet-Shield lifecycle.
        if event_type == "flight_offline":
            until_dt = occurred_dt + timedelta(hours=FLIGHT_SHIELD_MAX_HOURS)
            set_flight_quiet_shield(
                application.runtime,
                context,
                active=True,
                at=occurred_dt,
                event_id=event_id,
                until=until_dt,
                flight_no=str(event.get("flight_no") or ""),
            )
            return {
                "accepted": False,
                "reason": "flight_quiet_shield_engaged",
                "flight_shield_active": True,
            }

        shield_lifted = False
        if event_type in {"landed_flight", "arrived_home", "arrived_destination"}:
            if flight_quiet_shield_state(application.runtime, context, at) is not None:
                set_flight_quiet_shield(
                    application.runtime,
                    context,
                    active=False,
                    at=at,
                    event_id=event_id,
                )
                shield_lifted = True

        # 2. Context-only commuting ticks never emit memories or proactive messages.
        if event_type == "commuting":
            return {
                "accepted": False,
                "reason": "travel_commuting_context_only",
                "memory_recorded": False,
            }

        from .mobile_life_signals import (
            DEFAULT_PROACTIVE_TRAVEL_MODE,
            normalize_proactive_travel_mode,
        )

        # Resolve proactive travel care mode (default = "minimal_quiet", 1-click "warm_check_in").
        proactive_travel_mode = DEFAULT_PROACTIVE_TRAVEL_MODE
        if event.get("proactive_travel_mode"):
            proactive_travel_mode = normalize_proactive_travel_mode(event.get("proactive_travel_mode"))
        else:
            mode_getter = getattr(_runtime, "mobile_proactive_travel_mode", None)
            if callable(mode_getter):
                try:
                    proactive_travel_mode = normalize_proactive_travel_mode(mode_getter(user_id))
                except Exception:
                    proactive_travel_mode = DEFAULT_PROACTIVE_TRAVEL_MODE

        # 3. Strict event_id deduplication + per-phase cooldown BEFORE recording travel memory
        #    so duplicate arrivals or rapid retries never double-write travel/home memories.
        seen_key = f"reality.travel.seen_event:{context.key}:{event_id}"
        if application.runtime.read_one("SELECT value FROM runtime_metadata WHERE key = ?", (seen_key,)) is not None:
            return {
                "accepted": False,
                "reason": "travel_event_duplicate",
                "proactive_travel_mode": proactive_travel_mode,
                "memory_recorded": False,
                "flight_shield_lifted": shield_lifted,
            }
        phase_key = f"reality.travel.phase_last:{context.key}:{event_type}"
        mem_phase_key = f"reality.travel.memory_phase_last:{context.key}:{event_type}"
        cooldown_min = TRAVEL_PHASE_COOLDOWN_MINUTES.get(event_type, 90)
        if reaction_mode == "active":
            cooldown_min = min(cooldown_min, 60)
        if (
            _within_phase_cooldown(application.runtime, phase_key, at=at, cooldown_minutes=cooldown_min)
            or _within_phase_cooldown(application.runtime, mem_phase_key, at=at, cooldown_minutes=cooldown_min)
        ):
            return {
                "accepted": False,
                "reason": "travel_phase_cooldown",
                "proactive_travel_mode": proactive_travel_mode,
                "memory_recorded": False,
                "flight_shield_lifted": shield_lifted,
            }

        # 4. Human-rhythm milestone & trip-plan departure eligibility gates (evaluated before memory write).
        dist_km = _safe_travel_num(event.get("distance_km")) or 0.0
        duration_min = _safe_travel_num(event.get("duration_min")) or 0.0
        offline_gap_min = _safe_travel_num(event.get("offline_gap_min")) or 0.0
        trip_plan_id = str(event.get("trip_plan_id") or "").strip()
        is_cross_city = _is_cross_city_travel(event, from_place, to_place)

        tz_name = "Asia/Shanghai"
        try:
            pref_snapshot = application.proactive.preferences.read(context, observed_at=at)
            pref_vals = getattr(getattr(pref_snapshot, "value", None), "values", None)
            if isinstance(pref_vals, Mapping) and pref_vals.get("quiet_timezone"):
                tz_name = str(pref_vals["quiet_timezone"])
        except Exception:
            pass
        try:
            local_hour = at.astimezone(ZoneInfo(tz_name)).hour
        except Exception:
            local_hour = at.hour
        is_late_night = local_hour >= 22 or local_hour < 5

        warm_mode = proactive_travel_mode == "warm_check_in"
        post_trip = bool(
            dist_km >= 10.0 or duration_min >= 30.0 or offline_gap_min >= 30.0
            or trip_plan_id or mode in {"flight", "rail"} or shield_lifted
            or str(event.get("source") or "").strip().lower() == "wifi_anchor"
        )
        if event_type == "arrived_home":
            if not (warm_mode or is_late_night or post_trip or reaction_mode == "active"):
                return {
                    "accepted": False,
                    "reason": "travel_home_routine_skipped",
                    "proactive_travel_mode": proactive_travel_mode,
                    "memory_recorded": False,
                    "flight_shield_lifted": shield_lifted,
                }
        elif event_type == "arrived_destination":
            eligible = bool(
                warm_mode
                or is_cross_city or dist_km >= 20.0 or trip_plan_id
                or (reaction_mode == "active" and dist_km >= 5.0)
            )
            if not eligible:
                return {
                    "accepted": False,
                    "reason": "travel_destination_short_skipped",
                    "proactive_travel_mode": proactive_travel_mode,
                    "memory_recorded": False,
                    "flight_shield_lifted": shield_lifted,
                }
        elif event_type == "departed":
            is_plan_triggered = bool(
                trip_plan_id or str(event.get("source") or "").strip().lower() == "life_signal_auto"
            )
            if is_plan_triggered and to_place.get("kind") != "airport":
                plan_departure_ts = _resolve_trip_plan_departure_ts(event, _runtime, user_id, trip_plan_id)
                within_time_window = (
                    plan_departure_ts is not None
                    and abs(occurred_dt.timestamp() - plan_departure_ts) <= DEPARTURE_PLAN_TIME_WINDOW_SECONDS
                )
                meets_distance = dist_km >= DEPARTURE_PLAN_MIN_DISTANCE_KM
                if not (within_time_window or meets_distance):
                    return {
                        "accepted": False,
                        "reason": "travel_departure_plan_gate_blocked",
                        "proactive_travel_mode": proactive_travel_mode,
                        "memory_recorded": False,
                        "flight_shield_lifted": shield_lifted,
                    }
            planned_or_long = bool(
                warm_mode
                or is_plan_triggered or dist_km >= 20.0 or mode in {"flight", "rail"}
                or to_place.get("kind") == "airport" or reaction_mode == "active"
            )
            if not planned_or_long:
                return {
                    "accepted": False,
                    "reason": "travel_departure_routine_skipped",
                    "proactive_travel_mode": proactive_travel_mode,
                    "memory_recorded": False,
                    "flight_shield_lifted": shield_lifted,
                }
        elif event_type not in {"arrived_airport", "landed_flight"}:
            return {
                "accepted": False,
                "reason": "travel_event_type_unsupported",
                "proactive_travel_mode": proactive_travel_mode,
                "memory_recorded": False,
            }

        # 5. Concise, coordinate-free factual travel memory (strictly after dedup, cooldown, and gates).
        memory_recorded = await self._record_travel_memory(
            application,
            context,
            event,
            event_id=event_id,
            event_type=event_type,
            mode=mode,
            from_place=from_place,
            to_place=to_place,
            at=occurred_dt,
            post_trip=post_trip,
            cooldown_min=cooldown_min,
        )

        # 6. Silent reaction / Car-Bluetooth quiet queue guards.
        if reaction_mode == "silent":
            return {
                "accepted": False,
                "reason": "travel_reaction_silent",
                "proactive_travel_mode": proactive_travel_mode,
                "memory_recorded": memory_recorded,
                "flight_shield_lifted": shield_lifted,
            }

        car_bt_checker = getattr(_runtime, "is_car_bluetooth_active", None)
        car_bt_active = bool(event.get("car_bluetooth_connected") or event.get("driving_quiet_shield"))
        if not car_bt_active and callable(car_bt_checker):
            try:
                car_bt_active = bool(car_bt_checker(user_id))
            except Exception:
                car_bt_active = False
        is_urgent_safety = bool(event.get("urgent"))
        if car_bt_active and not is_urgent_safety and not event.get("_flushed_from_car_queue"):
            enqueuer = getattr(_runtime, "enqueue_car_quiet_travel_event", None)
            queued = False
            if callable(enqueuer):
                try:
                    queued = bool(enqueuer(user_id, dict(event)))
                except Exception:
                    queued = False
            return {
                "accepted": False,
                "queued": queued,
                "reason": "car_bluetooth_quiet_queue",
                "proactive_travel_mode": proactive_travel_mode,
                "memory_recorded": memory_recorded,
                "flight_shield_lifted": shield_lifted,
            }

        # 7. Bind context & verify proactive authorization + preferences.
        application.contact_schedule.bind_context(context)
        application.notify()
        if application.proactive.proactive_denied(context):
            return {
                "accepted": False,
                "reason": "proactive_contact_not_authorized",
                "memory_recorded": memory_recorded,
                "flight_shield_lifted": shield_lifted,
            }
        preferences = require(application.proactive.preferences.read(context, observed_at=at))
        env_reason = preferences.reason("environment")
        if env_reason:
            return {
                "accepted": False,
                "reason": env_reason,
                "memory_recorded": memory_recorded,
                "flight_shield_lifted": shield_lifted,
            }
        values = getattr(preferences, "values", None)
        if isinstance(values, Mapping) and values.get("automatic_enabled") is False:
            return {
                "accepted": False,
                "reason": "contact_automatic_disabled",
                "memory_recorded": memory_recorded,
                "flight_shield_lifted": shield_lifted,
            }

        # 8. Verify persona & recheck capability before publishing source.
        await self.contexts.verified_persona(original, user_id)
        self.contexts.recheck(original, user_id)
        if "reality.snapshot.read" not in {tool.action for tool in application.external.catalog_for(context)}:
            return {"accepted": False, "reason": "reality_location_not_authorized"}

        at = application.now()
        reference = SourceRef(
            "reality-travel-" + uuid4().hex,
            "reality.travel",
            context.scope,
            VersionRef("travel-" + uuid4().hex, 1),
            at,
            at + timedelta(minutes=10),
        )
        schedule = getattr(application, "contact_schedule", None)
        if schedule is None:
            return {"accepted": False, "reason": "contact_schedule_unavailable"}
        is_moving = event_type in _TRAVEL_MOVING_TYPES
        try:
            automatic_origin, batch, _event = schedule.reality_travel_origin(
                context,
                at,
                event_id=event_id,
                event_type=event_type,
                occurred_at=occurred_dt.timestamp(),
                source_id=reference.source_id,
                is_moving=is_moving,
                mode=mode,
                reaction_mode=reaction_mode,
            )
        except TaskError as error:
            return {
                "accepted": False,
                "reason": error.code,
                "memory_recorded": memory_recorded,
                "flight_shield_lifted": shield_lifted,
            }

        # Strictly coordinate-free source evidence payload.
        payload_data = {
            "event": "authorized_mobile_travel_milestone",
            "event_id": event_id,
            "event_type": event_type,
            "mode": mode,
            "mode_label": TRAVEL_MODE_LABELS.get(mode, "出行"),
            "is_moving": is_moving,
            "occurred_at": occurred_dt.timestamp(),
            "source": "android_travel_event",
            "meaning": "手机经授权上报的出行节点线索（不含坐标），仅供自然贴心关心参考；不要表现出监控或盘问行踪。",
        }
        if from_place:
            payload_data["from_place"] = from_place
        if to_place:
            payload_data["to_place"] = to_place
        if dist_km > 0:
            payload_data["distance_km"] = round(dist_km, 1)
        if duration_min > 0:
            payload_data["duration_min"] = round(duration_min, 1)
        if offline_gap_min > 0:
            payload_data["offline_gap_min"] = round(offline_gap_min, 1)
        if event.get("flight_no"):
            payload_data["flight_no"] = str(event["flight_no"])[:24]
        if trip_plan_id:
            payload_data["trip_plan_id"] = trip_plan_id[:80]

        payload = encode(payload_data)
        require(application.proactive.sources.publish(
            SourceRecord(reference, context.audience, digest(payload), payload),
            observed_at=at,
        ))
        opportunity = Opportunity(
            "reality-travel-" + digest([context.key, event_id, reference.source_id]),
            context.scope,
            at,
            at + timedelta(minutes=10),
        )
        thought_prompts = {
            "arrived_airport": "对方刚抵达机场准备出行，判断是否适合自然轻声叮嘱一路顺利或候机休息；不追问细节，没有合适话头就留白。",
            "landed_flight": "对方的航班刚刚落地恢复在线，判断是否适合自然温柔地问候一声落地辛苦；不表现出监控感，没有合适话头就留白。",
            "arrived_home": "对方刚刚到家，判断是否适合结合时间或旅途自然说一句回来歇一歇；不要盘问行踪，没有合适话头就留白。",
            "arrived_destination": "对方刚跨城抵达新的目的地，判断是否适合自然轻声问候安顿与休息；不追问行踪，没有合适话头就留白。",
            "departed": "对方刚踏上计划中的长途出行，判断是否适合简单自然地祝一路顺风；不要啰嗦催促，没有合适话头就留白。",
        }
        thought = Thought(
            "reality-travel-thought-" + digest([event_id, reference]),
            opportunity,
            ThoughtKind.CONVERSATION,
            thought_prompts.get(event_type, "手机陪伴终端上报了一条出行节点，判断是否值得自然关心一句。"),
            EvidenceSnapshot(context.scope, at, (reference,)),
            1.0,
        )
        result = await application.proactive.contact(
            context,
            opportunity,
            (ContactIntent("environment", thought),),
            role_instruction=batch["role_instruction"],
            selection_seed=opportunity.opportunity_id,
            automatic_origin=automatic_origin,
        )
        if result.is_success:
            with application.runtime.transaction() as connection:
                connection.execute(
                    "INSERT INTO runtime_metadata(key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (seen_key, stamp(at)),
                )
                connection.execute(
                    "INSERT INTO runtime_metadata(key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (phase_key, stamp(at)),
                )
        return {
            "accepted": result.is_success,
            "reason": None if result.is_success else result.failure.code,
            "proactive_travel_mode": proactive_travel_mode,
            "memory_recorded": memory_recorded,
            "flight_shield_lifted": shield_lifted,
        }

    async def route_phone_weather_alert(self, user_id, alert_card):
        """Route a phone extreme weather alert card into ``weather_alert_port`` with deduplication."""
        from .mobile_life_signals import attach_phone_weather_alert_port

        if not isinstance(alert_card, Mapping):
            return {"accepted": False, "reason": "weather_alert_invalid"}
        try:
            original = self.contexts.target(user_id)
        except Exception as exc:
            return {"accepted": False, "reason": getattr(exc, "code", "target_unavailable")}
        _session, application, context, _runtime = original
        if context.scope.kind is not ScopeKind.PRIVATE:
            return {"accepted": False, "reason": "weather_alert_private_only"}
        catalog = application.external.catalog_for(context) if application.external is not None else ()
        if "reality.snapshot.read" not in {tool.action for tool in catalog}:
            return {"accepted": False, "reason": "reality_location_not_authorized"}

        clock = getattr(application, "now", None)
        port = attach_phone_weather_alert_port(application, now=clock if callable(clock) else None)
        if port is None:
            return {"accepted": False, "reason": "weather_alert_port_unavailable"}

        stage = str(alert_card.get("stage") or "").strip().lower()
        if stage == "cleared":
            cleared = port.clear_phone_alert(alert_card)
            return {
                "accepted": True,
                "cleared": cleared,
                "deduplicated": False,
            }

        city_hint = str(alert_card.get("weather_city") or alert_card.get("destination") or "").strip()
        alert, inserted_new = port.ingest_phone_alert(alert_card, city_hint=city_hint)
        if inserted_new:
            schedule = getattr(application, "contact_schedule", None)
            events = getattr(schedule, "official_alert_events", None) if schedule is not None else None
            if events is not None and isinstance(getattr(events, "retry_at", None), dict):
                events.retry_at.pop(context.key, None)
            try:
                application.notify()
            except Exception:
                pass
        return {
            "accepted": True,
            "deduplicated": not inserted_new,
            "alert_id": alert.identifier,
            "severity": alert.severity,
            "event_name": alert.event_name,
        }
