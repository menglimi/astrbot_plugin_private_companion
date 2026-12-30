"""Pure-domain shared-activity diary & reminiscence seeds (Together + Native Games).

When a Together watch/read/call session or a Native Game finishes, emit one
bounded, factual ``SharedActivityDiarySeed`` record into ``runtime_metadata``
(zero extra LLM calls, zero SQLite schema migration) with rolling 30-day TTL
pruning. Evening diary writing and reminiscence contacts read these seeds
directly while preserving strict per-window ``scope_key`` isolation.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import json
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from companion_v2.execution.models import digest, encode, stamp


SHARED_ACTIVITY_SEED_PREFIX = "shared-activity-diary-seed.v1:"
MAX_SEEDS_PER_DAY = 16
MAX_SEED_RETENTION_DAYS = 30
ACTIVITY_KINDS = frozenset({"together_watch", "together_read", "together_call", "game_completed"})
SEED_OUTCOMES = frozenset({"bot_win", "player_win", "draw", "completed", "milestone"})
_LOCAL_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

_GAME_LABELS = {
    "gomoku": "五子棋",
    "xiangqi": "中国象棋",
    "tictactoe": "井字棋",
    "turtle_soup": "海龟汤",
    "pig_dice": "掷骰竞分",
    "draw_guess": "你画我猜",
    "blackjack": "二十一点",
}


def _clean(value: object, *, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.replace("\x00", "").split()).strip()[:limit]


def _normalize_local_date(value: str | date) -> str:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if not isinstance(value, str) or _LOCAL_DATE_RE.fullmatch(value.strip()) is None:
        raise ValueError("local_date must be YYYY-MM-DD")
    cleaned = value.strip()
    if date.fromisoformat(cleaned).isoformat() != cleaned:
        raise ValueError("local_date is invalid")
    return cleaned


def _normalize_timestamp(value: str | datetime) -> str:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return stamp(value)
    if isinstance(value, str) and value.strip():
        return value.strip()[:64]
    return stamp(datetime.now(timezone.utc))


@dataclass(frozen=True)
class SharedActivityDiarySeed:
    """One factual shared-activity record for evening diaries and later reminiscence."""

    seed_id: str
    owner_key: str
    scope_key: str
    activity_kind: str
    local_date: str
    title: str
    summary: str
    outcome: str = "completed"
    mood_tone: str = "warm"
    reminiscence_hook: str = ""
    created_at: str = ""
    metadata: tuple[tuple[str, str], ...] = ()

    def __post_init__(self):
        if not isinstance(self.seed_id, str) or not self.seed_id.strip() or len(self.seed_id) > 128:
            raise ValueError("seed_id must be a bounded non-empty string")
        if not isinstance(self.owner_key, str) or not self.owner_key.strip() or len(self.owner_key) > 128:
            raise ValueError("owner_key must be a bounded non-empty string")
        if not isinstance(self.scope_key, str) or not self.scope_key.strip() or len(self.scope_key) > 256:
            raise ValueError("scope_key must be a bounded non-empty string")
        if self.activity_kind not in ACTIVITY_KINDS:
            raise ValueError(f"unsupported activity_kind: {self.activity_kind}")
        object.__setattr__(self, "local_date", _normalize_local_date(self.local_date))
        title = _clean(self.title, limit=120)
        summary = _clean(self.summary, limit=480)
        if not title or not summary:
            raise ValueError("title and summary must not be blank")
        object.__setattr__(self, "title", title)
        object.__setattr__(self, "summary", summary)
        if self.outcome not in SEED_OUTCOMES:
            raise ValueError(f"unsupported outcome: {self.outcome}")
        object.__setattr__(self, "mood_tone", _clean(self.mood_tone, limit=32) or "warm")
        object.__setattr__(self, "reminiscence_hook", _clean(self.reminiscence_hook, limit=240))
        object.__setattr__(self, "created_at", _normalize_timestamp(self.created_at))
        if isinstance(self.metadata, dict):
            pairs = tuple(sorted((_clean(str(k), limit=48), _clean(str(v), limit=160))
                                 for k, v in self.metadata.items() if str(k).strip()))
            object.__setattr__(self, "metadata", pairs[:16])

    def to_dict(self) -> dict:
        return {
            "seed_id": self.seed_id,
            "owner_key": self.owner_key,
            "scope_key": self.scope_key,
            "activity_kind": self.activity_kind,
            "local_date": self.local_date,
            "title": self.title,
            "summary": self.summary,
            "outcome": self.outcome,
            "mood_tone": self.mood_tone,
            "reminiscence_hook": self.reminiscence_hook,
            "created_at": self.created_at,
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "SharedActivityDiarySeed":
        raw_meta = data.get("metadata")
        meta_pairs = (
            tuple(sorted((str(k), str(v)) for k, v in raw_meta.items()))
            if isinstance(raw_meta, dict) else ()
        )
        return cls(
            seed_id=str(data["seed_id"]),
            owner_key=str(data["owner_key"]),
            scope_key=str(data["scope_key"]),
            activity_kind=str(data["activity_kind"]),
            local_date=str(data["local_date"]),
            title=str(data["title"]),
            summary=str(data["summary"]),
            outcome=str(data.get("outcome") or "completed"),
            mood_tone=str(data.get("mood_tone") or "warm"),
            reminiscence_hook=str(data.get("reminiscence_hook") or ""),
            created_at=str(data.get("created_at") or ""),
            metadata=meta_pairs,
        )

    def to_diary_material(self) -> dict:
        """Project into a concise, structured material record for evening diary writing."""
        return {
            "kind": "shared_activity_diary_seed",
            "seed_id": self.seed_id,
            "activity_kind": self.activity_kind,
            "local_date": self.local_date,
            "title": self.title,
            "summary": self.summary,
            "outcome": self.outcome,
            "mood_tone": self.mood_tone,
            "reminiscence_hook": self.reminiscence_hook,
        }

    def to_reminiscence_material(self, *, days_ago: int) -> dict:
        """Project into a future reminiscence callback candidate."""
        return {
            "kind": "shared_activity_reminiscence",
            "seed_id": self.seed_id,
            "activity_kind": self.activity_kind,
            "local_date": self.local_date,
            "days_ago": max(0, int(days_ago)),
            "title": self.title,
            "summary": self.summary,
            "outcome": self.outcome,
            "hook": self.reminiscence_hook,
        }


def build_together_diary_seed(
    *,
    owner_key: str,
    scope_key: str,
    room_id: str,
    mode: str,
    title: str,
    summary: str = "",
    chapter_or_progress: str = "",
    local_date: str | date,
    observed_at: str | datetime,
    epoch: int = 0,
) -> SharedActivityDiarySeed:
    """Create a deterministic diary seed when a Together watch/read/call session finishes."""
    norm_mode = str(mode or "").strip().lower()
    if norm_mode in {"read", "novel", "book", "reading"}:
        activity_kind = "together_read"
        verb = "一起读了"
        mood = "cozy"
    elif norm_mode in {"call", "voice"}:
        activity_kind = "together_call"
        verb = "一起聊了会儿"
        mood = "warm"
    else:
        activity_kind = "together_watch"
        verb = "一起看了"
        mood = "warm"
    clean_title = _clean(title, limit=100) or ("共读时光" if activity_kind == "together_read" else "一起看片")
    progress = _clean(chapter_or_progress, limit=80)
    clean_summary = _clean(summary, limit=420)
    if not clean_summary:
        clean_summary = f"{verb}《{clean_title}》" + (f"（{progress}）" if progress else "")
    hook = (
        f"写晚间日记或过几天闲聊时，可以自然提一句一起体验《{clean_title}》的印象，不强行复述剧情。"
    )
    iso_date = _normalize_local_date(local_date)
    seed_id = "seed-together-" + digest([owner_key, scope_key, activity_kind, str(room_id), int(epoch), iso_date])[:20]
    meta = [("room_id", _clean(str(room_id), limit=64)), ("mode", norm_mode or "watch"), ("epoch", str(int(epoch)))]
    if progress:
        meta.append(("progress", progress))
    return SharedActivityDiarySeed(
        seed_id=seed_id,
        owner_key=owner_key,
        scope_key=scope_key,
        activity_kind=activity_kind,
        local_date=iso_date,
        title=clean_title,
        summary=clean_summary,
        outcome="completed",
        mood_tone=mood,
        reminiscence_hook=hook,
        created_at=_normalize_timestamp(observed_at),
        metadata=tuple(sorted(meta)),
    )


def build_game_diary_seed(
    *,
    owner_key: str,
    scope_key: str,
    room_id: str,
    game_type: str,
    outcome: str,
    score_summary: str = "",
    moves: int = 0,
    local_date: str | date,
    observed_at: str | datetime,
) -> SharedActivityDiarySeed:
    """Create a deterministic diary seed when a Native Game round completes."""
    norm_game = str(game_type or "").strip().lower()
    label = _GAME_LABELS.get(norm_game, _clean(game_type, limit=40) or "小游戏")
    raw_outcome = str(outcome or "").strip().lower()
    if raw_outcome in {"bot", "bot_win", "ai", "ai_win"}:
        norm_outcome = "bot_win"
        result_phrase = "角色赢下了这一局"
        mood = "proud"
        hook = f"写日记或过几天闲聊时可以带着小得意提一下这盘{label}，别显得刻意炫耀。"
    elif raw_outcome in {"human", "human_win", "player", "player_win", "user", "user_win"}:
        norm_outcome = "player_win"
        result_phrase = "对方赢下了这一局"
        mood = "playful"
        hook = f"写日记或过几天闲聊时可以轻松调侃这盘{label}，顺口说下次再战。"
    elif raw_outcome in {"draw", "tie"}:
        norm_outcome = "draw"
        result_phrase = "双方打成平手"
        mood = "warm"
        hook = f"这盘{label}难分高下，适合写进日记里记一笔。"
    elif raw_outcome in {"cooperative_success", "milestone"}:
        norm_outcome = "milestone"
        result_phrase = "两人配合拿下了这一局"
        mood = "warm"
        hook = f"一起解开这局{label}很有默契，适合留作晚间日记的小片段。"
    else:
        norm_outcome = "completed"
        result_phrase = "一起完成了一局"
        mood = "cozy"
        hook = f"一起玩{label}的过程很轻松，适合留作晚间日记的小片段。"

    clean_score = _clean(score_summary, limit=180)
    move_note = f"（共 {int(moves)} 手）" if isinstance(moves, int) and moves > 0 else ""
    summary = f"一起玩了一局{label}{move_note}，{result_phrase}。" + (f" {clean_score}" if clean_score else "")
    iso_date = _normalize_local_date(local_date)
    seed_id = "seed-game-" + digest([owner_key, scope_key, norm_game, str(room_id), norm_outcome, iso_date, int(moves)])[:20]
    meta = [("room_id", _clean(str(room_id), limit=64)), ("game_type", norm_game or "game")]
    if isinstance(moves, int) and moves > 0:
        meta.append(("moves", str(moves)))
    return SharedActivityDiarySeed(
        seed_id=seed_id,
        owner_key=owner_key,
        scope_key=scope_key,
        activity_kind="game_completed",
        local_date=iso_date,
        title=f"{label}对局",
        summary=summary,
        outcome=norm_outcome,
        mood_tone=mood,
        reminiscence_hook=hook,
        created_at=_normalize_timestamp(observed_at),
        metadata=tuple(sorted(meta)),
    )


def local_date_for(now: datetime, *, application=None, context=None, timezone_name: str | None = None) -> str:
    """Resolve the role's local ISO date from explicit/configured timezone, falling back to UTC."""
    tz_candidates: list[str] = []
    if isinstance(timezone_name, str) and timezone_name.strip():
        tz_candidates.append(timezone_name.strip())
    if application is not None and context is not None:
        role_state = getattr(application, "role_state", None)
        settings_fn = getattr(role_state, "settings", None)
        if callable(settings_fn):
            try:
                settings, _ = settings_fn(context)
                tz = settings.get("planning_timezone") if isinstance(settings, dict) else None
                if isinstance(tz, str) and tz.strip():
                    tz_candidates.append(tz.strip())
            except Exception:
                pass
    if application is not None:
        msg_tz = getattr(getattr(application, "messages", None), "timezone_name", None)
        if isinstance(msg_tz, str) and msg_tz.strip():
            tz_candidates.append(msg_tz.strip())
    aware = now if now.tzinfo is not None else now.replace(tzinfo=timezone.utc)
    for tz_name in tz_candidates:
        try:
            return aware.astimezone(ZoneInfo(tz_name)).date().isoformat()
        except (ZoneInfoNotFoundError, KeyError, ValueError):
            continue
    return aware.date().isoformat()


