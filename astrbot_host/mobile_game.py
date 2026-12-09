"""Paired phones create and rematch games via the external game_companion plugin."""

from __future__ import annotations

from collections import OrderedDict
import re
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from companion_v2.execution.models import TaskError
from .mobile_together import MobileTogetherBridge, REQUEST_ID

EXTERNAL_GAME_PLUGIN_ID = "astrbot_plugin_game_companion"
EXTERNAL_GAME_API_VERSION = "companion.external-game.v1"
_GAME_TYPE_RE = re.compile(r"^[a-z0-9_]{1,48}$")
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_MAX_GAMES = 128
_MAX_BLOCKERS = 4
_MAX_IDEMPOTENCY_ENTRIES = 64


def _clean_text(value: Any, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.split()).strip()[:limit]


def discover_external_game_api(context: Any) -> Any | None:
    """Return the active external game_companion extension_api without importing it."""
    get_stars = getattr(context, "get_all_stars", None) if context is not None else None
    if not callable(get_stars):
        return None
    try:
        stars = list(get_stars() or ())
    except Exception:
        return None
    matches = [
        star
        for star in stars
        if (getattr(star, "root_dir_name", None) or getattr(star, "name", None))
        == EXTERNAL_GAME_PLUGIN_ID
    ]
    if len(matches) != 1:
        return None
    star = matches[0]
    if getattr(star, "activated", False) is not True:
        return None
    api = getattr(getattr(star, "star_cls", None), "extension_api", None)
    if api is None or getattr(api, "api_version", None) != EXTERNAL_GAME_API_VERSION:
        return None
    return api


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
    ):
        return ""
    netloc = f"[{host}]:{port}" if ":" in host else f"{host}:{port}"
    return urlunsplit((parsed.scheme, netloc, "", "", ""))


def external_game_local_base_url(context: Any) -> str:
    """Return the validated loopback origin of a running external game_companion server."""
    api = discover_external_game_api(context)
    getter = getattr(api, "local_base_url", None) if api is not None else None
    if not callable(getter):
        return ""
    try:
        raw = getter()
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
        if not isinstance(entry, dict) or entry.get("enabled") is not True:
            continue
        game_type = str(entry.get("game_type") or "").strip()
        if not _GAME_TYPE_RE.fullmatch(game_type) or game_type in seen:
            continue
        seen.add(game_type)
        label = _clean_text(entry.get("label"), 40) or game_type
        description = _clean_text(entry.get("description"), 120) or "星光游戏伴侣房间"
        items.append({
            "game_type": game_type,
            "label": label,
            "description": description,
            "enabled": True,
            "mode": "external_game_companion",
        })
        if len(items) >= _MAX_GAMES:
            break
    return items


