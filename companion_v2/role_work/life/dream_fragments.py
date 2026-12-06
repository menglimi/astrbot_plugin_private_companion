"""Weighted decaying dream-fragment pool and bounded post-wake energy delta.

Fragments are drawn from real recent moments (chat, diary, reading, activities,
photos, habits) with exponential time decay and usage damping. Synthetic cliché
props (such as "桌面/窗光/凉茶/旧便签") are explicitly filtered out so dreams
stay grounded in genuine recent impressions. After waking, dream quality and
tone apply a gentle bounded energy adjustment (`-8..+8`) consumed once by the
first post-wake state maintenance round.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
import json
from math import isfinite
import re

from companion_v2.execution.models import digest
from companion_v2.foundation.refs import normalize_utc


DREAM_FRAGMENT_POOL_PREFIX = "role.life.dream_fragments.v1:"
DREAM_ENERGY_EFFECT_PREFIX = "role.life.dream_energy.v1:"
DREAM_FRAGMENT_VERSION = 1

MAX_DREAM_FRAGMENTS = 32
MAX_FRAGMENT_CHARS = 180
DEFAULT_HALF_LIFE_HOURS = 72.0
MAX_FRAGMENT_AGE_HOURS = 14 * 24.0
DEFAULT_POST_WAKE_MAX_AGE_HOURS = 18.0
MIN_EFFECTIVE_WEIGHT = 0.05
USAGE_DAMPING = 0.65

MIN_DREAM_ENERGY_DELTA = -8
MAX_DREAM_ENERGY_DELTA = 8

ALLOWED_SOURCE_KINDS = frozenset({
    "chat", "diary", "reading", "activity", "photo", "habit", "dream",
})

# Synthetic cliché filler props excluded from dream generation.
CLICHE_FILLER_TOKENS = (
    "桌面",
    "窗光",
    "凉茶",
    "旧便签",
    "台灯暖光",
    "杯沿水汽",
    "发黄的纸页",
    "路边橘猫",
    "太阳雨",
    "烤好的吐司",
)

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[。！？!?…\n])")


def dream_owner_key(context) -> str:
    scope = context.scope
    return digest([
        "role-dream-pool.v1",
        scope.installation_id,
        scope.bot_id,
        context.role_binding.role.subject_id,
    ])


def contains_cliche_filler(text: str) -> bool:
    """Return True when text relies on banned generic dream cliché props."""
    if type(text) is not str:
        return False
    compact = " ".join(text.split())
    return any(token in compact for token in CLICHE_FILLER_TOKENS)


def sanitize_fragment_text(text: str, *, reject_cliche: bool = True) -> str:
    if type(text) is not str:
        return ""
    cleaned = " ".join(text.split()).strip()[:MAX_FRAGMENT_CHARS]
    if not cleaned:
        return ""
    if reject_cliche and contains_cliche_filler(cleaned):
        return ""
    return cleaned


def extract_fragment_snippet(
    text: str,
    *,
    max_chars: int = MAX_FRAGMENT_CHARS,
    reject_cliche: bool = True,
) -> str:
    """Extract a concise grounded sensory/event sentence from daily prose."""
    if type(text) is not str:
        return ""
    compact = " ".join(text.split()).strip()
    if not compact:
        return ""
    limit = max(24, min(MAX_FRAGMENT_CHARS, int(max_chars)))
    candidates = [part.strip() for part in _SENTENCE_SPLIT_RE.split(compact) if part.strip()]
    for candidate in candidates:
        cleaned = sanitize_fragment_text(candidate[:limit], reject_cliche=reject_cliche)
        if len(cleaned) >= 4:
            return cleaned
    return sanitize_fragment_text(compact[:limit], reject_cliche=reject_cliche)


def mood_to_valence(mood) -> float:
    """Map structured four-axis role mood (joy/anger/sorrow/fear) into [-1.0, 1.0]."""
    if type(mood) is not dict:
        return 0.0
    try:
        joy = float(mood["joy"])
        anger = float(mood["anger"])
        sorrow = float(mood["sorrow"])
        fear = float(mood["fear"])
        baseline = float(mood.get("baseline", 6))
    except (KeyError, TypeError, ValueError):
        return 0.0
    if not all(isfinite(value) for value in (joy, anger, sorrow, fear, baseline)):
        return 0.0
    if joy >= baseline:
        joy_shift = (joy - baseline) / max(1.0, 10.0 - baseline)
    else:
        joy_shift = (joy - baseline) / max(1.0, baseline - 1.0)
    distress_peak = max(anger, sorrow, fear)
    distress_shift = max(0.0, (distress_peak - 1.0) / 9.0)
    raw = joy_shift * 0.9 - distress_shift * 0.95
    return round(max(-1.0, min(1.0, raw)), 4)


def read_role_mood_valence(runtime, context) -> float:
    """Best-effort read of the role's current persisted four-axis mood valence."""
    if runtime is None or context is None:
        return 0.0
    try:
        from companion_v2.role_work.state.ownership import RoleStateRecords

        record = RoleStateRecords(runtime).get(context, "current")
        values = record.get("values") if isinstance(record, dict) else None
        if isinstance(values, dict):
            return mood_to_valence(values.get("mood"))
    except Exception:
        return 0.0
    return 0.0


