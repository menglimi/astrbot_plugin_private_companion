"""Pure-domain multi-slot wardrobe resolver and cross-modal weather/sleep care bridge.

Zero AstrBot imports, zero extra LLM calls.  Handles:
- Weather & season classification (freezing / cold / cool / mild / warm / hot + rain/snow/wind).
- Multi-slot conflict stripping (whole dress/jumpsuit vs upper/lower pants/skirt, intimate gating).
- Rotation cooldown enforcement with graceful fallback when all items are on cooldown.
- Mirror-selfie intent detection and clean framing guidance.
- Sleep / weather -> cozy/warm layer boost + optional gentle care hint & warm voice cue.
- Backward-compatible ``suggested_garment`` projection for existing daily-outfit callers.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
import hashlib
import re

from .models import WardrobeItem, WardrobeOutfit, WardrobeSlot


# Structured WardrobeItem fields (thermal_tier, rain_friendly, cozy, bottom_kind,
# style_tags, season_tags) are always authoritative when populated. These compact
# English fallback tag sets are consulted ONLY for legacy items lacking structured fields.
_ATTRIBUTE_FALLBACK_TAGS: dict[str, frozenset[str]] = {
    "warm": frozenset({"coat", "wool", "sweater", "knit", "down", "puffer", "scarf", "boot", "warm", "fleece", "winter", "cold", "freezing"}),
    "rain": frozenset({"trench", "windbreaker", "waterproof", "rain", "rainy", "hooded", "boot"}),
    "light": frozenset({"short sleeve", "sleeveless", "sundress", "linen", "chiffon", "sandal", "summer", "light", "hot"}),
    "cozy": frozenset({"lounge", "cozy", "soft", "home", "cardigan", "hoodie", "knit", "pajamas"}),
}
_WARM_EN_TAGS = _ATTRIBUTE_FALLBACK_TAGS["warm"]
_RAIN_EN_TAGS = _ATTRIBUTE_FALLBACK_TAGS["rain"]
_LIGHT_EN_TAGS = _ATTRIBUTE_FALLBACK_TAGS["light"]
_COZY_EN_TAGS = _ATTRIBUTE_FALLBACK_TAGS["cozy"]

# Structured non-daily occasion/style tags excluded from automatic daily rotation.
# Special-occasion, ceremonial, sleepwear, uniform, swimwear, and disguise entries
# remain available for explicit/scene-triggered selection without leaking into
# ordinary daily outfit picks even when all daily items are on cooldown.
_NON_DAILY_EN_TAGS: frozenset[str] = frozenset({
    "wedding", "bridal", "formal", "gown", "evening_gown", "ballgown",
    "sleepwear", "nightwear", "pajamas", "pyjamas", "lingerie",
    "costume", "cosplay", "disguise",
    "uniform", "school_uniform",
    "swim", "swimwear", "swimsuit", "bikini",
    "ceremonial",
})
_NON_DAILY_ZH_TAGS: frozenset[str] = frozenset({
    "婚纱", "礼服", "晚礼服", "正式礼服", "演出服",
    "睡衣", "内衣",
    "变装", "制服", "校服",
    "泳装", "泳衣", "比基尼",
})
NON_DAILY_STYLE_TAGS: frozenset[str] = _NON_DAILY_EN_TAGS | _NON_DAILY_ZH_TAGS

_MIRROR_SELFIE_RE = re.compile(
    r"对镜|全身镜|\bmirror[\s_-]*selfie\b|\bfull[\s_-]*length\s+mirror\b",
    re.IGNORECASE,
)

# Unified conflicting English garment noun strippers keyed by structured bottom_kind.
_CONFLICTING_GARMENT_RES: dict[str, re.Pattern[str]] = {
    "pants": re.compile(
        r"\b(?:blue\s+|denim\s+|black\s+|straight\s+|wide[\s-]leg\s+)?(?:jeans|trousers|pants|shorts)\b",
        re.IGNORECASE,
    ),
    "skirt": re.compile(
        r"\b(?:pleated\s+|mini\s+|midi\s+|denim\s+)?skirt\b",
        re.IGNORECASE,
    ),
    "dress": re.compile(
        r"\b(?:floral\s+|summer\s+|midi\s+|maxi\s+)?(?:sundress|dress|jumpsuit)\b",
        re.IGNORECASE,
    ),
}
_PANTS_PHRASES_RE = _CONFLICTING_GARMENT_RES["pants"]
_SKIRT_PHRASES_RE = _CONFLICTING_GARMENT_RES["skirt"]
_DRESS_PHRASES_RE = _CONFLICTING_GARMENT_RES["dress"]

SLOT_ORDER: tuple[str, ...] = (
    WardrobeSlot.WHOLE.value,
    WardrobeSlot.UPPER.value,
    WardrobeSlot.LOWER.value,
    WardrobeSlot.OUTER.value,
    WardrobeSlot.FEET.value,
    WardrobeSlot.ACCESSORY.value,
    WardrobeSlot.INTIMATE.value,
)

_SLOT_LABELS_ZH = {
    WardrobeSlot.WHOLE.value: "连体/套装",
    WardrobeSlot.UPPER.value: "上装",
    WardrobeSlot.LOWER.value: "下装",
    WardrobeSlot.OUTER.value: "外套",
    WardrobeSlot.FEET.value: "鞋履",
    WardrobeSlot.ACCESSORY.value: "配饰",
    WardrobeSlot.INTIMATE.value: "贴身",
}


@dataclass(frozen=True)
class WeatherOutfitProfile:
    """Normalized weather & season signals driving layer and fabric choices."""

    temp_band: str  # freezing | cold | cool | mild | warm | hot | unknown
    season: str  # winter | spring | summer | autumn
    temperature_c: float | None = None
    condition: str = ""
    rainy: bool = False
    snowy: bool = False
    windy: bool = False
    sunny: bool = False

    @property
    def needs_outerwear(self) -> bool:
        return self.temp_band in {"freezing", "cold", "cool"} or self.rainy or self.snowy or self.windy

    @property
    def is_chilly(self) -> bool:
        return self.temp_band in {"freezing", "cold"} or self.snowy

    @property
    def weather_tags(self) -> frozenset[str]:
        tags = {self.temp_band}
        if self.rainy:
            tags.add("rainy")
        if self.snowy:
            tags.add("snowy")
        if self.windy:
            tags.add("windy")
        if self.sunny:
            tags.add("sunny")
        return frozenset(t for t in tags if t and t != "unknown")


@dataclass(frozen=True)
class SleepCareSummary:
    """Conservative rest summary derived from optional sleep observations."""

    short_sleep: bool = False
    late_sleep: bool = False
    duration_minutes: float | None = None
    bedtime_hour: int | None = None


@dataclass(frozen=True)
class ResolvedOutfit:
    """Cohesive, conflict-free outfit resolution for daily outfit or photo turns."""

    slots: dict[str, WardrobeItem]
    outfit_id: str | None = None
    outfit_name: str = ""
    prompt_summary: str = ""
    suggested_garment: dict[str, str] | None = None
    weather_profile: WeatherOutfitProfile | None = None
    mirror_selfie: bool = False
    mirror_guidance: str = ""
    care_hint: str = ""
    warm_voice_cue: str = ""
    care_reasons: tuple[str, ...] = ()
    stripped_conflicts: tuple[str, ...] = ()

    @property
    def item_ids(self) -> tuple[str, ...]:
        return tuple(self.slots[slot].item_id for slot in SLOT_ORDER if slot in self.slots)

    def to_material_dict(self) -> dict:
        data: dict = {
            "outfit_id": self.outfit_id,
            "outfit_name": self.outfit_name,
            "prompt_summary": self.prompt_summary,
            "slots": {
                slot: {
                    "item_id": self.slots[slot].item_id,
                    "name": self.slots[slot].name,
                    "description": self.slots[slot].description[:240],
                }
                for slot in SLOT_ORDER
                if slot in self.slots
            },
            "mirror_selfie": self.mirror_selfie,
        }
        if self.mirror_guidance:
            data["mirror_guidance"] = self.mirror_guidance
        if self.weather_profile is not None:
            data["weather_band"] = self.weather_profile.temp_band
            data["season"] = self.weather_profile.season
            data["needs_outerwear"] = self.weather_profile.needs_outerwear
        if self.stripped_conflicts:
            data["stripped_conflicts"] = list(self.stripped_conflicts)
        return data


def _season_for_date(local_date: str | date | None) -> str:
    month = 4
    if isinstance(local_date, date):
        month = local_date.month
    elif isinstance(local_date, str) and len(local_date) >= 7:
        try:
            month = date.fromisoformat(local_date[:10]).month
        except ValueError:
            month = 4
    if month in (12, 1, 2):
        return "winter"
    if month in (3, 4, 5):
        return "spring"
    if month in (6, 7, 8):
        return "summer"
    return "autumn"


def _parse_float(value) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if parsed != parsed:  # NaN check
        return None
    return parsed


def classify_weather_profile(weather: Mapping | None, local_date: str | date | None = None) -> WeatherOutfitProfile:
    """Classify observed weather into clothing temperature band, season, and conditions."""
    season = _season_for_date(local_date)
    if not isinstance(weather, Mapping):
        return WeatherOutfitProfile(temp_band="unknown", season=season)
    temp = _parse_float(weather.get("temperature_c"))
    wind = _parse_float(weather.get("wind_kph"))
    condition = str(weather.get("condition") or "").strip()
    folded = condition.casefold()
    precip = str(weather.get("precip_kind") or "").strip().lower()
    rainy = (
        bool(weather.get("rainy"))
        or precip == "rain"
        or "雨" in condition
        or any(tok in folded for tok in ("rain", "drizzle", "shower", "storm"))
    )
    snowy = (
        bool(weather.get("snowy"))
        or precip == "snow"
        or "雪" in condition
        or any(tok in folded for tok in ("snow", "sleet", "blizzard"))
    )
    sunny = (not rainy and not snowy) and (
        bool(weather.get("sunny"))
        or precip == "clear"
        or "晴" in condition
        or any(tok in folded for tok in ("clear", "sun"))
    )
    windy = (
        bool(weather.get("windy"))
        or (wind is not None and wind >= 24.0)
        or ("风" in condition and "微风" not in condition)
        or ("wind" in folded)
    )
    if temp is None:
        temp_band = "cold" if snowy else "cool" if rainy else "unknown"
    elif temp <= 5.0:
        temp_band = "freezing"
    elif temp <= 12.0:
        temp_band = "cold"
    elif temp <= 19.0:
        temp_band = "cool"
    elif temp <= 25.0:
        temp_band = "mild"
    elif temp <= 30.0:
        temp_band = "warm"
    else:
        temp_band = "hot"
    # Temperature overrides calendar season on anomalous days (e.g. cold snap or heat wave).
    if temp_band in {"freezing", "cold"} and season not in {"winter", "autumn"}:
        season = "winter" if temp_band == "freezing" else "autumn"
    elif temp_band in {"warm", "hot"} and season not in {"summer", "spring"}:
        season = "summer"
    return WeatherOutfitProfile(
        temp_band=temp_band,
        season=season,
        temperature_c=temp,
        condition=condition,
        rainy=rainy,
        snowy=snowy,
        windy=windy,
        sunny=sunny,
    )


def summarize_sleep_context(sleep_context, *, local_zone=None) -> SleepCareSummary:
    """Project optional sleep observation (SleepContext or mapping) into conservative rest flags."""
    if sleep_context is None:
        return SleepCareSummary()
    duration = None
    ended_at = None
    bedtime_hour = None
    explicit_late = False
    if isinstance(sleep_context, Mapping):
        duration = _parse_float(sleep_context.get("duration_minutes"))
        raw_ended = sleep_context.get("ended_at")
        if isinstance(raw_ended, datetime):
            ended_at = raw_ended
        elif isinstance(raw_ended, str) and raw_ended.strip():
            try:
                ended_at = datetime.fromisoformat(raw_ended.strip().replace("Z", "+00:00"))
            except ValueError:
                ended_at = None
        raw_bed = sleep_context.get("bedtime_hour")
        if isinstance(raw_bed, int) and not isinstance(raw_bed, bool) and 0 <= raw_bed <= 23:
            bedtime_hour = raw_bed
        explicit_late = bool(sleep_context.get("late_sleep"))
    else:
        duration = _parse_float(getattr(sleep_context, "duration_minutes", None))
        raw_ended = getattr(sleep_context, "ended_at", None)
        if isinstance(raw_ended, datetime):
            ended_at = raw_ended
    if bedtime_hour is None and ended_at is not None and duration is not None and duration > 0:
        from datetime import timedelta
        started = ended_at - timedelta(minutes=duration)
        if local_zone is not None and started.tzinfo is not None:
            started = started.astimezone(local_zone)
        bedtime_hour = started.hour
    short_sleep = duration is not None and duration < 360.0
    late_sleep = explicit_late or (bedtime_hour is not None and 1 <= bedtime_hour <= 5)
    return SleepCareSummary(
        short_sleep=short_sleep,
        late_sleep=late_sleep,
        duration_minutes=duration,
        bedtime_hour=bedtime_hour,
    )


def detect_mirror_selfie(prompt_text: str) -> bool:
    """Return whether a photo prompt asks for a mirror selfie / full-body outfit check."""
    return isinstance(prompt_text, str) and bool(_MIRROR_SELFIE_RE.search(prompt_text))


def mirror_selfie_guidance(prompt_text: str) -> str:
    """Return concise framing guidance when the user asks for a mirror selfie."""
    if not detect_mirror_selfie(prompt_text):
        return ""
    return (
        "对镜自拍构图：全身或大半身自然映在镜中，单手自然持手机且不遮挡脸部与主体穿搭，"
        "保持左右服装细节一致，镜面干净无贴纸和文字。"
    )


def strip_conflicting_garments(
    items_by_slot: Mapping[str, WardrobeItem],
    *,
    allow_intimate: bool = False,
    prefer_whole: bool | None = None,
) -> tuple[dict[str, WardrobeItem], tuple[str, ...]]:
    """Remove mutually exclusive slot pairings (whole dress vs upper/lower, intimate unless allowed).

    Returns ``(clean_slots, stripped_reasons)``.
    """
    cleaned: dict[str, WardrobeItem] = {}
    stripped: list[str] = []
    for raw_slot, item in items_by_slot.items():
        slot = raw_slot.value if isinstance(raw_slot, WardrobeSlot) else str(raw_slot).strip().lower()
        if slot == WardrobeSlot.INTIMATE.value and not allow_intimate:
            stripped.append(f"intimate:{item.item_id}")
            continue
        cleaned[slot] = item

    has_whole = WardrobeSlot.WHOLE.value in cleaned
    has_upper = WardrobeSlot.UPPER.value in cleaned
    has_lower = WardrobeSlot.LOWER.value in cleaned
    if has_whole and (has_upper or has_lower):
        # Decide whether the full-body piece or the separates pair wins.
        keep_whole = prefer_whole if prefer_whole is not None else not (has_upper and has_lower)
        if keep_whole:
            if has_upper:
                removed = cleaned.pop(WardrobeSlot.UPPER.value)
                stripped.append(f"conflict_upper_with_whole:{removed.item_id}")
            if has_lower:
                removed = cleaned.pop(WardrobeSlot.LOWER.value)
                stripped.append(f"conflict_lower_with_whole:{removed.item_id}")
        else:
            removed = cleaned.pop(WardrobeSlot.WHOLE.value)
            stripped.append(f"conflict_whole_with_separates:{removed.item_id}")
    return cleaned, tuple(stripped)


def _garment_blob(entry) -> str:
    if isinstance(entry, WardrobeItem):
        return f"{entry.name} {entry.description} {' '.join(entry.tags)}".casefold()
    if isinstance(entry, Mapping):
        name = str(entry.get("name") or "")
        desc = str(entry.get("description") or "")
        raw_tags = entry.get("tags") or ()
        tags = " ".join(str(t) for t in raw_tags) if isinstance(raw_tags, (list, tuple, set)) else ""
        return f"{name} {desc} {tags}".casefold()
    return ""


def _bottom_kind_for(entry) -> str:
    if isinstance(entry, WardrobeItem):
        if entry.bottom_kind:
            return entry.bottom_kind
        blob = " ".join((*entry.garment_tags_en, *entry.tags, entry.name)).casefold()
    elif isinstance(entry, Mapping):
        explicit = str(entry.get("bottom_kind") or "").strip().lower()
        if explicit:
            return explicit
        blob = _garment_blob(entry)
    else:
        return ""
    if any(tok in blob for tok in ("dress", "sundress", "one-piece", "jumpsuit")):
        return "dress"
    if "skirt" in blob:
        return "skirt"
    if any(tok in blob for tok in ("jeans", "pants", "trousers", "shorts")):
        return "pants"
    return ""


def strip_conflicting_garment_phrases(text: str, selected_slots: Mapping[str, WardrobeItem | Mapping]) -> str:
    """Strip contradictory garment nouns from fallback text using structured ``bottom_kind`` / slots."""
    if not isinstance(text, str) or not text.strip() or not selected_slots:
        return text or ""
    result = text
    whole_item = selected_slots.get(WardrobeSlot.WHOLE.value)
    lower_item = selected_slots.get(WardrobeSlot.LOWER.value)
    if whole_item is not None:
        if _bottom_kind_for(whole_item) == "dress":
            result = _PANTS_PHRASES_RE.sub("", result)
    elif lower_item is not None:
        lower_kind = _bottom_kind_for(lower_item)
        if lower_kind == "skirt":
            result = _PANTS_PHRASES_RE.sub("", result)
            result = _DRESS_PHRASES_RE.sub("", result)
        elif lower_kind in ("pants", "shorts"):
            result = _SKIRT_PHRASES_RE.sub("", result)
            result = _DRESS_PHRASES_RE.sub("", result)
    # Clean dangling separators left behind after stripping.
    result = re.sub(r"[,，、;；]\s*[,，、;；]+", "，", result)
    result = re.sub(r"\s{2,}", " ", result).strip(" ,，、;；")
    return result


def _is_non_daily_tag(raw_tag: str) -> bool:
    if not isinstance(raw_tag, str):
        return False
    cleaned = raw_tag.strip().casefold()
    if not cleaned:
        return False
    normalized = cleaned.replace("-", "_").replace(" ", "_")
    if normalized in NON_DAILY_STYLE_TAGS:
        return True
    if any(tok in _NON_DAILY_EN_TAGS for tok in normalized.split("_") if tok):
        return True
    return any(zh in cleaned for zh in _NON_DAILY_ZH_TAGS)


def is_daily_rotation_eligible_item(
    item: WardrobeItem,
    *,
    allow_intimate: bool = False,
    allow_special_occasion: bool = False,
) -> bool:
    """Return whether a wardrobe item may be auto-selected in daily outfit rotation."""
    if not allow_intimate and item.is_intimate:
        return False
    if not allow_special_occasion:
        for tag in (*item.style_tags, *item.tags, *item.garment_tags_en):
            if _is_non_daily_tag(tag):
                return False
    return True


def is_daily_rotation_eligible_outfit(
    outfit: WardrobeOutfit,
    items_by_id: Mapping[str, WardrobeItem] | None = None,
    *,
    allow_intimate: bool = False,
    allow_special_occasion: bool = False,
) -> bool:
    """Return whether a named outfit bundle may be auto-selected in daily rotation."""
    if not allow_special_occasion:
        if any(_is_non_daily_tag(tag) for tag in outfit.style_tags):
            return False
    if items_by_id is not None:
        for slot_name, ref_id in outfit.slot_items:
            if slot_name == WardrobeSlot.INTIMATE.value and not allow_intimate:
                continue
            matched = items_by_id.get(ref_id)
            if matched is not None and not is_daily_rotation_eligible_item(
                matched,
                allow_intimate=allow_intimate,
                allow_special_occasion=allow_special_occasion,
            ):
                return False
    return True


def _days_since(last_worn_at: str | None, local_date: str) -> int | None:
    if not last_worn_at:
        return None
    try:
        today = date.fromisoformat(local_date[:10])
        worn = date.fromisoformat(last_worn_at[:10])
    except ValueError:
        return None
    return (today - worn).days


def _recency_rank(last_worn_at: str | None, local_date: str) -> tuple[int, int]:
    """Higher tuple ranks less recently worn entries first (never-worn highest)."""
    if not last_worn_at:
        return (1, 0)
    elapsed = _days_since(last_worn_at, local_date)
    if elapsed is None:
        return (1, 0)
    return (0, elapsed)


def _on_cooldown(
    last_worn_at: str | None,
    cooldown_days: int,
    local_date: str,
    *,
    default_rotation_days: int = 0,
) -> bool:
    window = cooldown_days if cooldown_days > 0 else default_rotation_days
    if window <= 0 or not last_worn_at:
        return False
    elapsed = _days_since(last_worn_at, local_date)
    if elapsed is None:
        return False
    return 0 <= elapsed < window


def _stable_tiebreak(seed: str, identifier: str) -> str:
    return hashlib.sha256(f"{seed}:{identifier}".encode("utf-8")).hexdigest()[:12]


def _item_blob(item: WardrobeItem) -> str:
    return " ".join((
        item.name,
        item.description,
        " ".join(item.garment_tags_en),
        " ".join(item.tags),
        " ".join(item.style_tags),
        " ".join(item.season_tags),
    )).casefold()


def _structured_item_tokens(item: WardrobeItem) -> frozenset[str]:
    tokens: set[str] = set()
    for raw in (*item.garment_tags_en, *item.tags, *item.style_tags, *item.season_tags):
        cleaned = str(raw or "").strip().casefold()
        if cleaned:
            tokens.add(cleaned)
    return frozenset(tokens)


def _matches_attribute_tags(item: WardrobeItem, blob: str, attr: str) -> bool:
    tag_set = _ATTRIBUTE_FALLBACK_TAGS[attr]
    structured = _structured_item_tokens(item)
    if structured and any(tok in tag_set or any(k in tok for k in tag_set) for tok in structured):
        return True
    return any(k in blob for k in tag_set)


def _item_is_warm(item: WardrobeItem, blob: str) -> bool:
    if item.thermal_tier:
        return item.thermal_tier in {"freezing", "cold"}
    return _matches_attribute_tags(item, blob, "warm")


def _item_is_light(item: WardrobeItem, blob: str) -> bool:
    if item.thermal_tier:
        return item.thermal_tier in {"warm", "hot"}
    return _matches_attribute_tags(item, blob, "light")


def _item_is_rain_friendly(item: WardrobeItem, blob: str) -> bool:
    if item.rain_friendly:
        return True
    return _matches_attribute_tags(item, blob, "rain")


def _item_is_cozy(item: WardrobeItem, blob: str) -> bool:
    if item.cozy:
        return True
    return _matches_attribute_tags(item, blob, "cozy")


def _score_item(
    item: WardrobeItem,
    weather: WeatherOutfitProfile,
    sleep: SleepCareSummary,
    local_date: str,
    recent_worn_ids: frozenset[str],
    default_rotation_days: int,
    seed: str,
) -> tuple[float, tuple[int, int], str]:
    blob = _item_blob(item)
    score = 0.0
    if weather.season in item.season_tags:
        score += 3.0
    elif item.season_tags:
        score -= 1.5
    if weather.is_chilly:
        if _item_is_warm(item, blob):
            score += 4.0
        if _item_is_light(item, blob):
            score -= 4.5
    elif weather.temp_band in {"warm", "hot"}:
        if _item_is_light(item, blob):
            score += 3.5
        if _item_is_warm(item, blob):
            score -= 4.0
    if weather.rainy or weather.windy:
        if _item_is_rain_friendly(item, blob):
            score += 3.5
    if sleep.short_sleep or sleep.late_sleep:
        if _item_is_cozy(item, blob):
            score += 2.2
    if item.item_id in recent_worn_ids or _on_cooldown(
        item.last_worn_at, item.rotation_cooldown_days, local_date, default_rotation_days=default_rotation_days
    ):
        score -= 6.0
    return score, _recency_rank(item.last_worn_at, local_date), _stable_tiebreak(seed, item.item_id)


def _score_outfit(
    outfit: WardrobeOutfit,
    weather: WeatherOutfitProfile,
    sleep: SleepCareSummary,
    local_date: str,
    recent_worn_ids: frozenset[str],
    default_rotation_days: int,
    seed: str,
) -> tuple[float, tuple[int, int], str]:
    score = 0.0
    if weather.season in outfit.season_tags:
        score += 3.0
    elif outfit.season_tags:
        score -= 1.5
    weather_overlap = len(weather.weather_tags.intersection(outfit.weather_tags))
    score += weather_overlap * 3.5
    if weather.is_chilly and any(t in outfit.weather_tags for t in ("warm", "hot", "sunny")):
        score -= 5.0
    if weather.temp_band in {"warm", "hot"} and any(t in outfit.weather_tags for t in ("cold", "freezing", "snowy")):
        score -= 5.0
    if weather.rainy and "rainy" in outfit.weather_tags:
        score += 4.5
    if (sleep.short_sleep or sleep.late_sleep) and ("cozy" in outfit.style_tags or "home" in outfit.style_tags):
        score += 2.0
    if outfit.outfit_id in recent_worn_ids or _on_cooldown(
        outfit.last_worn_at, outfit.rotation_cooldown_days, local_date, default_rotation_days=default_rotation_days
    ):
        score -= 7.0
    return score, _recency_rank(outfit.last_worn_at, local_date), _stable_tiebreak(seed, outfit.outfit_id)


def compose_cross_modal_care(
    weather: WeatherOutfitProfile,
    sleep: SleepCareSummary,
) -> tuple[str, str, tuple[str, ...]]:
    """Build an optional, zero-LLM gentle care hint & warm voice cue from weather + sleep."""
    reasons: list[str] = []
    clauses: list[str] = []
    if sleep.late_sleep:
        reasons.append("late_sleep")
        clauses.append("昨晚睡得偏晚")
    elif sleep.short_sleep:
        reasons.append("short_sleep")
        clauses.append("最近一次睡得偏短")

    weather_parts: list[str] = []
    if weather.temp_band == "freezing":
        reasons.append("freezing_weather")
        weather_parts.append("今天特别冷")
    elif weather.temp_band == "cold":
        reasons.append("cold_weather")
        weather_parts.append("今天降温偏冷")
    if weather.snowy:
        reasons.append("snowy_weather")
        weather_parts.append("还在下雪")
    elif weather.rainy:
        reasons.append("rainy_weather")
        weather_parts.append("外面有雨")
    elif weather.windy and weather.needs_outerwear:
        reasons.append("windy_weather")
        weather_parts.append("风有点大")
    if weather_parts:
        clauses.append("，".join(weather_parts))

    if not reasons:
        return "", "", ()

    advice: list[str] = []
    if weather.is_chilly or weather.rainy or weather.snowy:
        advice.append("出门记得加件保暖防风外套" if weather.rainy or weather.windy else "出门记得多穿一点")
    if sleep.late_sleep or sleep.short_sleep:
        advice.append("有空记得休息补个觉")
    hint = "，".join(clauses) + ("，" + "，".join(advice) if advice else "") + "。"
    voice_cue = "轻柔关心地慢声叮嘱" if (sleep.late_sleep or sleep.short_sleep) else "温和提醒的柔和语气"
    return hint, voice_cue, tuple(reasons)


def format_outfit_prompt_summary(slots: Mapping[str, WardrobeItem], *, outfit_name: str = "") -> str:
    """Assemble a concise, structured outfit description from resolved slots."""
    parts: list[str] = []
    for slot in SLOT_ORDER:
        item = slots.get(slot)
        if item is None:
            continue
        label = _SLOT_LABELS_ZH.get(slot, slot)
        detail = item.description.strip()
        if detail:
            parts.append(f"{label}：{item.name}（{detail[:120]}）")
        else:
            parts.append(f"{label}：{item.name}")
    body = "；".join(parts)
    if outfit_name and body:
        return f"【{outfit_name}】{body}"
    return body or outfit_name


def resolve_outfit_for_context(
    items: Iterable[WardrobeItem],
    outfits: Iterable[WardrobeOutfit] = (),
    *,
    local_date: str,
    weather: Mapping | None = None,
    sleep_context=None,
    local_zone=None,
    prompt_text: str = "",
    recent_worn_ids: Iterable[str] = (),
    rotation_days: int = 7,
    allow_intimate: bool = False,
    allow_special_occasion: bool = False,
    seed: str = "",
) -> ResolvedOutfit:
    """Select a weather/season/cooldown-aware, conflict-free outfit across wardrobe slots."""
    weather_profile = classify_weather_profile(weather, local_date)
    sleep_summary = summarize_sleep_context(sleep_context, local_zone=local_zone)
    care_hint, warm_voice_cue, care_reasons = compose_cross_modal_care(weather_profile, sleep_summary)
    mirror = detect_mirror_selfie(prompt_text)
    mirror_note = mirror_selfie_guidance(prompt_text)

    all_items = tuple(items)
    all_items_by_id = {item.item_id: item for item in all_items}
    eligible_items = [
        item for item in all_items
        if is_daily_rotation_eligible_item(
            item,
            allow_intimate=allow_intimate,
            allow_special_occasion=allow_special_occasion,
        )
    ]
    by_id = {item.item_id: item for item in eligible_items}
    recent_set = frozenset(recent_worn_ids or ())
    effective_seed = seed or local_date

    chosen_outfit: WardrobeOutfit | None = None
    raw_slots: dict[str, WardrobeItem] = {}

    # 1. Try named outfit bundles first when they resolve to at least one eligible item.
    resolvable_outfits: list[tuple[WardrobeOutfit, dict[str, WardrobeItem]]] = []
    for outfit in outfits or ():
        if not is_daily_rotation_eligible_outfit(
            outfit,
            all_items_by_id,
            allow_intimate=allow_intimate,
            allow_special_occasion=allow_special_occasion,
        ):
            continue
        resolved_bundle: dict[str, WardrobeItem] = {}
        for slot_name, ref_id in outfit.slot_items:
            if slot_name == WardrobeSlot.INTIMATE.value and not allow_intimate:
                continue
            matched = by_id.get(ref_id)
            if matched is not None:
                resolved_bundle[slot_name] = matched
        if resolved_bundle:
            resolvable_outfits.append((outfit, resolved_bundle))

    if resolvable_outfits:
        ranked_outfits = sorted(
            resolvable_outfits,
            key=lambda pair: _score_outfit(
                pair[0], weather_profile, sleep_summary, local_date,
                recent_set, rotation_days, effective_seed,
            ),
            reverse=True,
        )
        best_outfit, best_bundle = ranked_outfits[0]
        best_score = _score_outfit(
            best_outfit, weather_profile, sleep_summary, local_date,
            recent_set, rotation_days, effective_seed,
        )[0]
        if best_score > -4.0 or not eligible_items:
            chosen_outfit = best_outfit
            raw_slots = dict(best_bundle)

    # Helper to pick the top-scoring item for one slot.
    def _pick_slot(slot_name: str) -> WardrobeItem | None:
        pool = [item for item in eligible_items if item.slot.value == slot_name]
        if not pool:
            return None
        pool.sort(
            key=lambda item: _score_item(
                item, weather_profile, sleep_summary, local_date,
                recent_set, rotation_days, effective_seed,
            ),
            reverse=True,
        )
        return pool[0]

    # 2. If no bundle was chosen, compose cleanly from per-slot inventory.
    prefer_whole: bool | None = None
    if not raw_slots and eligible_items:
        whole_pick = _pick_slot(WardrobeSlot.WHOLE.value)
        upper_pick = _pick_slot(WardrobeSlot.UPPER.value)
        lower_pick = _pick_slot(WardrobeSlot.LOWER.value)
        if upper_pick and lower_pick and whole_pick:
            sep_score = (
                _score_item(upper_pick, weather_profile, sleep_summary, local_date, recent_set, rotation_days, effective_seed)[0]
                + _score_item(lower_pick, weather_profile, sleep_summary, local_date, recent_set, rotation_days, effective_seed)[0]
            ) / 2.0
            whole_score = _score_item(
                whole_pick, weather_profile, sleep_summary, local_date, recent_set, rotation_days, effective_seed
            )[0]
            if whole_score > sep_score + 0.5:
                raw_slots[WardrobeSlot.WHOLE.value] = whole_pick
                prefer_whole = True
            else:
                raw_slots[WardrobeSlot.UPPER.value] = upper_pick
                raw_slots[WardrobeSlot.LOWER.value] = lower_pick
                prefer_whole = False
        elif upper_pick and lower_pick:
            raw_slots[WardrobeSlot.UPPER.value] = upper_pick
            raw_slots[WardrobeSlot.LOWER.value] = lower_pick
            prefer_whole = False
        elif whole_pick:
            raw_slots[WardrobeSlot.WHOLE.value] = whole_pick
            prefer_whole = True
        else:
            if upper_pick:
                raw_slots[WardrobeSlot.UPPER.value] = upper_pick
            if lower_pick:
                raw_slots[WardrobeSlot.LOWER.value] = lower_pick

        feet_pick = _pick_slot(WardrobeSlot.FEET.value)
        if feet_pick:
            raw_slots[WardrobeSlot.FEET.value] = feet_pick
        acc_pick = _pick_slot(WardrobeSlot.ACCESSORY.value)
        if acc_pick and (weather_profile.is_chilly or _score_item(
            acc_pick, weather_profile, sleep_summary, local_date, recent_set, rotation_days, effective_seed
        )[0] >= 1.5):
            raw_slots[WardrobeSlot.ACCESSORY.value] = acc_pick

    # 3. Weather-aware outerwear guarantee: cold/rainy/snowy/windy adds an outer layer if available.
    if weather_profile.needs_outerwear and WardrobeSlot.OUTER.value not in raw_slots:
        outer_pick = _pick_slot(WardrobeSlot.OUTER.value)
        if outer_pick is not None:
            raw_slots[WardrobeSlot.OUTER.value] = outer_pick
    elif weather_profile.temp_band in {"warm", "hot"} and not weather_profile.rainy:
        # Don't force heavy outerwear on hot/warm sunny days.
        outer_item = raw_slots.get(WardrobeSlot.OUTER.value)
        if outer_item is not None and _item_is_warm(outer_item, _item_blob(outer_item)):
            raw_slots.pop(WardrobeSlot.OUTER.value, None)

    clean_slots, stripped = strip_conflicting_garments(
        raw_slots, allow_intimate=allow_intimate, prefer_whole=prefer_whole,
    )

    outfit_name = chosen_outfit.name if chosen_outfit is not None else ""
    summary = format_outfit_prompt_summary(clean_slots, outfit_name=outfit_name)
    suggested_garment: dict[str, str] | None = None
    if clean_slots:
        primary_names = [clean_slots[s].name for s in SLOT_ORDER if s in clean_slots]
        suggested_name = outfit_name or " + ".join(primary_names[:3])
        suggested_garment = {
            "name": suggested_name[:120],
            "details": summary[:400],
        }

    return ResolvedOutfit(
        slots=clean_slots,
        outfit_id=chosen_outfit.outfit_id if chosen_outfit is not None else None,
        outfit_name=outfit_name,
        prompt_summary=summary,
        suggested_garment=suggested_garment,
        weather_profile=weather_profile,
        mirror_selfie=mirror,
        mirror_guidance=mirror_note,
        care_hint=care_hint,
        warm_voice_cue=warm_voice_cue,
        care_reasons=care_reasons,
        stripped_conflicts=stripped,
    )


__all__ = [
    "NON_DAILY_STYLE_TAGS",
    "ResolvedOutfit",
    "SLOT_ORDER",
    "SleepCareSummary",
    "WeatherOutfitProfile",
    "classify_weather_profile",
    "compose_cross_modal_care",
    "detect_mirror_selfie",
    "format_outfit_prompt_summary",
    "is_daily_rotation_eligible_item",
    "is_daily_rotation_eligible_outfit",
    "mirror_selfie_guidance",
    "resolve_outfit_for_context",
    "strip_conflicting_garment_phrases",
    "strip_conflicting_garments",
    "summarize_sleep_context",
]
