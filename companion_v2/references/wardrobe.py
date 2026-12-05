"""The role's wardrobe: how much of it may reach a generation, and how.

Wardrobe items are data, not configuration. V1 kept the item list inside the
config document with an ``invisible`` flag, which meant an installation's clothes
lived in a settings blob. V2 keeps the items as registered rows
(``companion_v2/references``) and leaves only switches and ceilings here — a list
of items is not a scalar, and the configuration registry cannot hold one.

Both switches default to off, and the two ceilings default to the V1 values, so an
installation that never edits this group behaves as it did before.
"""

from __future__ import annotations

from companion_v2.configuration.models import ConfigLayer, ConfigTarget, ConfigurationError
from companion_v2.configuration.owners import SparseConfigurationOwner
from companion_v2.configuration.registry import FieldDefinition, ValueKind
from companion_v2.execution.models import require

from .models import ReferenceSource, ReferenceState, WardrobeItem, WardrobeOutfit, WardrobeSlot


GROUP = "wardrobe"
OWNER = GROUP
LAYER = (ConfigLayer.ROLE,)

# V1 bounded the operator's own words at 800 characters and never truncated them.
MAX_TENDENCY = 800
MAX_IMAGE_PROMPT = 800

DEFAULTS = {
    # Off until an operator turns the wardrobe on for this role.
    "enabled": False,
    # The operator's own note about how the role tends to dress.
    "tendency": "",
    # Whether the wardrobe may be described in a prompt at all.
    "prompt_enabled": False,
    # How many items one prompt may name.
    "prompt_max_items": 12,
    # How many pictures one outfit request may take in.
    "image_max_count": 3,
    # How the role should be dressed, in the operator's words.
    "image_prompt": "",
}
LIMITS = {"prompt_max_items": (1, 24), "image_max_count": (1, 8)}
BOOLEAN_FIELDS = ("enabled", "prompt_enabled")
INTEGER_FIELDS = tuple(LIMITS)
TEXT_FIELDS = {"tendency": MAX_TENDENCY, "image_prompt": MAX_IMAGE_PROMPT}


def target_for(context):
    return ConfigTarget(context.scope.installation_id, ConfigLayer.ROLE,
                        context.role_binding.role, bot_id=context.scope.bot_id)


def validate(values):
    if type(values) is not dict or set(values) != set(DEFAULTS):
        raise ConfigurationError("wardrobe_configuration_invalid",
                                 "provide the declared wardrobe settings")
    if any(type(values[name]) is not bool for name in BOOLEAN_FIELDS):
        raise ConfigurationError("wardrobe_configuration_invalid", "wardrobe switches must be boolean")
    for name, maximum in TEXT_FIELDS.items():
        value = values[name]
        if type(value) is not str:
            raise ConfigurationError("wardrobe_configuration_invalid", f"{name} must be text")
        # Refused, never truncated: a silently shortened note would look saved.
        if len(value) > maximum:
            raise ConfigurationError("wardrobe_configuration_invalid",
                                     f"{name} exceeds {maximum} characters")
    for name in INTEGER_FIELDS:
        low, high = LIMITS[name]
        value = values[name]
        if type(value) is not int or isinstance(value, bool) or not low <= value <= high:
            raise ConfigurationError("wardrobe_configuration_invalid",
                                     f"{name} must be an integer from {low} to {high}")
    return values


def configuration_fields():
    definitions = []
    for name, value in DEFAULTS.items():
        if name in TEXT_FIELDS:
            kind = ValueKind.TEXT
        elif type(value) is bool:
            kind = ValueKind.BOOLEAN
        else:
            kind = ValueKind.INTEGER
        bounds = ({"minimum": LIMITS[name][0], "maximum": LIMITS[name][1]} if name in LIMITS
                  else {"maximum": TEXT_FIELDS[name]} if name in TEXT_FIELDS else {})
        definitions.append(FieldDefinition(GROUP + "." + name, GROUP, GROUP, kind, value,
                                          layers=LAYER, owner_id=OWNER, **bounds))
    return tuple(definitions)


class WardrobeConfigurationOwner(SparseConfigurationOwner):
    owner_id = OWNER

    def preview_set(self, target, fields, *, changes):
        result = super().preview_set(target, fields, changes=changes)
        validate({key.removeprefix(GROUP + "."): item.value for key, item in result.items()})
        return result

    def write(self, target, fields, *, changes, reset, expected_revision, observed_at):
        with self.store.transaction():
            result = super().write(target, fields, changes=changes, reset=reset,
                                   expected_revision=expected_revision, observed_at=observed_at)
            validate({key.removeprefix(GROUP + "."): item.value
                      for key, item in self.read(target, fields).fields.items()})
            return result


