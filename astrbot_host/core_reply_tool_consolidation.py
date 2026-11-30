"""Lazy/active game tool gating and launcher dispatch for native core replies."""

from __future__ import annotations

from collections.abc import Mapping
import json
from typing import Any

from companion_v2.execution.models import TaskError, encode
from companion_v2.games.native.context import GAME_LABELS
from companion_v2.model_gateway.models import ToolSpec


GAME_OPEN_ACTION = "game.open"
GAME_KIND_ORDER = (
    "tictactoe",
    "gomoku",
    "pig_dice",
    "blackjack",
    "xiangqi",
    "turtle_soup",
    "draw_guess",
)
GAME_CREATE_BY_KIND = {kind: f"game.{kind}.create" for kind in GAME_KIND_ORDER}
_CREATE_TO_KIND = {action: kind for kind, action in GAME_CREATE_BY_KIND.items()}
_KNOWN_GAME_KINDS = frozenset(GAME_KIND_ORDER)
_ACTIVE_INTERACTIVE_ROOM_STATUSES = frozenset({
    "waiting",
    "setup",
    "active",
    "rematch_pending",
    "paused",
})
_DIFFICULTIES = ("easy", "normal", "hard")
_GOMOKU_SIDES = ("black", "white")
_XIANGQI_SIDES = ("red", "black")


def game_kind_for_action(action: str) -> str | None:
    """Return the canonical game kind for a native ``game.<kind>.*`` action."""
    if not isinstance(action, str) or not action.startswith("game.") or action == GAME_OPEN_ACTION:
        return None
    parts = action.split(".")
    if len(parts) < 3:
        return None
    kind = parts[1]
    return kind if kind in _KNOWN_GAME_KINDS else None


def authorized_game_kinds(offered) -> tuple[str, ...]:
    """Return canonically ordered game kinds whose create action is authorized."""
    present = {
        _CREATE_TO_KIND[item.spec.action]
        for item in offered
        if item.spec.action in _CREATE_TO_KIND
    }
    return tuple(kind for kind in GAME_KIND_ORDER if kind in present)


def _is_native_game_provider(candidate) -> bool:
    if candidate is None:
        return False
    if callable(getattr(candidate, "active_game_kinds", None)):
        return True
    return getattr(candidate, "store", None) is not None and getattr(candidate, "plugin", None) is not None


def _provider_active_game_kinds(provider, context_doc: dict[str, Any]) -> frozenset[str]:
    """Read active enabled game kinds from NativeGameProvider without modifying hashed game source."""
    if provider is None or not isinstance(context_doc, dict):
        return frozenset()
    active_reader = getattr(provider, "active_game_kinds", None)
    if callable(active_reader):
        try:
            return frozenset(kind for kind in active_reader(context_doc) if kind in _KNOWN_GAME_KINDS)
        except Exception:
            return frozenset()
    if getattr(provider, "closed", False):
        return frozenset()
    store = getattr(provider, "store", None)
    lock = getattr(store, "lock", None)
    data = getattr(store, "data", None)
    plugin = getattr(provider, "plugin", None)
    if store is None or lock is None or not isinstance(data, Mapping):
        return frozenset()
    try:
        from companion_v2.games.native import provider as game_provider
        scope = game_provider._hash(game_provider._context(context_doc))
    except Exception:
        return frozenset()
    with lock:
        scopes = data.get("scopes")
        if not isinstance(scopes, Mapping):
            return frozenset()
        rooms = scopes.get(scope, {})
        if not isinstance(rooms, Mapping):
            return frozenset()
        found: set[str] = set()
        for room in rooms.values():
            if not isinstance(room, Mapping) or room.get("status") != "active":
                continue
            kind = game_provider._record_kind(room)
            if kind in _KNOWN_GAME_KINDS and getattr(plugin, f"native_v2_{kind}_enabled", False):
                found.add(kind)
        return frozenset(found)


