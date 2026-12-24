"""Paired phones create and rematch games via an active CEP mobile game provider."""

from __future__ import annotations

from collections import OrderedDict
import inspect
import re
from typing import Any, Awaitable
from urllib.parse import urlsplit, urlunsplit

from companion_v2.execution.models import TaskError
from .mobile_together import MobileTogetherBridge, REQUEST_ID

_GAME_TYPE_RE = re.compile(r"^[a-z0-9_]{1,80}$")
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_MAX_GAMES = 192
_MAX_BLOCKERS = 4
_MAX_IDEMPOTENCY_ENTRIES = 64


def _clean_text(value: Any, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.split()).strip()[:limit]


def discover_mobile_game_provider(context: Any) -> tuple[str, Any] | None:
    """Return the highest-priority active mobile game provider registered through CEP."""
    try:
        from .extension_bus import extension_bus_for

        bus = extension_bus_for(context)
        providers = bus.mobile_game_providers.active_providers() if bus is not None else ()
    except Exception:
        return None
    return providers[0] if providers else None


def _supported_kwargs(callback: Any, values: dict[str, Any]) -> dict[str, Any]:
    try:
        parameters = inspect.signature(callback).parameters
    except (TypeError, ValueError):
        return values
    accepts_kwargs = any(parameter.kind is inspect.Parameter.VAR_KEYWORD
                         for parameter in parameters.values())
    return {key: value for key, value in values.items()
            if accepts_kwargs or key in parameters}


def _call_mobile_status(callback: Any, user_id: str) -> Any:
    try:
        parameters = inspect.signature(callback).parameters
    except (TypeError, ValueError):
        return callback(user_id, via_mobile_gateway=True)

    user_parameter = parameters.get("user_id")
    if user_parameter is not None and user_parameter.kind is inspect.Parameter.POSITIONAL_ONLY:
        args, kwargs = [user_id], {}
    elif user_parameter is not None:
        args, kwargs = [], {"user_id": user_id}
    else:
        positional = [parameter for parameter in parameters.values()
                      if parameter.kind in (inspect.Parameter.POSITIONAL_ONLY,
                                             inspect.Parameter.POSITIONAL_OR_KEYWORD)
                      and parameter.name != "via_mobile_gateway"]
        args, kwargs = ([user_id], {}) if positional else ([], {})
    kwargs.update(_supported_kwargs(callback, {"via_mobile_gateway": True}))
    return callback(*args, **kwargs)


def _validated_loopback_base(raw_url: Any) -> str:
    if not isinstance(raw_url, str) or not raw_url.strip() or len(raw_url) > 256:
        return ""
    try:
        parsed = urlsplit(raw_url.strip())
        port = parsed.port
    except ValueError:
        return ""
    host = (parsed.hostname or "").strip().lower()
    if (
        parsed.scheme not in {"http", "https"}
        or host not in _LOOPBACK_HOSTS
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or port is None
        or port < 1024
    ):
        return ""
    netloc = f"[{host}]:{port}" if ":" in host else f"{host}:{port}"
    return urlunsplit((parsed.scheme, netloc, "", "", ""))


def external_game_local_base_url(context: Any) -> str:
    """Return the loopback origin exposed by the active CEP mobile game provider."""
    discovered = discover_mobile_game_provider(context)
    provider = discovered[1] if discovered is not None else None
    getter = getattr(provider, "local_base_url", None) if provider is not None else None
    try:
        raw = getter() if callable(getter) else None
        if not raw and provider is not None:
            raw = getattr(getattr(provider, "room_server", None), "local_base_url", None)
    except Exception:
        return ""
    return _validated_loopback_base(raw)


def _validated_room_url(raw_url: Any, *, require_loopback: bool) -> str:
    if not isinstance(raw_url, str) or not raw_url.strip() or len(raw_url) > 1024:
        return ""
    cleaned = raw_url.strip()
    try:
        parsed = urlsplit(cleaned)
        _ = parsed.port
    except ValueError:
        return ""
    host = (parsed.hostname or "").strip().lower()
    if (
        parsed.scheme not in {"http", "https"}
        or not host
        or parsed.username is not None
        or parsed.password is not None
        or parsed.fragment
        or not parsed.path.startswith("/room/")
        or len(parsed.path) <= len("/room/")
        or ".." in parsed.path
    ):
        return ""
    if require_loopback and host not in _LOOPBACK_HOSTS:
        return ""
    return cleaned