class WardrobeSettings:
    """Read one role's wardrobe options without inventing a second scope."""

    def __init__(self, configuration, *, target_resolver=None):
        self.configuration = configuration
        self.target_resolver = target_resolver

    def target(self, context):
        return self.target_resolver(context) if self.target_resolver else target_for(context)

    def read(self, context, at):
        snapshot = require(self.configuration.read(context.actor, target=target_for(context),
                                                  group_id=GROUP, observed_at=at))
        target = self.target(context)
        if target != target_for(context):
            # Authorize the original actor above; share only role material.
            owner = WardrobeConfigurationOwner(self.configuration.runtime)
            with self.configuration.store.read_snapshot():
                shared = owner.read(target, configuration_fields())
            return validate({key.removeprefix(GROUP + '.'): item.value
                             for key, item in shared.fields.items()})
        return validate({key.removeprefix(GROUP + "."): value for key, value in snapshot.values.items()})


# --- Curated multi-slot starter wardrobe presets -----------------------------
# Pure-domain starter items and named outfit bundles that operators can install
# on demand without hand-authoring every slot. Kept well within the 24-item cap.
STARTER_WARDROBE_ITEMS: tuple[WardrobeItem, ...] = (
    WardrobeItem(
        item_id="preset-upper-cream-knit",
        name="米白针织毛衣",
        description="柔软微宽松米白色圆领针织衫，适合春秋单穿或冬季内搭",
        tags=("针织", "日常", "温柔"),
        slot=WardrobeSlot.UPPER,
        style_tags=("casual", "cozy", "gentle"),
        season_tags=("spring", "autumn", "winter"),
        rotation_cooldown_days=3,
    ),
    WardrobeItem(
        item_id="preset-upper-linen-blouse",
        name="浅蓝棉麻短袖衬衫",
        description="清爽透气的浅天蓝色棉麻短袖衬衫，微卷袖口",
        tags=("衬衫", "清爽", "夏季"),
        slot=WardrobeSlot.UPPER,
        style_tags=("casual", "fresh"),
        season_tags=("spring", "summer"),
        rotation_cooldown_days=2,
    ),
    WardrobeItem(
        item_id="preset-lower-pleated-skirt",
        name="深棕格纹百褶裙",
        description="高腰中短格纹百褶裙，利落显腿长",
        tags=("裙装", "学院", "日常"),
        slot=WardrobeSlot.LOWER,
        style_tags=("preppy", "casual", "gentle"),
        season_tags=("spring", "autumn"),
        rotation_cooldown_days=3,
    ),
    WardrobeItem(
        item_id="preset-lower-straight-jeans",
        name="浅蓝直筒牛仔裤",
        description="水洗浅蓝色高腰直筒牛仔裤，百搭舒适",
        tags=("牛仔", "休闲", "百搭"),
        slot=WardrobeSlot.LOWER,
        style_tags=("casual", "commute"),
        season_tags=("spring", "summer", "autumn", "winter"),
        rotation_cooldown_days=2,
    ),
    WardrobeItem(
        item_id="preset-whole-floral-dress",
        name="奶黄碎花连衣裙",
        description="轻盈收腰小碎花连衣裙，裙摆自然垂坠",
        tags=("连衣裙", "温柔", "约会"),
        slot=WardrobeSlot.WHOLE,
        style_tags=("romantic", "fresh", "gentle"),
        season_tags=("spring", "summer"),
        rotation_cooldown_days=4,
    ),
    WardrobeItem(
        item_id="preset-whole-home-lounge",
        name="燕麦色居家针织套装",
        description="亲肤软糯的燕麦色家居长袖长裤套装，放松透气",
        tags=("居家", "舒适", "休闲"),
        slot=WardrobeSlot.WHOLE,
        style_tags=("home", "cozy"),
        season_tags=("spring", "autumn", "winter"),
        rotation_cooldown_days=2,
    ),
    WardrobeItem(
        item_id="preset-outer-camel-coat",
        name="驼色羊毛呢大衣",
        description="中长款双排扣驼色羊毛大衣，防风保暖",
        tags=("大衣", "保暖", "秋冬"),
        slot=WardrobeSlot.OUTER,
        style_tags=("elegant", "warm", "commute"),
        season_tags=("autumn", "winter"),
        rotation_cooldown_days=2,
    ),
    WardrobeItem(
        item_id="preset-outer-rain-trench",
        name="雾灰防风连帽风衣",
        description="防泼水轻便中长款连帽风衣，阴雨天出门实用利落",
        tags=("风衣", "雨天", "防风"),
        slot=WardrobeSlot.OUTER,
        style_tags=("commute", "rainy", "casual"),
        season_tags=("spring", "autumn"),
        rotation_cooldown_days=2,
    ),
    WardrobeItem(
        item_id="preset-outer-cardigan",
        name="奶杏色针织开衫",
        description="薄款软绵开衫外套，适合微凉天气叠穿",
        tags=("开衫", "叠穿", "温柔"),
        slot=WardrobeSlot.OUTER,
        style_tags=("cozy", "gentle", "casual"),
        season_tags=("spring", "autumn"),
        rotation_cooldown_days=2,
    ),
    WardrobeItem(
        item_id="preset-feet-canvas-sneakers",
        name="白色低帮帆布鞋",
        description="干净轻便的纯白帆布板鞋",
        tags=("运动鞋", "休闲", "百搭"),
        slot=WardrobeSlot.FEET,
        style_tags=("casual", "fresh"),
        season_tags=("spring", "summer", "autumn"),
        rotation_cooldown_days=1,
    ),
    WardrobeItem(
        item_id="preset-feet-ankle-boots",
        name="焦糖色短筒马丁靴",
        description="防滑保暖短靴，雨天与降温天都好走",
        tags=("短靴", "保暖", "雨天"),
        slot=WardrobeSlot.FEET,
        style_tags=("warm", "commute", "rainy"),
        season_tags=("autumn", "winter"),
        rotation_cooldown_days=1,
    ),
    WardrobeItem(
        item_id="preset-acc-knit-scarf",
        name="格纹羊绒围巾",
        description="柔和米驼格纹羊绒围巾，冷天护颈提气色",
        tags=("围巾", "保暖", "配饰"),
        slot=WardrobeSlot.ACCESSORY,
        style_tags=("warm", "cozy", "gentle"),
        season_tags=("autumn", "winter"),
        rotation_cooldown_days=2,
    ),
)

