"""Platform-agnostic daily health snapshot validation and non-diagnostic projection.

Pure domain module (zero AstrBot SDK / aiohttp imports). Supports Apple HealthKit,
Android Health Connect, Xiaomi Mi Fitness, Huawei Health mobile push, Samsung Health,
Garmin, and custom wearable/plugin sources through one strict schema (v1).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime, timedelta, timezone
import math
import re
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .health_context import MAX_SUMMARY, SNAPSHOT_VERSION

HEALTH_SNAPSHOT_SCHEMA_VERSION = 1
MAX_DAYS_PER_REQUEST = 30
MAX_WORKOUTS_PER_DAY = 20
RETENTION_DAYS = 90
DAILY_MAX_AGE_SECONDS = 36 * 3600

SUPPORTED_HEALTH_SOURCES: tuple[str, ...] = (
    "healthkit",
    "health_connect",
    "mi_fitness",
    "huawei_health",
    "samsung_health",
    "garmin",
    "custom",
)

HEALTH_SOURCE_LABELS: dict[str, str] = {
    "healthkit": "Apple 健康",
    "health_connect": "Android Health Connect",
    "mi_fitness": "小米运动健康",
    "huawei_health": "华为运动健康（移动端）",
    "samsung_health": "Samsung Health",
    "garmin": "Garmin",
    "custom": "其他已授权健康源",
}

ALLOWED_WORKOUT_TYPES = frozenset({
    "running",
    "walking",
    "cycling",
    "swimming",
    "strength",
    "other",
})

WORKOUT_TYPE_LABELS: dict[str, str] = {
    "running": "跑步",
    "walking": "步行",
    "cycling": "骑行",
    "swimming": "游泳",
    "strength": "力量训练",
    "other": "运动",
}

FORBIDDEN_IDENTITY_KEYS = frozenset({
    "user_id",
    "uid",
    "owner_id",
    "account_id",
    "subject_id",
    "principal_id",
})

_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class HealthSnapshotError(ValueError):
    """Structured validation error carrying an explicit HTTP status code."""

    def __init__(self, message: str, *, status: int = 422) -> None:
        super().__init__(message)
        self.status = int(status)
        self.message = message


def _finite_number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    val = float(value)
    return val if math.isfinite(val) else None


def _strict_int(value: Any, *, lo: int, hi: int, field: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise HealthSnapshotError(f"请求体无效：{field} 必须为整数", status=422)
    if value < lo or value > hi:
        raise HealthSnapshotError(f"请求体无效：{field} 超出合法范围（{lo}..{hi}）", status=422)
    return value


def _strict_float(value: Any, *, lo: float, hi: float, field: str) -> float | None:
    if value is None:
        return None
    num = _finite_number(value)
    if num is None:
        raise HealthSnapshotError(f"请求体无效：{field} 必须为有限数值", status=422)
    if num < lo or num > hi:
        raise HealthSnapshotError(f"请求体无效：{field} 超出合法范围（{lo:g}..{hi:g}）", status=422)
    return round(num, 3)


def _clean_text(value: Any, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:limit]


def _validate_sleep(raw: Any) -> dict[str, Any] | None:
    if raw is None:
        return None
    if not isinstance(raw, Mapping):
        raise HealthSnapshotError("请求体无效：sleep 必须为对象", status=422)
    out: dict[str, Any] = {}
    for key in ("in_bed_min", "asleep_min", "deep_min", "rem_min"):
        val = _strict_int(raw.get(key), lo=0, hi=1440, field=f"sleep.{key}")
        if val is not None:
            out[key] = val
    awake = _strict_int(raw.get("awake_count"), lo=0, hi=96, field="sleep.awake_count")
    if awake is not None:
        out["awake_count"] = awake
    for ts_key in ("bedtime", "waketime"):
        if raw.get(ts_key) is not None:
            ts = _finite_number(raw.get(ts_key))
            if ts is None or ts <= 0:
                raise HealthSnapshotError(f"请求体无效：sleep.{ts_key} 必须为正时间戳", status=422)
            out[ts_key] = round(ts, 3)
    return out or None


def _validate_workouts(raw: Any) -> tuple[list[dict[str, Any]], str | None]:
    if raw is None:
        return [], None
    if not isinstance(raw, list) or len(raw) > MAX_WORKOUTS_PER_DAY:
        return [], "invalid_workout"
    normalized: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, Mapping):
            return [], "invalid_workout"
        wtype = _clean_text(item.get("type"), 32).lower()
        if wtype not in ALLOWED_WORKOUT_TYPES:
            return [], "invalid_workout"
        start = _finite_number(item.get("start"))
        if start is None or start <= 0:
            return [], "invalid_workout"
        raw_dur = item.get("duration_sec")
        if isinstance(raw_dur, bool) or not isinstance(raw_dur, int) or raw_dur < 1 or raw_dur > 86400:
            return [], "invalid_workout"
        entry: dict[str, Any] = {"type": wtype, "start": round(start, 3), "duration_sec": raw_dur}
        if item.get("energy_kcal") is not None:
            energy = _finite_number(item.get("energy_kcal"))
            if energy is None or energy < 0 or energy > 20000:
                return [], "invalid_workout"
            entry["energy_kcal"] = round(energy, 2)
        if item.get("distance_m") is not None:
            dist = _finite_number(item.get("distance_m"))
            if dist is None or dist < 0 or dist > 100000:
                return [], "invalid_workout"
            entry["distance_m"] = round(dist, 2)
        normalized.append(entry)
    return normalized, None


def validate_health_snapshot_request(payload: Any, *, now: datetime | None = None) -> dict[str, Any]:
    """Validate top-level and per-day fields of POST /health/snapshot."""
    if not isinstance(payload, Mapping):
        raise HealthSnapshotError("请求体无效：必须为 JSON 对象", status=422)

    for forbidden in FORBIDDEN_IDENTITY_KEYS:
        if forbidden in payload:
            raise HealthSnapshotError("请求身份与令牌绑定不符", status=403)

    schema_ver = payload.get("schema_version")
    if isinstance(schema_ver, bool) or schema_ver != HEALTH_SNAPSHOT_SCHEMA_VERSION:
        raise HealthSnapshotError("请求体无效：schema_version 必须为 1", status=422)

    source = _clean_text(payload.get("source"), 40).lower()
    if source not in SUPPORTED_HEALTH_SOURCES:
        raise HealthSnapshotError(f"请求体无效：不支持的健康数据源 {source or '(空)'}", status=422)

    request_id = ""
    if payload.get("request_id") is not None:
        raw_rid = payload.get("request_id")
        if not isinstance(raw_rid, str) or not _REQUEST_ID_RE.fullmatch(raw_rid.strip()):
            raise HealthSnapshotError("请求体无效：request_id 格式不合法", status=422)
        request_id = raw_rid.strip()

    tz_name = _clean_text(payload.get("timezone"), 80)
    if not tz_name:
        raise HealthSnapshotError("请求体无效：缺少 IANA timezone", status=422)
    try:
        tz = ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, KeyError, ValueError):
        raise HealthSnapshotError(f"请求体无效：非法时区 {tz_name}", status=422)

    observed_now = now if (isinstance(now, datetime) and now.tzinfo is not None) else datetime.now(timezone.utc)
    now_epoch = observed_now.timestamp()

    captured_at = _finite_number(payload.get("captured_at"))
    if captured_at is None:
        raise HealthSnapshotError("请求体无效：captured_at 必须为 epoch 秒", status=422)
    if captured_at > 10_000_000_000:
        captured_at /= 1000.0
    if captured_at < now_epoch - 30 * 86400 or captured_at > now_epoch + 10 * 60:
        raise HealthSnapshotError("请求体无效：captured_at 超出允许时间窗口", status=422)

    device_info: dict[str, str] = {}
    if payload.get("device") is not None:
        raw_dev = payload.get("device")
        if not isinstance(raw_dev, Mapping):
            raise HealthSnapshotError("请求体无效：device 必须为对象", status=422)
        dev_platform = _clean_text(raw_dev.get("platform"), 32).lower()
        dev_name = _clean_text(raw_dev.get("name"), 64)
        if dev_platform:
            device_info["platform"] = dev_platform
        if dev_name:
            device_info["name"] = dev_name

    raw_days = payload.get("days")
    if not isinstance(raw_days, list) or not (1 <= len(raw_days) <= MAX_DAYS_PER_REQUEST):
        raise HealthSnapshotError(f"请求体无效：days 必须包含 1 至 {MAX_DAYS_PER_REQUEST} 天数据", status=422)

    local_today = observed_now.astimezone(tz).date()
    earliest_date = local_today - timedelta(days=MAX_DAYS_PER_REQUEST)
    latest_date = local_today + timedelta(days=1)

    accepted_by_date: dict[str, dict[str, Any]] = {}
    rejected: list[dict[str, str]] = []

    for item in raw_days:
        if not isinstance(item, Mapping):
            raise HealthSnapshotError("请求体无效：days[] 元素必须为对象", status=422)
        raw_date = str(item.get("date") or "").strip()
        if not _DATE_RE.fullmatch(raw_date):
            rejected.append({"date": raw_date[:32], "reason": "invalid_date"})
            continue
        try:
            parsed_day = date.fromisoformat(raw_date)
        except ValueError:
            rejected.append({"date": raw_date[:32], "reason": "invalid_date"})
            continue
        if parsed_day < earliest_date or parsed_day > latest_date:
            rejected.append({"date": raw_date, "reason": "date_out_of_range"})
            continue

        sleep = _validate_sleep(item.get("sleep"))
        raw_resting_hr = item.get("resting_hr")
        if raw_resting_hr is None and item.get("resting_heart_rate") is not None:
            raw_resting_hr = item.get("resting_heart_rate")
        if isinstance(raw_resting_hr, float) and math.isfinite(raw_resting_hr):
            raw_resting_hr = int(round(raw_resting_hr))
        resting_hr = _strict_int(raw_resting_hr, lo=20, hi=250, field="resting_hr")
        hrv = _strict_float(item.get("hrv_sdnn_ms"), lo=0.0, hi=500.0, field="hrv_sdnn_ms")
        steps = _strict_int(item.get("steps"), lo=0, hi=200000, field="steps")
        active_kcal = _strict_float(item.get("active_energy_kcal"), lo=0.0, hi=20000.0, field="active_energy_kcal")
        workouts, workout_err = _validate_workouts(item.get("workouts"))
        if workout_err is not None:
            rejected.append({"date": raw_date, "reason": workout_err})
            continue

        day_record: dict[str, Any] = {"date": raw_date}
        if sleep:
            day_record["sleep"] = sleep
        if resting_hr is not None:
            day_record["resting_hr"] = resting_hr
        if hrv is not None:
            day_record["hrv_sdnn_ms"] = hrv
        if steps is not None:
            day_record["steps"] = steps
        if active_kcal is not None:
            day_record["active_energy_kcal"] = active_kcal
        if workouts:
            day_record["workouts"] = workouts

        if len(day_record) == 1:
            rejected.append({"date": raw_date, "reason": "no_metrics"})
            continue

        accepted_by_date[raw_date] = day_record

    return {
        "schema_version": HEALTH_SNAPSHOT_SCHEMA_VERSION,
        "request_id": request_id,
        "source": source,
        "timezone": tz_name,
        "captured_at": round(captured_at, 3),
        "device": device_info,
        "days": list(accepted_by_date.values()),
        "rejected": rejected,
    }


def _format_sleep_minutes(minutes: int) -> str:
    hours, rem = divmod(max(0, int(minutes)), 60)
    if hours > 0 and rem > 0:
        return f"{hours}小时{rem}分"
    if hours > 0:
        return f"{hours}小时"
    return f"{rem}分钟"


def daily_health_fresh(captured_at: float, now: float, max_age_seconds: int = DAILY_MAX_AGE_SECONDS) -> bool:
    return captured_at > 0 and -600 <= now - captured_at <= max(300, max_age_seconds)


def project_daily_health_context(
    records: list[Mapping[str, Any]],
    *,
    observed_at: datetime,
    max_age_seconds: int = DAILY_MAX_AGE_SECONDS,
) -> dict[str, Any] | None:
    """Project recent daily health rows (multi-source) into bounded conversation.health.v1."""
    if not isinstance(observed_at, datetime) or observed_at.tzinfo is None:
        raise ValueError("health context requires a timezone-aware observation time")
    if not records:
        return None

    now_epoch = observed_at.timestamp()
    fresh: list[dict[str, Any]] = []
    for row in records:
        if not isinstance(row, Mapping):
            continue
        cap = _finite_number(row.get("captured_at"))
        if cap is None or not daily_health_fresh(cap, now_epoch, max_age_seconds):
            continue
        payload = row.get("payload")
        if not isinstance(payload, Mapping):
            continue
        fresh.append({
            "source": _clean_text(row.get("source"), 40).lower() or "custom",
            "date": _clean_text(row.get("date"), 16),
            "captured_at": cap,
            "updated_at": _finite_number(row.get("updated_at")) or cap,
            "payload": payload,
        })
    if not fresh:
        return None

    fresh.sort(key=lambda r: (r["captured_at"], r["updated_at"], r["date"]), reverse=True)
    winning_source = fresh[0]["source"]
    source_rows = [r for r in fresh if r["source"] == winning_source]
    source_rows.sort(key=lambda r: r["date"], reverse=True)
    latest = source_rows[0]
    day_payload = latest["payload"]
    captured_epoch = latest["captured_at"]
    captured_iso = datetime.fromtimestamp(captured_epoch, timezone.utc).isoformat()
    age_seconds = max(0, round(now_epoch - captured_epoch))

    measurements: list[dict[str, Any]] = []
    parts: list[str] = []

    sleep = day_payload.get("sleep") if isinstance(day_payload.get("sleep"), Mapping) else None
    if sleep and isinstance(sleep.get("asleep_min"), int):
        asleep = sleep["asleep_min"]
        measurements.append({
            "type": "sleep_asleep_min", "label": "睡眠时长", "value": asleep, "unit": "min",
            "captured_at": captured_iso,
        })
        sleep_note = f"睡眠 {_format_sleep_minutes(asleep)}"
        if isinstance(sleep.get("deep_min"), int):
            sleep_note += f"（深睡 {_format_sleep_minutes(sleep['deep_min'])}）"
        parts.append(sleep_note)

    if isinstance(day_payload.get("steps"), int):
        steps = day_payload["steps"]
        measurements.append({
            "type": "steps", "label": "步数", "value": steps, "unit": "steps",
            "captured_at": captured_iso,
        })
        parts.append(f"步数 {steps} 步")

    if isinstance(day_payload.get("resting_hr"), int):
        rhr = day_payload["resting_hr"]
        measurements.append({
            "type": "resting_hr", "label": "静息心率", "value": rhr, "unit": "bpm",
            "captured_at": captured_iso,
        })
        parts.append(f"静息心率 {rhr} bpm")

    hrv_val = _finite_number(day_payload.get("hrv_sdnn_ms"))
    if hrv_val is not None:
        measurements.append({
            "type": "hrv_sdnn_ms", "label": "HRV", "value": round(hrv_val, 1), "unit": "ms",
            "captured_at": captured_iso,
        })
        parts.append(f"HRV {hrv_val:g} ms")

    kcal_val = _finite_number(day_payload.get("active_energy_kcal"))
    if kcal_val is not None:
        measurements.append({
            "type": "active_energy_kcal", "label": "活动消耗", "value": round(kcal_val, 1), "unit": "kcal",
            "captured_at": captured_iso,
        })
        parts.append(f"活动消耗 {kcal_val:g} kcal")

    workouts = day_payload.get("workouts") if isinstance(day_payload.get("workouts"), list) else []
    if workouts:
        w_parts = []
        for w in workouts[:3]:
            if not isinstance(w, Mapping):
                continue
            label = WORKOUT_TYPE_LABELS.get(str(w.get("type") or "other"), "运动")
            dur_min = max(1, round(int(w.get("duration_sec") or 0) / 60))
            w_parts.append(f"{label} {dur_min} 分钟")
        if w_parts:
            parts.append("运动：" + "、".join(w_parts))

    if not parts:
        return None

    source_label = HEALTH_SOURCE_LABELS.get(winning_source, winning_source)
    header = f"{latest['date']}（{source_label}）："
    summary = (header + "；".join(parts))[:MAX_SUMMARY]
    return {
        "version": SNAPSHOT_VERSION,
        "basis": "user_authorized_device_health",
        "privacy": "private_only",
        "source": f"unified_health:{winning_source}",
        "source_platform": winning_source,
        "date": latest["date"],
        "captured_at": captured_iso,
        "age_seconds": age_seconds,
        "measurements": measurements,
        "activity": "",
        "summary": summary,
    }


__all__ = [
    "ALLOWED_WORKOUT_TYPES",
    "FORBIDDEN_IDENTITY_KEYS",
    "HEALTH_SNAPSHOT_SCHEMA_VERSION",
    "HEALTH_SOURCE_LABELS",
    "HealthSnapshotError",
    "MAX_DAYS_PER_REQUEST",
    "MAX_WORKOUTS_PER_DAY",
    "RETENTION_DAYS",
    "SUPPORTED_HEALTH_SOURCES",
    "daily_health_fresh",
    "project_daily_health_context",
    "validate_health_snapshot_request",
]