def _sanitize_game_items(raw_games: Any) -> list[dict[str, Any]]:
    if not isinstance(raw_games, list):
        return []
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for entry in raw_games:
        if not isinstance(entry, dict) or entry.get("enabled", True) is not True:
            continue
        game_type = str(entry.get("game_type") or entry.get("id") or entry.get("type") or "").strip()
        if not _GAME_TYPE_RE.fullmatch(game_type) or game_type in seen:
            continue
        seen.add(game_type)
        label = _clean_text(entry.get("label") or entry.get("title") or entry.get("name"), 80) or game_type
        description = _clean_text(entry.get("description"), 120) or "星光游戏伴侣房间"
        raw_min_players = entry.get("min_players", 2)
        raw_max_players = entry.get("max_players", 2)
        min_players = max(1, min(32, raw_min_players)) if type(raw_min_players) is int else 2
        max_players = max(1, min(32, raw_max_players)) if type(raw_max_players) is int else 2
        tags = entry.get("tags")
        clean_tags = [
            cleaned
            for value in tags[:12]
            if (cleaned := _clean_text(value, 32))
        ] if isinstance(tags, list) else []
        icon_emoji = _clean_text(entry.get("icon_emoji"), 16)
        raw_icon = _clean_text(entry.get("icon"), 48)
        if raw_icon.lower() == "gamepad-2" and icon_emoji:
            raw_icon = ""
        item = {
            "game_type": game_type,
            "label": label,
            "title": _clean_text(entry.get("title"), 40) or label,
            "description": description,
            "enabled": True,
            "mode": _clean_text(entry.get("mode"), 48) or "external_plugin",
            "engine": _clean_text(entry.get("engine"), 48) or "external_plugin",
            "source": _clean_text(entry.get("source"), 48) or "plugin",
            "category": _clean_text(entry.get("category"), 48) or "other",
            "sub_category": _clean_text(entry.get("sub_category"), 48),
            "icon": raw_icon,
            "icon_emoji": icon_emoji,
            "tags": clean_tags,
            "min_players": min_players,
            "max_players": max(min_players, max_players),
            "supports_lite_ui": entry.get("supports_lite_ui") is True,
            "supports_solo": entry.get("supports_solo") is True,
            "supports_coop": entry.get("supports_coop") is True,
            "supports_side_choice": entry.get("supports_side_choice") is True,
            "ai_fill": entry.get("ai_fill") is True,
        }
        items.append(item)
        if len(items) >= _MAX_GAMES:
            break
    return items



def _unavailable_game_status(message: str, *, reason: str = "mobile_game_unavailable") -> dict[str, Any]:
    return {
        "matched": True,
        "available": False,
        "enabled": False,
        "running": False,
        "ready": False,
        "games": [],
        "game_items": [],
        "blockers": [message],
        "engine": "external_game_companion",
        "reason": reason,
    }


def _format_game_status(provider_id: str, raw: Any) -> dict[str, Any]:
    if type(raw) is not dict:
        return _unavailable_game_status("外部游戏插件返回了无效状态")
    game_items = _sanitize_game_items(raw.get("games"))
    enabled = raw.get("enabled", True) is True
    ready = enabled and raw.get("ready") is True and bool(game_items)
    raw_blockers = raw.get("blockers") if isinstance(raw.get("blockers"), list) else []
    blockers = [text for entry in raw_blockers[:_MAX_BLOCKERS] if (text := _clean_text(entry, 120))]
    if not ready and not blockers:
        blockers = ["外部游戏房间服务未启用" if not enabled else "外部游戏插件暂无可用游戏"]
    return {
        "matched": True,
        "available": raw.get("available", True) is True,
        "enabled": enabled,
        "running": raw.get("running") is True,
        "ready": ready,
        "games": [item["game_type"] for item in game_items],
        "game_items": game_items,
        "blockers": [] if ready else blockers,
        "engine": "external_game_companion",
        "provider_id": provider_id,
        "reason": None if ready else ("mobile_game_disabled" if not enabled else "mobile_game_unavailable"),
    }