def _resolve_game_runtime_and_provider(app) -> tuple[Any, Any]:
    """Unwrap composed tool ports (e.g. CompositeAstrBotToolPort) to locate GameRuntime and NativeGameProvider."""
    service = None
    provider = None
    pending = [getattr(app, "native_tool_port", None)]
    visited: set[int] = set()
    while pending:
        port = pending.pop(0)
        if port is None or id(port) in visited:
            continue
        visited.add(id(port))
        service_getter = getattr(port, "service", None)
        if service is None and callable(service_getter):
            try:
                candidate = service_getter("game")
            except Exception:
                candidate = None
            if candidate is not None:
                service = candidate
        if service is not None and provider is None:
            provider = getattr(service, "_native_provider", None)
        api_getter = getattr(port, "api", None)
        if (service is None or provider is None) and callable(api_getter):
            try:
                candidate = api_getter("game")
            except Exception:
                candidate = None
            if candidate is not None:
                if provider is None and _is_native_game_provider(candidate):
                    provider = candidate
                if service is None:
                    plugin = getattr(candidate, "_plugin", None)
                    if plugin is not None:
                        service = plugin
                        if provider is None:
                            provider = getattr(plugin, "_native_provider", None)
        if service is not None and provider is not None:
            break
        nested = getattr(port, "ports", ())
        if isinstance(nested, (tuple, list)):
            pending.extend(nested)
    if service is None:
        service = getattr(app, "game_service", None)
        if service is not None and provider is None:
            provider = getattr(service, "_native_provider", None)
    return service, provider


def active_game_kinds_for_session(session) -> frozenset[str]:
    """Inspect in-memory active or invited game rooms for this exact conversation."""
    active: set[str] = set()
    state = getattr(session, "state", None)
    if isinstance(state, dict):
        turn_active = state.get("_active_game_kinds")
        if isinstance(turn_active, (set, frozenset, list, tuple)):
            active.update(kind for kind in turn_active if kind in _KNOWN_GAME_KINDS)

    app = getattr(session, "application", None)
    service, provider = _resolve_game_runtime_and_provider(app)
    if provider is None and service is None:
        return frozenset(active)

    if provider is not None:
        try:
            context_doc = json.loads(encode(session.context))
        except Exception:
            context_doc = None
        if isinstance(context_doc, dict):
            active.update(_provider_active_game_kinds(provider, context_doc))

    manager = getattr(service, "manager", None)
    for_session = getattr(manager, "for_session", None)
    if callable(for_session):
        session_ids = set()
        event_session = str(getattr(getattr(session, "event", None), "unified_msg_origin", "") or "").strip()
        if event_session:
            session_ids.add(event_session)
        scope_session = str(getattr(getattr(session, "context", None), "scope", None)
                            and getattr(session.context.scope, "session_id", "") or "").strip()
        if scope_session:
            session_ids.add(scope_session)
        for session_id in session_ids:
            try:
                rooms = for_session(session_id) or ()
            except Exception:
                continue
            for room in rooms:
                status = getattr(room, "status", None)
                kind = getattr(room, "game_type", None)
                if status in _ACTIVE_INTERACTIVE_ROOM_STATUSES and kind in _KNOWN_GAME_KINDS:
                    active.add(kind)

    return frozenset(active)


def game_open_spec(kinds: tuple[str, ...]) -> ToolSpec:
    """Build the single static window-invariant launcher spec for authorized games."""
    ordered = tuple(kind for kind in GAME_KIND_ORDER if kind in kinds)
    labels = "、".join(f"{kind}({GAME_LABELS[kind]})" for kind in ordered)
    has_gomoku = "gomoku" in ordered
    has_xiangqi = "xiangqi" in ordered
    description = (
        f"开始或接续已授权的聊天/网页游戏并返回房间链接（已有未结束对局时接续原局）。支持：{labels}。"
    )
    properties: dict[str, Any] = {
        "game_type": {
            "type": "string",
            "enum": list(ordered),
            "description": "要开始或接续的游戏类型。",
        },
    }
    if any(kind != "turtle_soup" for kind in ordered):
        properties["difficulty"] = {
            "type": "string",
            "enum": list(_DIFFICULTIES),
            "description": "难度（海龟汤不填，其余默认 normal）。",
        }
    if has_gomoku or has_xiangqi:
        if has_gomoku and has_xiangqi:
            sides = ["black", "white", "red"]
            side_desc = "用户执棋方：五子棋填 black/white（角色执黑先下填 white），象棋填 red/black。"
        elif has_gomoku:
            sides = ["black", "white"]
            side_desc = "用户（发言者）执棋颜色：让角色执黑先下时填 white，默认 black。"
        else:
            sides = ["red", "black"]
            side_desc = "中国象棋用户执棋方（red/black，默认 red）。"
        properties["human_side"] = {
            "type": "string",
            "enum": sides,
            "description": side_desc,
        }
    schema = {
        "type": "object",
        "properties": properties,
        "required": ["game_type"],
        "additionalProperties": False,
    }
    return ToolSpec(GAME_OPEN_ACTION, description, encode(schema))


