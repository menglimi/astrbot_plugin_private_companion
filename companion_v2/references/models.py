"""Value objects for role reference material.

A reference asset is a *registration*: it names an asset that some owner already
stores, records the SHA-256 that owner asserted, and declares what the material
may be used for. The bytes are never copied here, so the registrant stays the
single source and the same picture can serve several declared roles without
"this picture was used" silently granting all of them.

C2-1 requires the digest to be checked when the material is *used*, not only when
it is registered: a file that changed after registration must be refused rather
than quietly influencing a generation.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from companion_v2.foundation.refs import ReferenceValidationError, normalize_utc


class ReferenceKind(str, Enum):
    """What the material is for. Wardrobe items share the asset table."""

    REFERENCE_IMAGE = "reference_image"
    WARDROBE_ITEM = "wardrobe_item"


class ReferenceRole(str, Enum):
    """The V1 use vocabulary, kept verbatim so a planner matches a slot by name."""

    IDENTITY = "identity"
    CO_CHARACTER = "co_character"
    OUTFIT = "outfit"
    POSE = "pose"
    SCENE = "scene"
    STYLE = "style"
    BACKGROUND = "background"
    CONTINUITY = "continuity"
    EDIT_SOURCE = "edit_source"
    EDIT_MASK = "edit_mask"


class ReferenceSource(str, Enum):
    OPERATOR = "operator"
    PROVIDER = "provider"


class ReferenceState(str, Enum):
    ACTIVE = "active"
    WITHDRAWN = "withdrawn"


class WardrobeSlot(str, Enum):
    """Body-part slot for multi-slot wardrobe composition and conflict stripping."""

    UPPER = "upper"
    LOWER = "lower"
    WHOLE = "whole"
    OUTER = "outer"
    FEET = "feet"
    ACCESSORY = "accessory"
    INTIMATE = "intimate"


MAX_LABEL = 120
MAX_MEDIA_REF = 512
MAX_MIME = 120
MAX_ASSET_BYTES = 20 * 1024 * 1024
MAX_ROLE_REFERENCE_BYTES = 256 * 1024 * 1024
MAX_WARDROBE_NAME = 120
MAX_WARDROBE_DESCRIPTION = 2000
MAX_WARDROBE_TAGS = 16
MAX_TAG = 40
MAX_ROTATION_COOLDOWN_DAYS = 365
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

_SHA256 = re.compile(r"[0-9a-f]{64}")


def _opaque(value, *, field, maximum):
    if (not isinstance(value, str) or not value or value != value.strip()
            or len(value) > maximum or "\x00" in value):
        raise ReferenceValidationError(f"{field} must be a bounded opaque token")
    return value


def _text(value, *, field, maximum, required=True):
    if value is None:
        value = ""
    if not isinstance(value, str) or value != value.strip():
        raise ReferenceValidationError(f"{field} must be a trimmed string")
    if len(value) > maximum:
        raise ReferenceValidationError(f"{field} exceeds {maximum} characters")
    if required and not value:
        raise ReferenceValidationError(f"{field} must not be blank")
    return value


@dataclass(frozen=True)
class ContentDigest:
    """The SHA-256 a registrant asserted, checked again whenever it is used."""

    sha256: str

    def __post_init__(self):
        if not isinstance(self.sha256, str) or _SHA256.fullmatch(self.sha256) is None:
            raise ReferenceValidationError("content digest must be a lowercase SHA-256 hex string")

    def matches(self, payload: bytes) -> bool:
        """Compare against real bytes; the only honest way to trust a registration."""
        import hashlib
        if not isinstance(payload, bytes):
            raise ReferenceValidationError("content must be bytes")
        return hashlib.sha256(payload).hexdigest() == self.sha256


@dataclass(frozen=True)
class ReferenceAsset:
    asset_id: str
    kind: ReferenceKind
    role: ReferenceRole
    content_hash: ContentDigest
    size_bytes: int
    mime_type: str
    media_ref: str
    source: ReferenceSource
    state: ReferenceState = ReferenceState.ACTIVE
    label: str = ""
    revision: int = 1
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def __post_init__(self):
        _opaque(self.asset_id, field="asset_id", maximum=128)
        if not isinstance(self.kind, ReferenceKind) or not isinstance(self.role, ReferenceRole):
            raise ReferenceValidationError("a reference asset requires its kind and role")
        if not isinstance(self.content_hash, ContentDigest):
            raise ReferenceValidationError("a reference asset requires its asserted digest")
        if (type(self.size_bytes) is not int or isinstance(self.size_bytes, bool)
                or not 0 < self.size_bytes <= MAX_ASSET_BYTES):
            raise ReferenceValidationError("asset size is outside its bounded range")
        _text(self.mime_type, field="mime_type", maximum=MAX_MIME)
        _opaque(self.media_ref, field="media_ref", maximum=MAX_MEDIA_REF)
        if not isinstance(self.source, ReferenceSource) or not isinstance(self.state, ReferenceState):
            raise ReferenceValidationError("a reference asset requires its source and state")
        _text(self.label, field="label", maximum=MAX_LABEL, required=False)
        if type(self.revision) is not int or self.revision < 1:
            raise ReferenceValidationError("asset revision must be a positive integer")
        for name in ("created_at", "updated_at"):
            value = getattr(self, name)
            if value is not None:
                object.__setattr__(self, name, normalize_utc(value, field=name))

    def verify(self, payload: bytes) -> bool:
        return self.content_hash.matches(payload)

    @property
    def roles(self):
        """The primary declared role; extra roles are separate rows, never implied."""
        return (self.role,)


def _validate_tag_tuple(values, *, field):
    if not isinstance(values, tuple) or len(values) > MAX_WARDROBE_TAGS:
        raise ReferenceValidationError(f"{field} must be a bounded tuple")
    for tag in values:
        _text(tag, field=field, maximum=MAX_TAG)
    if len(set(values)) != len(values):
        raise ReferenceValidationError(f"{field} must be unique")
    return values


def _validate_last_worn_at(value):
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip() or value != value.strip() or len(value) > 64:
        raise ReferenceValidationError("last_worn_at must be an ISO date or timestamp")
    from datetime import date
    if _ISO_DATE_RE.fullmatch(value):
        if date.fromisoformat(value).isoformat() != value:
            raise ReferenceValidationError("last_worn_at date is invalid")
        return value
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise ReferenceValidationError("last_worn_at must be a valid ISO date or timestamp") from error
    if parsed.tzinfo is None:
        raise ReferenceValidationError("last_worn_at timestamp must include timezone")
    return value


def _validate_cooldown_days(value):
    if (type(value) is not int or isinstance(value, bool)
            or not 0 <= value <= MAX_ROTATION_COOLDOWN_DAYS):
        raise ReferenceValidationError("rotation_cooldown_days must be an integer from 0 to 365")
    return value


THERMAL_TIERS = frozenset({"", "freezing", "cold", "cool", "mild", "warm", "hot"})
BOTTOM_KINDS = frozenset({"", "pants", "skirt", "dress", "shorts", "none"})


@dataclass(frozen=True)
class WardrobeItem:
    """An entry in the role's wardrobe; the picture, if any, is a reference asset."""

    item_id: str
    name: str
    description: str = ""
    tags: tuple[str, ...] = ()
    asset_id: str | None = None
    source: ReferenceSource = ReferenceSource.OPERATOR
    state: ReferenceState = ReferenceState.ACTIVE
    revision: int = 1
    created_at: datetime | None = None
    updated_at: datetime | None = None
    slot: WardrobeSlot | str = WardrobeSlot.WHOLE
    style_tags: tuple[str, ...] = ()
    season_tags: tuple[str, ...] = ()
    last_worn_at: str | None = None
    rotation_cooldown_days: int = 0
    garment_tags_en: tuple[str, ...] = ()
    thermal_tier: str = ""
    rain_friendly: bool = False
    bottom_kind: str = ""
    cozy: bool = False

    def __post_init__(self):
        _opaque(self.item_id, field="item_id", maximum=128)
        _text(self.name, field="name", maximum=MAX_WARDROBE_NAME)
        _text(self.description, field="description", maximum=MAX_WARDROBE_DESCRIPTION, required=False)
        _validate_tag_tuple(self.tags, field="wardrobe tags")
        if self.asset_id is not None:
            _opaque(self.asset_id, field="asset_id", maximum=128)
        if not isinstance(self.source, ReferenceSource) or not isinstance(self.state, ReferenceState):
            raise ReferenceValidationError("a wardrobe item requires its source and state")
        if type(self.revision) is not int or self.revision < 1:
            raise ReferenceValidationError("item revision must be a positive integer")
        for name in ("created_at", "updated_at"):
            value = getattr(self, name)
            if value is not None:
                object.__setattr__(self, name, normalize_utc(value, field=name))
        try:
            coerced_slot = self.slot if isinstance(self.slot, WardrobeSlot) else WardrobeSlot(str(self.slot).strip().lower())
        except ValueError as error:
            raise ReferenceValidationError("wardrobe slot is unsupported") from error
        object.__setattr__(self, "slot", coerced_slot)
        _validate_tag_tuple(self.style_tags, field="style_tags")
        _validate_tag_tuple(self.season_tags, field="season_tags")
        _validate_last_worn_at(self.last_worn_at)
        _validate_cooldown_days(self.rotation_cooldown_days)
        _validate_tag_tuple(self.garment_tags_en, field="garment_tags_en")
        tier = str(self.thermal_tier or "").strip().lower()
        if tier not in THERMAL_TIERS:
            raise ReferenceValidationError("thermal_tier must be a declared thermal enum")
        object.__setattr__(self, "thermal_tier", tier)
        if type(self.rain_friendly) is not bool:
            raise ReferenceValidationError("rain_friendly must be boolean")
        bkind = str(self.bottom_kind or "").strip().lower()
        if bkind not in BOTTOM_KINDS:
            raise ReferenceValidationError("bottom_kind must be a declared bottom kind enum")
        object.__setattr__(self, "bottom_kind", bkind)
        if type(self.cozy) is not bool:
            raise ReferenceValidationError("cozy must be boolean")

    @property
    def is_intimate(self) -> bool:
        return self.slot is WardrobeSlot.INTIMATE