STARTER_WARDROBE_OUTFITS: tuple[WardrobeOutfit, ...] = (
    WardrobeOutfit(
        outfit_id="preset-outfit-spring-casual",
        name="春日轻暖日常",
        description="浅蓝衬衫搭直筒牛仔与针织开衫，轻快舒服",
        slot_items=(
            ("upper", "preset-upper-linen-blouse"),
            ("lower", "preset-lower-straight-jeans"),
            ("outer", "preset-outer-cardigan"),
            ("feet", "preset-feet-canvas-sneakers"),
        ),
        style_tags=("casual", "fresh"),
        season_tags=("spring", "autumn"),
        weather_tags=("cool", "mild"),
        rotation_cooldown_days=3,
        is_preset=True,
    ),
    WardrobeOutfit(
        outfit_id="preset-outfit-summer-breeze",
        name="晴夏微风碎花",
        description="奶黄碎花连衣裙配小白鞋，清爽灵动",
        slot_items=(
            ("whole", "preset-whole-floral-dress"),
            ("feet", "preset-feet-canvas-sneakers"),
        ),
        style_tags=("romantic", "fresh"),
        season_tags=("spring", "summer"),
        weather_tags=("warm", "hot", "sunny"),
        rotation_cooldown_days=4,
        is_preset=True,
    ),
    WardrobeOutfit(
        outfit_id="preset-outfit-autumn-knit",
        name="秋日针织学院",
        description="米白针织衫配深棕格纹百褶裙与开衫，温柔有层次",
        slot_items=(
            ("upper", "preset-upper-cream-knit"),
            ("lower", "preset-lower-pleated-skirt"),
            ("outer", "preset-outer-cardigan"),
            ("feet", "preset-feet-ankle-boots"),
        ),
        style_tags=("gentle", "preppy", "cozy"),
        season_tags=("spring", "autumn"),
        weather_tags=("cool", "mild"),
        rotation_cooldown_days=3,
        is_preset=True,
    ),
    WardrobeOutfit(
        outfit_id="preset-outfit-rainy-commute",
        name="雨天防风叠穿",
        description="防泼水连帽风衣内搭米白针织与牛仔裤，配防滑短靴",
        slot_items=(
            ("upper", "preset-upper-cream-knit"),
            ("lower", "preset-lower-straight-jeans"),
            ("outer", "preset-outer-rain-trench"),
            ("feet", "preset-feet-ankle-boots"),
        ),
        style_tags=("commute", "rainy", "casual"),
        season_tags=("spring", "autumn", "winter"),
        weather_tags=("rainy", "windy", "cool", "cold"),
        rotation_cooldown_days=2,
        is_preset=True,
    ),
    WardrobeOutfit(
        outfit_id="preset-outfit-winter-warm",
        name="冬日暖绒大衣",
        description="米白毛衣配直筒牛仔，外搭驼色羊毛大衣、围巾与短靴，从容御寒",
        slot_items=(
            ("upper", "preset-upper-cream-knit"),
            ("lower", "preset-lower-straight-jeans"),
            ("outer", "preset-outer-camel-coat"),
            ("feet", "preset-feet-ankle-boots"),
            ("accessory", "preset-acc-knit-scarf"),
        ),
        style_tags=("warm", "elegant", "cozy"),
        season_tags=("autumn", "winter"),
        weather_tags=("cold", "freezing", "snowy", "windy"),
        rotation_cooldown_days=2,
        is_preset=True,
    ),
    WardrobeOutfit(
        outfit_id="preset-outfit-cozy-home",
        name="慵懒居家软糯",
        description="燕麦色居家针织套装，适合熬夜后放松休整或宅家日常",
        slot_items=(
            ("whole", "preset-whole-home-lounge"),
        ),
        style_tags=("home", "cozy"),
        season_tags=("spring", "autumn", "winter"),
        weather_tags=("indoor", "mild", "cool"),
        rotation_cooldown_days=2,
        is_preset=True,
    ),
)