def _storage_key(owner_key: str, local_date: str) -> str:
    return f"{SHARED_ACTIVITY_SEED_PREFIX}{owner_key}:{local_date}"


def record_shared_activity_diary_seed(
    runtime,
    seed: SharedActivityDiarySeed,
    *,
    retention_days: int = MAX_SEED_RETENTION_DAYS,
) -> SharedActivityDiarySeed:
    """Idempotently persist one seed into ``runtime_metadata`` and prune keys past the retention TTL."""
    key = _storage_key(seed.owner_key, seed.local_date)
    prefix = f"{SHARED_ACTIVITY_SEED_PREFIX}{seed.owner_key}:"
    keep_days = max(1, min(int(retention_days), 365))
    cutoff_date = (date.fromisoformat(seed.local_date) - timedelta(days=keep_days)).isoformat()
    cutoff_key = f"{prefix}{cutoff_date}"
    with runtime.transaction() as connection:
        row = connection.execute("SELECT value FROM runtime_metadata WHERE key = ?", (key,)).fetchone()
        existing: list[dict] = []
        if row is not None:
            try:
                parsed = json.loads(row["value"])
                if isinstance(parsed, dict) and isinstance(parsed.get("seeds"), list):
                    existing = [item for item in parsed["seeds"] if isinstance(item, dict)]
            except (TypeError, ValueError, json.JSONDecodeError):
                existing = []
        updated = [item for item in existing if item.get("seed_id") != seed.seed_id]
        updated.append(seed.to_dict())
        updated = updated[-MAX_SEEDS_PER_DAY:]
        connection.execute(
            """INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
               ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
            (key, encode({"seeds": updated})),
        )
        connection.execute(
            "DELETE FROM runtime_metadata WHERE key >= ? AND key < ?",
            (prefix, cutoff_key),
        )
    try:
        from companion_v2.role_work.life.homeostasis import bump_homeostasis_epoch
        bump_homeostasis_epoch(runtime)
    except Exception:
        pass
    return seed


def get_shared_activity_diary_seed(
    runtime,
    owner_key: str,
    local_date: str,
    seed_id: str,
    *,
    scope_key: str | None = None,
) -> SharedActivityDiarySeed | None:
    """Read one exact seed by ``(owner_key, local_date, seed_id)`` with optional ``scope_key`` check."""
    read_one = getattr(runtime, "read_one", None)
    if not callable(read_one) or not owner_key or not seed_id:
        return None
    try:
        iso = _normalize_local_date(local_date)
    except ValueError:
        return None
    row = read_one("SELECT value FROM runtime_metadata WHERE key = ?", (_storage_key(owner_key, iso),))
    if row is None:
        return None
    try:
        doc = json.loads(row["value"])
    except (TypeError, ValueError, json.JSONDecodeError):
        return None
    raw_list = doc.get("seeds") if isinstance(doc, dict) else None
    if not isinstance(raw_list, list):
        return None
    for entry in raw_list:
        if not isinstance(entry, dict) or entry.get("seed_id") != seed_id:
            continue
        try:
            seed = SharedActivityDiarySeed.from_dict(entry)
        except (KeyError, ValueError, TypeError):
            return None
        if scope_key is not None and seed.scope_key != scope_key:
            return None
        return seed
    return None


def list_shared_activity_diary_seeds(
    runtime,
    owner_key: str,
    *,
    local_date: str | None = None,
    scope_key: str | None = None,
    days: int = 7,
    reference_date: str | date | None = None,
    limit: int = 16,
) -> tuple[SharedActivityDiarySeed, ...]:
    """Read recent shared-activity diary seeds for one role (newest first)."""
    read_one = getattr(runtime, "read_one", None)
    read_all = getattr(runtime, "read_all", None)
    if not callable(read_one) or not callable(read_all) or not owner_key:
        return ()
    capped = max(1, min(int(limit), 64))
    rows = []
    if local_date is not None:
        iso = _normalize_local_date(local_date)
        row = read_one("SELECT key, value FROM runtime_metadata WHERE key = ?", (_storage_key(owner_key, iso),))
        if row is not None:
            rows = [row]
    else:
        prefix = f"{SHARED_ACTIVITY_SEED_PREFIX}{owner_key}:"
        prefix_end = f"{SHARED_ACTIVITY_SEED_PREFIX}{owner_key};"
        rows = read_all(
            "SELECT key, value FROM runtime_metadata WHERE key >= ? AND key < ?",
            (prefix, prefix_end),
        )
    cutoff_date: str | None = None
    if local_date is None and days > 0:
        ref = date.fromisoformat(_normalize_local_date(reference_date)) if reference_date else date.today()
        cutoff_date = (ref - timedelta(days=max(0, int(days) - 1))).isoformat()

    seeds: list[SharedActivityDiarySeed] = []
    for row in rows:
        try:
            doc = json.loads(row["value"])
        except (TypeError, ValueError, json.JSONDecodeError):
            continue
        raw_list = doc.get("seeds") if isinstance(doc, dict) else None
        if not isinstance(raw_list, list):
            continue
        for entry in raw_list:
            if not isinstance(entry, dict):
                continue
            try:
                seed = SharedActivityDiarySeed.from_dict(entry)
            except (KeyError, ValueError, TypeError):
                continue
            if scope_key is not None and seed.scope_key != scope_key:
                continue
            if cutoff_date is not None and seed.local_date < cutoff_date:
                continue
            seeds.append(seed)
    seeds.sort(key=lambda s: (s.created_at, s.seed_id), reverse=True)
    return tuple(seeds[:capped])


def project_diary_seed_materials(
    runtime,
    owner_key: str,
    *,
    local_date: str,
    scope_key: str | None = None,
    limit: int = 8,
) -> tuple[dict, ...]:
    """Return structured shared-activity diary seed materials for one local date."""
    seeds = list_shared_activity_diary_seeds(
        runtime, owner_key, local_date=local_date, scope_key=scope_key, limit=limit,
    )
    return tuple(seed.to_diary_material() for seed in seeds)


def project_reminiscence_seed_materials(
    runtime,
    owner_key: str,
    *,
    reference_date: str | date,
    scope_key: str | None = None,
    min_age_days: int = 1,
    max_age_days: int = 14,
    limit: int = 6,
) -> tuple[dict, ...]:
    """Return past shared-activity seeds aged ``min_age_days..max_age_days`` for reminiscence."""
    ref_iso = _normalize_local_date(reference_date)
    ref_day = date.fromisoformat(ref_iso)
    seeds = list_shared_activity_diary_seeds(
        runtime, owner_key, scope_key=scope_key, days=max_age_days + 1,
        reference_date=ref_iso, limit=max(16, limit * 2),
    )
    projected: list[dict] = []
    for seed in seeds:
        age = (ref_day - date.fromisoformat(seed.local_date)).days
        if min_age_days <= age <= max_age_days:
            projected.append(seed.to_reminiscence_material(days_ago=age))
            if len(projected) >= limit:
                break
    return tuple(projected)


__all__ = [
    "ACTIVITY_KINDS",
    "MAX_SEEDS_PER_DAY",
    "MAX_SEED_RETENTION_DAYS",
    "SEED_OUTCOMES",
    "SHARED_ACTIVITY_SEED_PREFIX",
    "SharedActivityDiarySeed",
    "build_game_diary_seed",
    "build_together_diary_seed",
    "get_shared_activity_diary_seed",
    "list_shared_activity_diary_seeds",
    "local_date_for",
    "project_diary_seed_materials",
    "project_reminiscence_seed_materials",
    "record_shared_activity_diary_seed",
]