@dataclass(frozen=True)
class DreamFragment:
    fragment_id: str
    text: str
    source_kind: str
    created_at: datetime
    base_weight: float = 1.0
    valence: float = 0.0
    used_count: int = 0

    def __post_init__(self):
        if type(self.fragment_id) is not str or not self.fragment_id.strip():
            raise ValueError("fragment_id must be non-empty")
        object.__setattr__(self, "fragment_id", self.fragment_id.strip()[:120])
        cleaned = " ".join(str(self.text or "").split()).strip()[:MAX_FRAGMENT_CHARS]
        if not cleaned:
            raise ValueError("dream fragment text must not be empty")
        object.__setattr__(self, "text", cleaned)
        kind = str(self.source_kind or "chat").strip().lower()
        if kind not in ALLOWED_SOURCE_KINDS:
            raise ValueError(f"unsupported dream fragment source_kind: {kind!r}")
        object.__setattr__(self, "source_kind", kind)
        object.__setattr__(self, "created_at", normalize_utc(self.created_at, field="created_at"))
        if (type(self.base_weight) not in (int, float) or isinstance(self.base_weight, bool)
                or not isfinite(self.base_weight)):
            raise ValueError("base_weight must be a finite number")
        object.__setattr__(self, "base_weight", round(max(0.2, min(2.0, float(self.base_weight))), 4))
        if (type(self.valence) not in (int, float) or isinstance(self.valence, bool)
                or not isfinite(self.valence)):
            raise ValueError("valence must be a finite number")
        object.__setattr__(self, "valence", round(max(-1.0, min(1.0, float(self.valence))), 4))
        if type(self.used_count) is not int or isinstance(self.used_count, bool) or self.used_count < 0:
            raise ValueError("used_count must be a non-negative integer")

    def effective_weight(self, at: datetime, *, half_life_hours: float = DEFAULT_HALF_LIFE_HOURS) -> float:
        observed = normalize_utc(at, field="decay observed_at")
        age_hours = max(0.0, (observed - self.created_at).total_seconds() / 3600.0)
        if age_hours > MAX_FRAGMENT_AGE_HOURS:
            return 0.0
        half_life = max(1.0, float(half_life_hours))
        time_decay = 0.5 ** (age_hours / half_life)
        use_decay = USAGE_DAMPING ** self.used_count
        return round(self.base_weight * time_decay * use_decay, 4)

    def document(self) -> dict:
        return {
            "fragment_id": self.fragment_id,
            "text": self.text,
            "source_kind": self.source_kind,
            "created_at": self.created_at.isoformat(),
            "base_weight": self.base_weight,
            "valence": self.valence,
            "used_count": self.used_count,
        }

    @classmethod
    def from_document(cls, data: dict) -> "DreamFragment":
        return cls(
            fragment_id=data["fragment_id"],
            text=data["text"],
            source_kind=data.get("source_kind", "chat"),
            created_at=datetime.fromisoformat(str(data["created_at"]).replace("Z", "+00:00")),
            base_weight=float(data.get("base_weight", 1.0)),
            valence=float(data.get("valence", 0.0)),
            used_count=int(data.get("used_count", 0)),
        )