def starter_wardrobe_presets(*, season: str | None = None) -> tuple[tuple[WardrobeItem, ...], tuple[WardrobeOutfit, ...]]:
    """Return curated starter items and outfit bundles, optionally filtered by season."""
    if not season:
        return STARTER_WARDROBE_ITEMS, STARTER_WARDROBE_OUTFITS
    key = str(season).strip().lower()
    items = tuple(item for item in STARTER_WARDROBE_ITEMS if not item.season_tags or key in item.season_tags)
    item_ids = {item.item_id for item in items}
    outfits = tuple(
        outfit for outfit in STARTER_WARDROBE_OUTFITS
        if (not outfit.season_tags or key in outfit.season_tags)
        and all(ref in item_ids for _, ref in outfit.slot_items)
    )
    return items, outfits


def seed_starter_wardrobe(repository, owner: str, *, created_at, season: str | None = None) -> dict[str, int]:
    """Idempotently install curated starter wardrobe presets without leaving dangling outfits."""
    from companion_v2.storage.reference_asset_schema import reference_limit, wardrobe_outfit_limit

    items, outfits = starter_wardrobe_presets(season=season)
    existing_items = {item.item_id for item in repository.list_items(owner, state=None)}
    active_item_ids = {item.item_id for item in repository.list_items(owner, state=ReferenceState.ACTIVE)}
    active_item_count = repository.count_active_items(owner)
    added_items = 0
    for preset in items:
        if preset.item_id in existing_items:
            continue
        if active_item_count >= reference_limit():
            break
        repository.put_item(
            owner,
            WardrobeItem(
                item_id=preset.item_id,
                name=preset.name,
                description=preset.description,
                tags=preset.tags,
                source=ReferenceSource.OPERATOR,
                slot=preset.slot,
                style_tags=preset.style_tags,
                season_tags=preset.season_tags,
                rotation_cooldown_days=preset.rotation_cooldown_days,
                created_at=created_at,
                updated_at=created_at,
            ),
            created_at=created_at,
        )
        existing_items.add(preset.item_id)
        active_item_ids.add(preset.item_id)
        active_item_count += 1
        added_items += 1

    existing_outfits = {outfit.outfit_id for outfit in repository.list_outfits(owner, state=None)}
    active_outfit_count = repository.count_outfits(owner)
    added_outfits = 0
    skipped_outfits = 0
    for preset in outfits:
        if preset.outfit_id in existing_outfits:
            continue
        if active_outfit_count >= wardrobe_outfit_limit():
            skipped_outfits += 1
            continue
        if not all(ref_id in active_item_ids for _, ref_id in preset.slot_items):
            skipped_outfits += 1
            continue
        repository.put_outfit(
            owner,
            WardrobeOutfit(
                outfit_id=preset.outfit_id,
                name=preset.name,
                description=preset.description,
                slot_items=preset.slot_items,
                style_tags=preset.style_tags,
                season_tags=preset.season_tags,
                weather_tags=preset.weather_tags,
                rotation_cooldown_days=preset.rotation_cooldown_days,
                is_preset=True,
                source=ReferenceSource.OPERATOR,
                created_at=created_at,
                updated_at=created_at,
            ),
            created_at=created_at,
        )
        existing_outfits.add(preset.outfit_id)
        active_outfit_count += 1
        added_outfits += 1
    return {
        "items_added": added_items,
        "outfits_added": added_outfits,
        "outfits_skipped": skipped_outfits,
    }


__all__ = ["DEFAULTS", "GROUP", "LAYER", "LIMITS", "MAX_IMAGE_PROMPT", "MAX_TENDENCY", "OWNER",
           "STARTER_WARDROBE_ITEMS", "STARTER_WARDROBE_OUTFITS",
           "WardrobeConfigurationOwner", "WardrobeSettings", "configuration_fields",
           "seed_starter_wardrobe", "starter_wardrobe_presets", "target_for", "validate"]