@dataclass(frozen=True)
class WardrobeOutfit:
    """A named multi-slot outfit bundle referencing wardrobe items by slot."""

    outfit_id: str
    name: str
    description: str = ""
    slot_items: tuple[tuple[str, str], ...] = ()
    style_tags: tuple[str, ...] = ()
    season_tags: tuple[str, ...] = ()
    weather_tags: tuple[str, ...] = ()
    last_worn_at: str | None = None
    rotation_cooldown_days: int = 3
    is_preset: bool = False
    source: ReferenceSource = ReferenceSource.OPERATOR
    state: ReferenceState = ReferenceState.ACTIVE
    revision: int = 1
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def __post_init__(self):
        _opaque(self.outfit_id, field="outfit_id", maximum=128)
        _text(self.name, field="name", maximum=MAX_WARDROBE_NAME)
        _text(self.description, field="description", maximum=MAX_WARDROBE_DESCRIPTION, required=False)
        if isinstance(self.slot_items, dict):
            normalized = tuple(sorted((str(k).strip().lower(), str(v).strip()) for k, v in self.slot_items.items()))
            object.__setattr__(self, "slot_items", normalized)
        if not isinstance(self.slot_items, tuple) or len(self.slot_items) > len(WardrobeSlot):
            raise ReferenceValidationError("outfit slot_items must be a bounded tuple of (slot, item_id) pairs")
        seen_slots: set[str] = set()
        normalized_pairs: list[tuple[str, str]] = []
        for entry in self.slot_items:
            if not isinstance(entry, tuple) or len(entry) != 2:
                raise ReferenceValidationError("outfit slot entry must be a (slot, item_id) pair")
            raw_slot, item_ref = entry
            try:
                slot = raw_slot if isinstance(raw_slot, WardrobeSlot) else WardrobeSlot(str(raw_slot).strip().lower())
            except ValueError as error:
                raise ReferenceValidationError("outfit slot is unsupported") from error
            if slot.value in seen_slots:
                raise ReferenceValidationError("outfit cannot declare the same slot twice")
            seen_slots.add(slot.value)
            _opaque(item_ref, field="slot item_id", maximum=128)
            normalized_pairs.append((slot.value, item_ref))
        object.__setattr__(self, "slot_items", tuple(sorted(normalized_pairs)))
        _validate_tag_tuple(self.style_tags, field="style_tags")
        _validate_tag_tuple(self.season_tags, field="season_tags")
        _validate_tag_tuple(self.weather_tags, field="weather_tags")
        _validate_last_worn_at(self.last_worn_at)
        _validate_cooldown_days(self.rotation_cooldown_days)
        if type(self.is_preset) is not bool:
            raise ReferenceValidationError("is_preset must be boolean")
        if not isinstance(self.source, ReferenceSource) or not isinstance(self.state, ReferenceState):
            raise ReferenceValidationError("a wardrobe outfit requires its source and state")
        if type(self.revision) is not int or self.revision < 1:
            raise ReferenceValidationError("outfit revision must be a positive integer")
        for name in ("created_at", "updated_at"):
            value = getattr(self, name)
            if value is not None:
                object.__setattr__(self, name, normalize_utc(value, field=name))

    def slots_dict(self) -> dict[str, str]:
        return dict(self.slot_items)

    @property
    def item_ids(self) -> tuple[str, ...]:
        return tuple(item_id for _, item_id in self.slot_items)
