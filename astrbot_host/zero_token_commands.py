"""Deterministic zero-LLM, zero-token slash commands for ``/陪伴`` and ``/陪伴群``.

High-frequency read inspections and quick toggles execute directly in Python
before debounce/LLM intake and reply via platform direct notices, burning ZERO
LLM tokens while leaving natural-language commands and non-matching subcommands
untouched.
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import inspect
import json
import logging
import threading
import time
from typing import Any

from companion_v2.conversation.group_llm_block import GroupLLMBlock, group_block_key, minutes_since
from companion_v2.execution.models import TaskError, digest
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import OperationRef, ScopeKind, VersionRef

from .binding import message_text
from .command_authority import is_core_subject
from .private_notice import send_private_notice, send_text_notice
from .recalls import authenticate_notice_route


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ZeroTokenCommand:
    root: str  # "private" (/陪伴) or "group" (/陪伴群)
    action: str  # status, schedule, outfit, memory, voice, help, group_status, group_toggle, group_help
    argument: str = ""
    raw_subcommand: str = ""


_PRIVATE_ALIASES: dict[str, str] = {
    "状态": "status",
    "status": "status",
    "日程": "schedule",
    "今日日程": "schedule",
    "查看日程": "schedule",
    "schedule": "schedule",
    "calendar": "schedule",
    "穿搭": "outfit",
    "今日穿搭": "outfit",
    "衣柜": "outfit",
    "outfit": "outfit",
    "wardrobe": "outfit",
    "记忆": "memory",
    "记忆状态": "memory",
    "memory": "memory",
    "语音": "voice",
    "语音状态": "voice",
    "voice": "voice",
    "帮助": "help",
    "help": "help",
    "?": "help",
    "？": "help",
}

_GROUP_ALIASES: dict[str, str] = {
    "状态": "group_status",
    "status": "group_status",
    "成员": "group_members",
    "群成员": "group_members",
    "members": "group_members",
    "people": "group_members",
    "开关": "group_toggle",
    "toggle": "group_toggle",
    "开启": "group_toggle_on",
    "启用": "group_toggle_on",
    "on": "group_toggle_on",
    "关闭": "group_toggle_off",
    "停用": "group_toggle_off",
    "off": "group_toggle_off",
    "帮助": "group_help",
    "help": "group_help",
    "?": "group_help",
    "？": "group_help",
}

_VOICE_TOGGLE_ON = frozenset({"开", "开启", "打开", "启用", "on", "true", "1"})
_VOICE_TOGGLE_OFF = frozenset({"关", "关闭", "停用", "关掉", "off", "false", "0"})
_VOICE_LANGUAGES = {
    "中文": "zh", "汉语": "zh", "普通话": "zh", "zh": "zh",
    "日语": "ja", "日文": "ja", "日本語": "ja", "ja": "ja",
    "英语": "en", "英文": "en", "en": "en",
}
_VOICE_LANGUAGE_LABELS = {"zh": "中文", "ja": "日语", "en": "英语"}

_INACTIVE_SCHEDULE_STATES = frozenset({"cancelled", "canceled", "retired", "deleted", "archived"})
_STATUS_TEXT_KEYS = ("description", "label", "summary", "text", "feeling", "status", "phrase")

_PRIVATE_HELP_TEXT = (
    "【陪伴零 Token 快捷指令】\n"
    "• /陪伴 状态 — 查看角色精力、心情、饥饿、睡眠与当前位置\n"
    "• /陪伴 日程 — 查看当前有效日程与约定安排\n"
    "• /陪伴 穿搭 — 查看今日穿搭记录与衣柜概况\n"
    "• /陪伴 记忆 [关键词] — 查看活跃记忆条数与近期/匹配记忆\n"
    "• /陪伴 语音 [开启|关闭|中文|日语|英语] — 查看或快捷切换本窗口语音与语种\n"
    "• /陪伴 帮助 — 显示本帮助\n"
    "提示：以上斜杠指令直接由程序执行（0 LLM Token）；自然语言聊天与其他功能指令照常生效。"
)

_GROUP_HELP_TEXT = (
    "【陪伴群零 Token 快捷指令】\n"
    "• /陪伴群 状态 — 查看本群陪伴回复开关、语音状态与群记忆概况\n"
    "• /陪伴群 成员 [关键词|管理|熟人|禁言] — 查看本群成员概览、管理、熟人、禁言或搜索群友\n"
    "• /陪伴群 开关 [开启|关闭] — 切换本群陪伴回复（仅安装管理员可用）\n"
    "• /陪伴群 帮助 — 显示本帮助\n"
    "提示：以上斜杠指令直接由程序执行（0 LLM Token）；正常 @ 聊天照常生效。"
)


class GroupCommandRateLimiter:
    """Bounded per-(group, member) cooldown and per-group token bucket limiter.

    Prevents ordinary group members from triggering reply spam via repeated
    zero-token commands while keeping memory strictly bounded.
    """

    def __init__(
        self,
        *,
        member_cooldown_seconds: float = 10.0,
        group_capacity: float = 3.0,
        group_window_seconds: float = 30.0,
        max_entries: int = 2048,
    ) -> None:
        self.member_cooldown_seconds = max(0.0, float(member_cooldown_seconds))
        self.group_capacity = max(1.0, float(group_capacity))
        self.group_window_seconds = max(1.0, float(group_window_seconds))
        self.max_entries = max(64, int(max_entries))
        self._lock = threading.Lock()
        self._member_last: OrderedDict[tuple[str, str], float] = OrderedDict()
        self._group_buckets: OrderedDict[str, tuple[float, float]] = OrderedDict()

    def _prune(self, mapping: OrderedDict) -> None:
        while len(mapping) > self.max_entries:
            mapping.popitem(last=False)

    def allow(self, group_id: str, sender_id: str, now_ts: float) -> bool:
        """Consume one token for ``(group_id, sender_id)`` or return ``False``."""
        gid = str(group_id or "")
        uid = str(sender_id or "")
        member_key = (gid, uid)
        refill_rate = self.group_capacity / self.group_window_seconds

        with self._lock:
            last_seen = self._member_last.get(member_key)
            if last_seen is not None and (now_ts - last_seen) < self.member_cooldown_seconds:
                return False

            tokens, last_refill = self._group_buckets.get(gid, (self.group_capacity, now_ts))
            elapsed = max(0.0, now_ts - last_refill)
            tokens = min(self.group_capacity, tokens + elapsed * refill_rate)
            if tokens < 1.0:
                self._group_buckets[gid] = (tokens, now_ts)
                self._group_buckets.move_to_end(gid)
                self._prune(self._group_buckets)
                return False

            self._group_buckets[gid] = (tokens - 1.0, now_ts)
            self._group_buckets.move_to_end(gid)
            self._prune(self._group_buckets)

            self._member_last[member_key] = now_ts
            self._member_last.move_to_end(member_key)
            self._prune(self._member_last)
            return True


def _rate_limiter_for(controller: Any) -> GroupCommandRateLimiter:
    existing = getattr(controller, "_zero_token_group_limiter", None)
    if isinstance(existing, GroupCommandRateLimiter):
        return existing
    limiter = GroupCommandRateLimiter()
    try:
        setattr(controller, "_zero_token_group_limiter", limiter)
    except AttributeError:
        pass
    return limiter


def _current_timestamp(controller: Any) -> float:
    now_fn = getattr(controller, "now", None)
    if callable(now_fn):
        try:
            current = now_fn()
            if isinstance(current, datetime):
                if current.tzinfo is None:
                    current = current.replace(tzinfo=timezone.utc)
                return current.timestamp()
        except Exception:
            pass
    return time.monotonic()


def _resolve_now(application: Any) -> datetime:
    now_fn = getattr(application, "now", None)
    if callable(now_fn):
        try:
            current = now_fn()
            if isinstance(current, datetime):
                if current.tzinfo is None:
                    return current.replace(tzinfo=timezone.utc)
                return current
        except Exception:
            pass
    return datetime.now(timezone.utc)


def _parse_iso_datetime(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    try:
        dt = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _match_subcommand(tail: str, aliases: dict[str, str]) -> tuple[str | None, str, str]:
    cleaned = tail.strip()
    if not cleaned:
        return None, "", ""
    folded = cleaned.casefold()
    for alias in sorted(aliases, key=len, reverse=True):
        key = alias.casefold()
        if folded == key:
            return aliases[alias], "", alias
        if folded.startswith(key + " "):
            return aliases[alias], cleaned[len(alias):].strip(), alias
    return None, "", ""


def parse_zero_token_command(text: object) -> ZeroTokenCommand | None:
    """Parse explicit slash-prefixed ``/陪伴 ...`` and ``/陪伴群 ...`` commands.

    Non-slash messages (natural language) and unrecognized subcommands always
    return ``None`` so normal chat and legacy functional commands remain intact.
    """
    if type(text) is not str:
        return None
    stripped = text.strip()
    if not stripped or stripped[0] not in ("/", "／"):
        return None
    body = stripped[1:].strip()
    if not body:
        return None

    parts = body.split(maxsplit=1)
    head = parts[0]
    tail = parts[1].strip() if len(parts) > 1 else ""

    if head == "陪伴群":
        action, arg, sub = _match_subcommand(tail, _GROUP_ALIASES)
        if action:
            return ZeroTokenCommand("group", action, arg, sub)
        return None
    if head.startswith("陪伴群") and len(head) > len("陪伴群"):
        combined = (head[len("陪伴群"):] + (" " + tail if tail else "")).strip()
        action, arg, sub = _match_subcommand(combined, _GROUP_ALIASES)
        if action:
            return ZeroTokenCommand("group", action, arg, sub)
        return None

    if head == "陪伴":
        action, arg, sub = _match_subcommand(tail, _PRIVATE_ALIASES)
        if action:
            return ZeroTokenCommand("private", action, arg, sub)
        return None
    if head.startswith("陪伴") and len(head) > len("陪伴"):
        combined = (head[len("陪伴"):] + (" " + tail if tail else "")).strip()
        action, arg, sub = _match_subcommand(combined, _PRIVATE_ALIASES)
        if action:
            return ZeroTokenCommand("private", action, arg, sub)
        return None

    return None


def _is_group_core_admin(session: Any, route: Any, target: Any, *, at: Any) -> bool:
    """Resolve authenticated sender in a group and require installation core admin."""
    checker = getattr(session, "is_core_sender", None)
    if callable(checker):
        try:
            return bool(checker(route, target, at=at))
        except Exception:
            pass
    try:
        from companion_v2.identity_policy.models import AuthenticatedHostPrincipal
        from .multi_authority import HOST_ID

        principal = AuthenticatedHostPrincipal(
            session.runtime.installation_id,
            HOST_ID,
            route.platform_id,
            route.sender,
            target.bot_id,
            route.login,
        )
        resolved = session.authority.identities.resolve_authenticated(principal, observed_at=at)
        if not resolved.is_success:
            return False
        return is_core_subject(session.runtime, resolved.unwrap().subject)
    except Exception:
        return False


def _format_mapping_value(val: Mapping[str, Any], default: str) -> str:
    """Extract clean human-readable text from a structured state value without leaking JSON."""
    for field in _STATUS_TEXT_KEYS:
        candidate = val.get(field)
        if isinstance(candidate, str) and candidate.strip():
            return candidate.strip()

    # Fallback: format only clean scalar descriptions, never raw truncated JSON.
    parts: list[str] = []
    for key, item in val.items():
        if not isinstance(key, str) or key.startswith("_"):
            continue
        if isinstance(item, str) and item.strip():
            parts.append(item.strip())
        elif isinstance(item, (int, float)) and not isinstance(item, bool):
            parts.append(f"{key}:{item}")
        if len(parts) >= 3:
            break
    return " · ".join(parts)[:120] if parts else default


def _format_private_status(application: Any, context: Any) -> str:
    role_state = getattr(application, "role_state", None)
    values: dict[str, Any] = {}
    updated_at = ""
    if role_state is not None and callable(getattr(role_state, "read", None)):
        try:
            current = role_state.read(context)
            if isinstance(current, Mapping):
                if current.get("state") == "disabled":
                    return "【角色状态】\n当前角色后台状态维护处于关闭状态（可在陪伴小屋 → 状态与日程开启）。"
                raw_values = current.get("values")
                values = dict(raw_values) if isinstance(raw_values, Mapping) else {}
                updated_at = str(current.get("updated_at") or current.get("observed_at") or "")
            elif hasattr(current, "values") and isinstance(current.values, Mapping):
                values = dict(current.values)
                updated_at = str(getattr(current, "updated_at", "") or getattr(current, "observed_at", "") or "")
        except Exception:
            values = {}

    if not values:
        return "【角色状态】\n当前暂无已记录的角色状态快照（可在陪伴小屋 → 状态与日程开启后台状态维护）。"

    def _pick(key: str, default: str = "未记录") -> str:
        val = values.get(key)
        if val is None or val == "":
            return default
        if isinstance(val, Mapping):
            return _format_mapping_value(val, default)
        return str(val).strip() or default

    lines = [
        "【角色当前状态】（零 Token 即时读取）",
        f"• 精力：{_pick('energy')}",
        f"• 心情：{_pick('mood')}",
        f"• 饥饿：{_pick('hunger')} | 健康：{_pick('health')}",
        f"• 睡眠：{_pick('sleep')} | 忙碌：{_pick('busy')}",
        f"• 位置：{_pick('location')}",
    ]
    if updated_at:
        lines.append(f"• 更新时间：{updated_at[:19]}")
    return "\n".join(lines)


def _schedule_sort_key(item: Mapping[str, Any]) -> tuple[int, str]:
    schedule = item.get("schedule")
    if isinstance(schedule, Mapping):
        exceptions = schedule.get("exceptions") if isinstance(schedule.get("exceptions"), Mapping) else item.get("exceptions")
        if isinstance(exceptions, Mapping) and exceptions.get("0"):
            return (0, str(exceptions["0"]))
        anchor = schedule.get("anchor")
        if isinstance(anchor, str) and anchor.strip():
            return (0, anchor.strip())
    for key in ("start", "starts_at", "scheduled_at", "at"):
        val = item.get(key)
        if isinstance(val, str) and val.strip():
            return (0, val.strip())
    return (1, str(item.get("title") or ""))


def _is_schedule_active(item: Mapping[str, Any], now: datetime) -> bool:
    state_name = str(item.get("state") or "").strip().lower()
    if state_name in _INACTIVE_SCHEDULE_STATES:
        return False

    schedule = item.get("schedule")
    if isinstance(schedule, Mapping):
        frequency = str(schedule.get("frequency") or "once").strip().lower()
        duration_raw = schedule.get("duration_minutes")
        duration = timedelta(minutes=max(0, int(duration_raw))) if isinstance(duration_raw, (int, float)) and not isinstance(duration_raw, bool) else timedelta(0)

        until_dt = _parse_iso_datetime(schedule.get("until") or item.get("until"))
        if until_dt is not None and until_dt < now:
            return False

        if frequency == "once":
            candidates: list[datetime] = []
            anchor_dt = _parse_iso_datetime(schedule.get("anchor"))
            if anchor_dt is not None:
                candidates.append(anchor_dt)
            exceptions = item.get("exceptions")
            if isinstance(exceptions, Mapping):
                for val in exceptions.values():
                    exc_dt = _parse_iso_datetime(val)
                    if exc_dt is not None:
                        candidates.append(exc_dt)
            if candidates:
                return any((dt + duration) >= now for dt in candidates)
        return True

    # Flat schedule fallback (e.g. simplified entries with end/ends_at/scheduled_at)
    end_dt = _parse_iso_datetime(item.get("ends_at") or item.get("end"))
    if end_dt is not None:
        return end_dt >= now
    start_dt = _parse_iso_datetime(item.get("scheduled_at") or item.get("starts_at") or item.get("start"))
    if start_dt is not None:
        duration_raw = item.get("duration_minutes")
        duration = timedelta(minutes=max(0, int(duration_raw))) if isinstance(duration_raw, (int, float)) and not isinstance(duration_raw, bool) else timedelta(0)
        return (start_dt + duration) >= now
    return True


def _call_calendar_reader(reader: Any, context: Any, *, active_since: datetime) -> Any:
    try:
        sig = inspect.signature(reader)
        if "active_since" in sig.parameters:
            return reader(context, active_since=active_since)
    except (TypeError, ValueError):
        pass
    try:
        return reader(context)
    except TypeError:
        return reader()


def _format_private_schedule(application: Any, context: Any) -> str:
    calendar = getattr(application, "calendar", None)
    now = _resolve_now(application)
    raw_items: list[dict[str, Any]] = []
    if calendar is not None:
        records = getattr(calendar, "records", None)
        for reader_name in ("list_active", "list_for_context", "list"):
            reader = getattr(records, reader_name, None) or getattr(calendar, reader_name, None)
            if callable(reader):
                try:
                    raw = _call_calendar_reader(reader, context, active_since=now)
                    if isinstance(raw, (list, tuple)):
                        raw_items = [dict(x) for x in raw if isinstance(x, Mapping)]
                        break
                except Exception:
                    pass

    items = [item for item in raw_items if _is_schedule_active(item, now)]
    items.sort(key=_schedule_sort_key)

    if not items:
        return "【今日日程】\n当前没有已登记的有效日程或约定。"
    kind_labels = {"role_plan": "角色安排", "commitment": "共同约定", "user_report": "用户自述"}
    lines = [f"【有效日程一览】（共 {len(items)} 项，零 Token 即时读取）"]
    for item in items[:8]:
        title = str(item.get("title") or "未命名事项").strip()
        kind = kind_labels.get(str(item.get("kind") or ""), "日程")
        presence = str(item.get("presence") or "").strip()
        suffix = f" · 状态「{presence}」" if presence else ""
        lines.append(f"• [{kind}] {title}{suffix}")
    if len(items) > 8:
        lines.append(f"… 其余 {len(items) - 8} 项可在陪伴小屋 → 状态与日程查看。")
    return "\n".join(lines)


def _format_private_outfit(application: Any, context: Any) -> str:
    from companion_v2.references.daily_outfit import list_daily_outfit_records
    from companion_v2.references.models import ReferenceState
    from companion_v2.references.service import owner_key as reference_owner_key

    runtime = getattr(application, "runtime", None)
    try:
        owner = reference_owner_key(context)
    except Exception:
        owner = ""

    wardrobe_items: list[Any] = []
    references = getattr(application, "references", None)
    assets = getattr(references, "assets", None) if references is not None else None
    if owner and assets is not None and callable(getattr(assets, "list_items", None)):
        try:
            wardrobe_items = list(assets.list_items(owner, state=ReferenceState.ACTIVE))
        except Exception:
            wardrobe_items = []
    elif references is not None and callable(getattr(references, "list_items", None)):
        try:
            wardrobe_items = list(references.list_items(context, allow_disabled=True))
        except Exception:
            wardrobe_items = []
    elif owner and runtime is not None and callable(getattr(runtime, "read_all", None)):
        try:
            wardrobe_items = list(
                runtime.read_all(
                    """SELECT name FROM wardrobe_items
                       WHERE owner_key = ? AND state = 'active'
                       ORDER BY updated_at DESC, item_id DESC""",
                    (owner,),
                )
            )
        except Exception:
            wardrobe_items = []

    wardrobe_count = len(wardrobe_items)
    wardrobe_names: list[str] = []
    for item in wardrobe_items[:5]:
        if isinstance(item, Mapping):
            name = str(item.get("name") or item.get("label") or "").strip()
        elif hasattr(item, "keys"):
            name = str(item["name"] or "").strip()
        else:
            name = str(getattr(item, "name", "") or "").strip()
        if name:
            wardrobe_names.append(name)

    outfit_records: list[dict[str, Any]] = []
    if runtime is not None and owner:
        try:
            outfit_records = list_daily_outfit_records(runtime, owner)
        except Exception:
            outfit_records = []

    lines = ["【今日穿搭与衣柜】（零 Token 即时读取）"]
    if outfit_records:
        latest = outfit_records[0]
        day = str(latest.get("local_date") or latest.get("date") or "最近")
        desc = str(
            latest.get("summary")
            or latest.get("outfit_text")
            or latest.get("garment")
            or ""
        ).strip()
        if not desc:
            details: list[str] = []
            weather = latest.get("weather")
            if isinstance(weather, Mapping):
                w_text = str(weather.get("summary") or weather.get("condition") or weather.get("text") or "").strip()
                if w_text:
                    details.append(f"天气：{w_text}")
            activities = latest.get("activities")
            if isinstance(activities, (list, tuple)):
                act_list = [str(a).strip() for a in activities[:3] if str(a).strip()]
                if act_list:
                    details.append("安排：" + "、".join(act_list))
            desc = "已生成每日穿搭图" + (f"（{' · '.join(details)}）" if details else "")
        lines.append(f"• 最近穿搭（{day}）：{desc[:80]}")
    else:
        lines.append("• 今日穿搭：尚未生成今日穿搭记录")
    if wardrobe_count:
        preview = "、".join(wardrobe_names)
        lines.append(f"• 衣柜服装：共 {wardrobe_count} 件" + (f"（含 {preview}）" if preview else ""))
    else:
        lines.append("• 衣柜服装：当前为空（可在陪伴小屋 → 外观与衣柜添加）")
    return "\n".join(lines)


def _extract_memory_display(record: Mapping[str, Any]) -> tuple[str, str, str]:
    """Unpack ``record['proposal']`` (production schema) with top-level fallback."""
    proposal = record.get("proposal")
    payload: Mapping[str, Any] = proposal if isinstance(proposal, Mapping) else record
    rep = str(payload.get("representation") or record.get("representation") or "").strip()
    pred = str(payload.get("predicate") or record.get("predicate") or "").strip()
    obj = str(payload.get("object") or record.get("object") or "").strip()
    display = rep or (f"{pred}：{obj}" if (pred and obj) else (pred or obj))
    return display, pred, obj


def _is_record_archived(record: Mapping[str, Any]) -> bool:
    if record.get("forgotten") is True:
        return True
    archive = record.get("archive")
    return isinstance(archive, Mapping) and str(archive.get("state") or "").strip().lower() == "archived"


def _format_private_memory(application: Any, context: Any, query: str = "") -> str:
    from companion_v2.memory.models import owner_key as memory_owner_key

    runtime = getattr(application, "runtime", None)
    try:
        owner = memory_owner_key(context)
    except Exception:
        return "【私聊记忆概览】\n当前会话缺少有效私聊关系上下文，无法读取记忆。"

    active_count = 0
    inactive_count = 0
    snippets: list[str] = []

    if runtime is not None and callable(getattr(runtime, "read_all", None)):
        try:
            count_rows = runtime.read_all(
                "SELECT state, COUNT(*) AS cnt FROM memory_atoms WHERE owner_key = ? GROUP BY state",
                (owner,),
            )
            for row in count_rows:
                state_name = str(row["state"] or "")
                cnt = int(row["cnt"] or 0)
                if state_name == "active":
                    active_count += cnt
                else:
                    inactive_count += cnt
        except Exception:
            pass

        try:
            atom_rows = runtime.read_all(
                """SELECT atom_id, record_json FROM memory_atoms
                   WHERE owner_key = ? AND state = 'active'
                   ORDER BY updated_at DESC, atom_id DESC
                   LIMIT 80""",
                (owner,),
            )
            needle = query.strip().casefold()
            for row in atom_rows:
                raw_json = row["record_json"]
                try:
                    record = json.loads(raw_json) if isinstance(raw_json, str) else {}
                except ValueError:
                    record = {}
                if not isinstance(record, Mapping) or _is_record_archived(record):
                    continue
                display, pred, obj = _extract_memory_display(record)
                if not display:
                    continue
                if needle:
                    haystack = f"{display} {pred} {obj}".casefold()
                    if needle not in haystack:
                        continue
                snippets.append(display[:80])
                if len(snippets) >= 5:
                    break
        except Exception:
            pass

    lines = [
        f"【私聊记忆概览】（活跃 {active_count} 条，已归档 {inactive_count} 条，零 Token 即时读取）",
    ]
    if query.strip():
        lines.append(f"• 关键词筛选：「{query.strip()}」")
    if snippets:
        for item in snippets[:5]:
            lines.append(f"• {item}")
    else:
        lines.append("• 暂无可展示的匹配记忆条目。")
    return "\n".join(lines)


def _handle_private_voice(application: Any, context: Any, argument: str) -> str:
    from companion_v2.conversation.reply_settings import GROUP, OWNER, target_for

    configuration = getattr(application, "configuration", None)
    if configuration is None:
        return "【语音状态】\n配置服务当前不可用。"
    target = target_for(context)
    now = _resolve_now(application)
    read = configuration.read(context.actor, target=target, group_id=GROUP, observed_at=now)
    if getattr(read, "failure", None) is not None:
        return f"未执行：读取语音设置失败（{read.failure.code}）。"
    snapshot = read.unwrap()
    values = snapshot.values
    enabled = bool(values.get(GROUP + ".voice_enabled", False))
    lang = str(values.get(GROUP + ".voice_language") or "zh")
    lang_label = _VOICE_LANGUAGE_LABELS.get(lang, lang)
    trigger_mode = str(values.get(GROUP + ".voice_trigger_mode") or "default")

    arg = " ".join((argument or "").split()).casefold()
    if not arg:
        return (
            "【当前窗口语音状态】（零 Token 即时读取）\n"
            f"• 语音回复：{'已开启' if enabled else '已关闭'}\n"
            f"• 当前语种：{lang_label}（{lang}）\n"
            f"• 触发策略：{trigger_mode}\n"
            "快捷操作：发送 /陪伴 语音 开启、/陪伴 语音 关闭 或 /陪伴 语音 日语。"
        )

    changes: dict[str, Any] = {}
    action_label = ""
    if arg in _VOICE_TOGGLE_ON:
        if enabled:
            return f"未更改：当前窗口语音回复已经是开启状态（语种：{lang_label}）。"
        changes[GROUP + ".voice_enabled"] = True
        action_label = "已开启当前窗口语音回复"
    elif arg in _VOICE_TOGGLE_OFF:
        if not enabled:
            return "未更改：当前窗口语音回复已经是关闭状态。"
        changes[GROUP + ".voice_enabled"] = False
        action_label = "已关闭当前窗口语音回复"
    elif arg in _VOICE_LANGUAGES:
        next_lang = _VOICE_LANGUAGES[arg]
        next_label = _VOICE_LANGUAGE_LABELS[next_lang]
        if next_lang == lang:
            return f"未更改：当前窗口语音语种已经是{next_label}。"
        changes[GROUP + ".voice_language"] = next_lang
        action_label = f"已将当前窗口语音语种切换为{next_label}"
    else:
        return "未执行：参数可选 开启、关闭、中文、日语、英语，例如「/陪伴 语音 开启」。"

    identifier = "zero-token-voice-" + digest([context.key, arg, snapshot.edit_token])
    operation = OperationRef(identifier, OWNER, target.authorization_scope, VersionRef(identifier, 1), identifier)
    receipt = configuration.patch(
        context.actor,
        target=target,
        group_id=GROUP,
        operation=operation,
        expected_edit_token=snapshot.edit_token,
        changes=changes,
        observed_at=now,
    )
    if getattr(receipt, "failure", None) is not None:
        return f"未执行：保存语音设置失败（{receipt.failure.code}）。"
    return f"【语音设置】{action_label}（零 Token 即时生效）。"


def _count_group_slang(session: Any, target: Any, context: Any = None) -> int | None:
    """Count real group-scoped slang entries from ``application.semantics.store`` if available."""
    application = getattr(session, "application", None)
    semantics = getattr(application, "semantics", None) if application is not None else None
    store = getattr(semantics, "store", None) if semantics is not None else None
    if store is None or not callable(getattr(store, "list", None)):
        return None
    owner = ""
    owner_fn = getattr(semantics, "owner", None)
    if context is not None and callable(owner_fn):
        try:
            owner = str(owner_fn(context) or "")
        except Exception:
            owner = ""
    if not owner:
        return None
    try:
        total = 0
        after = ""
        while total < 500:
            page = store.list(owner, "slang", after=after)
            if not page:
                break
            total += len(page)
            if len(page) < 50:
                break
            last_id = page[-1].get("id") if isinstance(page[-1], Mapping) else getattr(page[-1], "id", "")
            if not last_id or last_id == after:
                break
            after = str(last_id)
        return total
    except Exception:
        return None


def _format_group_status(session: Any, target: Any, block_status: Mapping | None, *, context: Any = None) -> str:
    gid = getattr(target, "group_id", "") or "未知群聊"
    if block_status is None:
        llm_line = "正常运行（未封锁）"
    else:
        llm_line = (
            f"已暂停（开始于 {str(block_status.get('started_at') or '')[:19]}，"
            f"操作者 {block_status.get('operator') or '管理员'}）"
        )

    lines = [
        f"【陪伴群状态】（群 {gid} · 零 Token 即时读取）",
        f"• 陪伴回复开关：{llm_line}",
    ]
    slang_count = _count_group_slang(session, target, context=context)
    if slang_count is not None:
        lines.append(f"• 群黑话词条数：{slang_count}")
    lines.append("管理员可发送 /陪伴群 开关 [开启|关闭] 随时切换。")
    return "\n".join(lines)


async def _resolve_private_context(controller: Any, session: Any, event: Any, target: Any, route: Any) -> Any:
    """Resolve authenticated private ``TaskContext`` on both multi-host and single-host controllers."""
    prepare = getattr(controller, "prepare_core_reply_context", None)
    if callable(prepare):
        plan = await prepare(event, target)
        if plan is None or getattr(plan, "failure", None) is not None:
            return None
        context = plan.unwrap().context
        if context.scope.kind is not ScopeKind.PRIVATE:
            return None
        return context

    # Single-host fallback (AstrBotStagingController): validate pinned private profile target
    # against the already authenticated notice route so commands never leak to the main LLM.
    application = getattr(session, "application", None)
    app_state = getattr(application, "state", "running")
    if app_state != "running":
        return None
    profile = getattr(session, "profile", None)
    pinned_ctx = getattr(profile, "target", None)
    scope = getattr(pinned_ctx, "scope", None)
    if pinned_ctx is None or scope is None or getattr(scope, "kind", None) is not ScopeKind.PRIVATE:
        return None
    if (
        str(getattr(scope, "platform", "")) != str(getattr(route, "platform_id", ""))
        or str(getattr(scope, "account_id", "")) != str(getattr(route, "login", ""))
        or str(getattr(scope, "native_scope_id", "")) != str(getattr(route, "peer", ""))
    ):
        return None
    route_bot = str(getattr(route, "bot_id", "") or "")
    scope_bot = str(getattr(scope, "bot_id", "") or "")
    if route_bot and scope_bot and route_bot != scope_bot:
        return None
    return pinned_ctx


def _execute_private_action_sync(application: Any, context: Any, command: ZeroTokenCommand) -> str | None:
    if command.action == "status":
        return _format_private_status(application, context)
    if command.action == "schedule":
        return _format_private_schedule(application, context)
    if command.action == "outfit":
        return _format_private_outfit(application, context)
    if command.action == "memory":
        return _format_private_memory(application, context, command.argument)
    if command.action == "voice":
        return _handle_private_voice(application, context, command.argument)
    return None


def _execute_group_toggle_sync(
    block: GroupLLMBlock,
    key: str,
    command: ZeroTokenCommand,
    *,
    operator: str,
    at: Any,
) -> str:
    arg = command.argument.strip().casefold()
    current = block.status(key)
    if command.action == "group_toggle_on" or arg in _VOICE_TOGGLE_ON:
        desired_enabled = True
    elif command.action == "group_toggle_off" or arg in _VOICE_TOGGLE_OFF:
        desired_enabled = False
    elif not arg:
        desired_enabled = current is not None  # flip current state
    else:
        desired_enabled = None

    if desired_enabled is None:
        return "未执行：请使用 /陪伴群 开关 开启、/陪伴群 开关 关闭，或直接 /陪伴群 开关 切换。"
    if desired_enabled:
        released = block.release(key, operator=operator)
        if released is None:
            return "本群陪伴回复本来就是开启状态，无需重复操作。"
        elapsed = minutes_since(released.get("started_at"), at)
        span = f"（暂停持续 {elapsed} 分钟）" if elapsed is not None else ""
        return f"已开启本群陪伴回复{span}。"
    val = block.block(key, operator=operator)
    if val.get("replayed"):
        return "本群陪伴回复已处于暂停状态，本次未重复修改。"
    return "已关闭本群陪伴回复（管理员发送 /陪伴群 开关 开启 即可恢复）。"


async def receive_zero_token_command(
    controller: Any,
    event: Any,
    *,
    channel: str,
    target: Any = None,
) -> Outcome | None:
    """Intercept and execute deterministic zero-token ``/陪伴`` & ``/陪伴群`` commands.

    Returns ``None`` when the message is not one of the zero-token slash commands
    so normal chat and existing handlers proceed untouched.
    """
    command = parse_zero_token_command(message_text(event))
    if command is None:
        return None

    session = getattr(controller, "session", None)
    if session is None or getattr(session, "runtime", None) is None:
        return None

    # Channel isolation checks (prevent private data leakage in groups and vice versa)
    if command.root == "private" and channel != "private":
        route = authenticate_notice_route(controller, event, ScopeKind.GROUP, expected_post="message")
        if route is None:
            return None
        group_target = target
        if group_target is None and hasattr(getattr(controller, "settings", None), "group_target"):
            group_target = controller.settings.group_target(route.platform_id, route.login, route.peer)
        if group_target is not None:
            block = GroupLLMBlock(session.runtime, now=controller.now)
            key = group_block_key(
                platform_id=group_target.platform_id,
                account_id=group_target.account_id,
                bot_id=group_target.bot_id,
                group_id=group_target.group_id,
            )
            blocked = await asyncio.to_thread(block.status, key)
            if blocked is not None:
                return Outcome.success({
                    "handled": True, "zero_token": True,
                    "action": "channel_mismatch_silenced", "suppressed": True, "text": "",
                })
        limiter = _rate_limiter_for(controller)
        if not limiter.allow(route.peer, route.sender, _current_timestamp(controller)):
            return Outcome.success({
                "handled": True, "zero_token": True,
                "action": "rate_limited", "suppressed": True, "text": "",
            })
        text = "未执行：/陪伴 指令仅在私聊窗口可用，群聊请使用 /陪伴群 帮助。"
        receipt = await send_text_notice(controller, route, text=text)
        if receipt.get("state") != "delivered":
            return Outcome.failed("zero_token_reply_not_sent", "reply could not be delivered")
        return Outcome.success({"handled": True, "zero_token": True, "action": "channel_mismatch", "text": text})

    if command.root == "group" and channel != "group":
        route = authenticate_notice_route(controller, event, ScopeKind.PRIVATE, expected_post="message")
        if route is None:
            return None
        text = "未执行：/陪伴群 指令仅在群聊窗口可用，私聊请使用 /陪伴 帮助。"
        receipt = await send_private_notice(controller, event, text=text, route=route)
        if receipt.get("state") != "delivered":
            return Outcome.failed("zero_token_reply_not_sent", "reply could not be delivered")
        return Outcome.success({"handled": True, "zero_token": True, "action": "channel_mismatch", "text": text})

    # --- Group zero-token commands ---
    if command.root == "group":
        route = authenticate_notice_route(controller, event, ScopeKind.GROUP, expected_post="message")
        if route is None:
            return None
        if target is None and hasattr(getattr(controller, "settings", None), "group_target"):
            target = controller.settings.group_target(route.platform_id, route.login, route.peer)
        if target is None or getattr(target, "ephemeral", False) or getattr(target, "group_id", None) != route.peer:
            return None

        key = group_block_key(
            platform_id=target.platform_id,
            account_id=target.account_id,
            bot_id=target.bot_id,
            group_id=target.group_id,
        )
        block = GroupLLMBlock(session.runtime, now=controller.now)
        at = controller.now()

        is_admin = await asyncio.to_thread(_is_group_core_admin, session, route, target, at=at)
        block_status = await asyncio.to_thread(block.status, key)

        if not is_admin:
            # While the group is paused by an admin, silence non-admin command probes
            # so ordinary members cannot spam group announcements during a pause.
            if block_status is not None:
                return Outcome.success({
                    "handled": True, "zero_token": True,
                    "action": "group_paused_silenced", "suppressed": True, "text": "",
                })
            limiter = _rate_limiter_for(controller)
            if not limiter.allow(target.group_id, route.sender, _current_timestamp(controller)):
                return Outcome.success({
                    "handled": True, "zero_token": True,
                    "action": "rate_limited", "suppressed": True, "text": "",
                })

        if command.action == "group_help":
            text = _GROUP_HELP_TEXT
        elif command.action == "group_members":
            from .group_roster import format_group_members_command
            text = await format_group_members_command(controller, event, target, command.argument)
        elif command.action == "group_status":
            group_context = None
            prepare = getattr(controller, "prepare_core_reply_context", None)
            if callable(prepare):
                try:
                    plan = await prepare(event, target)
                    if plan is not None and getattr(plan, "is_success", False):
                        group_context = plan.unwrap().context
                except Exception:
                    group_context = None
            text = await asyncio.to_thread(
                _format_group_status, session, target, block_status, context=group_context,
            )
        else:
            # group_toggle / group_toggle_on / group_toggle_off — requires core admin!
            if not is_admin:
                text = "未执行：只有安装管理员可以切换本群陪伴开关。"
            else:
                text = await asyncio.to_thread(
                    _execute_group_toggle_sync, block, key, command, operator=route.sender, at=at,
                )

        receipt = await send_text_notice(controller, route, text=text)
        if receipt.get("state") != "delivered":
            return Outcome.failed("zero_token_reply_not_sent", "group zero-token reply could not be delivered")
        return Outcome.success({"handled": True, "zero_token": True, "action": command.action, "text": text})

    # --- Private zero-token commands ---
    route = authenticate_notice_route(controller, event, ScopeKind.PRIVATE, expected_post="message")
    if route is None:
        return None

    if command.action == "help":
        text = _PRIVATE_HELP_TEXT
    else:
        try:
            context = await _resolve_private_context(controller, session, event, target, route)
            if context is None:
                return None
            application = session.application
            result_text = await asyncio.to_thread(_execute_private_action_sync, application, context, command)
            if result_text is None:
                return None
            text = result_text
        except TaskError as error:
            text = f"未执行：指令处理失败（{error.code}）。"
        except Exception as error:  # noqa: BLE001
            logger.warning("[CompanionV2] 零 Token 指令异常 action=%s error_type=%s", command.action, type(error).__name__)
            text = f"未执行：指令处理异常（{type(error).__name__}）。"

    receipt = await send_private_notice(controller, event, text=text, route=route)
    if receipt.get("state") != "delivered":
        return Outcome.failed("zero_token_reply_not_sent", "private zero-token reply could not be delivered")
    return Outcome.success({"handled": True, "zero_token": True, "action": command.action, "text": text})