class MobileGameBridge(MobileTogetherBridge):
    """Delegate authenticated paired-phone game calls to astrbot_plugin_game_companion."""

    def __init__(self, controller: Any) -> None:
        super().__init__(controller)
        self._create_receipts: OrderedDict[tuple[str, str, str], tuple[str, Any, dict[str, Any]]] = OrderedDict()

    def _external_api(self) -> Any | None:
        if getattr(self.controller, "_terminated", False):
            return None
        return discover_external_game_api(getattr(self.controller, "context", None))

    def available(self) -> bool:
        return self._external_api() is not None

    def _recheck_external_target(self, session_token: str, user_id: str, session: Any,
                                 application: Any, context: Any, ext: Any) -> None:
        if self._mobile_user(session_token) != user_id:
            raise TaskError("mobile_v2_context_changed", "手机会话绑定已变更")
        current = self._target_context(user_id)
        if current is None or current[0] is not session or current[1] is not application or current[2] != context:
            raise TaskError("mobile_v2_context_changed", "当前私聊目标或角色已变更")
        if self._external_api() is not ext:
            raise TaskError("mobile_v2_provider_changed", "外部游戏插件已重载或停用")

    def status(self, session_token: str) -> dict[str, Any]:
        user_id = self._mobile_user(session_token)
        if self._target_context(user_id) is None:
            return {"matched": False, "ready": False, "games": [], "engine": "external_game_companion"}
        ext = self._external_api()
        status_fn = getattr(ext, "mobile_status", None) if ext is not None else None
        if not callable(status_fn):
            return {
                "matched": True,
                "available": False,
                "enabled": False,
                "running": False,
                "ready": False,
                "games": [],
                "game_items": [],
                "blockers": ["请先安装并启用外部游戏插件 astrbot_plugin_game_companion"],
                "engine": "external_game_companion",
                "reason": "external_game_plugin_missing",
            }
        try:
            raw = status_fn(via_mobile_gateway=True)
        except Exception:
            return {
                "matched": True,
                "available": False,
                "enabled": False,
                "running": False,
                "ready": False,
                "games": [],
                "game_items": [],
                "blockers": ["外部游戏插件状态暂时不可读取"],
                "engine": "external_game_companion",
                "reason": "mobile_game_unavailable",
            }
        if type(raw) is not dict:
            return {
                "matched": True,
                "available": False,
                "enabled": False,
                "running": False,
                "ready": False,
                "games": [],
                "game_items": [],
                "blockers": ["外部游戏插件返回了无效状态"],
                "engine": "external_game_companion",
                "reason": "mobile_game_unavailable",
            }
        game_items = _sanitize_game_items(raw.get("games"))
        enabled = raw.get("enabled") is True
        ready = raw.get("ready") is True and bool(game_items)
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
            "blockers": blockers,
            "engine": "external_game_companion",
            "reason": None if ready else ("mobile_game_disabled" if not enabled else "mobile_game_unavailable"),
        }

    async def create(self, session_token: str, request_id: str, kind: str,
                     *, via_mobile_gateway: bool = False) -> dict[str, Any]:
        if type(request_id) is not str or not REQUEST_ID.fullmatch(request_id):
            raise TaskError("mobile_request_id_required", "创建游戏需要保持不变的 request_id")
        normalized_kind = str(kind or "").strip().removeprefix("native_v2:")
        if not _GAME_TYPE_RE.fullmatch(normalized_kind):
            raise TaskError("mobile_game_invalid", "游戏类型不可用")
        user_id = self._mobile_user(session_token)
        resolved = self._target_context(user_id)
        if resolved is None:
            raise TaskError("mobile_v2_context_unavailable", "请先将手机用户绑定到 V2 私聊目标")
        session, application, context = resolved
        ext = self._external_api()
        creator = getattr(ext, "mobile_create_room", None) if ext is not None else None
        if not callable(creator):
            raise TaskError(
                "external_game_plugin_missing",
                "请先安装并启用外部游戏插件 astrbot_plugin_game_companion",
            )
        receipt_key = (str(getattr(context, "key", "") or ""), user_id, request_id)
        cached = self._create_receipts.get(receipt_key)
        if cached is not None:
            cached_kind, cached_ext, cached_response = cached
            if cached_ext is ext and cached_kind == normalized_kind:
                self._create_receipts.move_to_end(receipt_key)
                return {**cached_response, "result": dict(cached_response["result"])}
            if cached_ext is ext and cached_kind != normalized_kind:
                raise TaskError("mobile_request_id_conflict", "相同的 request_id 不能用于不同游戏类型")
        try:
            raw = await creator(user_id, normalized_kind, via_mobile_gateway=bool(via_mobile_gateway))
        except TaskError:
            raise
        except PermissionError as exc:
            raise TaskError("mobile_game_not_authorized", _clean_text(str(exc), 120) or "当前未开放此游戏") from exc
        except ValueError as exc:
            raise TaskError("mobile_game_invalid", _clean_text(str(exc), 120) or "游戏类型不可用") from exc
        except (RuntimeError, OSError) as exc:
            raise TaskError("mobile_game_unavailable", _clean_text(str(exc), 120) or "外部游戏房间服务不可用") from exc
        self._recheck_external_target(session_token, user_id, session, application, context, ext)
        if type(raw) is not dict:
            raise TaskError("mobile_game_result_invalid", "外部游戏插件回执格式无效")
        room_id = _clean_text(raw.get("room_id"), 128)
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
        self._create_receipts[receipt_key] = (normalized_kind, ext, response)
        self._create_receipts.move_to_end(receipt_key)
        while len(self._create_receipts) > _MAX_IDEMPOTENCY_ENTRIES:
            self._create_receipts.popitem(last=False)
        return {**response, "result": dict(response["result"])}

    async def rematch(self, session_token: str, room_id: str, *, force: bool = False,
                      via_mobile_gateway: bool = False) -> dict[str, Any]:
        if type(room_id) is not str or not room_id.strip() or len(room_id.strip()) > 128:
            raise TaskError("mobile_game_room_invalid", "游戏房间编号无效")
        cleaned_room_id = room_id.strip()
        user_id = self._mobile_user(session_token)
        resolved = self._target_context(user_id)
        if resolved is None:
            raise TaskError("mobile_v2_context_unavailable", "请先将手机用户绑定到 V2 私聊目标")
        session, application, context = resolved
        ext = self._external_api()
        rematcher = getattr(ext, "mobile_rematch_room", None) if ext is not None else None
        if not callable(rematcher):
            raise TaskError(
                "external_game_plugin_missing",
                "请先安装并启用支持再来一局的外部游戏插件 astrbot_plugin_game_companion",
            )
        try:
            raw = await rematcher(
                user_id,
                cleaned_room_id,
                force=bool(force),
                via_mobile_gateway=bool(via_mobile_gateway),
            )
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
        self._recheck_external_target(session_token, user_id, session, application, context, ext)
        if type(raw) is not dict:
            raise TaskError("mobile_game_result_invalid", "外部游戏插件回执格式无效")
        new_room_id = _clean_text(raw.get("room_id"), 128)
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
