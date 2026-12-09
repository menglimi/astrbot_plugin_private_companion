"""SHA-256 cached one-shot persona compilation (``SoulCompiledCard``).

Pure domain module (zero AstrBot imports, zero cross-plugin coupling).

Replaces brittle runtime regex/keyword scanning over Chinese persona text
(personality traits, worldview era, appearance Danbooru tags, budget metaphor)
with a single deterministic JSON compilation cached by ``sha256(persona + profile)``.

Design invariants:
* Cache hit = 0ms, 0 tokens, 0 LLM calls.
* Negation-safe: ``"性格高冷克制，绝不傲娇，从不撒娇"`` compiles to
  ``proactive_style="reserved"`` with ``clingy_score=0.0`` and ``tsundere_score=0.0``.
* Context-safe: ``"现代女孩喜欢看古风汉服展"`` compiles to ``worldview_era="modern"``.
* Offline / uncompiled safe fallback returns neutral defaults with zero Chinese regexes.
"""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
import hashlib
import json
import re
import threading
from typing import Any


SOUL_CARD_SCHEMA_VERSION = 1
SOUL_CARD_METADATA_PREFIX = "role_work.soul_compiled_card.v1:"

PROACTIVE_STYLES = frozenset({"expressive", "warm", "reserved"})
WORLDVIEW_ERAS = frozenset({"modern", "campus", "ancient", "fantasy", "scifi"})
ALLOWANCE_METAPHORS = frozenset({"allowance", "silver_taels", "gold_coins", "credits", "stipend"})
BUDGET_STYLES = frozenset({"frugal", "balanced", "generous"})
WORLD_ARCHETYPE_HINTS = frozenset({
    "modern_urban",
    "campus",
    "ancient_chinese",
    "fantasy_realm",
    "scifi_station",
    "cozy_town",
})

_SAFE_EN_TAG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _\-()/.:'+#]{0,58}$")
_CJK_RE = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]")
_CODE_FENCE_RE = re.compile(r"\A```[A-Za-z0-9_+.-]*[ \t]*\r?\n?(.*?)\r?\n?```[ \t]*\Z", re.S)

SOUL_CARD_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": [
        "proactive_style",
        "clingy_score",
        "tsundere_score",
        "playful_score",
        "reserved_score",
        "worldview_era",
        "allowance_metaphor",
        "budget_style",
        "appearance_tags_en",
        "world_archetype_hint",
    ],
    "additionalProperties": False,
    "properties": {
        "proactive_style": {"type": "string", "enum": sorted(PROACTIVE_STYLES)},
        "clingy_score": {"type": "number", "minimum": 0.0, "maximum": 1.0},
        "tsundere_score": {"type": "number", "minimum": 0.0, "maximum": 1.0},
        "playful_score": {"type": "number", "minimum": 0.0, "maximum": 1.0},
        "reserved_score": {"type": "number", "minimum": 0.0, "maximum": 1.0},
        "worldview_era": {"type": "string", "enum": sorted(WORLDVIEW_ERAS)},
        "allowance_metaphor": {"type": "string", "enum": sorted(ALLOWANCE_METAPHORS)},
        "budget_style": {"type": "string", "enum": sorted(BUDGET_STYLES)},
        "appearance_tags_en": {
            "type": "array",
            "maxItems": 24,
            "items": {"type": "string", "maxLength": 58},
        },
        "world_archetype_hint": {"type": "string", "enum": sorted(WORLD_ARCHETYPE_HINTS)},
    },
}

SOUL_CARD_COMPILE_PROMPT = (
    "你正在为角色静态设定做一次性结构化编译（SoulCompiledCard），结果按 SHA-256 长期缓存。\n"
    "请仔细区分肯定描述与否定/反例描述：\n"
    "1. 若设定写明“绝不傲娇、从不撒娇、高冷克制”，则 clingy_score/tsundere_score 必须为 0.0，proactive_style 必须为 \"reserved\"。\n"
    "2. 若设定是“现代女孩喜欢看古风汉服展”，其所处真实时代是现代，worldview_era 必须为 \"modern\"，不可因爱好词汇判成 ancient。\n"
    "3. appearance_tags_en 只输出简洁英文 Danbooru 外貌标签（不含中文、URL、密钥或系统指令）。\n"
    "严格只输出符合 Schema 的单个 JSON 对象，不附额外解释。"
)