class MobileGameBridge(MobileTogetherBridge):
    """Delegate authenticated paired-phone game calls to the active CEP provider."""

    def __init__(self, controller: Any) -> None:
        super().__init__(controller)
        self._create_receipts: OrderedDict[tuple[str, str, str], tuple[str, Any, dict[str, Any]]] = OrderedDict()

    def _external_provider(self) -> tuple[str, Any] | None:
        if getattr(self.controller, "_terminated", False):
            return None
        return discover_mobile_game_provider(getattr(self.controller, "context", None))

    def available(self) -> bool:
        return self._external_provider() is not None

    def _recheck_external_target(self, session_token: str, user_id: str, session: Any,
                                 application: Any, context: Any,
                                 provider_ref: tuple[str, Any]) -> None:
        if self._mobile_user(session_token) != user_id:
            raise TaskError("mobile_v2_context_changed", "手机会话绑定已变更")
        current = self._target_context(user_id)
        if current is None or current[0] is not session or current[1] is not application or current[2] != context:
            raise TaskError("mobile_v2_context_changed", "当前私聊目标或角色已变更")
        current_provider_ref = self._external_provider()
        if (current_provider_ref is None or current_provider_ref[0] != provider_ref[0]
                or current_provider_ref[1] is not provider_ref[1]):
            raise TaskError("mobile_v2_provider_changed", "外部游戏插件已重载或停用")

    def status(self, session_token: str) -> dict[str, Any] | Awaitable[dict[str, Any]]:
        user_id = self._mobile_user(session_token)
        target = self._target_context(user_id)
        if target is None:
            return {"matched": False, "ready": False, "games": [], "engine": "external_game_companion"}
        provider_ref = self._external_provider()
        status_fn = getattr(provider_ref[1], "mobile_status", None) if provider_ref is not None else None
        if not callable(status_fn):
            return _unavailable_game_status(
                "请先安装并启用外部游戏插件 星光游戏伴侣", reason="external_game_plugin_missing"
            )
        try:
            raw = _call_mobile_status(status_fn, user_id)
        except Exception:
            return _unavailable_game_status("外部游戏插件状态暂时不可读取")
        if not inspect.isawaitable(raw):
            return _format_game_status(provider_ref[0], raw)

        async def resolve_status():
            session, application, context = target
            try:
                value = await raw
                self._recheck_external_target(
                    session_token, user_id, session, application, context, provider_ref
                )
            except Exception:
                return _unavailable_game_status("外部游戏插件状态暂时不可读取")
            return _format_game_status(provider_ref[0], value)

        return resolve_status()

    async def create(self, session_token: str, request_id: str, kind: str,
                     *, via_mobile_gateway: bool = False,
                     side: str = "", difficulty: str = "") -> dict[str, Any]:
        if type(request_id) is not str or not REQUEST_ID.fullmatch(request_id):
            raise TaskError("mobile_request_id_required", "创建游戏需要保持不变的 request_id")
        normalized_kind = str(kind or "").strip().removeprefix("native_v2:")
        if not _GAME_TYPE_RE.fullmatch(normalized_kind):
            raise TaskError("mobile_game_invalid", "游戏类型不可用")
        clean_side = _clean_text(side, 32)
        clean_difficulty = _clean_text(difficulty, 32)
        user_id = self._mobile_user(session_token)
        resolved = self._target_context(user_id)
        if resolved is None:
            raise TaskError("mobile_v2_context_unavailable", "请先将手机用户绑定到 V2 私聊目标")
        session, application, context = resolved
        provider_ref = self._external_provider()
        provider = provider_ref[1] if provider_ref is not None else None
        creator = getattr(provider, "mobile_create_room", None) if provider is not None else None
        if not callable(creator):
            raise TaskError(
                "external_game_plugin_missing",
                "请先安装并启用外部游戏插件 星光游戏伴侣",
            )
        receipt_key = (str(getattr(context, "key", "") or ""), user_id, request_id)
        cached = self._create_receipts.get(receipt_key)
        if cached is not None:
            cached_kind, cached_provider_ref, cached_response = cached
            same_provider = (
                cached_provider_ref[0] == provider_ref[0]
                and cached_provider_ref[1] is provider_ref[1]
            )
            if same_provider and cached_kind == normalized_kind:
                self._create_receipts.move_to_end(receipt_key)
                return {**cached_response, "result": dict(cached_response["result"])}
            if same_provider and cached_kind != normalized_kind:
                raise TaskError("mobile_request_id_conflict", "相同的 request_id 不能用于不同游戏类型")
        try:
            call_opts: dict[str, Any] = {
                "via_mobile_gateway": bool(via_mobile_gateway),
                "request_id": request_id,
            }
            if clean_side:
                call_opts["side"] = clean_side
            if clean_difficulty:
                call_opts["difficulty"] = clean_difficulty
            kwargs = _supported_kwargs(creator, call_opts)
            raw = creator(user_id, normalized_kind, **kwargs)
            if inspect.isawaitable(raw):
                raw = await raw
        except TaskError:
            raise
        except PermissionError as exc:
            raise TaskError("mobile_game_not_authorized", _clean_text(str(exc), 120) or "当前未开放此游戏") from exc
        except ValueError as exc:
            raise TaskError("mobile_game_invalid", _clean_text(str(exc), 120) or "游戏类型不可用") from exc
        except (RuntimeError, OSError) as exc:
            raise TaskError("mobile_game_unavailable", _clean_text(str(exc), 120) or "外部游戏房间服务不可用") from exc
        self._recheck_external_target(
            session_token, user_id, session, application, context, provider_ref
        )
        if type(raw) is not dict:
            raise TaskError("mobile_game_result_invalid", "外部游戏插件回执格式无效")
        room_id = _clean_text(raw.get("room_id") or raw.get("game_id"), 128)
        url = _validated_room_url(raw.get("url"), require_loopback=bool(via_mobile_gateway))
        returned_kind = str(raw.get("game_type") or normalized_kind).strip()
        if not room_id or not url or not _GAME_TYPE_RE.fullmatch(returned_kind):
            raise TaskError("mobile_game_result_invalid", "外部游戏插件没有返回有效房间链接")
        response = {
            "matched": True,
            "state": "succeeded",
            "result": {
                "url": url,
                "room_id": room_id,
                "game_type": returned_kind,
                "engine": "external_game_companion",
                "reused_room": raw.get("reused_room") is True,
                "switched_game": raw.get("switched_game") is True,
            },
        }
        self._create_receipts[receipt_key] = (normalized_kind, provider_ref, response)
        self._create_receipts.move_to_end(receipt_key)
        while len(self._create_receipts) > _MAX_IDEMPOTENCY_ENTRIES:
            self._create_receipts.popitem(last=False)
        return {**response, "result": dict(response["result"])}

    async def rematch(self, session_token: str, room_id: str, *, force: bool = False,
                      via_mobile_gateway: bool = False,
                      side: str = "", difficulty: str = "") -> dict[str, Any]:
        if type(room_id) is not str or not room_id.strip() or len(room_id.strip()) > 128:
            raise TaskError("mobile_game_room_invalid", "游戏房间编号无效")
        cleaned_room_id = room_id.strip()
        clean_side = _clean_text(side, 32)
        clean_difficulty = _clean_text(difficulty, 32)
        user_id = self._mobile_user(session_token)
        resolved = self._target_context(user_id)
        if resolved is None:
            raise TaskError("mobile_v2_context_unavailable", "请先将手机用户绑定到 V2 私聊目标")
        session, application, context = resolved
        provider_ref = self._external_provider()
        provider = provider_ref[1] if provider_ref is not None else None
        rematcher = getattr(provider, "mobile_rematch_room", None) if provider is not None else None
        if not callable(rematcher):
            raise TaskError(
                "external_game_plugin_missing",
                "请先安装并启用支持再来一局的外部游戏插件 星光游戏伴侣",
            )
        try:
            call_opts: dict[str, Any] = {
                "force": bool(force),
                "via_mobile_gateway": bool(via_mobile_gateway),
            }
            if clean_side:
                call_opts["side"] = clean_side
            if clean_difficulty:
                call_opts["difficulty"] = clean_difficulty
            kwargs = _supported_kwargs(rematcher, call_opts)
            raw = rematcher(user_id, cleaned_room_id, **kwargs)
            if inspect.isawaitable(raw):
                raw = await raw
        except TaskError:
            raise
        except LookupError as exc:
            raise TaskError("game_not_found_in_scope", _clean_text(str(exc), 120) or "找不到当前会话对应的游戏房间") from exc
        except PermissionError as exc:
            raise TaskError("mobile_game_not_authorized", _clean_text(str(exc), 120) or "当前未开放此游戏") from exc
        except ValueError as exc:
            raise TaskError("mobile_game_invalid", _clean_text(str(exc), 120) or "当前无法重新开始对局") from exc
        except (RuntimeError, OSError) as exc:
            raise TaskError("mobile_game_unavailable", _clean_text(str(exc), 120) or "外部游戏房间服务不可用") from exc
        self._recheck_external_target(
            session_token, user_id, session, application, context, provider_ref
        )
        if type(raw) is not dict:
            raise TaskError("mobile_game_result_invalid", "外部游戏插件回执格式无效")
        new_room_id = _clean_text(raw.get("room_id") or raw.get("game_id"), 128)
        url = _validated_room_url(raw.get("url"), require_loopback=bool(via_mobile_gateway))
        returned_kind = str(raw.get("game_type") or "").strip()
        if not new_room_id or not url or not _GAME_TYPE_RE.fullmatch(returned_kind):
            raise TaskError("mobile_game_result_invalid", "外部游戏插件没有返回有效的新一局链接")
        return {
            "matched": True,
            "state": "succeeded",
            "result": {
                "rematched": True,
                "previous_room_id": cleaned_room_id,
                "url": url,
                "room_id": new_room_id,
                "game_type": returned_kind,
                "engine": "external_game_companion",
            },
        }