@dataclass(frozen=True)
class DreamEnergyEffect:
    """Gentle post-wake energy shift derived from sleep and dream tone."""

    energy_delta: int
    quality_band: str
    summary: str
    computed_at: datetime
    consumed_at: datetime | None = None

    def __post_init__(self):
        if (type(self.energy_delta) is not int or isinstance(self.energy_delta, bool)
                or not MIN_DREAM_ENERGY_DELTA <= self.energy_delta <= MAX_DREAM_ENERGY_DELTA):
            raise ValueError(
                f"dream energy_delta must be an integer in [{MIN_DREAM_ENERGY_DELTA}, {MAX_DREAM_ENERGY_DELTA}]"
            )
        object.__setattr__(self, "computed_at", normalize_utc(self.computed_at, field="computed_at"))
        if self.consumed_at is not None:
            object.__setattr__(self, "consumed_at", normalize_utc(self.consumed_at, field="consumed_at"))

    def document(self) -> dict:
        doc = {
            "energy_delta": self.energy_delta,
            "quality_band": self.quality_band,
            "summary": self.summary,
            "computed_at": self.computed_at.isoformat(),
        }
        if self.consumed_at is not None:
            doc["consumed_at"] = self.consumed_at.isoformat()
        return doc

    @classmethod
    def from_document(cls, data: dict) -> "DreamEnergyEffect":
        raw_consumed = data.get("consumed_at")
        consumed_at = (
            datetime.fromisoformat(str(raw_consumed).replace("Z", "+00:00"))
            if isinstance(raw_consumed, str) and raw_consumed.strip()
            else None
        )
        return cls(
            energy_delta=int(data["energy_delta"]),
            quality_band=str(data.get("quality_band") or "neutral"),
            summary=str(data.get("summary") or ""),
            computed_at=datetime.fromisoformat(str(data["computed_at"]).replace("Z", "+00:00")),
            consumed_at=consumed_at,
        )


def compute_dream_energy_delta(
    *,
    sleep_quality: float | None = None,
    dream_valence: float = 0.0,
    recall_clarity: str = "partial",
    afterglow_mode: str = "auto",
    interruptions: int = 0,
    at: datetime,
) -> DreamEnergyEffect:
    """Compute a gentle bounded post-wake energy adjustment in ``-8..+8``."""
    observed = normalize_utc(at, field="energy effect time")
    valence = max(-1.0, min(1.0, float(dream_valence if isfinite(dream_valence) else 0.0)))
    quality = 72.0 if sleep_quality is None else max(0.0, min(100.0, float(sleep_quality)))
    # Quality around 70 is neutral; high quality (~92) contributes +3.5, poor (~35) contributes -5.5.
    quality_score = (quality - 70.0) / 6.5
    valence_score = valence * 3.5
    interrupt_penalty = min(4.0, max(0, int(interruptions)) * 1.2)
    clarity_scale = {"vivid": 1.15, "clear": 1.15, "full": 1.15, "partial": 1.0,
                     "fragments": 1.0, "faint": 0.75, "afterglow": 0.75, "none": 0.5}.get(
        str(recall_clarity or "partial").strip().lower(), 1.0
    )
    afterglow_scale = {"轻": 0.7, "标准": 1.0, "明显": 1.25, "auto": 1.0}.get(
        str(afterglow_mode or "auto").strip(), 1.0
    )
    raw_delta = (quality_score + valence_score * clarity_scale - interrupt_penalty) * afterglow_scale
    clamped = max(MIN_DREAM_ENERGY_DELTA, min(MAX_DREAM_ENERGY_DELTA, int(round(raw_delta))))
    if clamped >= 4:
        band, summary = "restorative", "昨晚睡得安稳，梦境余韵轻快，醒来后精神缓过来了不少。"
    elif clamped >= 1:
        band, summary = "gentle", "醒来时带着一点柔和的梦境余温，精力略有回升。"
    elif clamped == 0:
        band, summary = "neutral", "梦的痕迹淡淡的，醒后精力基本平稳。"
    elif clamped >= -3:
        band, summary = "restless", "梦里有些零碎起伏，刚醒来时还有点发沉。"
    else:
        band, summary = "draining", "睡得不太踏实，梦境偏消耗心神，醒来精力偏低。"
    return DreamEnergyEffect(energy_delta=clamped, quality_band=band, summary=summary, computed_at=observed)


