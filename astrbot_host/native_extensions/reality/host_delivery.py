"""Real device output and chat delivery owned by the current V2 runtime."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
import json
import math
from uuid import uuid4

from astrbot.api.message_components import Plain
from astrbot.core.message.message_event_result import MessageChain

from companion_v2.conversation.location_context import sanitize_activity_note
from companion_v2.conversation.text_processing import strip_internal_expression_protocol
from companion_v2.execution.models import TaskError, digest, encode, require
from companion_v2.foundation.refs import OperationRef, SourceRef, VersionRef
from companion_v2.sources.models import SourceRecord
from companion_v2.storage.models import OperationState
from companion_v2.storage.repositories import OperationRepository
from .travel_fusion import check_departure_gate, resolve_travel_cadence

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
        if not diagnostic:
            raw_travel = observed.get("travel") if isinstance(observed.get("travel"), Mapping) else None
            if (
                "travel_reaction_mode" in observed
                or "proactive_travel_mode" in observed
                or (raw_travel is not None and ("reaction_mode" in raw_travel or "proactive_travel_mode" in raw_travel))
            ):
                cadence = resolve_travel_cadence(
                    reaction_mode=(
                        observed.get("travel_reaction_mode")
                        if "travel_reaction_mode" in observed
                        else (raw_travel.get("reaction_mode") if raw_travel is not None else None)
                    ),
                    proactive_travel_mode=(
                        observed.get("proactive_travel_mode")
                        if "proactive_travel_mode" in observed
                        else (raw_travel.get("proactive_travel_mode") if raw_travel is not None else None)
                    ),
                )
                if cadence == "silent":
                    return {"accepted": False, "reason": "travel_cadence_silent"}
            trip_plan = observed.get("trip_plan") if isinstance(observed.get("trip_plan"), Mapping) else None
            if trip_plan is not None and trip_plan.get("departure_at") is not None:
                dep_distance = (
                    (raw_travel or {}).get("distance_km")
                    if raw_travel is not None and raw_travel.get("distance_km") is not None
                    else trip_plan.get("distance_km")
                )
                if dep_distance is not None:
                    gate = check_departure_gate(observed_at, trip_plan.get("departure_at"), dep_distance)
                    if not gate["allowed"]:
                        return {"accepted": False, "reason": "travel_departure_gate_blocked"}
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
