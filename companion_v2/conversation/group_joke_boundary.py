"""Per-member group teasing comfort and joke-boundary memory.

Tracks per-member sensitivity in group chat cleanly inside a bounded,
single-transaction store so the character remembers who does not enjoy teasing,
while allowing old tension to decay naturally over time or soften upon
reconciliation.

Stored under its own ``runtime_metadata`` prefix (separate from anonymous
``conversation.group_observation.v1``) and strictly scoped to ``ScopeKind.GROUP``
so group joke boundaries never leak across groups or into private chat.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import json
import re

from companion_v2.decision.turn_intent_bundle import coerce_turn_intent_bundle
from companion_v2.foundation.refs import ScopeKind, normalize_utc


JOKE_BOUNDARY_PREFIX = "conversation.group_joke_boundary.v1:"
JOKE_BOUNDARY_VERSION = 1

MAX_MEMBERS_PER_GROUP = 128
MAX_MEMBER_ID_CHARS = 128
DEFAULT_HALF_LIFE_DAYS = 7.0
MIN_STORED_SENSITIVITY = 1.0

CAUTIOUS_THRESHOLD = 25.0
STRICT_THRESHOLD = 60.0
ALLOWED_LEVELS = frozenset({"open", "cautious", "strict"})

STRONG_OBJECTION_DELTA = 35.0
MILD_OBJECTION_DELTA = 25.0
PLAYFUL_EASE_DELTA = -8.0

# Minimal offline-only explicit boundary fallback when Laya TurnIntentBundle is absent.
_NEGATED_BOUNDARY_RE = re.compile(r"(?:没|没有|不是|并非)(?:真的|真)?生气")
_EXPLICIT_BOUNDARY_RE = re.compile(r"(?:别|不要)再?拿我开玩笑|别开这种玩笑")


def joke_boundary_owner_key(context) -> str:
    """Return the canonical group owner key, or empty string outside group scope."""
    scope = getattr(context, "scope", None)
    if getattr(scope, "kind", None) is not ScopeKind.GROUP:
        return ""
    from companion_v2.memory.group.access import owner_key

    return owner_key(context)


def classify_joke_signal(
    text: str,
    *,
    turn_intent_bundle=None,
) -> tuple[str, float]:
    """Classify one group utterance into a teasing-sensitivity signal and delta.

    Consumes existing Laya ``TurnIntentBundle`` heads (``group_mood``,
    ``turn_posture``, ``turn_tone``) authoritatively so ironic banter such as
    ``"笑死我真的生气了"`` (``group_mood="playful_tease"``) aligns with Laya and
    never triggers a false objection lock.
    """
    bundle = coerce_turn_intent_bundle(turn_intent_bundle)
    if bundle is not None and bundle.is_laya_bundle and (
        bundle.has_head("group_mood")
        or bundle.has_head("turn_posture")
        or bundle.has_head("turn_tone")
    ):
        mood = bundle.group_mood if bundle.has_head("group_mood") else None
        posture = bundle.turn_posture if bundle.has_head("turn_posture") else None
        tone = bundle.turn_tone if bundle.has_head("turn_tone") else None
        if posture == "hostile" or (mood == "heated" and posture == "distressed"):
            return "strong_objection", STRONG_OBJECTION_DELTA
        if mood == "heated" or (posture == "serious" and tone == "upset"):
            return "mild_objection", MILD_OBJECTION_DELTA
        if mood == "playful_tease" or posture == "playful" or tone == "playful":
            return "playful_ease", PLAYFUL_EASE_DELTA
        return "neutral", 0.0

    if type(text) is not str:
        return "neutral", 0.0
    compact = " ".join(text.split()).strip()
    if not compact:
        return "neutral", 0.0
    if _NEGATED_BOUNDARY_RE.search(compact):
        return "playful_ease", PLAYFUL_EASE_DELTA
    if _EXPLICIT_BOUNDARY_RE.search(compact):
        return "strong_objection", STRONG_OBJECTION_DELTA
    return "neutral", 0.0


@dataclass(frozen=True)
class MemberJokeBoundary:
    """Bounded per-member joke sensitivity record inside one group."""

    member_id: str
    sensitivity: float
    objection_count: int
    updated_at: datetime
    last_objection_at: datetime | None = None
    manual_level: str = ""

    def __post_init__(self):
        mid = str(self.member_id or "").strip()[:MAX_MEMBER_ID_CHARS]
        if not mid:
            raise ValueError("member_id must be non-empty")
        object.__setattr__(self, "member_id", mid)
        value = max(0.0, min(100.0, float(self.sensitivity)))
        object.__setattr__(self, "sensitivity", round(value, 2))
        if type(self.objection_count) is not int or isinstance(self.objection_count, bool) or self.objection_count < 0:
            raise ValueError("objection_count must be a non-negative integer")
        object.__setattr__(self, "updated_at", normalize_utc(self.updated_at, field="updated_at"))
        if self.last_objection_at is not None:
            object.__setattr__(
                self,
                "last_objection_at",
                normalize_utc(self.last_objection_at, field="last_objection_at"),
            )
        manual = str(self.manual_level or "").strip().lower()
        if manual and manual not in ALLOWED_LEVELS:
            raise ValueError(f"unsupported manual joke boundary level: {manual!r}")
        object.__setattr__(self, "manual_level", manual)

    def effective_sensitivity(self, at: datetime, *, half_life_days: float = DEFAULT_HALF_LIFE_DAYS) -> float:
        observed = normalize_utc(at, field="boundary observed_at")
        age_days = max(0.0, (observed - self.updated_at).total_seconds() / 86400.0)
        half_life = max(0.25, float(half_life_days))
        decayed = self.sensitivity * (0.5 ** (age_days / half_life))
        return round(max(0.0, min(100.0, decayed)), 2)

    def comfort_level(self, at: datetime, *, half_life_days: float = DEFAULT_HALF_LIFE_DAYS) -> str:
        if self.manual_level:
            return self.manual_level
        score = self.effective_sensitivity(at, half_life_days=half_life_days)
        if score >= STRICT_THRESHOLD:
            return "strict"
        if score >= CAUTIOUS_THRESHOLD:
            return "cautious"
        return "open"

    def document(self) -> dict:
        return {
            "member_id": self.member_id,
            "sensitivity": self.sensitivity,
            "objection_count": self.objection_count,
            "updated_at": self.updated_at.isoformat(),
            "last_objection_at": self.last_objection_at.isoformat() if self.last_objection_at is not None else None,
            "manual_level": self.manual_level,
        }

    @classmethod
    def from_document(cls, data: dict) -> "MemberJokeBoundary":
        raw_obj = data.get("last_objection_at")
        return cls(
            member_id=data["member_id"],
            sensitivity=float(data.get("sensitivity", 0.0)),
            objection_count=int(data.get("objection_count", 0)),
            updated_at=datetime.fromisoformat(str(data["updated_at"]).replace("Z", "+00:00")),
            last_objection_at=(
                datetime.fromisoformat(str(raw_obj).replace("Z", "+00:00"))
                if isinstance(raw_obj, str) and raw_obj.strip()
                else None
            ),
            manual_level=str(data.get("manual_level") or ""),
        )


def boundary_hint_for_level(level: str) -> str:
    """Compact ephemeral hint (<= 70 chars) for user-side turn context; empty when open."""
    if level == "strict":
        return "这位群友不太喜欢被开玩笑，本轮请认真温和回应，不要调侃或起哄。"
    if level == "cautious":
        return "这位群友对玩笑较敏感，本轮保持礼貌克制，少用反讽或打趣。"
    return ""


class GroupJokeBoundaryStore:
    """Bounded per-group, per-member joke-boundary store (atomic SQLite or memory)."""

    def __init__(
        self,
        runtime=None,
        *,
        max_members: int = MAX_MEMBERS_PER_GROUP,
        half_life_days: float = DEFAULT_HALF_LIFE_DAYS,
    ):
        self._runtime = runtime
        self._max_members = max(8, min(512, int(max_members)))
        self._half_life_days = max(0.25, float(half_life_days))
        self._memory: dict[str, dict[str, MemberJokeBoundary]] = {}

    @staticmethod
    def _key(group_owner: str) -> str:
        return JOKE_BOUNDARY_PREFIX + str(group_owner)

    @staticmethod
    def _decode_map(raw_value: str) -> dict[str, MemberJokeBoundary]:
        try:
            saved = json.loads(raw_value)
            raw_members = saved.get("members") if isinstance(saved, dict) else None
            if not isinstance(raw_members, list):
                return {}
        except (ValueError, TypeError):
            return {}
        found: dict[str, MemberJokeBoundary] = {}
        for item in raw_members:
            if not isinstance(item, dict):
                continue
            try:
                record = MemberJokeBoundary.from_document(item)
                found[record.member_id] = record
            except (ValueError, TypeError, KeyError):
                continue
        return found

    def _load_map(self, group_owner: str, *, connection=None) -> dict[str, MemberJokeBoundary]:
        if self._runtime is None:
            return dict(self._memory.get(str(group_owner), {}))
        if connection is not None:
            row = connection.execute(
                "SELECT value FROM runtime_metadata WHERE key = ?",
                (self._key(group_owner),),
            ).fetchone()
        else:
            row = self._runtime.read_one(
                "SELECT value FROM runtime_metadata WHERE key = ?",
                (self._key(group_owner),),
            )
        if row is None:
            return {}
        return self._decode_map(row["value"])

    def _save_map_in_connection(
        self,
        connection,
        group_owner: str,
        members: dict[str, MemberJokeBoundary],
        *,
        at: datetime,
    ) -> None:
        observed = normalize_utc(at, field="save observed_at")
        kept = [
            record for record in members.values()
            if record.manual_level
            or record.effective_sensitivity(observed, half_life_days=self._half_life_days) >= MIN_STORED_SENSITIVITY
        ]
        kept.sort(key=lambda item: (item.updated_at, item.sensitivity, item.member_id), reverse=True)
        bounded = kept[: self._max_members]
        if self._runtime is None:
            self._memory[str(group_owner)] = {item.member_id: item for item in bounded}
            return
        payload = json.dumps(
            {"version": JOKE_BOUNDARY_VERSION, "members": [item.document() for item in bounded]},
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        connection.execute(
            """INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
            (self._key(group_owner), payload),
        )

    def get(self, group_owner: str, member_id: str) -> MemberJokeBoundary | None:
        mid = str(member_id or "").strip()[:MAX_MEMBER_ID_CHARS]
        if not mid or not group_owner:
            return None
        return self._load_map(group_owner).get(mid)

    def comfort_level(self, group_owner: str, member_id: str, *, at: datetime) -> str:
        record = self.get(group_owner, member_id)
        if record is None:
            return "open"
        return record.comfort_level(at, half_life_days=self._half_life_days)

    def boundary_hint(self, group_owner: str, member_id: str, *, at: datetime) -> str:
        return boundary_hint_for_level(self.comfort_level(group_owner, member_id, at=at))

    def observe_message(
        self,
        group_owner: str,
        member_id: str,
        text: str,
        *,
        at: datetime,
        turn_intent_bundle=None,
    ) -> MemberJokeBoundary:
        observed = normalize_utc(at, field="observe observed_at")
        mid = str(member_id or "").strip()[:MAX_MEMBER_ID_CHARS]
        if not mid:
            raise ValueError("member_id must be non-empty")
        signal, delta = classify_joke_signal(text, turn_intent_bundle=turn_intent_bundle)
        is_objection = signal in ("strong_objection", "mild_objection")

        def _apply(connection) -> MemberJokeBoundary:
            members = self._load_map(group_owner, connection=connection)
            current = members.get(mid)
            base = current.effective_sensitivity(observed, half_life_days=self._half_life_days) if current else 0.0
            next_score = max(0.0, min(100.0, base + delta))
            updated = MemberJokeBoundary(
                member_id=mid,
                sensitivity=next_score,
                objection_count=(current.objection_count if current else 0) + (1 if is_objection else 0),
                updated_at=observed,
                last_objection_at=observed if is_objection else (current.last_objection_at if current else None),
                manual_level=current.manual_level if current else "",
            )
            if delta != 0.0 or current is not None:
                members[mid] = updated
                self._save_map_in_connection(connection, group_owner, members, at=observed)
            return updated

        if self._runtime is None:
            return _apply(None)
        if delta == 0.0 and self._load_map(group_owner).get(mid) is None:
            return MemberJokeBoundary(member_id=mid, sensitivity=0.0, objection_count=0, updated_at=observed)
        with self._runtime.transaction() as connection:
            return _apply(connection)

    def record_reconciliation(
        self,
        group_owner: str,
        member_id: str,
        *,
        at: datetime,
        reduction: float = 25.0,
    ) -> MemberJokeBoundary:
        observed = normalize_utc(at, field="reconciliation observed_at")
        mid = str(member_id or "").strip()[:MAX_MEMBER_ID_CHARS]

        def _apply(connection) -> MemberJokeBoundary:
            members = self._load_map(group_owner, connection=connection)
            current = members.get(mid)
            base = current.effective_sensitivity(observed, half_life_days=self._half_life_days) if current else 0.0
            next_score = max(0.0, base - max(0.0, float(reduction)))
            updated = MemberJokeBoundary(
                member_id=mid,
                sensitivity=next_score,
                objection_count=current.objection_count if current else 0,
                updated_at=observed,
                last_objection_at=current.last_objection_at if current else None,
                manual_level=current.manual_level if current else "",
            )
            members[mid] = updated
            self._save_map_in_connection(connection, group_owner, members, at=observed)
            return updated

        if self._runtime is None:
            return _apply(None)
        with self._runtime.transaction() as connection:
            return _apply(connection)

    def set_manual_level(
        self,
        group_owner: str,
        member_id: str,
        level: str,
        *,
        at: datetime,
    ) -> MemberJokeBoundary:
        observed = normalize_utc(at, field="manual boundary time")
        mid = str(member_id or "").strip()[:MAX_MEMBER_ID_CHARS]
        clean_level = str(level or "").strip().lower()
        if clean_level and clean_level not in ALLOWED_LEVELS:
            raise ValueError(f"unsupported manual joke boundary level: {clean_level!r}")

        def _apply(connection) -> MemberJokeBoundary:
            members = self._load_map(group_owner, connection=connection)
            current = members.get(mid)
            score = current.effective_sensitivity(observed, half_life_days=self._half_life_days) if current else 0.0
            updated = MemberJokeBoundary(
                member_id=mid,
                sensitivity=score,
                objection_count=current.objection_count if current else 0,
                updated_at=observed,
                last_objection_at=current.last_objection_at if current else None,
                manual_level=clean_level,
            )
            members[mid] = updated
            self._save_map_in_connection(connection, group_owner, members, at=observed)
            return updated

        if self._runtime is None:
            return _apply(None)
        with self._runtime.transaction() as connection:
            return _apply(connection)

    def list_sensitive(self, group_owner: str, *, at: datetime) -> tuple[MemberJokeBoundary, ...]:
        observed = normalize_utc(at, field="list observed_at")
        members = self._load_map(group_owner)
        sensitive = [
            record for record in members.values()
            if record.comfort_level(observed, half_life_days=self._half_life_days) != "open"
        ]
        sensitive.sort(
            key=lambda item: (item.effective_sensitivity(observed, half_life_days=self._half_life_days), item.updated_at),
            reverse=True,
        )
        return tuple(sensitive)


__all__ = [
    "ALLOWED_LEVELS",
    "CAUTIOUS_THRESHOLD",
    "DEFAULT_HALF_LIFE_DAYS",
    "GroupJokeBoundaryStore",
    "JOKE_BOUNDARY_PREFIX",
    "MAX_MEMBERS_PER_GROUP",
    "MemberJokeBoundary",
    "STRICT_THRESHOLD",
    "boundary_hint_for_level",
    "classify_joke_signal",
    "joke_boundary_owner_key",
]