def gate_game_tools(offered, *, active_kinds: frozenset[str], wrap_offered):
    """Gate idle ``game.<kind>.*`` tools behind active/invited room state.

    When games are authorized for a private chat:
      - Always expose one lightweight static launcher (``game.open``) keyed only
        on window-authorized game kinds so idle turns keep an invariant prefix.
      - Expose a game kind's play/snapshot/close tools only while that kind has
        an active or invited room in the current conversation.
    """
    has_game_tools = any(game_kind_for_action(item.spec.action) is not None for item in offered)
    if not has_game_tools:
        return list(offered)
    creatable = authorized_game_kinds(offered)
    result = []
    launcher_inserted = False
    for item in offered:
        kind = game_kind_for_action(item.spec.action)
        if kind is None:
            result.append(item)
            continue
        if creatable and not launcher_inserted:
            result.append(wrap_offered(game_open_spec(creatable), "game_launcher"))
            launcher_inserted = True
        if kind in active_kinds:
            if creatable and item.spec.action == GAME_CREATE_BY_KIND.get(kind):
                continue
            result.append(item)
    return result


def resolve_game_open_call(
    arguments: Mapping[str, Any],
    *,
    authorized_kinds: frozenset[str],
) -> tuple[str, dict[str, Any]]:
    """Map ``game.open`` arguments to the underlying ``game.<kind>.create`` call."""
    if not isinstance(arguments, Mapping):
        raise TaskError("invalid_tool_arguments", "game.open arguments must be an object")
    extra_keys = set(arguments) - {"game_type", "difficulty", "human_side"}
    if extra_keys:
        raise TaskError("invalid_tool_arguments", "game.open received unsupported parameters")
    game_type = arguments.get("game_type")
    if not isinstance(game_type, str) or game_type not in _KNOWN_GAME_KINDS:
        raise TaskError("invalid_tool_arguments", "game_type must be a supported game kind")
    if game_type not in authorized_kinds:
        raise TaskError("core_tool_unavailable", "the requested game type is not authorized for this conversation")

    create_action = GAME_CREATE_BY_KIND[game_type]
    if game_type == "turtle_soup":
        if "human_side" in arguments:
            raise TaskError("invalid_tool_arguments", "turtle_soup does not accept human_side")
        if "difficulty" in arguments and arguments["difficulty"] not in _DIFFICULTIES:
            raise TaskError("invalid_tool_arguments", "invalid game difficulty")
        return create_action, {}

    difficulty = arguments.get("difficulty", "normal")
    if not isinstance(difficulty, str) or difficulty not in _DIFFICULTIES:
        raise TaskError("invalid_tool_arguments", "difficulty must be easy, normal, or hard")

    if game_type == "gomoku":
        create_args: dict[str, Any] = {"difficulty": difficulty}
        if "human_side" in arguments:
            side = arguments["human_side"]
            if side not in _GOMOKU_SIDES:
                raise TaskError("invalid_tool_arguments", "gomoku human_side must be black or white")
            create_args["human_side"] = side
        return create_action, create_args

    if game_type == "xiangqi":
        side = arguments.get("human_side", "red")
        if side not in _XIANGQI_SIDES:
            raise TaskError("invalid_tool_arguments", "xiangqi human_side must be red or black")
        return create_action, {"difficulty": difficulty, "human_side": side}

    if "human_side" in arguments:
        raise TaskError("invalid_tool_arguments", f"{game_type} does not accept human_side")
    return create_action, {"difficulty": difficulty}