def apply_post_wake_energy_delta(current_energy: int | None, delta: int) -> int | None:
    """Apply a bounded dream ``energy_delta`` (`-8..+8`) safely to role energy (`0..100`)."""
    if current_energy is None:
        return None
    if type(current_energy) is not int or isinstance(current_energy, bool):
        raise ValueError("current_energy must be an integer or None")
    if type(delta) is not int or isinstance(delta, bool):
        raise ValueError("delta must be an integer")
    bounded_delta = max(MIN_DREAM_ENERGY_DELTA, min(MAX_DREAM_ENERGY_DELTA, delta))
    return max(0, min(100, current_energy + bounded_delta))


def build_dream_material_prompt(fragments: tuple[DreamFragment, ...] | list[DreamFragment]) -> str:
    """Render concrete recent dream fragments into a per-round user_instruction block."""
    items = [item for item in (fragments or ()) if isinstance(item, DreamFragment) and not contains_cliche_filler(item.text)]
    if not items:
        return ""
    lines = [f"- ({item.source_kind}) {item.text}" for item in items[:6]]
    return (
        "近期真实梦境碎片参考（按时间衰减与权重筛选，可自然揉进三拍感官梦境弧光里，不必全用；"
        "禁止用桌面、窗光、凉茶、旧便签等通用套话道具自行补场景）：\n"
        + "\n".join(lines)
    )