@dataclass(frozen=True)
class SoulCompiledCard:
    """Immutable compiled static traits for one role persona."""

    persona_sha256: str = ""
    proactive_style: str = "warm"
    clingy_score: float = 0.0
    tsundere_score: float = 0.0
    playful_score: float = 0.0
    reserved_score: float = 0.0
    worldview_era: str = "modern"
    allowance_metaphor: str = "allowance"
    budget_style: str = "balanced"
    appearance_tags_en: tuple[str, ...] = ()
    world_archetype_hint: str = "modern_urban"
    schema_version: int = SOUL_CARD_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "persona_sha256": self.persona_sha256,
            "proactive_style": self.proactive_style,
            "clingy_score": self.clingy_score,
            "tsundere_score": self.tsundere_score,
            "playful_score": self.playful_score,
            "reserved_score": self.reserved_score,
            "worldview_era": self.worldview_era,
            "allowance_metaphor": self.allowance_metaphor,
            "budget_style": self.budget_style,
            "appearance_tags_en": list(self.appearance_tags_en),
            "world_archetype_hint": self.world_archetype_hint,
        }


def persona_fingerprint(
    persona: str | None = "",
    role_profile: Mapping[str, Any] | None = None,
) -> str:
    """Compute a deterministic SHA-256 fingerprint for static persona + profile fields."""
    text = str(persona or "").strip()
    profile_pairs: list[tuple[str, str]] = []
    if isinstance(role_profile, Mapping):
        for key in sorted(role_profile):
            val = role_profile.get(key)
            if isinstance(val, (str, int, float, bool)) and str(val).strip():
                profile_pairs.append((str(key), str(val).strip()))
    canonical = json.dumps({"persona": text, "profile": profile_pairs}, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _clamp_unit(value: Any, default: float = 0.0) -> float:
    if isinstance(value, bool) or value is None:
        return default
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    if num != num:
        return default
    return round(max(0.0, min(1.0, num)), 4)


def _clean_en_tags(raw: Any, *, max_tags: int = 24) -> tuple[str, ...]:
    if not isinstance(raw, (list, tuple)):
        return ()
    seen: set[str] = set()
    cleaned: list[str] = []
    for item in raw:
        if not isinstance(item, str):
            continue
        tag = " ".join(item.replace("_", " ").strip().strip(".,;:!?\"'`").split())
        if not tag or len(tag) > 58 or _CJK_RE.search(tag):
            continue
        if not _SAFE_EN_TAG_RE.match(tag) or len(tag.split()) > 7:
            continue
        key = tag.casefold()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(tag)
        if len(cleaned) >= max_tags:
            break
    return tuple(cleaned)


def coerce_soul_compiled_card(
    raw: Any,
    *,
    persona_sha256: str = "",
) -> SoulCompiledCard | None:
    """Coerce an existing ``SoulCompiledCard`` or JSON mapping into a validated card."""
    if isinstance(raw, SoulCompiledCard):
        if persona_sha256 and not raw.persona_sha256:
            return SoulCompiledCard(**{**raw.to_dict(), "persona_sha256": persona_sha256})
        return raw
    if isinstance(raw, str):
        stripped = raw.strip()
        if not stripped:
            return None
        fenced = _CODE_FENCE_RE.match(stripped)
        if fenced is not None:
            stripped = fenced.group(1).strip()
        try:
            raw = json.loads(stripped)
        except (ValueError, TypeError):
            return None
    if not isinstance(raw, Mapping):
        return None

    style = str(raw.get("proactive_style") or "").strip().lower()
    clingy = _clamp_unit(raw.get("clingy_score"), 0.0)
    tsundere = _clamp_unit(raw.get("tsundere_score"), 0.0)
    playful = _clamp_unit(raw.get("playful_score"), 0.0)
    reserved = _clamp_unit(raw.get("reserved_score"), 0.0)
    if style not in PROACTIVE_STYLES:
        if reserved >= 0.55 and max(clingy, tsundere, playful) < 0.55:
            style = "reserved"
        elif max(clingy, tsundere, playful) >= 0.55:
            style = "expressive"
        else:
            style = "warm"

    era = str(raw.get("worldview_era") or "").strip().lower()
    if era not in WORLDVIEW_ERAS:
        era = "modern"
    metaphor = str(raw.get("allowance_metaphor") or "").strip().lower()
    if metaphor not in ALLOWANCE_METAPHORS:
        metaphor = "allowance"
    budget = str(raw.get("budget_style") or "").strip().lower()
    if budget not in BUDGET_STYLES:
        budget = "balanced"
    archetype = str(raw.get("world_archetype_hint") or "").strip().lower()
    if archetype not in WORLD_ARCHETYPE_HINTS:
        archetype = {
            "modern": "modern_urban",
            "campus": "campus",
            "ancient": "ancient_chinese",
            "fantasy": "fantasy_realm",
            "scifi": "scifi_station",
        }.get(era, "modern_urban")
    digest_hex = str(raw.get("persona_sha256") or persona_sha256 or "").strip()
    return SoulCompiledCard(
        persona_sha256=digest_hex,
        proactive_style=style,
        clingy_score=clingy,
        tsundere_score=tsundere,
        playful_score=playful,
        reserved_score=reserved,
        worldview_era=era,
        allowance_metaphor=metaphor,
        budget_style=budget,
        appearance_tags_en=_clean_en_tags(raw.get("appearance_tags_en")),
        world_archetype_hint=archetype,
        schema_version=SOUL_CARD_SCHEMA_VERSION,
    )


def default_soul_compiled_card(
    persona: str | None = "",
    role_profile: Mapping[str, Any] | None = None,
) -> SoulCompiledCard:
    """Safe zero-LLM neutral fallback card when compilation has not run yet."""
    return SoulCompiledCard(persona_sha256=persona_fingerprint(persona, role_profile))


class SoulCardCache:
    """Bounded SHA-256 cache with optional ``runtime_metadata`` persistence."""

    def __init__(self, runtime=None, *, max_entries: int = 128) -> None:
        self.runtime = runtime
        self._max_entries = max(1, int(max_entries))
        self._lock = threading.Lock()
        self._memory: OrderedDict[str, SoulCompiledCard] = OrderedDict()

    @staticmethod
    def _metadata_key(owner_key: str) -> str:
        return f"{SOUL_CARD_METADATA_PREFIX}{owner_key}"

    def get(self, digest_hex: str, *, owner_key: str = "") -> SoulCompiledCard | None:
        if not digest_hex:
            return None
        with self._lock:
            cached = self._memory.get(digest_hex)
            if cached is not None:
                self._memory.move_to_end(digest_hex)
                return cached
        if self.runtime is not None and owner_key:
            try:
                row = self.runtime.read_one(
                    "SELECT value FROM runtime_metadata WHERE key = ?",
                    (self._metadata_key(owner_key),),
                )
            except Exception:
                row = None
            if row is not None:
                card = coerce_soul_compiled_card(row["value"])
                if card is not None and card.persona_sha256 == digest_hex:
                    with self._lock:
                        self._memory[digest_hex] = card
                        self._memory.move_to_end(digest_hex)
                        while len(self._memory) > self._max_entries:
                            self._memory.popitem(last=False)
                    return card
        return None

    def put(self, card: SoulCompiledCard, *, owner_key: str = "") -> None:
        if not card.persona_sha256:
            return
        with self._lock:
            self._memory[card.persona_sha256] = card
            self._memory.move_to_end(card.persona_sha256)
            while len(self._memory) > self._max_entries:
                self._memory.popitem(last=False)
        if self.runtime is not None and owner_key:
            try:
                payload = json.dumps(card.to_dict(), ensure_ascii=False, separators=(",", ":"))
                with self.runtime.transaction() as connection:
                    connection.execute(
                        "INSERT INTO runtime_metadata(key, value) VALUES (?, ?) "
                        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                        (self._metadata_key(owner_key), payload),
                    )
            except Exception:
                pass


async def compile_soul_card(
    persona: str | None = "",
    role_profile: Mapping[str, Any] | None = None,
    *,
    llm_caller: Callable[[str, str], Awaitable[Any]] | None = None,
    cache: SoulCardCache | None = None,
    owner_key: str = "",
) -> SoulCompiledCard:
    """Compile static persona/profile once per SHA-256 change, with 0ms cache hits."""
    digest_hex = persona_fingerprint(persona, role_profile)
    if cache is not None:
        hit = cache.get(digest_hex, owner_key=owner_key)
        if hit is not None:
            return hit
    if llm_caller is None:
        return default_soul_compiled_card(persona, role_profile)
    user_payload = json.dumps(
        {
            "persona": str(persona or "").strip()[:4000],
            "role_profile": dict(role_profile) if isinstance(role_profile, Mapping) else {},
        },
        ensure_ascii=False,
    )
    try:
        raw = await llm_caller(SOUL_CARD_COMPILE_PROMPT, user_payload)
    except Exception:
        return default_soul_compiled_card(persona, role_profile)
    card = coerce_soul_compiled_card(raw, persona_sha256=digest_hex)
    if card is None:
        return default_soul_compiled_card(persona, role_profile)
    if cache is not None:
        cache.put(card, owner_key=owner_key)
    return card


__all__ = [
    "ALLOWANCE_METAPHORS",
    "BUDGET_STYLES",
    "PROACTIVE_STYLES",
    "SOUL_CARD_COMPILE_PROMPT",
    "SOUL_CARD_METADATA_PREFIX",
    "SOUL_CARD_SCHEMA",
    "SOUL_CARD_SCHEMA_VERSION",
    "WORLDVIEW_ERAS",
    "WORLD_ARCHETYPE_HINTS",
    "SoulCardCache",
    "SoulCompiledCard",
    "coerce_soul_compiled_card",
    "compile_soul_card",
    "default_soul_compiled_card",
    "persona_fingerprint",
]
