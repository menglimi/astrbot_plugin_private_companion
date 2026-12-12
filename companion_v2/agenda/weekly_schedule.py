"""Read-only parser and day resolver for structured weekly timetables and fixed shifts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, time, timedelta
import json
from typing import Mapping

from .annual_calendar import AnnualCalendar
from .models import INTERRUPTIBILITY_CHOICES as INTERRUPTIBILITIES

try:
    import chinese_calendar as _chinese_calendar
except ImportError:
    _chinese_calendar = None


SCHEMA = "companion.weekly-schedule.v1"
MAX_BYTES = 32768
MAX_SLOTS = 32
MAX_ENTRIES = 128
MAX_OVERRIDES = 64
MAX_OVERRIDE_ENTRIES = 32

PARITIES = frozenset(("all", "odd", "even"))
INTERRUPTIBILITY_DEFAULT = "busy"
OVERRIDE_ACTIONS = frozenset(("cancel", "replace"))


@dataclass(frozen=True)
class TimeSlot:
    start: time
    end: time
    minutes: int


@dataclass(frozen=True)
class WeeklyScheduleItem:
    start: time
    end: time
    minutes: int
    title: str
    detail: str = ""
    location: str = ""
    presence: str = ""
    interruptibility: str = "busy"


@dataclass(frozen=True)
class WeeklyScheduleEntry:
    weekday: int
    start: time
    end: time
    minutes: int
    title: str
    detail: str = ""
    location: str = ""
    presence: str = ""
    interruptibility: str = "busy"
    parity: str = "all"
    weeks: tuple[int, int] | None = None

    def as_item(self) -> WeeklyScheduleItem:
        return WeeklyScheduleItem(
            start=self.start,
            end=self.end,
            minutes=self.minutes,
            title=self.title,
            detail=self.detail,
            location=self.location,
            presence=self.presence,
            interruptibility=self.interruptibility,
        )


@dataclass(frozen=True)
class DayOverride:
    action: str
    entries: tuple[WeeklyScheduleItem, ...] = ()
    reason: str = ""


@dataclass(frozen=True)
class ResolvedDaySchedule:
    local_date: date
    weekday: int
    week_number: int | None
    status: str
    items: tuple[WeeklyScheduleItem, ...]
    holiday_label: str | None = None
    override_reason: str | None = None


def _statutory_holiday_label(
    day: date,
    annual_calendars: tuple[AnnualCalendar, ...] = (),
    *,
    holiday_enabled: bool = True,
    holiday_country: str = "CN",
) -> str | None:
    """Return statutory holiday label if ``day`` is a statutory holiday, else None.

    Ordinary weekends without an explicit holiday name are NOT treated as statutory
    holidays so weekend classes or shifts continue normally. Explicit makeup workdays
    in ``annual_calendars`` are treated as workdays without auto-remapping weekdays.
    """
    calendar = next((item for item in annual_calendars if item.year == day.year), None)
    if calendar is not None:
        configured = calendar.on(day)
        if configured.makeup_workday is not None:
            return None
        if configured.holiday is not None:
            return configured.holiday
    if holiday_enabled and holiday_country == "CN" and _chinese_calendar is not None:
        try:
            detail = _chinese_calendar.get_holiday_detail(day)
            if isinstance(detail, tuple) and len(detail) >= 2:
                is_hol, name = detail[0], detail[1]
                if is_hol and isinstance(name, str) and name.strip():
                    return name.strip()
        except (OSError, AttributeError, IndexError, NotImplementedError, TypeError, ValueError):
            pass
    return None


@dataclass(frozen=True)
class WeeklySchedule:
    term_start: date | None
    term_end: date | None
    skip_holidays: bool
    slots: tuple[tuple[str, TimeSlot], ...]
    entries: tuple[WeeklyScheduleEntry, ...]
    overrides: tuple[tuple[date, DayOverride], ...]

    def week_number_for(self, day: date) -> int | None:
        if self.term_start is None:
            return None
        term_monday = self.term_start - timedelta(days=self.term_start.weekday())
        return ((day - term_monday).days // 7) + 1

    def resolve_day(
        self,
        local_day: date,
        *,
        annual_calendars: tuple[AnnualCalendar, ...] = (),
        holiday_enabled: bool = True,
        holiday_country: str = "CN",
    ) -> ResolvedDaySchedule:
        if not isinstance(local_day, date):
            raise ValueError("local_day must be a date")
        weekday = local_day.isoweekday()
        week_number = self.week_number_for(local_day)

        override = next((item for item_day, item in self.overrides if item_day == local_day), None)
        if override is not None:
            if override.action == "cancel":
                return ResolvedDaySchedule(
                    local_date=local_day,
                    weekday=weekday,
                    week_number=week_number,
                    status="override_cancelled",
                    items=(),
                    override_reason=override.reason or None,
                )
            items = tuple(sorted(override.entries, key=lambda item: (item.start, item.end, item.title)))
            return ResolvedDaySchedule(
                local_date=local_day,
                weekday=weekday,
                week_number=week_number,
                status="override_replaced",
                items=items,
                override_reason=override.reason or None,
            )

        if (self.term_start is not None and local_day < self.term_start) or (
            self.term_end is not None and local_day > self.term_end
        ):
            return ResolvedDaySchedule(
                local_date=local_day,
                weekday=weekday,
                week_number=week_number,
                status="outside_term",
                items=(),
            )

        if self.skip_holidays:
            holiday_label = _statutory_holiday_label(
                local_day,
                annual_calendars,
                holiday_enabled=holiday_enabled,
                holiday_country=holiday_country,
            )
            if holiday_label is not None:
                return ResolvedDaySchedule(
                    local_date=local_day,
                    weekday=weekday,
                    week_number=week_number,
                    status="holiday_skipped",
                    items=(),
                    holiday_label=holiday_label,
                )

        matched: list[WeeklyScheduleItem] = []
        for entry in self.entries:
            if entry.weekday != weekday:
                continue
            if entry.weeks is not None:
                if week_number is None or not entry.weeks[0] <= week_number <= entry.weeks[1]:
                    continue
            if entry.parity == "odd" and (week_number is None or week_number % 2 != 1):
                continue
            if entry.parity == "even" and (week_number is None or week_number % 2 != 0):
                continue
            matched.append(entry.as_item())

        matched.sort(key=lambda item: (item.start, item.end, item.title))
        return ResolvedDaySchedule(
            local_date=local_day,
            weekday=weekday,
            week_number=week_number,
            status="active" if matched else "no_entries",
            items=tuple(matched),
        )


def _decode(payload: object) -> Mapping[str, object]:
    if isinstance(payload, Mapping):
        return payload
    if isinstance(payload, bytes):
        payload = payload.decode("utf-8")
    if type(payload) is str:
        value = json.loads(payload)
        if isinstance(value, Mapping):
            return value
    raise ValueError("weekly schedule must be a JSON object")


def _parse_date(value: object, field: str) -> date:
    if type(value) is not str:
        raise ValueError(field)
    try:
        parsed = date.fromisoformat(value)
    except ValueError as error:
        raise ValueError(field) from error
    if parsed.isoformat() != value:
        raise ValueError(field)
    return parsed


def _parse_hhmm(value: object, field: str) -> time:
    if type(value) is not str or len(value) != 5 or value[2] != ":":
        raise ValueError(field)
    hour_text, minute_text = value[:2], value[3:]
    if not (hour_text.isdigit() and minute_text.isdigit()):
        raise ValueError(field)
    hour, minute = int(hour_text), int(minute_text)
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError(field)
    return time(hour, minute)


def _minutes_between(start: time, end: time, field: str) -> int:
    start_total = start.hour * 60 + start.minute
    end_total = end.hour * 60 + end.minute
    if end_total <= start_total:
        raise ValueError(field)
    return end_total - start_total


def _parse_text(value: object, field: str, *, required: bool = False, max_len: int = 96) -> str:
    if value is None:
        if required:
            raise ValueError(field)
        return ""
    if type(value) is not str or any(ord(ch) < 32 and ch not in ("\n", "\t") for ch in value):
        raise ValueError(field)
    cleaned = " ".join(value.split())
    if required and not cleaned:
        raise ValueError(field)
    if len(cleaned) > max_len:
        raise ValueError(field)
    return cleaned


def _parse_slot_range(raw: Mapping[str, object], slots: Mapping[str, TimeSlot], prefix: str) -> tuple[time, time, int]:
    has_slot = "slot" in raw and raw["slot"] is not None
    has_explicit = ("start" in raw and raw["start"] is not None) or ("end" in raw and raw["end"] is not None)
    if has_slot == has_explicit:
        raise ValueError(f"{prefix}.time")
    if has_slot:
        slot_name = raw["slot"]
        if type(slot_name) is not str or slot_name not in slots:
            raise ValueError(f"{prefix}.slot")
        chosen = slots[slot_name]
        return chosen.start, chosen.end, chosen.minutes
    start = _parse_hhmm(raw.get("start"), f"{prefix}.start")
    end = _parse_hhmm(raw.get("end"), f"{prefix}.end")
    minutes = _minutes_between(start, end, f"{prefix}.range")
    return start, end, minutes


def _parse_interruptibility(raw: object, field: str) -> str:
    if raw is None:
        return INTERRUPTIBILITY_DEFAULT
    if type(raw) is not str:
        raise ValueError(field)
    cleaned = raw.strip().lower().replace("-", "_")
    if cleaned not in INTERRUPTIBILITIES:
        raise ValueError(field)
    return cleaned


def _items_overlap(a_start: time, a_end: time, b_start: time, b_end: time) -> bool:
    return a_start < b_end and b_start < a_end


def _entries_can_cooccur(first: WeeklyScheduleEntry, second: WeeklyScheduleEntry) -> bool:
    if first.weekday != second.weekday:
        return False
    if first.parity != "all" and second.parity != "all" and first.parity != second.parity:
        return False
    if first.weeks is not None and second.weeks is not None:
        if first.weeks[1] < second.weeks[0] or second.weeks[1] < first.weeks[0]:
            return False
    return True


def _parse_override_item(raw: object, slots: Mapping[str, TimeSlot]) -> WeeklyScheduleItem:
    if not isinstance(raw, Mapping):
        raise ValueError("override.entry")
    allowed = {"slot", "start", "end", "title", "detail", "location", "presence", "interruptibility"}
    if set(raw) - allowed:
        raise ValueError("override.entry.fields")
    start, end, minutes = _parse_slot_range(raw, slots, "override.entry")
    title = _parse_text(raw.get("title"), "override.entry.title", required=True, max_len=96)
    detail = _parse_text(raw.get("detail"), "override.entry.detail", max_len=512)
    location = _parse_text(raw.get("location"), "override.entry.location", max_len=128)
    presence = _parse_text(raw.get("presence"), "override.entry.presence", max_len=8)
    interruptibility = _parse_interruptibility(raw.get("interruptibility"), "override.entry.interruptibility")
    return WeeklyScheduleItem(start, end, minutes, title, detail, location, presence, interruptibility)


def parse_weekly_schedule(payload: object) -> WeeklySchedule:
    """Parse the versioned canonical weekly schedule shape; performs no network or file I/O."""
    raw = _decode(payload)
    allowed_top = {"schema", "term_start", "term_end", "skip_holidays", "slots", "entries", "overrides"}
    if set(raw) - allowed_top:
        raise ValueError("fields")
    if raw.get("schema") != SCHEMA:
        raise ValueError("schema")

    term_start = _parse_date(raw["term_start"], "term_start") if raw.get("term_start") is not None else None
    term_end = _parse_date(raw["term_end"], "term_end") if raw.get("term_end") is not None else None
    if term_start is not None and term_end is not None and term_end < term_start:
        raise ValueError("term_range")

    skip_holidays = raw.get("skip_holidays", True)
    if type(skip_holidays) is not bool:
        raise ValueError("skip_holidays")

    raw_slots = raw.get("slots", {})
    if not isinstance(raw_slots, Mapping) or len(raw_slots) > MAX_SLOTS:
        raise ValueError("slots")
    slots_map: dict[str, TimeSlot] = {}
    for key, spec in raw_slots.items():
        if type(key) is not str or not 1 <= len(key.strip()) <= 32 or key != key.strip():
            raise ValueError("slot.key")
        if not isinstance(spec, Mapping) or set(spec) != {"start", "end"}:
            raise ValueError("slot.spec")
        start = _parse_hhmm(spec.get("start"), "slot.start")
        end = _parse_hhmm(spec.get("end"), "slot.end")
        minutes = _minutes_between(start, end, "slot.range")
        slots_map[key] = TimeSlot(start, end, minutes)

    raw_entries = raw.get("entries", [])
    if not isinstance(raw_entries, list) or len(raw_entries) > MAX_ENTRIES:
        raise ValueError("entries")
    allowed_entry = {
        "weekday", "slot", "start", "end", "title", "detail",
        "location", "presence", "interruptibility", "parity", "weeks",
    }
    entries: list[WeeklyScheduleEntry] = []
    for item in raw_entries:
        if not isinstance(item, Mapping) or set(item) - allowed_entry:
            raise ValueError("entry")
        weekday = item.get("weekday")
        if type(weekday) is not int or isinstance(weekday, bool) or not 1 <= weekday <= 7:
            raise ValueError("entry.weekday")
        start, end, minutes = _parse_slot_range(item, slots_map, "entry")
        title = _parse_text(item.get("title"), "entry.title", required=True, max_len=96)
        detail = _parse_text(item.get("detail"), "entry.detail", max_len=512)
        location = _parse_text(item.get("location"), "entry.location", max_len=128)
        presence = _parse_text(item.get("presence"), "entry.presence", max_len=8)
        interruptibility = _parse_interruptibility(item.get("interruptibility"), "entry.interruptibility")
        parity = item.get("parity", "all")
        if type(parity) is not str or parity not in PARITIES:
            raise ValueError("entry.parity")
        raw_weeks = item.get("weeks")
        weeks: tuple[int, int] | None = None
        if raw_weeks is not None:
            if (not isinstance(raw_weeks, list) or len(raw_weeks) != 2
                    or any(type(w) is not int or isinstance(w, bool) for w in raw_weeks)
                    or not 1 <= raw_weeks[0] <= raw_weeks[1] <= 53):
                raise ValueError("entry.weeks")
            weeks = (raw_weeks[0], raw_weeks[1])
        if (parity != "all" or weeks is not None) and term_start is None:
            raise ValueError("entry.term_start_required")
        entry = WeeklyScheduleEntry(
            weekday=weekday,
            start=start,
            end=end,
            minutes=minutes,
            title=title,
            detail=detail,
            location=location,
            presence=presence,
            interruptibility=interruptibility,
            parity=parity,
            weeks=weeks,
        )
        for existing in entries:
            if _entries_can_cooccur(existing, entry) and _items_overlap(existing.start, existing.end, entry.start, entry.end):
                raise ValueError("entry.overlap")
        entries.append(entry)

    raw_overrides = raw.get("overrides", {})
    if not isinstance(raw_overrides, Mapping) or len(raw_overrides) > MAX_OVERRIDES:
        raise ValueError("overrides")
    overrides: list[tuple[date, DayOverride]] = []
    for day_key, spec in raw_overrides.items():
        override_day = _parse_date(day_key, "override.date")
        if not isinstance(spec, Mapping) or set(spec) - {"action", "entries", "reason"}:
            raise ValueError("override.spec")
        action = spec.get("action")
        if type(action) is not str or action not in OVERRIDE_ACTIONS:
            raise ValueError("override.action")
        reason = _parse_text(spec.get("reason"), "override.reason", max_len=128)
        if action == "cancel":
            if spec.get("entries") not in (None, []):
                raise ValueError("override.cancel_entries")
            overrides.append((override_day, DayOverride(action="cancel", entries=(), reason=reason)))
            continue
        raw_override_entries = spec.get("entries")
        if not isinstance(raw_override_entries, list) or len(raw_override_entries) > MAX_OVERRIDE_ENTRIES:
            raise ValueError("override.entries")
        override_items: list[WeeklyScheduleItem] = []
        for entry_spec in raw_override_entries:
            parsed_item = _parse_override_item(entry_spec, slots_map)
            for existing_item in override_items:
                if _items_overlap(existing_item.start, existing_item.end, parsed_item.start, parsed_item.end):
                    raise ValueError("override.entry.overlap")
            override_items.append(parsed_item)
        overrides.append((override_day, DayOverride(action="replace", entries=tuple(override_items), reason=reason)))

    return WeeklySchedule(
        term_start=term_start,
        term_end=term_end,
        skip_holidays=skip_holidays,
        slots=tuple(sorted(slots_map.items())),
        entries=tuple(entries),
        overrides=tuple(sorted(overrides, key=lambda pair: pair[0])),
    )