class DreamFragmentPool:
    """Bounded weighted decaying dream-fragment pool stored atomically on ``runtime_metadata``."""

    def __init__(self, runtime, *, max_fragments: int = MAX_DREAM_FRAGMENTS):
        self._runtime = runtime
        self._max_fragments = max(4, min(64, int(max_fragments)))

    @staticmethod
    def _pool_key(owner: str) -> str:
        return DREAM_FRAGMENT_POOL_PREFIX + str(owner)

    @staticmethod
    def _energy_key(owner: str) -> str:
        return DREAM_ENERGY_EFFECT_PREFIX + str(owner)

    @staticmethod
    def _decode_items(raw_value: str) -> list[DreamFragment]:
        try:
            saved = json.loads(raw_value)
            raw = saved.get("items") if isinstance(saved, dict) else None
            if not isinstance(raw, list):
                return []
        except (ValueError, TypeError):
            return []
        items = []
        for entry in raw:
            if not isinstance(entry, dict):
                continue
            try:
                items.append(DreamFragment.from_document(entry))
            except (ValueError, TypeError, KeyError):
                continue
        return items

    def _load(self, owner: str, *, connection=None) -> list[DreamFragment]:
        if connection is not None:
            row = connection.execute(
                "SELECT value FROM runtime_metadata WHERE key = ?",
                (self._pool_key(owner),),
            ).fetchone()
        else:
            row = self._runtime.read_one(
                "SELECT value FROM runtime_metadata WHERE key = ?",
                (self._pool_key(owner),),
            )
        if row is None:
            return []
        return self._decode_items(row["value"])

    def _save_in_connection(self, connection, owner: str, items: list[DreamFragment], *, at: datetime) -> None:
        observed = normalize_utc(at, field="pool save time")
        pruned = [
            item for item in items
            if item.effective_weight(observed) >= MIN_EFFECTIVE_WEIGHT
        ]
        pruned.sort(
            key=lambda item: (item.effective_weight(observed), item.created_at, item.fragment_id),
            reverse=True,
        )
        bounded = pruned[: self._max_fragments]
        payload = json.dumps(
            {"version": DREAM_FRAGMENT_VERSION, "items": [item.document() for item in bounded]},
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        connection.execute(
            """INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
            (self._pool_key(owner), payload),
        )

    def add_fragment(
        self,
        owner: str,
        *,
        text: str,
        source_kind: str = "chat",
        at: datetime,
        base_weight: float = 1.0,
        valence: float = 0.0,
        fragment_id: str | None = None,
        reject_cliche: bool = True,
    ) -> DreamFragment | None:
        cleaned = sanitize_fragment_text(text, reject_cliche=reject_cliche)
        if not cleaned:
            return None
        observed = normalize_utc(at, field="fragment created_at")
        fid = str(fragment_id).strip()[:120] if fragment_id else "df-" + digest([owner, source_kind, cleaned.casefold()])[:24]
        fragment = DreamFragment(
            fragment_id=fid,
            text=cleaned,
            source_kind=source_kind,
            created_at=observed,
            base_weight=base_weight,
            valence=valence,
            used_count=0,
        )
        with self._runtime.transaction() as connection:
            existing = self._load(owner, connection=connection)
            deduped = [item for item in existing if item.fragment_id != fragment.fragment_id]
            deduped.append(fragment)
            self._save_in_connection(connection, owner, deduped, at=observed)
        return fragment

    def list_active(
        self,
        owner: str,
        *,
        at: datetime,
        half_life_hours: float = DEFAULT_HALF_LIFE_HOURS,
        exclude_dream_echo: bool = False,
    ) -> tuple[DreamFragment, ...]:
        observed = normalize_utc(at, field="pool read time")
        active = [
            item for item in self._load(owner)
            if (not exclude_dream_echo or item.source_kind != "dream")
            and item.effective_weight(observed, half_life_hours=half_life_hours) >= MIN_EFFECTIVE_WEIGHT
        ]
        active.sort(
            key=lambda item: (item.effective_weight(observed, half_life_hours=half_life_hours), item.created_at),
            reverse=True,
        )
        return tuple(active)

    def sample_for_dream(
        self,
        owner: str,
        *,
        at: datetime,
        limit: int = 4,
        seed: str = "",
        mark_used: bool = True,
        half_life_hours: float = DEFAULT_HALF_LIFE_HOURS,
        exclude_dream_echo: bool = True,
    ) -> tuple[DreamFragment, ...]:
        observed = normalize_utc(at, field="sample time")
        cap = max(1, min(8, int(limit)))

        def _score(item: DreamFragment) -> float:
            weight = item.effective_weight(observed, half_life_hours=half_life_hours)
            jitter = int(digest([owner, seed, item.fragment_id])[:8], 16) / 0x100000000
            return weight * (0.85 + 0.30 * jitter)

        if mark_used:
            with self._runtime.transaction() as connection:
                all_items = self._load(owner, connection=connection)
                eligible = [
                    item for item in all_items
                    if (not exclude_dream_echo or item.source_kind != "dream")
                    and item.effective_weight(observed, half_life_hours=half_life_hours) >= MIN_EFFECTIVE_WEIGHT
                ]
                if not eligible:
                    return ()
                eligible.sort(key=_score, reverse=True)
                chosen = tuple(eligible[:cap])
                chosen_ids = {item.fragment_id for item in chosen}
                updated = [
                    replace(item, used_count=item.used_count + 1) if item.fragment_id in chosen_ids else item
                    for item in all_items
                ]
                self._save_in_connection(connection, owner, updated, at=observed)
                return chosen

        all_items = self._load(owner)
        eligible = [
            item for item in all_items
            if (not exclude_dream_echo or item.source_kind != "dream")
            and item.effective_weight(observed, half_life_hours=half_life_hours) >= MIN_EFFECTIVE_WEIGHT
        ]
        if not eligible:
            return ()
        eligible.sort(key=_score, reverse=True)
        return tuple(eligible[:cap])

    def _read_effect(self, owner: str, *, connection=None) -> DreamEnergyEffect | None:
        if connection is not None:
            row = connection.execute(
                "SELECT value FROM runtime_metadata WHERE key = ?",
                (self._energy_key(owner),),
            ).fetchone()
        else:
            row = self._runtime.read_one(
                "SELECT value FROM runtime_metadata WHERE key = ?",
                (self._energy_key(owner),),
            )
        if row is None:
            return None
        try:
            return DreamEnergyEffect.from_document(json.loads(row["value"]))
        except (ValueError, TypeError, KeyError):
            return None

    def _write_effect(self, connection, owner: str, effect: DreamEnergyEffect) -> None:
        payload = json.dumps(
            effect.document(),
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        connection.execute(
            """INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
            (self._energy_key(owner), payload),
        )

    def record_post_wake_effect(self, owner: str, effect: DreamEnergyEffect) -> DreamEnergyEffect:
        with self._runtime.transaction() as connection:
            self._write_effect(connection, owner, effect)
        return effect

    def latest_post_wake_effect(self, owner: str) -> DreamEnergyEffect | None:
        return self._read_effect(owner)

    def pending_post_wake_effect(
        self,
        owner: str,
        *,
        at: datetime,
        max_age_hours: float = DEFAULT_POST_WAKE_MAX_AGE_HOURS,
    ) -> DreamEnergyEffect | None:
        observed = normalize_utc(at, field="post-wake read time")
        effect = self._read_effect(owner)
        if effect is None or effect.consumed_at is not None:
            return None
        age_hours = (observed - effect.computed_at).total_seconds() / 3600.0
        if age_hours < 0.0 or age_hours > max(0.5, float(max_age_hours)):
            return None
        return effect

    def consume_post_wake_effect(
        self,
        owner: str,
        *,
        at: datetime,
        computed_at: datetime | None = None,
        max_age_hours: float = DEFAULT_POST_WAKE_MAX_AGE_HOURS,
        connection=None,
    ) -> DreamEnergyEffect | None:
        """Atomically consume an unconsumed post-wake effect at most once."""
        observed = normalize_utc(at, field="post-wake consume time")
        expected_at = normalize_utc(computed_at, field="expected computed_at") if computed_at is not None else None

        def _consume(conn) -> DreamEnergyEffect | None:
            effect = self._read_effect(owner, connection=conn)
            if effect is None or effect.consumed_at is not None:
                return None
            if expected_at is not None and effect.computed_at != expected_at:
                return None
            age_hours = (observed - effect.computed_at).total_seconds() / 3600.0
            if age_hours < 0.0 or age_hours > max(0.5, float(max_age_hours)):
                return None
            consumed = replace(effect, consumed_at=observed)
            self._write_effect(conn, owner, consumed)
            return consumed

        if connection is not None:
            return _consume(connection)
        with self._runtime.transaction() as txn_connection:
            return _consume(txn_connection)


__all__ = [
    "ALLOWED_SOURCE_KINDS",
    "CLICHE_FILLER_TOKENS",
    "DEFAULT_HALF_LIFE_HOURS",
    "DEFAULT_POST_WAKE_MAX_AGE_HOURS",
    "DREAM_ENERGY_EFFECT_PREFIX",
    "DREAM_FRAGMENT_POOL_PREFIX",
    "DreamEnergyEffect",
    "DreamFragment",
    "DreamFragmentPool",
    "MAX_DREAM_ENERGY_DELTA",
    "MAX_DREAM_FRAGMENTS",
    "MAX_FRAGMENT_AGE_HOURS",
    "MIN_DREAM_ENERGY_DELTA",
    "MIN_EFFECTIVE_WEIGHT",
    "apply_post_wake_energy_delta",
    "build_dream_material_prompt",
    "compute_dream_energy_delta",
    "contains_cliche_filler",
    "dream_owner_key",
    "extract_fragment_snippet",
    "mood_to_valence",
    "read_role_mood_valence",
    "sanitize_fragment_text",
]
