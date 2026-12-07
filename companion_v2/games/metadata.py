"""Authoritative server-side game catalog metadata and outcome normalization.

Replaces client-side keyword heuristics (such as substring ``"go"`` hijacking
``"bingo"`` or localized Chinese settlement parsing) with explicit, strictly
enumerated contract fields:
- ``category``: ``"board" | "strategy" | "deduction" | "party"``
- ``icon``: canonical glyph/emoji for UI rendering
- ``outcome``: ``"win" | "loss" | "draw"`` (from the human player's perspective)
"""

from __future__ import annotations

from typing import Any, Mapping


VALID_GAME_CATEGORIES: tuple[str, ...] = ("board", "strategy", "deduction", "party")
VALID_GAME_OUTCOMES: tuple[str, ...] = ("win", "loss", "draw")

GAME_CATALOG_METADATA: dict[str, dict[str, Any]] = {
    "tictactoe": {
        "game_type": "tictactoe",
        "label": "井字棋",
        "category": "board",
        "icon": "⭕",
        "description": "3×3 棋盘，由 Bot 人格决定三档棋力。",
        "min_players": 1,
        "max_players": 2,
    },
    "gomoku": {
        "game_type": "gomoku",
        "label": "五子棋",
        "category": "board",
        "icon": "⚫",
        "description": "15×15 棋盘，由 Bot 人格决定三档棋力。",
        "min_players": 1,
        "max_players": 2,
    },
    "xiangqi": {
        "game_type": "xiangqi",
        "label": "中国象棋",
        "category": "board",
        "icon": "♟️",
        "description": "使用独立 Pikafish 引擎进行对局。",
        "min_players": 1,
        "max_players": 2,
    },
    "pig_dice": {
        "game_type": "pig_dice",
        "label": "掷骰竞分",
        "category": "strategy",
        "icon": "🎲",
        "description": "继续冒险或及时收手，由 Bot 人格决定风险倾向。",
        "min_players": 1,
        "max_players": 2,
    },
    "blackjack": {
        "game_type": "blackjack",
        "label": "二十一点",
        "category": "strategy",
        "icon": "🃏",
        "description": "用户当闲家、Bot 当庄家比点数；支持 1-6 位玩家各自对庄。",
        "min_players": 1,
        "max_players": 6,
    },
    "turtle_soup": {
        "game_type": "turtle_soup",
        "label": "海龟汤",
        "category": "deduction",
        "icon": "🍲",
        "description": "支持 Bot 出题、玩家出题和多人轮流参与。",
        "min_players": 1,
        "max_players": 6,
    },
    "draw_guess": {
        "game_type": "draw_guess",
        "label": "你画我猜",
        "category": "party",
        "icon": "🎨",
        "description": "用户作画，Bot 使用视觉模型猜图。",
        "min_players": 1,
        "max_players": 2,
    },
}

_CATEGORY_DEFAULT_ICONS: dict[str, str] = {
    "board": "♟️",
    "strategy": "🃏",
    "deduction": "🔍",
    "party": "🎉",
}

_OUTCOME_ENUM_MAP: dict[str, str] = {
    "user": "win",
    "player": "win",
    "human": "win",
    "human_win": "win",
    "cooperative_success": "win",
    "win": "win",
    "companion": "loss",
    "bot": "loss",
    "bot_win": "loss",
    "cooperative_unsolved": "loss",
    "loss": "loss",
    "draw": "draw",
    "tie": "draw",
    "mixed": "draw",
}


def canonical_game_kind(game_type: Any) -> str:
    """Normalize ``native_v2:<kind>`` or plain ``<kind>`` into canonical lowercase kind."""
    raw = str(game_type or "").strip().lower()
    if raw.startswith("native_v2:"):
        raw = raw[len("native_v2:"):].strip()
    return raw


def normalize_game_category(value: Any, *, default: str = "") -> str:
    """Validate an explicit category against ``VALID_GAME_CATEGORIES`` without guessing."""
    raw = str(value or "").strip().lower()
    if raw in VALID_GAME_CATEGORIES:
        return raw
    return default


def resolve_game_metadata(
    game_type: Any,
    *,
    explicit_category: Any = "",
    explicit_icon: Any = "",
    label: Any = "",
    description: Any = "",
) -> dict[str, Any]:
    """Return authoritative ``category`` and ``icon`` for a game descriptor.

    Uses exact canonical lookup or explicit server-declared category only;
    never performs substring heuristics so names like ``bingo`` or
    ``dragon_quest`` can never be misclassified as board games.
    """
    kind = canonical_game_kind(game_type)
    builtin = GAME_CATALOG_METADATA.get(kind)
    category = normalize_game_category(explicit_category)
    if not category:
        category = builtin["category"] if builtin else "party"
    icon = str(explicit_icon or "").strip()
    if not icon:
        icon = builtin["icon"] if builtin else _CATEGORY_DEFAULT_ICONS.get(category, "🎮")
    resolved_label = str(label or "").strip() or (builtin["label"] if builtin else kind)
    resolved_description = str(description or "").strip() or (
        builtin["description"] if builtin else "陪伴游戏房间"
    )
    return {
        "game_type": kind,
        "label": resolved_label,
        "category": category,
        "icon": icon,
        "description": resolved_description,
        "min_players": builtin["min_players"] if builtin else 1,
        "max_players": builtin["max_players"] if builtin else 2,
    }


def normalize_game_outcome(value: Any) -> str | None:
    """Map canonical winner/outcome enums to ``"win" | "loss" | "draw"``."""
    raw = str(value or "").strip().lower()
    if not raw:
        return None
    return _OUTCOME_ENUM_MAP.get(raw)


def enrich_game_descriptor(descriptor: Mapping[str, Any]) -> dict[str, Any]:
    """Ensure any game catalog descriptor carries authoritative ``category`` and ``icon``."""
    result = dict(descriptor)
    meta = resolve_game_metadata(
        result.get("game_type") or result.get("id") or result.get("kind"),
        explicit_category=result.get("category"),
        explicit_icon=result.get("icon"),
        label=result.get("label") or result.get("title"),
        description=result.get("description"),
    )
    result["category"] = meta["category"]
    result["icon"] = meta["icon"]
    if not str(result.get("label") or "").strip():
        result["label"] = meta["label"]
    if not str(result.get("description") or "").strip():
        result["description"] = meta["description"]
    return result
