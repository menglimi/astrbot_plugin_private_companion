"""Unified multi-platform GroupRosterService, zero-wordlist search, and group-people query engine.

Provides one shared, host-scoped read-only group roster cache with:
- Tier 1 rich read-only adapters (OneBot v11, Telegram, Discord) + O(1) member probes
- Tier 2 AstrBot standard ``await event.get_group()`` fallback (Lark/Slack/KOOK/Satori/LINE/etc.)
- Tier 3 graceful degradation (``completeness="observed_only"``, never throws)
- 180s TTL, per-group singleflight ``asyncio.Lock``, LRU(64), 4s API timeout,
  15m stale-while-error fallback, and 15s ``fresh=True`` cooldown
- OneBot notice instant invalidation / O(1) in-place patching
- Inbound group message O(1) live patching with zero API calls
- Zero-wordlist 5-tier multi-signal fuzzy search and hard <=2,500-byte compact JSON cap
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
import inspect
import json
import logging
import time
from typing import Any
import unicodedata

from companion_v2.foundation.display_names import sanitize_display_name, truncate_graphemes


logger = logging.getLogger(__name__)

DEFAULT_TTL_SECONDS = 180.0
STALE_WHILE_ERROR_SECONDS = 900.0
FRESH_COOLDOWN_SECONDS = 15.0
API_TIMEOUT_SECONDS = 4.0
MAX_CACHED_GROUPS = 64

DEFAULT_QUERY_LIMIT = 15
MAX_QUERY_LIMIT = 25
MAX_TOOL_JSON_BYTES = 2500
MAX_ROSTER_NAME_GRAPHEMES = 48
GROUP_REGULARS_MAX_CHARS = 480
GROUP_REGULARS_LIMIT = 12

_VALID_ROLES = frozenset({"owner", "admin", "member"})
_ROLE_RANK = {"owner": 0, "admin": 1, "member": 2}
_GROUP_ROSTER_NOTICES = frozenset({
    "group_increase",
    "group_decrease",
    "group_admin",
    "group_ban",
    "group_card",
})
_ONEBOT_FAMILIES = frozenset({"aiocqhttp", "onebot", "onebot_v11", "onebot_qq", "napcat", "lagrange"})
_TELEGRAM_FAMILIES = frozenset({"telegram", "tg"})
_DISCORD_FAMILIES = frozenset({"discord"})


def sanitize_roster_text(value: Any, *, max_graphemes: int = MAX_ROSTER_NAME_GRAPHEMES) -> str:
    """Sanitize platform/member text against control chars, BiDi spoofing, and XML tag injection."""
    if not isinstance(value, str):
        return ""
    # Neutralize angle brackets BEFORE sanitize_display_name's leading '>' stripping
    # so tags like </group_regulars><system> are visibly escaped rather than silently dropped.
    escaped = value.replace("<", "&lt;").replace(">", "&gt;")
    cleaned = sanitize_display_name(escaped, max_graphemes=max_graphemes)
    if not cleaned:
        return ""
    cleaned = cleaned.replace("<", "&lt;").replace(">", "&gt;")
    return truncate_graphemes(cleaned, max_graphemes)


def _normalize_id(value: Any) -> str:
    if value is None or isinstance(value, bool):
        return ""
    text = str(value).strip()
    return text if text and text != "0" else ""


def _int_or_zero(value: Any) -> int:
    if isinstance(value, bool) or value is None:
        return 0
    try:
        parsed = int(value)
        return parsed if parsed > 0 else 0
    except (TypeError, ValueError):
        return 0


def _timestamp_to_int(value: Any) -> int:
    if isinstance(value, datetime):
        dt = value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
        return max(0, int(dt.timestamp()))
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return max(0, int(value))
    return _int_or_zero(value)


def _normalize_role(value: Any) -> str:
    text = str(value or "").strip().casefold()
    if text in ("owner", "creator", "group_owner"):
        return "owner"
    if text in ("admin", "administrator", "manager", "group_admin"):
        return "admin"
    return "member"


def _format_iso_date(ts: int) -> str:
    if ts <= 0:
        return ""
    try:
        return datetime.fromtimestamp(ts, tz=timezone.utc).date().isoformat()
    except (OSError, OverflowError, ValueError):
        return ""


def _unwrap_onebot_payload(raw: Any) -> Any:
    if isinstance(raw, Mapping) and ("status" in raw or "retcode" in raw):
        status = str(raw.get("status", "ok") or "ok").casefold()
        retcode = raw.get("retcode", 0)
        if status != "ok" or (retcode not in (0, None)):
            raise RuntimeError(f"onebot_action_failed:{status}:{retcode}")
        return raw.get("data")
    return raw


async def _call_onebot(call_action, action: str, *, self_id: str = "", timeout: float = API_TIMEOUT_SECONDS, **params):
    """Invoke a OneBot call_action safely with optional self_id and strict timeout."""
    kwargs = dict(params)
    if self_id:
        kwargs["self_id"] = self_id
    try:
        raw = await asyncio.wait_for(call_action(action, **kwargs), timeout=timeout)
    except TypeError:
        if "self_id" not in kwargs:
            raise
        kwargs.pop("self_id", None)
        raw = await asyncio.wait_for(call_action(action, **kwargs), timeout=timeout)
    return _unwrap_onebot_payload(raw)


def _detect_platform_family(event: Any) -> str:
    meta = getattr(event, "platform_meta", None)
    name = getattr(meta, "name", None)
    if isinstance(name, str) and name.strip():
        return name.strip().casefold()
    getter = getattr(event, "get_platform_name", None)
    if callable(getter):
        try:
            got = getter()
            if isinstance(got, str) and got.strip():
                return got.strip().casefold()
        except Exception:
            pass
    bot = getattr(event, "bot", None)
    if bot is not None:
        api = getattr(bot, "api", None)
        if callable(getattr(api, "call_action", None)) or callable(getattr(bot, "call_action", None)):
            return "aiocqhttp"
    cls_name = type(event).__name__.casefold()
    if "aiocqhttp" in cls_name or "onebot" in cls_name:
        return "aiocqhttp"
    if "telegram" in cls_name or "tg" in cls_name:
        return "telegram"
    if "discord" in cls_name:
        return "discord"
    return "unknown"


def _extract_event_route(event: Any) -> tuple[str, str, str, str]:
    """Return ``(platform_family, platform_id, bot_self_id, group_id)`` from an event."""
    family = _detect_platform_family(event)
    meta = getattr(event, "platform_meta", None)
    platform_id = str(getattr(meta, "id", "") or "").strip() or family
    msg = getattr(event, "message_obj", None)
    raw = getattr(msg, "raw_message", None)
    bot_self_id = ""
    for candidate in (
        getattr(msg, "self_id", None),
        raw.get("self_id") if isinstance(raw, Mapping) else None,
        getattr(event, "self_id", None),
    ):
        cleaned = _normalize_id(candidate)
        if cleaned:
            bot_self_id = cleaned
            break
    if not bot_self_id:
        getter = getattr(event, "get_self_id", None)
        if callable(getter):
            try:
                bot_self_id = _normalize_id(getter())
            except Exception:
                bot_self_id = ""
    group_id = ""
    getter = getattr(event, "get_group_id", None)
    if callable(getter):
        try:
            group_id = _normalize_id(getter())
        except Exception:
            group_id = ""
    if not group_id:
        for candidate in (
            getattr(msg, "group_id", None),
            raw.get("group_id") if isinstance(raw, Mapping) else None,
        ):
            cleaned = _normalize_id(candidate)
            if cleaned:
                group_id = cleaned
                break
    return family, platform_id, bot_self_id, group_id


def _onebot_call_action_from_event(event: Any):
    bot = getattr(event, "bot", None)
    if bot is None:
        return None
    api = getattr(bot, "api", None)
    fn = getattr(api, "call_action", None)
    if callable(fn):
        return fn
    fn = getattr(bot, "call_action", None)
    return fn if callable(fn) else None


def _telegram_client_from_event(event: Any):
    for attr in ("client", "bot"):
        client = getattr(event, attr, None)
        if client is not None and any(
            callable(getattr(client, name, None))
            for name in ("get_chat_administrators", "get_chat_member", "get_chat_member_count", "get_chat")
        ):
            return client
    return None


def _current_discord_channel(event, group_id):
    from companion_v2.adapters.astrbot.discord_channel import text_channel

    channel = text_channel(event.client, group_id)
    if channel is not event.message_obj.raw_message.channel:
        raise ValueError("Discord channel changed")
    return channel


def _discord_guild_from_event(event: Any, group_id: str):
    guild = getattr(event, "guild", None)
    if guild is not None:
        return guild
    msg = getattr(event, "message_obj", None)
    raw = getattr(msg, "raw_message", None)
    guild = getattr(raw, "guild", None)
    if guild is not None:
        return guild
    channel = getattr(raw, "channel", None)
    guild = getattr(channel, "guild", None)
    if guild is not None:
        return guild
    bot = getattr(event, "bot", None) or getattr(event, "client", None)
    getter = getattr(bot, "get_guild", None)
    if callable(getter) and group_id.isdigit():
        try:
            return getter(int(group_id))
        except Exception:
            return None
    return None


@dataclass(slots=True)
class RosterMember:
    user_id: str
    card: str = ""
    nickname: str = ""
    role: str = "member"
    title: str = ""
    level: str = ""
    join_time: int = 0
    last_sent_time: int = 0
    shut_up_until: int = 0
    is_robot: bool = False

    def display_name(self) -> str:
        return self.card or self.nickname or self.user_id

    def to_dict(self) -> dict[str, Any]:
        return {
            "user_id": self.user_id,
            "card": self.card,
            "nickname": self.nickname,
            "role": self.role,
            "title": self.title,
            "level": self.level,
            "join_time": self.join_time,
            "last_sent_time": self.last_sent_time,
            "shut_up_until": self.shut_up_until,
            "is_robot": self.is_robot,
        }


@dataclass(slots=True)
class GroupRosterSnapshot:
    platform_family: str
    group_id: str
    group_name: str = ""
    member_count: int | None = None
    max_member_count: int | None = None
    owner_id: str = ""
    admin_ids: tuple[str, ...] = ()
    members: tuple[RosterMember, ...] = ()
    by_id: dict[str, RosterMember] = field(default_factory=dict)
    completeness: str = "full"
    source: str = "live"
    fetched_at_mono: float = 0.0
    fetched_at_wall: float = 0.0
    platform_roster_supported: bool = True

    def cache_age_sec(self, now_mono: float | None = None) -> int:
        if self.fetched_at_mono <= 0.0:
            return 0
        now = time.monotonic() if now_mono is None else now_mono
        return max(0, int(now - self.fetched_at_mono))

    def to_dict(
        self,
        *,
        now_mono: float | None = None,
        stale: bool | None = None,
        member: RosterMember | None = None,
        member_in_group: bool | None = None,
    ) -> dict[str, Any]:
        is_stale = (self.source == "stale_cache") if stale is None else bool(stale)
        payload: dict[str, Any] = {
            "platform_family": self.platform_family,
            "group_id": self.group_id,
            "group_name": self.group_name,
            "member_count": self.member_count,
            "max_member_count": self.max_member_count,
            "owner_id": self.owner_id,
            "admin_ids": list(self.admin_ids),
            "members": [item.to_dict() for item in self.members],
            "completeness": self.completeness,
            "source": self.source,
            "fetched_at_mono": self.fetched_at_mono,
            "fetched_at_wall": self.fetched_at_wall,
            "cache_age_sec": self.cache_age_sec(now_mono),
            "stale": is_stale,
            "platform_roster_supported": self.platform_roster_supported,
        }
        if member is not None or member_in_group is not None:
            payload["member"] = member.to_dict() if member is not None else None
            payload["member_in_group"] = member_in_group
        return payload


@dataclass(slots=True)
class _CacheEntry:
    snapshot: GroupRosterSnapshot
    invalidated: bool = False
    group_info_loaded: bool = True


class GroupRosterService:
    """Shared host-scoped multi-platform group roster cache with singleflight & live patching."""

    def __init__(
        self,
        *,
        ttl_seconds: float = DEFAULT_TTL_SECONDS,
        stale_seconds: float = STALE_WHILE_ERROR_SECONDS,
        fresh_cooldown_seconds: float = FRESH_COOLDOWN_SECONDS,
        api_timeout_seconds: float = API_TIMEOUT_SECONDS,
        max_groups: int = MAX_CACHED_GROUPS,
        mono_clock=None,
        wall_clock=None,
    ) -> None:
        self.ttl_seconds = max(1.0, float(ttl_seconds))
        self.stale_seconds = max(self.ttl_seconds, float(stale_seconds))
        self.fresh_cooldown_seconds = max(0.0, float(fresh_cooldown_seconds))
        self.api_timeout_seconds = max(0.1, float(api_timeout_seconds))
        self.max_groups = max(4, int(max_groups))
        self._mono = mono_clock or time.monotonic
        self._wall = wall_clock or time.time
        self._cache: OrderedDict[tuple[str, str, str], _CacheEntry] = OrderedDict()
        self._locks: dict[tuple[str, str, str], asyncio.Lock] = {}

    def _lock_for(self, key: tuple[str, str, str]) -> asyncio.Lock:
        lock = self._locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[key] = lock
            if len(self._locks) > self.max_groups * 4:
                for candidate in tuple(self._locks):
                    if candidate not in self._cache and not self._locks[candidate].locked():
                        self._locks.pop(candidate, None)
                        if len(self._locks) <= self.max_groups * 2:
                            break
        return lock

    def _put_cache(
        self,
        key: tuple[str, str, str],
        snapshot: GroupRosterSnapshot,
        *,
        group_info_loaded: bool = True,
    ) -> None:
        self._cache[key] = _CacheEntry(
            snapshot=snapshot,
            invalidated=False,
            group_info_loaded=group_info_loaded,
        )
        self._cache.move_to_end(key)
        while len(self._cache) > self.max_groups:
            evicted_key, _ = self._cache.popitem(last=False)
            lock = self._locks.get(evicted_key)
            if lock is not None and not lock.locked():
                self._locks.pop(evicted_key, None)

    def _matching_entries(
        self,
        *,
        platform_id: str = "",
        bot_self_id: str = "",
        group_id: str,
    ) -> list[tuple[tuple[str, str, str], _CacheEntry]]:
        gid = _normalize_id(group_id)
        if not gid:
            return []
        exact_key = (platform_id, bot_self_id, gid)
        if platform_id and exact_key in self._cache:
            return [(exact_key, self._cache[exact_key])]
        matches = []
        for key, entry in self._cache.items():
            k_plat, k_self, k_gid = key
            if k_gid != gid:
                continue
            if platform_id and k_plat and k_plat != platform_id:
                continue
            if bot_self_id and k_self and k_self != bot_self_id:
                continue
            matches.append((key, entry))
        return matches

    def peek_cached(
        self,
        platform_id: str,
        bot_self_id: str,
        group_id: str,
        *,
        allow_stale: bool = False,
    ) -> GroupRosterSnapshot | None:
        """Read a cached snapshot without performing any network I/O."""
        matches = self._matching_entries(
            platform_id=platform_id,
            bot_self_id=bot_self_id,
            group_id=group_id,
        )
        if not matches:
            return None
        key, entry = matches[0]
        now_mono = self._mono()
        age = max(0.0, now_mono - entry.snapshot.fetched_at_mono)
        if not entry.invalidated and age < self.ttl_seconds:
            self._cache.move_to_end(key)
            return replace(entry.snapshot, source="cache")
        if allow_stale and age <= self.stale_seconds:
            return replace(entry.snapshot, source="stale_cache")
        return None

    def invalidate(self, *, platform_id: str = "", bot_self_id: str = "", group_id: str) -> int:
        """Mark cached snapshots for ``group_id`` invalidated so the next read refreshes live."""
        matches = self._matching_entries(
            platform_id=platform_id,
            bot_self_id=bot_self_id,
            group_id=group_id,
        )
        for _key, entry in matches:
            entry.invalidated = True
        return len(matches)

    def clear(self) -> None:
        self._cache.clear()

    def handle_notice_event(self, event: Any) -> bool:
        """Apply OneBot group notice invalidation or O(1) in-place cache patch.

        Returns True when a relevant group roster notice was handled.
        Never throws or performs network I/O.
        """
        try:
            msg = getattr(event, "message_obj", None)
            raw = getattr(msg, "raw_message", None)
            if not isinstance(raw, Mapping):
                return False
            if raw.get("post_type") != "notice":
                return False
            notice_type = str(raw.get("notice_type") or "").strip()
            if notice_type not in _GROUP_ROSTER_NOTICES:
                return False
            group_id = _normalize_id(raw.get("group_id") or getattr(msg, "group_id", None))
            if not group_id:
                return False
            meta = getattr(event, "platform_meta", None)
            platform_id = str(getattr(meta, "id", "") or "").strip()
            bot_self_id = _normalize_id(raw.get("self_id") or getattr(msg, "self_id", None))
            matches = self._matching_entries(
                platform_id=platform_id,
                bot_self_id=bot_self_id,
                group_id=group_id,
            )
            if not matches:
                return True

            user_id = _normalize_id(raw.get("user_id"))
            sub_type = str(raw.get("sub_type") or "").strip().casefold()
            notice_time = _int_or_zero(raw.get("time")) or int(self._wall())

            for _key, entry in matches:
                snap = entry.snapshot
                if notice_type == "group_increase":
                    entry.invalidated = True
                elif notice_type == "group_decrease":
                    if user_id and user_id in snap.by_id:
                        snap.by_id.pop(user_id, None)
                        snap.members = tuple(m for m in snap.members if m.user_id != user_id)
                        snap.admin_ids = tuple(aid for aid in snap.admin_ids if aid != user_id)
                        if snap.owner_id == user_id:
                            snap.owner_id = ""
                        if isinstance(snap.member_count, int) and snap.member_count > 0:
                            snap.member_count -= 1
                    entry.invalidated = True
                elif notice_type == "group_ban":
                    if not user_id:
                        # Whole-group ban (user_id == 0): invalidate so next query gets fresh state.
                        entry.invalidated = True
                    elif user_id in snap.by_id:
                        duration = _int_or_zero(raw.get("duration"))
                        shut_up_until = 0 if (sub_type == "lift_ban" or duration <= 0) else notice_time + duration
                        snap.by_id[user_id].shut_up_until = shut_up_until
                    else:
                        entry.invalidated = True
                elif notice_type == "group_admin":
                    if user_id and user_id in snap.by_id:
                        member = snap.by_id[user_id]
                        if member.role != "owner":
                            member.role = "admin" if sub_type == "set" else "member"
                        snap.admin_ids = tuple(
                            m.user_id for m in snap.members if m.role == "admin"
                        )
                    else:
                        entry.invalidated = True
                elif notice_type == "group_card":
                    raw_card = raw.get("card_new") if "card_new" in raw else raw.get("card")
                    new_card = sanitize_roster_text(raw_card if isinstance(raw_card, str) else "")
                    if user_id and user_id in snap.by_id:
                        snap.by_id[user_id].card = new_card
                    else:
                        entry.invalidated = True
            return True
        except Exception:
            return False

    def patch_from_inbound_message(
        self,
        *,
        platform_id: str = "",
        bot_self_id: str = "",
        group_id: str,
        user_id: str,
        card: str = "",
        nickname: str = "",
        sent_at: int | None = None,
        role: str = "",
    ) -> bool:
        """O(1) in-memory live patch on inbound group messages with ZERO platform API calls."""
        gid = _normalize_id(group_id)
        uid = _normalize_id(user_id)
        if not gid or not uid:
            return False
        matches = self._matching_entries(
            platform_id=platform_id,
            bot_self_id=bot_self_id,
            group_id=gid,
        )
        if not matches:
            return False
        clean_card = sanitize_roster_text(card) if card else ""
        clean_nick = sanitize_roster_text(nickname) if nickname else ""
        ts = _int_or_zero(sent_at) if sent_at is not None else int(self._wall())
        norm_role = _normalize_role(role) if role else ""
        patched = False
        for _key, entry in matches:
            snap = entry.snapshot
            member = snap.by_id.get(uid)
            if member is not None:
                if clean_card and member.card != clean_card:
                    member.card = clean_card
                if clean_nick and member.nickname != clean_nick:
                    member.nickname = clean_nick
                if ts > member.last_sent_time:
                    member.last_sent_time = ts
                if norm_role and norm_role in _VALID_ROLES and member.role != norm_role:
                    member.role = norm_role
                    if norm_role == "owner":
                        snap.owner_id = uid
                    snap.admin_ids = tuple(m.user_id for m in snap.members if m.role == "admin")
                patched = True
            elif snap.completeness != "full":
                created = RosterMember(
                    user_id=uid,
                    card=clean_card,
                    nickname=clean_nick,
                    role=norm_role if norm_role in _VALID_ROLES else "member",
                    last_sent_time=ts,
                )
                snap.by_id[uid] = created
                snap.members = (*snap.members, created)
                if created.role == "owner" and not snap.owner_id:
                    snap.owner_id = uid
                elif created.role == "admin" and uid not in snap.admin_ids:
                    snap.admin_ids = (*snap.admin_ids, uid)
                patched = True
        return patched

    async def get_snapshot(
        self,
        event: Any,
        *,
        fresh: bool = False,
        call_action=None,
        platform_id: str = "",
        bot_self_id: str = "",
        group_id: str = "",
        include_group_info: bool = True,
        pass_self_id: bool = True,
    ) -> GroupRosterSnapshot:
        """Fetch or reuse a cached ``GroupRosterSnapshot`` with singleflight and stale-while-error."""
        ev_family, ev_plat, ev_self, ev_gid = _extract_event_route(event)
        eff_family = ev_family
        eff_plat = platform_id or ev_plat
        eff_self = bot_self_id or ev_self
        eff_gid = _normalize_id(group_id) or ev_gid
        if not eff_gid:
            return GroupRosterSnapshot(
                platform_family=eff_family,
                group_id="",
                completeness="observed_only",
                source="observed_fallback",
                fetched_at_mono=self._mono(),
                fetched_at_wall=self._wall(),
                platform_roster_supported=False,
            )

        if eff_family in _DISCORD_FAMILIES and getattr(getattr(event, "message_obj", None), "raw_message", None) is not None:
            # Pycord already caches guild members. Re-evaluate channel overwrites on
            # each read, including permission changes inside the normal roster TTL.
            try:
                channel = _current_discord_channel(event, eff_gid)
                return await self._fetch_discord(event, channel.guild, eff_gid, platform_family=eff_family)
            except Exception as error:
                logger.debug("Discord channel roster unavailable: %s", type(error).__name__)
                return GroupRosterSnapshot(platform_family=eff_family, group_id=eff_gid,
                                           completeness="observed_only", source="observed_fallback",
                                           platform_roster_supported=False)

        key = (eff_plat, eff_self, eff_gid)
        cached = self._read_usable_cache(key, fresh=fresh)
        if cached is not None:
            entry = self._cache.get(key)
            if not include_group_info or entry is None or entry.group_info_loaded:
                return cached
            # Lazy O(1) group_info top-up when roster was previously warmed without group_info (e.g. poke).
            ob_call = call_action or _onebot_call_action_from_event(event)
            if callable(ob_call) and (eff_family in _ONEBOT_FAMILIES or call_action is not None):
                await self._top_up_onebot_group_info(
                    entry,
                    call_action=ob_call,
                    bot_self_id=eff_self if pass_self_id else "",
                    group_id=eff_gid,
                )
                return replace(entry.snapshot, source="cache")
            return cached

        lock = self._lock_for(key)
        async with lock:
            cached = self._read_usable_cache(key, fresh=fresh)
            if cached is not None:
                entry = self._cache.get(key)
                if include_group_info and entry is not None and not entry.group_info_loaded:
                    ob_call = call_action or _onebot_call_action_from_event(event)
                    if callable(ob_call) and (eff_family in _ONEBOT_FAMILIES or call_action is not None):
                        await self._top_up_onebot_group_info(
                            entry,
                            call_action=ob_call,
                            bot_self_id=eff_self if pass_self_id else "",
                            group_id=eff_gid,
                        )
                        return replace(entry.snapshot, source="cache")
                return cached
            try:
                live = await self._fetch_live(
                    event=event,
                    platform_family=eff_family,
                    bot_self_id=eff_self,
                    group_id=eff_gid,
                    call_action=call_action,
                    include_group_info=include_group_info,
                    pass_self_id=pass_self_id,
                )
            except Exception as error:
                logger.debug(
                    "[CompanionV2] 群名录实时拉取降级 group=%s family=%s error_type=%s",
                    eff_gid, eff_family, type(error).__name__,
                )
                stale = self._read_stale_cache(key)
                if stale is not None:
                    return stale
                return GroupRosterSnapshot(
                    platform_family=eff_family,
                    group_id=eff_gid,
                    completeness="observed_only",
                    source="observed_fallback",
                    fetched_at_mono=self._mono(),
                    fetched_at_wall=self._wall(),
                    platform_roster_supported=False,
                )
            if live.platform_roster_supported or live.members or live.group_name or live.member_count is not None:
                self._put_cache(key, live, group_info_loaded=include_group_info)
            return live

    async def get_snapshot_by_route(
        self,
        *,
        platform_id: str,
        bot_self_id: str,
        group_id: str,
        call_action,
        platform_family: str = "aiocqhttp",
        fresh: bool = False,
    ) -> GroupRosterSnapshot:
        """Route-based entry point for callers without an ``AstrMessageEvent`` (relay/display_names)."""
        gid = _normalize_id(group_id)
        if not gid:
            return GroupRosterSnapshot(
                platform_family=platform_family,
                group_id="",
                completeness="observed_only",
                source="observed_fallback",
                fetched_at_mono=self._mono(),
                fetched_at_wall=self._wall(),
                platform_roster_supported=False,
            )
        key = (platform_id or platform_family, bot_self_id or "", gid)
        cached = self._read_usable_cache(key, fresh=fresh)
        if cached is not None:
            return cached
        lock = self._lock_for(key)
        async with lock:
            cached = self._read_usable_cache(key, fresh=fresh)
            if cached is not None:
                return cached
            try:
                live = await self._fetch_onebot(
                    call_action=call_action,
                    bot_self_id=bot_self_id,
                    group_id=gid,
                    platform_family=platform_family,
                )
            except Exception:
                stale = self._read_stale_cache(key)
                if stale is not None:
                    return stale
                raise
            self._put_cache(key, live)
            return live

    async def probe_member(
        self,
        event: Any,
        user_id: str,
        *,
        fresh: bool = False,
        call_action=None,
    ) -> tuple[RosterMember | None, bool | None]:
        """O(1) single-member real-time probe without fetching the full group roster.

        Returns ``(member, in_group)`` where ``in_group`` is ``True``, ``False``
        (definitively not in group), or ``None`` (probe unavailable on this platform).
        """
        uid = _normalize_id(user_id)
        if not uid:
            return None, None
        family, platform_id, bot_self_id, group_id = _extract_event_route(event)
        if not group_id:
            return None, None

        # Fast path: warm cache hit when not requesting fresh and platform has full roster.
        if not fresh and family not in _DISCORD_FAMILIES:
            cached = self.peek_cached(platform_id, bot_self_id, group_id)
            if cached is not None and cached.completeness == "full":
                found = cached.by_id.get(uid)
                if found is not None:
                    return found, True
                return None, False

        # Tier-1A OneBot O(1) get_group_member_info
        ob_call = call_action or _onebot_call_action_from_event(event)
        if callable(ob_call) and (family in _ONEBOT_FAMILIES or call_action is not None) and group_id.isdigit() and uid.isdigit():
            try:
                data = await _call_onebot(
                    ob_call,
                    "get_group_member_info",
                    self_id=bot_self_id,
                    timeout=self.api_timeout_seconds,
                    group_id=int(group_id),
                    user_id=int(uid),
                    no_cache=bool(fresh),
                )
            except Exception as error:
                if "onebot_action_failed" in str(error) or type(error).__name__ == "ActionFailed":
                    self._remove_member_from_warm_cache(platform_id, bot_self_id, group_id, uid)
                    return None, False
                return None, None
            if not isinstance(data, Mapping) or not _normalize_id(data.get("user_id") or uid):
                return None, False
            member = self._parse_onebot_member(data, fallback_uid=uid)
            self._upsert_member_in_warm_cache(platform_id, bot_self_id, group_id, member)
            return member, True

        # Tier-1B Telegram O(1) get_chat_member
        tg_client = _telegram_client_from_event(event)
        if tg_client is not None and callable(getattr(tg_client, "get_chat_member", None)):
            try:
                chat_id = int(group_id) if group_id.lstrip("-").isdigit() else group_id
                tg_uid = int(uid) if uid.isdigit() else uid
                raw_member = await asyncio.wait_for(
                    tg_client.get_chat_member(chat_id, tg_uid),
                    timeout=self.api_timeout_seconds,
                )
            except Exception:
                return None, None
            status = str(getattr(raw_member, "status", "") or (
                raw_member.get("status") if isinstance(raw_member, Mapping) else ""
            )).strip().casefold()
            if status in ("left", "kicked", "banned"):
                return None, False
            member = self._parse_telegram_member(raw_member, fallback_uid=uid)
            if member is not None:
                self._upsert_member_in_warm_cache(platform_id, bot_self_id, group_id, member)
                return member, True
            return None, None

        # Tier-1C Discord guild.get_member
        if family in _DISCORD_FAMILIES and getattr(getattr(event, "message_obj", None), "raw_message", None) is not None:
            try:
                guild = _current_discord_channel(event, group_id).guild
            except Exception:
                return None, None
        else:
            guild = _discord_guild_from_event(event, group_id)
        if guild is not None and callable(getattr(guild, "get_member", None)) and uid.isdigit():
            try:
                dc_member = guild.get_member(int(uid))
            except Exception:
                dc_member = None
            if dc_member is not None:
                channel = getattr(getattr(getattr(event, "message_obj", None), "raw_message", None), "channel", None)
                if channel is not None and (str(channel.id) != group_id or not channel.permissions_for(dc_member).view_channel):
                    self._remove_member_from_warm_cache(platform_id, bot_self_id, group_id, uid)
                    return None, False
                parsed = self._parse_discord_member(dc_member, owner_id=str(getattr(guild, "owner_id", "") or ""))
                if parsed is not None:
                    self._upsert_member_in_warm_cache(platform_id, bot_self_id, group_id, parsed)
                    return parsed, True
            elif getattr(guild, "chunked", False):
                return None, False

        return None, None

    def _upsert_member_in_warm_cache(
        self, platform_id: str, bot_self_id: str, group_id: str, member: RosterMember,
    ) -> None:
        matches = self._matching_entries(
            platform_id=platform_id, bot_self_id=bot_self_id, group_id=group_id,
        )
        for _key, entry in matches:
            snap = entry.snapshot
            existed = member.user_id in snap.by_id
            snap.by_id[member.user_id] = member
            if existed:
                snap.members = tuple(
                    member if m.user_id == member.user_id else m for m in snap.members
                )
            else:
                snap.members = (*snap.members, member)
            if member.role == "owner":
                snap.owner_id = member.user_id
            snap.admin_ids = tuple(m.user_id for m in snap.members if m.role == "admin")

    def _remove_member_from_warm_cache(
        self, platform_id: str, bot_self_id: str, group_id: str, user_id: str,
    ) -> None:
        matches = self._matching_entries(
            platform_id=platform_id, bot_self_id=bot_self_id, group_id=group_id,
        )
        for _key, entry in matches:
            snap = entry.snapshot
            if user_id in snap.by_id:
                snap.by_id.pop(user_id, None)
                snap.members = tuple(m for m in snap.members if m.user_id != user_id)
                snap.admin_ids = tuple(aid for aid in snap.admin_ids if aid != user_id)

    def _read_usable_cache(self, key: tuple[str, str, str], *, fresh: bool) -> GroupRosterSnapshot | None:
        entry = self._cache.get(key)
        if entry is None or entry.invalidated:
            return None
        age = max(0.0, self._mono() - entry.snapshot.fetched_at_mono)
        if fresh:
            if age < self.fresh_cooldown_seconds:
                self._cache.move_to_end(key)
                return replace(entry.snapshot, source="cache")
            return None
        if age < self.ttl_seconds:
            self._cache.move_to_end(key)
            return replace(entry.snapshot, source="cache")
        return None

    def _read_stale_cache(self, key: tuple[str, str, str]) -> GroupRosterSnapshot | None:
        entry = self._cache.get(key)
        if entry is None:
            return None
        age = max(0.0, self._mono() - entry.snapshot.fetched_at_mono)
        if age <= self.stale_seconds:
            return replace(entry.snapshot, source="stale_cache")
        return None

    async def _fetch_live(
        self,
        *,
        event: Any,
        platform_family: str,
        bot_self_id: str,
        group_id: str,
        call_action=None,
        include_group_info: bool = True,
        pass_self_id: bool = True,
    ) -> GroupRosterSnapshot:
        # Tier 1A: OneBot rich direct path
        ob_call = call_action or _onebot_call_action_from_event(event)
        if callable(ob_call) and (platform_family in _ONEBOT_FAMILIES or call_action is not None):
            return await self._fetch_onebot(
                call_action=ob_call,
                bot_self_id=bot_self_id if pass_self_id else "",
                group_id=group_id,
                platform_family=platform_family if platform_family != "unknown" else "aiocqhttp",
                include_group_info=include_group_info,
            )

        # Tier 1B: Telegram rich direct path
        tg_client = _telegram_client_from_event(event)
        if tg_client is not None or platform_family in _TELEGRAM_FAMILIES:
            snap = await self._fetch_telegram(event, tg_client, group_id, platform_family="telegram")
            if snap is not None:
                return snap

        # Tier 1C: Discord guild cache + event.get_group()
        dc_guild = _discord_guild_from_event(event, group_id)
        if dc_guild is not None or platform_family in _DISCORD_FAMILIES:
            snap = await self._fetch_discord(event, dc_guild, group_id, platform_family="discord")
            if snap is not None:
                return snap

        # Tier 2: AstrBot standard await event.get_group() (Lark/Slack/KOOK/Satori/LINE/etc.)
        snap = await self._fetch_standard_event_group(event, group_id, platform_family=platform_family)
        if snap is not None:
            return snap

        # Tier 3: Graceful degradation
        return GroupRosterSnapshot(
            platform_family=platform_family,
            group_id=group_id,
            completeness="observed_only",
            source="observed_fallback",
            fetched_at_mono=self._mono(),
            fetched_at_wall=self._wall(),
            platform_roster_supported=False,
        )

    @staticmethod
    def _parse_onebot_member(item: Mapping[str, Any], *, fallback_uid: str = "") -> RosterMember:
        uid = _normalize_id(item.get("user_id")) or fallback_uid
        return RosterMember(
            user_id=uid,
            card=sanitize_roster_text(item.get("card") or ""),
            nickname=sanitize_roster_text(item.get("nickname") or ""),
            role=_normalize_role(item.get("role")),
            title=sanitize_roster_text(item.get("title") or ""),
            level=sanitize_roster_text(str(item.get("level") or ""), max_graphemes=16),
            join_time=_int_or_zero(item.get("join_time")),
            last_sent_time=_int_or_zero(item.get("last_sent_time")),
            shut_up_until=_int_or_zero(item.get("shut_up_timestamp") or item.get("shut_up_until")),
            is_robot=bool(item.get("is_robot")),
        )

    async def _top_up_onebot_group_info(
        self,
        entry: _CacheEntry,
        *,
        call_action,
        bot_self_id: str,
        group_id: str,
    ) -> None:
        gid_param: int | str = int(group_id) if group_id.isdigit() else group_id
        try:
            info_res = await _call_onebot(
                call_action,
                "get_group_info",
                self_id=bot_self_id,
                timeout=self.api_timeout_seconds,
                group_id=gid_param,
            )
        except Exception:
            entry.group_info_loaded = True
            return
        if isinstance(info_res, Mapping):
            snap = entry.snapshot
            gname = sanitize_roster_text(info_res.get("group_name") or info_res.get("name") or "")
            if gname:
                snap.group_name = gname
            raw_count = info_res.get("member_count")
            if isinstance(raw_count, int) and not isinstance(raw_count, bool) and raw_count >= 0:
                snap.member_count = raw_count
            raw_max = info_res.get("max_member_count")
            if isinstance(raw_max, int) and not isinstance(raw_max, bool) and raw_max > 0:
                snap.max_member_count = raw_max
        entry.group_info_loaded = True

    async def _fetch_onebot(
        self,
        *,
        call_action,
        bot_self_id: str,
        group_id: str,
        platform_family: str = "aiocqhttp",
        include_group_info: bool = True,
    ) -> GroupRosterSnapshot:
        gid_param: int | str = int(group_id) if group_id.isdigit() else group_id
        members_task = _call_onebot(
            call_action,
            "get_group_member_list",
            self_id=bot_self_id,
            timeout=self.api_timeout_seconds,
            group_id=gid_param,
        )
        if include_group_info:
            info_task = _call_onebot(
                call_action,
                "get_group_info",
                self_id=bot_self_id,
                timeout=self.api_timeout_seconds,
                group_id=gid_param,
            )
            info_res, members_res = await asyncio.gather(info_task, members_task, return_exceptions=True)
        else:
            info_res = None
            try:
                members_res = await members_task
            except BaseException as exc:
                members_res = exc

        if isinstance(members_res, BaseException):
            if isinstance(members_res, asyncio.CancelledError):
                raise members_res
            raise members_res
        if not isinstance(members_res, list):
            raise RuntimeError("onebot_member_list_invalid")

        group_name = ""
        member_count: int | None = None
        max_member_count: int | None = None
        if isinstance(info_res, Mapping):
            group_name = sanitize_roster_text(info_res.get("group_name") or info_res.get("name") or "")
            raw_count = info_res.get("member_count")
            if isinstance(raw_count, int) and not isinstance(raw_count, bool) and raw_count >= 0:
                member_count = raw_count
            raw_max = info_res.get("max_member_count")
            if isinstance(raw_max, int) and not isinstance(raw_max, bool) and raw_max > 0:
                max_member_count = raw_max

        members_list: list[RosterMember] = []
        by_id: dict[str, RosterMember] = {}
        owner_id = ""
        admin_ids: list[str] = []
        for raw_item in members_res:
            if not isinstance(raw_item, Mapping):
                continue
            uid = _normalize_id(raw_item.get("user_id"))
            if not uid or uid in by_id:
                continue
            member = self._parse_onebot_member(raw_item, fallback_uid=uid)
            by_id[uid] = member
            members_list.append(member)
            if member.role == "owner" and not owner_id:
                owner_id = uid
            elif member.role == "admin":
                admin_ids.append(uid)

        if member_count is None:
            member_count = len(members_list)

        return GroupRosterSnapshot(
            platform_family=platform_family,
            group_id=group_id,
            group_name=group_name,
            member_count=member_count,
            max_member_count=max_member_count,
            owner_id=owner_id,
            admin_ids=tuple(admin_ids),
            members=tuple(members_list),
            by_id=by_id,
            completeness="full",
            source="live",
            fetched_at_mono=self._mono(),
            fetched_at_wall=self._wall(),
            platform_roster_supported=True,
        )

    @staticmethod
    def _parse_telegram_member(raw_member: Any, *, fallback_uid: str = "") -> RosterMember | None:
        user = getattr(raw_member, "user", None)
        if user is None and isinstance(raw_member, Mapping):
            user = raw_member.get("user") or raw_member
        uid = _normalize_id(
            getattr(user, "id", None) if user is not None else (
                raw_member.get("user_id") if isinstance(raw_member, Mapping) else None
            )
        ) or fallback_uid
        if not uid:
            return None
        first = str(getattr(user, "first_name", "") or (user.get("first_name", "") if isinstance(user, Mapping) else "")).strip()
        last = str(getattr(user, "last_name", "") or (user.get("last_name", "") if isinstance(user, Mapping) else "")).strip()
        username = str(getattr(user, "username", "") or (user.get("username", "") if isinstance(user, Mapping) else "")).strip()
        full_name = " ".join(part for part in (first, last) if part)
        nickname = sanitize_roster_text(full_name or username)
        card = sanitize_roster_text(f"@{username}" if username and full_name and username.casefold() != full_name.casefold() else "")
        status = getattr(raw_member, "status", None)
        if status is None and isinstance(raw_member, Mapping):
            status = raw_member.get("status")
        custom_title = getattr(raw_member, "custom_title", None)
        if custom_title is None and isinstance(raw_member, Mapping):
            custom_title = raw_member.get("custom_title")
        until_date = getattr(raw_member, "until_date", None)
        if until_date is None and isinstance(raw_member, Mapping):
            until_date = raw_member.get("until_date")
        is_bot = bool(
            getattr(user, "is_bot", False) if user is not None else (
                user.get("is_bot", False) if isinstance(user, Mapping) else False
            )
        )
        shut_up = _timestamp_to_int(until_date) if str(status or "").casefold() == "restricted" else 0
        return RosterMember(
            user_id=uid,
            card=card,
            nickname=nickname,
            role=_normalize_role(status),
            title=sanitize_roster_text(custom_title or ""),
            shut_up_until=shut_up,
            is_robot=is_bot,
        )

    async def _fetch_telegram(
        self,
        event: Any,
        client: Any,
        group_id: str,
        *,
        platform_family: str = "telegram",
    ) -> GroupRosterSnapshot | None:
        chat_id: int | str = int(group_id) if group_id.lstrip("-").isdigit() else group_id
        group_name = ""
        member_count: int | None = None
        members_list: list[RosterMember] = []
        by_id: dict[str, RosterMember] = {}
        owner_id = ""
        admin_ids: list[str] = []

        if client is not None:
            tasks = {}
            if callable(getattr(client, "get_chat", None)):
                tasks["chat"] = asyncio.wait_for(client.get_chat(chat_id), timeout=self.api_timeout_seconds)
            count_fn = getattr(client, "get_chat_member_count", None) or getattr(client, "get_chat_members_count", None)
            if callable(count_fn):
                tasks["count"] = asyncio.wait_for(count_fn(chat_id), timeout=self.api_timeout_seconds)
            if callable(getattr(client, "get_chat_administrators", None)):
                tasks["admins"] = asyncio.wait_for(
                    client.get_chat_administrators(chat_id), timeout=self.api_timeout_seconds,
                )
            if tasks:
                keys = list(tasks.keys())
                results = await asyncio.gather(*(tasks[k] for k in keys), return_exceptions=True)
                res_map = dict(zip(keys, results))
                chat_obj = res_map.get("chat")
                if chat_obj is not None and not isinstance(chat_obj, BaseException):
                    title = getattr(chat_obj, "title", None) or (
                        chat_obj.get("title") if isinstance(chat_obj, Mapping) else None
                    )
                    group_name = sanitize_roster_text(title or "")
                cnt_obj = res_map.get("count")
                if isinstance(cnt_obj, int) and not isinstance(cnt_obj, bool) and cnt_obj >= 0:
                    member_count = cnt_obj
                admins_obj = res_map.get("admins")
                if isinstance(admins_obj, (list, tuple)):
                    for raw_admin in admins_obj:
                        parsed = self._parse_telegram_member(raw_admin)
                        if parsed is None or parsed.user_id in by_id:
                            continue
                        by_id[parsed.user_id] = parsed
                        members_list.append(parsed)
                        if parsed.role == "owner" and not owner_id:
                            owner_id = parsed.user_id
                        elif parsed.role == "admin":
                            admin_ids.append(parsed.user_id)

        # Supplement from AstrBot standard event.get_group() if client lacked fields
        if not members_list and member_count is None:
            std = await self._fetch_standard_event_group(event, group_id, platform_family=platform_family)
            if std is None:
                return None
            return replace(
                std,
                platform_family=platform_family,
                completeness="admins_and_observed_only",
                platform_roster_supported=True,
            )

        return GroupRosterSnapshot(
            platform_family=platform_family,
            group_id=group_id,
            group_name=group_name,
            member_count=member_count,
            owner_id=owner_id,
            admin_ids=tuple(admin_ids),
            members=tuple(members_list),
            by_id=by_id,
            completeness="admins_and_observed_only",
            source="live",
            fetched_at_mono=self._mono(),
            fetched_at_wall=self._wall(),
            platform_roster_supported=True,
        )

    @staticmethod
    def _parse_discord_member(dc_member: Any, *, owner_id: str = "") -> RosterMember | None:
        uid = _normalize_id(getattr(dc_member, "id", None))
        if not uid:
            return None
        nick = sanitize_roster_text(getattr(dc_member, "nick", None) or "")
        raw_name = getattr(dc_member, "global_name", None) or getattr(dc_member, "name", None) or getattr(dc_member, "display_name", None) or ""
        nickname = sanitize_roster_text(raw_name)
        role = "member"
        if owner_id and uid == owner_id:
            role = "owner"
        else:
            perms = getattr(dc_member, "guild_permissions", None)
            if getattr(perms, "administrator", False) or getattr(perms, "manage_guild", False):
                role = "admin"
        top_role = getattr(dc_member, "top_role", None)
        top_role_name = getattr(top_role, "name", "") if top_role is not None else ""
        if str(top_role_name or "").strip() == "@everyone":
            top_role_name = ""
        return RosterMember(
            user_id=uid,
            card=nick,
            nickname=nickname,
            role=role,
            title=sanitize_roster_text(top_role_name or ""),
            join_time=_timestamp_to_int(getattr(dc_member, "joined_at", None)),
            shut_up_until=_timestamp_to_int(getattr(dc_member, "timed_out_until", None)),
            is_robot=bool(getattr(dc_member, "bot", False)),
        )

    async def _fetch_discord(
        self,
        event: Any,
        guild: Any,
        group_id: str,
        *,
        platform_family: str = "discord",
    ) -> GroupRosterSnapshot | None:
        if guild is None:
            return await self._fetch_standard_event_group(event, group_id, platform_family=platform_family)
        channel = getattr(getattr(getattr(event, "message_obj", None), "raw_message", None), "channel", None)
        owner_id = _normalize_id(getattr(guild, "owner_id", None))
        if channel is not None:
            # Pycord filters TextChannel.members by view_channel. Never fall back to
            # guild.members or get_group() when a restricted channel has no roster.
            if str(channel.id) != group_id or getattr(channel, "guild", None) is not guild:
                raise ValueError("Discord roster belongs to another channel")
            raw_members = channel.members
            group_name = sanitize_roster_text(channel.name)
            member_count = len(raw_members) if guild.chunked else None
        else:
            group_name = sanitize_roster_text(getattr(guild, "name", None) or "")
            raw_count = getattr(guild, "member_count", None)
            member_count = raw_count if isinstance(raw_count, int) and not isinstance(raw_count, bool) else None
            raw_members = getattr(guild, "members", None) or ()
        members_list: list[RosterMember] = []
        by_id: dict[str, RosterMember] = {}
        admin_ids: list[str] = []
        for item in raw_members:
            parsed = self._parse_discord_member(item, owner_id=owner_id)
            if parsed is None or parsed.user_id in by_id:
                continue
            by_id[parsed.user_id] = parsed
            members_list.append(parsed)
            if parsed.role == "owner" and not owner_id:
                owner_id = parsed.user_id
            elif parsed.role == "admin":
                admin_ids.append(parsed.user_id)
        if not members_list and channel is None:
            std = await self._fetch_standard_event_group(event, group_id, platform_family=platform_family)
            if std is not None:
                return std
        completeness = "full" if members_list else "metadata_and_observed_only"
        if channel is not None:
            if owner_id not in by_id:
                owner_id = ""
            if not guild.chunked:
                completeness = "metadata_and_observed_only"
        return GroupRosterSnapshot(
            platform_family=platform_family,
            group_id=group_id,
            group_name=group_name,
            member_count=member_count if member_count is not None else (len(members_list) or None),
            owner_id=owner_id,
            admin_ids=tuple(admin_ids),
            members=tuple(members_list),
            by_id=by_id,
            completeness=completeness,
            source="live",
            fetched_at_mono=self._mono(),
            fetched_at_wall=self._wall(),
            platform_roster_supported=True,
        )

    async def _fetch_standard_event_group(
        self,
        event: Any,
        group_id: str,
        *,
        platform_family: str,
    ) -> GroupRosterSnapshot | None:
        getter = getattr(event, "get_group", None)
        if not callable(getter):
            return None
        try:
            group_obj = getter()
            if inspect.isawaitable(group_obj):
                group_obj = await asyncio.wait_for(group_obj, timeout=self.api_timeout_seconds)
        except Exception:
            return None
        if group_obj is None:
            return None

        group_name = sanitize_roster_text(getattr(group_obj, "group_name", None) or "")
        owner_id = _normalize_id(getattr(group_obj, "group_owner", None))
        raw_admins = getattr(group_obj, "group_admins", None) or ()
        admin_set = {_normalize_id(item) for item in raw_admins if _normalize_id(item)}
        raw_count = getattr(group_obj, "member_count", None)
        member_count = raw_count if isinstance(raw_count, int) and not isinstance(raw_count, bool) and raw_count >= 0 else None
        raw_members = getattr(group_obj, "members", None) or ()

        members_list: list[RosterMember] = []
        by_id: dict[str, RosterMember] = {}
        for item in raw_members:
            if isinstance(item, Mapping):
                uid = _normalize_id(item.get("user_id") or item.get("id"))
                raw_card = item.get("card") or ""
                raw_nick = item.get("nickname") or item.get("name") or ""
                raw_role = item.get("role") or ""
            else:
                uid = _normalize_id(getattr(item, "user_id", None) or getattr(item, "id", None))
                raw_card = getattr(item, "card", None) or ""
                raw_nick = getattr(item, "nickname", None) or getattr(item, "name", None) or ""
                raw_role = getattr(item, "role", None) or ""
            if not uid or uid in by_id:
                continue
            role = _normalize_role(raw_role) if raw_role else (
                "owner" if uid == owner_id else ("admin" if uid in admin_set else "member")
            )
            member = RosterMember(
                user_id=uid,
                card=sanitize_roster_text(raw_card),
                nickname=sanitize_roster_text(raw_nick),
                role=role,
            )
            by_id[uid] = member
            members_list.append(member)

        if members_list:
            completeness = "full"
            supported = True
        elif member_count is not None or owner_id or admin_set:
            completeness = "metadata_and_observed_only"
            supported = True
        else:
            # Base AstrMessageEvent.get_group() only echoes group_id (or minimal name) with no roster API.
            return GroupRosterSnapshot(
                platform_family=platform_family,
                group_id=group_id,
                group_name=group_name,
                completeness="observed_only",
                source="observed_fallback",
                fetched_at_mono=self._mono(),
                fetched_at_wall=self._wall(),
                platform_roster_supported=False,
            )

        return GroupRosterSnapshot(
            platform_family=platform_family,
            group_id=group_id,
            group_name=group_name,
            member_count=member_count if member_count is not None else len(members_list),
            owner_id=owner_id,
            admin_ids=tuple(sorted(admin_set)),
            members=tuple(members_list),
            by_id=by_id,
            completeness=completeness,
            source="live",
            fetched_at_mono=self._mono(),
            fetched_at_wall=self._wall(),
            platform_roster_supported=supported,
        )


# ---------------------------------------------------------------------------
# Host-scoped shared service resolver
# ---------------------------------------------------------------------------

def group_roster_service(owner: Any) -> GroupRosterService:
    """Return or lazily attach one shared ``GroupRosterService`` on a host controller/app."""
    if owner is None:
        return GroupRosterService()
    existing = getattr(owner, "group_roster", None)
    if isinstance(existing, GroupRosterService):
        return existing
    existing = getattr(owner, "_group_roster", None)
    if isinstance(existing, GroupRosterService):
        return existing
    # Check nested session/application if passed a controller.
    session = getattr(owner, "session", None)
    app = getattr(session, "application", None) if session is not None else None
    app_roster = getattr(app, "group_roster", None) if app is not None else None
    if isinstance(app_roster, GroupRosterService):
        try:
            setattr(owner, "_group_roster", app_roster)
        except (AttributeError, TypeError):
            pass
        return app_roster
    service = GroupRosterService()
    try:
        setattr(owner, "_group_roster", service)
    except (AttributeError, TypeError):
        pass
    if app is not None and getattr(app, "group_roster", None) is None:
        try:
            setattr(app, "group_roster", service)
        except (AttributeError, TypeError):
            pass
    return service


# ---------------------------------------------------------------------------
# Zero-wordlist 5-tier multi-signal fuzzy search
# ---------------------------------------------------------------------------

def _normalize_search_text(value: str) -> tuple[str, str]:
    """Return ``(nfkc_casefold, alnum_cjk_stripped)`` using Unicode categories (zero wordlists)."""
    norm = unicodedata.normalize("NFKC", value or "").strip().casefold()
    stripped = "".join(ch for ch in norm if unicodedata.category(ch)[:1] in ("L", "N"))
    return norm, stripped


def _is_subsequence(needle: str, haystack: str) -> bool:
    if not needle or len(needle) > len(haystack):
        return False
    it = iter(haystack)
    return all(ch in it for ch in needle)


def _bigram_jaccard(a: str, b: str) -> float:
    if len(a) < 2 or len(b) < 2:
        return 0.0
    set_a = {a[i : i + 2] for i in range(len(a) - 1)}
    set_b = {b[i : i + 2] for i in range(len(b) - 1)}
    if not set_a or not set_b:
        return 0.0
    return len(set_a & set_b) / len(set_a | set_b)


def score_member_match(
    query: str,
    *,
    user_id: str,
    current_names: tuple[str, ...] = (),
    alias_names: tuple[str, ...] = (),
    title: str = "",
) -> int:
    """Zero-wordlist 5-tier multi-signal match score (0 = no match, 100 = exact user_id)."""
    q_trim = (query or "").strip()
    if not q_trim:
        return 0
    if user_id and q_trim == user_id:
        return 100
    q_cf, q_strip = _normalize_search_text(q_trim)
    if not q_cf and not q_strip:
        return 0

    best = 0

    def _score_bucket(names: tuple[str, ...], *, is_current: bool) -> None:
        nonlocal best
        for raw_name in names:
            if not raw_name:
                continue
            n_cf, n_strip = _normalize_search_text(raw_name)
            if not n_cf and not n_strip:
                continue
            # Tier 2: normalized exact equality
            if q_cf and q_cf == n_cf:
                best = max(best, 92 if is_current else 88)
                continue
            # Tier 3: stripped exact (emoji/punct agnostic) or prefix match
            if q_strip and n_strip and q_strip == n_strip:
                best = max(best, 82 if is_current else 78)
                continue
            if q_cf and n_cf.startswith(q_cf):
                best = max(best, 80 if is_current else 76)
                continue
            if q_strip and n_strip and n_strip.startswith(q_strip):
                best = max(best, 77 if is_current else 75)
                continue
            # Tier 4: normalized substring
            if q_cf and q_cf in n_cf:
                best = max(best, 72 if is_current else 66)
                continue
            if q_strip and n_strip and q_strip in n_strip:
                best = max(best, 68 if is_current else 62)
                continue
            # Tier 5: ordered subsequence or character 2-gram Jaccard >= 0.35
            if q_strip and len(q_strip) >= 2 and n_strip:
                if _is_subsequence(q_strip, n_strip):
                    ratio = len(q_strip) / max(len(n_strip), 1)
                    best = max(best, min(58, int(46 + ratio * 12)))
                else:
                    jaccard = _bigram_jaccard(q_strip, n_strip)
                    if jaccard >= 0.35:
                        best = max(best, min(58, int(40 + (jaccard - 0.35) / 0.65 * 18)))

    _score_bucket(current_names, is_current=True)
    extra_aliases = (*alias_names, title) if title else alias_names
    _score_bucket(extra_aliases, is_current=False)
    return best


# ---------------------------------------------------------------------------
# Anti-token-bomb compact JSON serializer & unified 5-action query engine
# ---------------------------------------------------------------------------

def compact_json_capped(payload: dict[str, Any], *, max_bytes: int = MAX_TOOL_JSON_BYTES) -> str:
    """Serialize compact JSON strictly bounded to ``max_bytes`` UTF-8 bytes."""
    doc = dict(payload)

    def _encode(obj: Mapping[str, Any]) -> str:
        return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))

    encoded = _encode(doc)
    if len(encoded.encode("utf-8")) <= max_bytes:
        return encoded

    # Progressively trim expandable list fields until within the hard byte cap.
    list_keys = ("members", "items", "admins", "group_memories", "aliases", "recent_renames")
    for key in list_keys:
        items = doc.get(key)
        if not isinstance(items, list) or not items:
            continue
        trimmed = list(items)
        while trimmed:
            trimmed.pop()
            doc[key] = trimmed
            doc["truncated"] = True
            if key in ("members", "items"):
                doc["has_more"] = True
            encoded = _encode(doc)
            if len(encoded.encode("utf-8")) <= max_bytes:
                return encoded

    # Last-resort minimal envelope guarantee.
    minimal = {
        "ok": bool(doc.get("ok", True)),
        "group_id": str(doc.get("group_id") or ""),
        "truncated": True,
    }
    return _encode(minimal)


def _familiarity_band(active_days: int, msg_count: int) -> str:
    if active_days >= 14 or msg_count >= 120:
        return "熟识"
    if active_days >= 5 or msg_count >= 30:
        return "熟悉"
    if active_days >= 1 or msg_count >= 1:
        return "常见"
    return ""


def _build_fused_records(
    snapshot: GroupRosterSnapshot | None,
    clues: Mapping[str, Mapping[str, Any]],
    network_aliases: Mapping[str, tuple[str, ...]],
    *,
    now_wall: float,
) -> list[dict[str, Any]]:
    """Merge live roster members with group-public acquaintance clues (zero private data)."""
    all_uids: list[str] = []
    seen: set[str] = set()
    if snapshot is not None:
        for member in snapshot.members:
            if member.user_id not in seen:
                seen.add(member.user_id)
                all_uids.append(member.user_id)
    for uid in clues:
        if uid and uid not in seen:
            seen.add(uid)
            all_uids.append(uid)

    records: list[dict[str, Any]] = []
    for uid in all_uids:
        member = snapshot.by_id.get(uid) if snapshot is not None else None
        clue = clues.get(uid) or {}
        in_group = member is not None
        card = member.card if member is not None else sanitize_roster_text(clue.get("group_card") or "")
        nickname = member.nickname if member is not None else sanitize_roster_text(clue.get("platform_nickname") or "")
        admin_nick = sanitize_roster_text(clue.get("admin_nickname") or "")
        title = member.title if member is not None else ""
        role = member.role if member is not None else "member"
        active_days = _int_or_zero(clue.get("group_active_days"))
        msg_count = _int_or_zero(clue.get("group_msg_count"))
        known_in_group = active_days > 0 or msg_count > 0 or bool(clue.get("group_card"))
        familiarity_score = min(100, active_days * 4 + min(40, msg_count // 3)) if known_in_group else 0
        band = _familiarity_band(active_days, msg_count)

        # Deduplicated public aliases excluding primary displayed name.
        display = admin_nick or card or nickname or uid
        alias_pool: list[str] = []
        for candidate in (
            *(clue.get("known_names") or ()),
            *(network_aliases.get(uid) or ()),
            card,
            nickname,
            admin_nick,
        ):
            clean = sanitize_roster_text(candidate) if isinstance(candidate, str) else ""
            if clean and clean != display and clean not in alias_pool:
                alias_pool.append(clean)

        shut_up_until = member.shut_up_until if member is not None else 0
        muted = shut_up_until > int(now_wall)
        records.append({
            "user_id": uid,
            "display": display,
            "card": card,
            "nickname": nickname,
            "admin_nickname": admin_nick,
            "aliases": tuple(alias_pool[:6]),
            "recent_renames": tuple(clue.get("recent_renames") or ())[:3],
            "role": role,
            "title": title,
            "level": member.level if member is not None else "",
            "join_time": member.join_time if member is not None else 0,
            "last_sent_time": member.last_sent_time if member is not None else 0,
            "shut_up_until": shut_up_until,
            "muted": muted,
            "muted_remaining_sec": max(0, shut_up_until - int(now_wall)) if muted else 0,
            "is_robot": member.is_robot if member is not None else False,
            "in_group": in_group,
            "known_in_group": known_in_group,
            "familiarity": familiarity_score,
            "band": band,
            "active_days": active_days,
        })
    return records


def _compact_member_entry(rec: Mapping[str, Any], *, include_familiarity: bool = True) -> dict[str, Any]:
    out: dict[str, Any] = {"uid": rec["user_id"], "name": rec["display"]}
    if rec["nickname"] and rec["nickname"] != rec["display"]:
        out["nick"] = rec["nickname"]
    if rec["aliases"]:
        out["aliases"] = list(rec["aliases"][:3])
    if rec["role"] != "member":
        out["role"] = rec["role"]
    if rec["title"]:
        out["title"] = rec["title"]
    if rec["muted"]:
        out["muted"] = True
        out["muted_sec"] = rec["muted_remaining_sec"]
    if rec["is_robot"]:
        out["bot"] = True
    if include_familiarity and rec["band"]:
        out["band"] = rec["band"]
    if not rec["in_group"]:
        out["in_group"] = False
    return out


async def execute_group_people_query(
    *,
    roster_service: GroupRosterService,
    event: Any,
    group_id: str,
    arguments: Mapping[str, Any],
    clues: Mapping[str, Mapping[str, Any]] = (),
    network_aliases: Mapping[str, tuple[str, ...]] = (),
    call_action=None,
    max_bytes: int = MAX_TOOL_JSON_BYTES,
) -> tuple[dict[str, Any], str]:
    """Execute the unified 5-action group people query with hard anti-token-bomb caps."""
    action = str(arguments.get("action") or "summary").strip().casefold()
    fresh = bool(arguments.get("fresh", False))
    query_text = str(arguments.get("query") or "").strip()
    user_id = _normalize_id(arguments.get("user_id"))
    role_filter = str(arguments.get("role") or "").strip().casefold()
    item_filter = str(arguments.get("filter") or "").strip().casefold()
    sort_by = str(arguments.get("sort") or "").strip().casefold()
    raw_limit = arguments.get("limit", DEFAULT_QUERY_LIMIT)
    try:
        limit = max(1, min(MAX_QUERY_LIMIT, int(raw_limit)))
    except (TypeError, ValueError):
        limit = DEFAULT_QUERY_LIMIT
    try:
        offset = max(0, int(arguments.get("offset", 0) or 0))
    except (TypeError, ValueError):
        offset = 0

    now_wall = roster_service._wall()
    now_mono = roster_service._mono()
    clues_map: Mapping[str, Mapping[str, Any]] = clues if isinstance(clues, Mapping) else {}
    aliases_map: Mapping[str, tuple[str, ...]] = network_aliases if isinstance(network_aliases, Mapping) else {}

    # O(1) member probe shortcut when action="member" with explicit user_id.
    if action == "member" and user_id:
        probed, in_group = await roster_service.probe_member(
            event, user_id, fresh=fresh, call_action=call_action,
        )
        if probed is not None or in_group is not None:
            clue = clues_map.get(user_id) or {}
            snap_stub = GroupRosterSnapshot(
                platform_family=_detect_platform_family(event),
                group_id=group_id,
                members=(probed,) if probed is not None else (),
                by_id={probed.user_id: probed} if probed is not None else {},
                completeness="full" if in_group is not None else "observed_only",
                source="live" if fresh else "cache",
                fetched_at_mono=now_mono,
                fetched_at_wall=now_wall,
                platform_roster_supported=True,
            )
            recs = _build_fused_records(
                snap_stub,
                {user_id: clue} if clue else {},
                aliases_map,
                now_wall=now_wall,
            )
            rec = recs[0] if recs else None
            payload = _format_member_detail(
                group_id=group_id,
                user_id=user_id,
                rec=rec,
                in_group=bool(in_group),
                completeness=snap_stub.completeness,
                source=snap_stub.source,
                cache_age_sec=0,
            )
            return payload, compact_json_capped(payload, max_bytes=max_bytes)

    snapshot = await roster_service.get_snapshot(
        event,
        fresh=fresh,
        call_action=call_action,
        group_id=group_id,
    )
    records = _build_fused_records(snapshot, clues_map, aliases_map, now_wall=now_wall)
    age_sec = snapshot.cache_age_sec(now_mono)
    common = {
        "ok": True,
        "action": action,
        "group_id": group_id,
        "completeness": snapshot.completeness,
        "source": snapshot.source,
        "cache_age_sec": age_sec,
    }
    if not snapshot.platform_roster_supported:
        common["platform_roster_supported"] = False

    if action == "summary":
        owner_rec = next((r for r in records if r["role"] == "owner"), None)
        admins = [_compact_member_entry(r, include_familiarity=False)
                  for r in records if r["role"] == "admin"][:20]
        muted_count = sum(1 for r in records if r["muted"])
        regulars_count = sum(1 for r in records if r["known_in_group"])
        payload: dict[str, Any] = {
            **common,
            "group_name": snapshot.group_name,
            "member_count": snapshot.member_count if snapshot.member_count is not None else len(records),
            "muted_count": muted_count,
            "regulars_count": regulars_count,
        }
        if snapshot.max_member_count is not None:
            payload["max_member_count"] = snapshot.max_member_count
        if owner_rec is not None:
            payload["owner"] = _compact_member_entry(owner_rec, include_familiarity=False)
        if admins:
            payload["admins"] = admins
        return payload, compact_json_capped(payload, max_bytes=max_bytes)

    if action == "regulars":
        known = [r for r in records if r["known_in_group"]]
        if sort_by == "recent_active":
            known.sort(key=lambda r: (-r["last_sent_time"], -r["familiarity"], r["user_id"]))
        else:
            known.sort(key=lambda r: (-r["familiarity"], -r["last_sent_time"], -int(r["in_group"]), r["user_id"]))
        page = known[offset : offset + limit]
        payload = {
            **common,
            "total": len(known),
            "has_more": (offset + len(page)) < len(known),
            "members": [_compact_member_entry(r) for r in page],
        }
        return payload, compact_json_capped(payload, max_bytes=max_bytes)

    if action == "search":
        if not query_text:
            payload = {**common, "ok": False, "error": "query_required", "members": []}
            return payload, compact_json_capped(payload, max_bytes=max_bytes)
        pool = _apply_role_and_filter(records, role_filter=role_filter, item_filter=item_filter, now_wall=now_wall)
        scored: list[tuple[int, dict[str, Any]]] = []
        for rec in pool:
            score = score_member_match(
                query_text,
                user_id=rec["user_id"],
                current_names=(rec["card"], rec["nickname"], rec["admin_nickname"]),
                alias_names=rec["aliases"],
                title=rec["title"],
            )
            if score > 0:
                scored.append((score, rec))
        scored.sort(
            key=lambda pair: (
                -pair[0],
                -int(pair[1]["in_group"]),
                -pair[1]["familiarity"],
                -pair[1]["last_sent_time"],
                _ROLE_RANK.get(pair[1]["role"], 2),
                pair[1]["user_id"],
            )
        )
        page_items = [pair[1] for pair in scored[offset : offset + limit]]
        payload = {
            **common,
            "query": sanitize_roster_text(query_text),
            "total_matched": len(scored),
            "has_more": (offset + len(page_items)) < len(scored),
            "members": [_compact_member_entry(r) for r in page_items],
        }
        return payload, compact_json_capped(payload, max_bytes=max_bytes)

    if action == "member":
        target_rec = None
        if user_id:
            target_rec = next((r for r in records if r["user_id"] == user_id), None)
        elif query_text:
            scored = []
            for rec in records:
                sc = score_member_match(
                    query_text,
                    user_id=rec["user_id"],
                    current_names=(rec["card"], rec["nickname"], rec["admin_nickname"]),
                    alias_names=rec["aliases"],
                    title=rec["title"],
                )
                if sc > 0:
                    scored.append((sc, rec))
            scored.sort(
                key=lambda pair: (
                    -pair[0],
                    -int(pair[1]["in_group"]),
                    -pair[1]["familiarity"],
                    -pair[1]["last_sent_time"],
                    _ROLE_RANK.get(pair[1]["role"], 2),
                    pair[1]["user_id"],
                )
            )
            if scored:
                target_rec = scored[0][1]
        if target_rec is None:
            payload = {
                **common,
                "found": False,
                "in_group": False if snapshot.completeness == "full" else None,
            }
            return payload, compact_json_capped(payload, max_bytes=max_bytes)
        payload = _format_member_detail(
            group_id=group_id,
            user_id=target_rec["user_id"],
            rec=target_rec,
            in_group=target_rec["in_group"],
            completeness=snapshot.completeness,
            source=snapshot.source,
            cache_age_sec=age_sec,
        )
        return payload, compact_json_capped(payload, max_bytes=max_bytes)

    # action == "list" (default fallback)
    pool = _apply_role_and_filter(records, role_filter=role_filter, item_filter=item_filter, now_wall=now_wall)
    if sort_by == "familiarity":
        pool.sort(key=lambda r: (-r["familiarity"], -r["last_sent_time"], r["user_id"]))
    elif sort_by == "join_time" or item_filter == "recent_joined":
        pool.sort(key=lambda r: (-r["join_time"], r["user_id"]))
    elif sort_by == "role":
        pool.sort(key=lambda r: (_ROLE_RANK.get(r["role"], 2), -r["familiarity"], -r["last_sent_time"], r["user_id"]))
    elif item_filter == "inactive":
        pool.sort(key=lambda r: (r["last_sent_time"] or 0, r["user_id"]))
    else:
        pool.sort(key=lambda r: (-r["last_sent_time"], -r["familiarity"], _ROLE_RANK.get(r["role"], 2), r["user_id"]))
    page = pool[offset : offset + limit]
    payload = {
        **common,
        "total_matched": len(pool),
        "has_more": (offset + len(page)) < len(pool),
        "members": [_compact_member_entry(r) for r in page],
    }
    return payload, compact_json_capped(payload, max_bytes=max_bytes)


def _apply_role_and_filter(
    records: list[dict[str, Any]],
    *,
    role_filter: str,
    item_filter: str,
    now_wall: float,
) -> list[dict[str, Any]]:
    pool = list(records)
    if role_filter == "staff":
        pool = [r for r in pool if r["role"] in ("owner", "admin")]
    elif role_filter in _VALID_ROLES:
        pool = [r for r in pool if r["role"] == role_filter]

    if item_filter == "muted":
        pool = [r for r in pool if r["muted"]]
    elif item_filter == "titled":
        pool = [r for r in pool if r["title"]]
    elif item_filter == "recent_joined":
        pool = [r for r in pool if r["join_time"] > 0]
    elif item_filter == "recent_active":
        cutoff = int(now_wall) - 7 * 86400
        pool = [r for r in pool if r["last_sent_time"] >= cutoff]
    elif item_filter == "inactive":
        cutoff = int(now_wall) - 30 * 86400
        pool = [r for r in pool if r["in_group"] and (r["last_sent_time"] == 0 or r["last_sent_time"] < cutoff)]
    elif item_filter == "bots":
        pool = [r for r in pool if r["is_robot"]]
    elif item_filter == "known_only":
        pool = [r for r in pool if r["known_in_group"]]
    return pool


def _format_member_detail(
    *,
    group_id: str,
    user_id: str,
    rec: Mapping[str, Any] | None,
    in_group: bool,
    completeness: str,
    source: str,
    cache_age_sec: int,
) -> dict[str, Any]:
    base: dict[str, Any] = {
        "ok": True,
        "action": "member",
        "group_id": group_id,
        "uid": user_id,
        "found": rec is not None,
        "in_group": in_group,
        "completeness": completeness,
        "source": source,
        "cache_age_sec": cache_age_sec,
    }
    if rec is None:
        base["known_in_this_group"] = False
        return base
    base["known_in_this_group"] = bool(rec["known_in_group"])
    if rec["card"]:
        base["card"] = rec["card"]
    if rec["nickname"]:
        base["nick"] = rec["nickname"]
    if rec["admin_nickname"]:
        base["admin_nick"] = rec["admin_nickname"]
    if rec["role"] != "member":
        base["role"] = rec["role"]
    if rec["title"]:
        base["title"] = rec["title"]
    if rec["level"]:
        base["level"] = rec["level"]
    join_date = _format_iso_date(rec["join_time"])
    if join_date:
        base["join_date"] = join_date
    last_date = _format_iso_date(rec["last_sent_time"])
    if last_date:
        base["last_active_date"] = last_date
    if rec["muted"]:
        base["muted"] = True
        base["muted_remaining_sec"] = rec["muted_remaining_sec"]
    if rec["is_robot"]:
        base["bot"] = True
    if rec["band"]:
        base["familiarity_band"] = rec["band"]
    if rec["aliases"]:
        base["known_aliases"] = list(rec["aliases"])
    if rec["recent_renames"]:
        base["recent_renames"] = list(rec["recent_renames"])
    return base


# ---------------------------------------------------------------------------
# Single-install Layer-2 <group_regulars> anchor renderer (zero volatile counts)
# ---------------------------------------------------------------------------

def render_group_regulars_anchor(
    clues: Mapping[str, Mapping[str, Any]],
    *,
    limit: int = GROUP_REGULARS_LIMIT,
    max_chars: int = GROUP_REGULARS_MAX_CHARS,
    tool_name: str = "companion_v2_group_people",
) -> str:
    """Render a zero-volatile-counter ``<group_regulars>`` anchor strictly <= ``max_chars``."""
    if not isinstance(clues, Mapping) or not clues:
        return ""
    ranked = []
    for uid, clue in clues.items():
        if not isinstance(clue, Mapping):
            continue
        days = _int_or_zero(clue.get("group_active_days"))
        msgs = _int_or_zero(clue.get("group_msg_count"))
        primary = sanitize_roster_text(
            clue.get("admin_nickname") or clue.get("group_card") or clue.get("platform_nickname") or ""
        )
        if not primary or (days <= 0 and msgs <= 0 and not clue.get("group_card")):
            continue
        band = _familiarity_band(days, msgs) or "常见"
        aliases = []
        for raw_alias in (clue.get("known_names") or ()):
            clean = sanitize_roster_text(raw_alias) if isinstance(raw_alias, str) else ""
            if clean and clean != primary and clean not in aliases:
                aliases.append(clean)
        ranked.append((days, msgs, str(uid), primary, aliases[:1], band))

    if not ranked:
        return ""
    ranked.sort(key=lambda item: (-item[0], -item[1], item[2]))

    header = '<group_regulars scope="current_group_public">\n本群常见熟人（不含私聊关系，仅作自然参考）：'
    footer = f"（更多群友或详情可调用 {tool_name} 查询）\n</group_regulars>"
    budget = max(120, int(max_chars))
    overhead = len(header) + len(footer) + 2
    if overhead >= budget:
        return ""

    lines: list[str] = []
    used = overhead
    for _days, _msgs, _uid, primary, aliases, band in ranked[: max(1, int(limit))]:
        alias_part = f"｜也叫：{aliases[0]}" if aliases else ""
        line = f"- {primary}{alias_part}（{band}）"
        needed = len(line) + 1
        if used + needed > budget:
            break
        lines.append(line)
        used += needed

    if not lines:
        return ""
    rendered = "\n".join((header, *lines, footer))
    return rendered if len(rendered) <= budget else ""


def cached_group_people(application, context, *, member_ids=None):
    """Read cached member names for the group timeline or specific mentions."""
    names: dict[str, str] = {}
    members = {}
    scope = getattr(context, "scope", None)
    if scope is None:
        return names, members
    roster = getattr(application, "group_roster", None)
    if roster is not None and callable(getattr(roster, "peek_cached", None)):
        try:
            snap = roster.peek_cached(
                str(scope.platform),
                str(scope.account_id or scope.bot_id),
                str(scope.native_scope_id),
                allow_stale=True,
            )
            roster_members = getattr(snap, "members", ()) or ()
            by_id = getattr(snap, "by_id", None)
            if member_ids is not None and by_id:
                roster_members = (by_id[uid] for uid in member_ids if uid in by_id)
            for member in roster_members:
                uid = str(getattr(member, "user_id", "") or "").strip()
                if member_ids is not None and uid not in member_ids:
                    continue
                dn = member.display_name() if callable(getattr(member, "display_name", None)) else ""
                if uid and dn:
                    names[uid] = sanitize_roster_text(dn)
                    members[uid] = member
        except Exception:
            pass
    elif roster is not None and callable(getattr(roster, "cached_display_names", None)):
        try:
            cached = roster.cached_display_names(
                str(scope.platform),
                str(scope.bot_id),
                str(scope.native_scope_id),
            )
            if isinstance(cached, Mapping):
                for key, val in cached.items():
                    if member_ids is not None and str(key) not in member_ids:
                        continue
                    if isinstance(val, str) and val.strip():
                        names[str(key)] = sanitize_roster_text(val)
        except Exception:
            pass
    return names, members


def render_active_group_people_cards(
    target_uids,
    *,
    clues: Mapping[str, Mapping[str, Any]] | None = None,
    roster_members: Mapping[str, Any] | None = None,
    display_names: Mapping[str, str] | None = None,
    roles_by_uid: Mapping[str, str] | None = None,
    skip_uids=(),
    max_people: int = 3,
    max_chars: int = 360,
) -> str:
    """Render up to 3 compact active-thread group member cards (speaker / @ / quoted)."""
    skip = {str(uid).strip() for uid in (skip_uids or ()) if str(uid).strip()}
    ordered: list[str] = []
    for raw in target_uids or ():
        uid = str(raw or "").strip()
        if not uid or uid in skip or uid in ordered:
            continue
        ordered.append(uid)
        if len(ordered) >= max(1, min(3, int(max_people))):
            break
    if not ordered:
        return ""
    clues_map = clues if isinstance(clues, Mapping) else {}
    roster_map = roster_members if isinstance(roster_members, Mapping) else {}
    names_map = display_names if isinstance(display_names, Mapping) else {}
    tag_map = roles_by_uid if isinstance(roles_by_uid, Mapping) else {}
    header = '<group_active_people scope="current_group_public">\n本轮提及/相关群友简卡（不含私聊隐私）：'
    footer = "</group_active_people>"
    budget = max(120, int(max_chars))
    used = len(header) + len(footer) + 2
    lines: list[str] = []
    for uid in ordered:
        clue = clues_map.get(uid) if isinstance(clues_map.get(uid), Mapping) else {}
        member = roster_map.get(uid)
        primary = ""
        if clue:
            primary = sanitize_roster_text(
                clue.get("admin_nickname") or clue.get("group_card") or clue.get("platform_nickname")
                or clue.get("display_name") or clue.get("address_name") or ""
            )
        if not primary and member is not None and callable(getattr(member, "display_name", None)):
            primary = sanitize_roster_text(member.display_name())
        if not primary and uid in names_map:
            primary = sanitize_roster_text(names_map[uid])
        if not primary:
            continue
        tags: list[str] = []
        rel_tag = str(tag_map.get(uid) or "").strip()
        if rel_tag:
            tags.append(rel_tag)
        role_val = _normalize_role(getattr(member, "role", "")) if member is not None else ""
        if role_val == "owner":
            tags.append("群主")
        elif role_val == "admin":
            tags.append("管理")
        days = _int_or_zero(clue.get("group_active_days")) if clue else 0
        msgs = _int_or_zero(clue.get("group_msg_count")) if clue else 0
        band = _familiarity_band(days, msgs) if (days > 0 or msgs > 0) else ""
        if band:
            tags.append(band)
        aliases = []
        if clue:
            for raw_alias in (clue.get("known_names") or ()):
                clean = sanitize_roster_text(raw_alias) if isinstance(raw_alias, str) else ""
                if clean and clean != primary and clean not in aliases:
                    aliases.append(clean)
        alias_part = f"｜也叫：{aliases[0]}" if aliases else ""
        tag_part = f"（{' · '.join(tags)}）" if tags else ""
        tail = f"(*{uid[-4:]})" if len(uid) >= 4 else ""
        line = f"- {primary}{tail}{alias_part}{tag_part}"
        if used + len(line) + 1 > budget:
            break
        lines.append(line)
        used += len(line) + 1
    if not lines:
        return ""
    rendered = "\n".join((header, *lines, footer))
    return rendered if len(rendered) <= budget else ""


def external_handles_group_people(application: Any, event: Any = None) -> bool:
    """Return True when an active external memory provider declares ``handles_group_people=True``."""
    from companion_v2.adapters.astrbot.memory_providers import memory_provider_registry

    candidates: list[Any] = []
    reg_attr = getattr(application, "memory_provider_registry", None)
    if callable(reg_attr):
        try:
            candidates.append(reg_attr())
        except Exception:
            pass
    elif reg_attr is not None:
        candidates.append(reg_attr)
    for host_ctx in (
        getattr(application, "host_context", None),
        getattr(application, "context", None),
        getattr(event, "context", None),
    ):
        if host_ctx is not None:
            candidates.append(memory_provider_registry(host_ctx))
    for reg in candidates:
        if reg is None:
            continue
        checker = getattr(reg, "handles_group_people", None)
        if callable(checker):
            try:
                if checker() is True:
                    return True
            except Exception:
                continue
    return False


def _format_duration_brief(seconds: int) -> str:
    secs = max(0, int(seconds))
    if secs < 60:
        return f"{secs}秒"
    minutes = secs // 60
    if minutes < 60:
        return f"{minutes}分钟"
    hours = minutes // 60
    rem_min = minutes % 60
    if hours < 24:
        return f"{hours}小时{rem_min}分" if rem_min else f"{hours}小时"
    days = hours // 24
    return f"{days}天"


async def format_group_members_command(
    controller: Any,
    event: Any,
    target: Any,
    argument: str = "",
) -> str:
    """Format the read-only ``陪伴群 成员 [关键词|管理|熟人|禁言]`` manual command reply.

    Gracefully serves both single-install (PC-only) and dual-install (PC + MC)
    deployments with zero LLM tokens and a bounded message length.
    """
    started = time.monotonic()
    arg = str(argument or "").strip()
    folded = arg.casefold()
    group_id = _normalize_id(getattr(target, "group_id", None)) or _extract_event_route(event)[3]
    if not group_id:
        return "未识别到当前群号，请在群聊中使用「陪伴群 成员」。"

    session = getattr(controller, "session", None)
    application = getattr(session, "application", None) if session is not None else None
    runtime = getattr(controller, "runtime", None) or (
        getattr(session, "runtime", None) if session is not None else None
    )
    roster = group_roster_service(controller)
    dual_install = external_handles_group_people(
        application if application is not None else controller,
        event,
    )

    clues: dict[str, dict] = {}
    get_persona = getattr(controller, "persona_mapping_for_event", None)
    if runtime is not None and callable(get_persona):
        from companion_v2.memory.person.service import read_group_person_clues
        try:
            persona = await get_persona(event)
            if persona is not None and persona.bot_id == target.bot_id:
                clues = await asyncio.to_thread(
                    read_group_person_clues, runtime, group_id,
                    platform=target.platform_id, account_id=target.account_id, bot_id=target.bot_id,
                    role_id=persona.role_id, include_msg_count=True,
                )
        except Exception:
            clues = {}

    if folded in ("", "概览", "统计", "summary", "刷新", "fresh", "--fresh"):
        fresh = folded in ("刷新", "fresh", "--fresh")
        query_args: dict[str, Any] = {"action": "summary", "fresh": fresh}
        mode = "summary"
    elif folded in ("管理", "管理员", "群主", "admin", "admins", "staff", "--admins"):
        query_args = {"action": "list", "role": "staff", "sort": "role", "limit": 25}
        mode = "staff"
    elif folded in ("熟人", "常客", "regulars", "--regulars"):
        query_args = {"action": "regulars", "limit": 15}
        mode = "regulars"
    elif folded in ("禁言", "muted", "--muted"):
        query_args = {"action": "list", "filter": "muted", "limit": 25}
        mode = "muted"
    else:
        query_args = {"action": "search", "query": arg, "limit": 15}
        mode = "search"

    payload, _ = await execute_group_people_query(
        roster_service=roster,
        event=event,
        group_id=group_id,
        arguments=query_args,
        clues=clues,
        max_bytes=4096,
    )
    elapsed_ms = max(1, int((time.monotonic() - started) * 1000))
    source_label = {
        "live": "实时拉取",
        "cache": f"缓存({payload.get('cache_age_sec', 0)}s)",
        "stale_cache": "陈旧缓存兜底",
        "observed_fallback": "已观测成员降级",
    }.get(str(payload.get("source") or ""), "本地")
    mode_tag = "双装协同" if dual_install else "内置名录"

    lines: list[str] = []
    if mode == "summary":
        gname = str(payload.get("group_name") or "").strip()
        title_name = f"{gname}({group_id})" if gname else f"群 {group_id}"
        count = payload.get("member_count")
        max_count = payload.get("max_member_count")
        count_str = f"{count}/{max_count}" if (count is not None and max_count) else str(count if count is not None else "未知")
        lines.append(f"【群成员概览】{title_name} · {mode_tag} · {source_label} {elapsed_ms}ms")
        lines.append(f"• 成员总数：{count_str}｜本群熟人：{payload.get('regulars_count', 0)}｜当前禁言：{payload.get('muted_count', 0)}")
        owner = payload.get("owner")
        if isinstance(owner, Mapping):
            lines.append(f"• 群主：{owner.get('name', '')}({owner.get('uid', '')})")
        admins = payload.get("admins") or ()
        if admins:
            admin_names = "、".join(f"{a.get('name', '')}({a.get('uid', '')})" for a in admins[:8])
            extra = f" 等共{len(admins)}人" if len(admins) > 8 else ""
            lines.append(f"• 管理员：{admin_names}{extra}")
        if payload.get("platform_roster_supported") is False:
            lines.append("• 说明：当前平台不支持拉取完整成员名册，以下仅展示已观测成员。")
        lines.append("用法：陪伴群 成员 [关键词|管理|熟人|禁言|刷新]")
    elif mode == "staff":
        members = payload.get("members") or ()
        lines.append(f"【群主与管理员】（共 {payload.get('total_matched', len(members))} 人 · {source_label} {elapsed_ms}ms）")
        if not members:
            lines.append("暂未读取到群主或管理员信息。")
        for m in members[:20]:
            role_cn = "群主" if m.get("role") == "owner" else "管理"
            title_part = f"「{m['title']}」" if m.get("title") else ""
            lines.append(f"• [{role_cn}] {m.get('name', '')}({m.get('uid', '')}){title_part}")
    elif mode == "regulars":
        members = payload.get("members") or ()
        lines.append(f"【本群熟人】（共 {payload.get('total', len(members))} 人 · {mode_tag} {elapsed_ms}ms）")
        if not members:
            lines.append("本群暂时还没有累计出常见熟人记录。")
        for m in members[:15]:
            aliases = m.get("aliases") or ()
            alias_part = f"｜也叫：{'/'.join(aliases[:2])}" if aliases else ""
            band_part = f"（{m['band']}）" if m.get("band") else ""
            lines.append(f"• {m.get('name', '')}({m.get('uid', '')}){alias_part}{band_part}")
    elif mode == "muted":
        members = payload.get("members") or ()
        lines.append(f"【当前禁言成员】（共 {payload.get('total_matched', len(members))} 人 · {source_label} {elapsed_ms}ms）")
        if not members:
            lines.append("当前群内没有被禁言的成员。")
        for m in members[:20]:
            rem = _format_duration_brief(int(m.get("muted_sec") or 0))
            lines.append(f"• {m.get('name', '')}({m.get('uid', '')}) · 剩余约 {rem}")
    else:
        members = payload.get("members") or ()
        clean_q = sanitize_roster_text(arg)
        lines.append(f"【群成员搜索「{clean_q}」】（命中 {payload.get('total_matched', len(members))} 人 · {source_label} {elapsed_ms}ms）")
        if not members:
            lines.append(f"未找到匹配「{clean_q}」的群成员。")
        for m in members[:15]:
            tags = []
            if m.get("role") == "owner":
                tags.append("群主")
            elif m.get("role") == "admin":
                tags.append("管理")
            if m.get("title"):
                tags.append(str(m["title"]))
            if m.get("band"):
                tags.append(str(m["band"]))
            if m.get("muted"):
                tags.append("禁言中")
            tag_str = f" [{'/'.join(tags)}]" if tags else ""
            nick_str = f" (昵称:{m['nick']})" if m.get("nick") else ""
            lines.append(f"• {m.get('name', '')}{nick_str}({m.get('uid', '')}){tag_str}")

    output = "\n".join(lines)
    if len(output) > 1200:
        output = output[:1190].rstrip() + "\n…（已截断）"
    return output


__all__ = [
    "API_TIMEOUT_SECONDS",
    "DEFAULT_QUERY_LIMIT",
    "DEFAULT_TTL_SECONDS",
    "FRESH_COOLDOWN_SECONDS",
    "GROUP_REGULARS_LIMIT",
    "GROUP_REGULARS_MAX_CHARS",
    "GroupRosterService",
    "GroupRosterSnapshot",
    "MAX_CACHED_GROUPS",
    "MAX_QUERY_LIMIT",
    "MAX_TOOL_JSON_BYTES",
    "RosterMember",
    "STALE_WHILE_ERROR_SECONDS",
    "compact_json_capped",
    "execute_group_people_query",
    "external_handles_group_people",
    "format_group_members_command",
    "group_roster_service",
    "render_active_group_people_cards",
    "render_group_regulars_anchor",
    "sanitize_roster_text",
    "score_member_match",
]
