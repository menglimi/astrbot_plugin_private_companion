"""Paired phones discover, create, and rematch games via CEP v1 external providers."""

from __future__ import annotations

from collections import OrderedDict
import inspect
import re
from typing import Any, Callable
from urllib.parse import urlsplit, urlunsplit

from companion_v2.execution.models import TaskError
from .mobile_together import MobileTogetherBridge, REQUEST_ID

EXTERNAL_GAME_PLUGIN_ID = "astrbot_plugin_game_companion"
_GAME_TYPE_RE = re.compile(r"^[a-z0-9_]{1,80}$")
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_MAX_GAMES = 128
_MAX_BLOCKERS = 4
_MAX_IDEMPOTENCY_ENTRIES = 64


def _clean_text(value: Any, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.split()).strip()[:limit]


def _is_external_game_candidate(candidate: Any) -> bool:
    if candidate is None:
        return False
    return (
        callable(getattr(candidate, "mobile_status", None))
        and callable(getattr(candidate, "mobile_create_room", None))
        and (
            getattr(candidate, "room_server", None) is not None
            or callable(getattr(candidate, "local_base_url", None))
        )
    )


def discover_external_game_provider(
    context: Any,
    *,
    extension_bus: Any = None,
) -> tuple[str, Any] | None:
    """Return `(provider_id, provider)` from CEP v1 registry or activated plugin duck typing."""
    registry = getattr(extension_bus, "mobile_game_providers", None) if extension_bus is not None else None
    active_getter = getattr(registry, "active_providers", None) if registry is not None else None
    if callable(active_getter):
        try:
            registered = active_getter()
        except Exception:
            registered = ()
        if registered:
            return registered[0]
    get_stars = getattr(context, "get_all_stars", None) if context is not None else None
    if not callable(get_stars):
        return None
    try:
        stars = get_stars() or ()
    except Exception:
        return None
    for star in stars:
        if getattr(star, "activated", False) is not True:
            continue
        plugin = getattr(star, "star_cls", None)
        for candidate in (
            plugin,
            getattr(plugin, "service", None),
            getattr(plugin, "api", None),
            getattr(plugin, "extension_api", None),
        ):
            if _is_external_game_candidate(candidate):
                return ("external_plugin", candidate)
    return None


def _validated_loopback_base(raw_url: Any) -> str:
    if not isinstance(raw_url, str) or not raw_url.strip() or len(raw_url) > 256:
        return ""
    try:
        parsed = urlsplit(raw_url.strip().rstrip("/"))
        port = parsed.port
    except ValueError:
        return ""
    host = (parsed.hostname or "").strip().lower()
    if host == "0.0.0.0":
        host = "127.0.0.1"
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


def external_game_provider_base_url(provider: Any) -> str:
    """Return the validated loopback origin of an external mobile game provider."""
    if provider is None:
        return ""
    room_server = getattr(provider, "room_server", None)
    raw = getattr(room_server, "local_base_url", "") if room_server is not None else ""
    if not raw:
        for attr in ("local_base_url", "_room_base_url"):
            getter = getattr(provider, attr, None)
            if callable(getter):
                try:
                    raw = getter()
                except Exception:
                    raw = ""
                if raw:
                    break
    return _validated_loopback_base(raw)


def external_game_local_base_url(context: Any, *, extension_bus: Any = None) -> str:
    """Return the validated loopback origin of the active external game provider."""
    discovered = discover_external_game_provider(context, extension_bus=extension_bus)
    return external_game_provider_base_url(discovered[1]) if discovered is not None else ""


def validated_external_room_url(raw_url: Any, *, require_loopback: bool) -> str:
    """Validate that an external game room URL is a safe `/room/...` HTTP(S) URL."""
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


def _invoke_status(status_fn: Callable[..., Any], user_id: str, *, via_mobile_gateway: bool) -> Any:
    args: tuple[Any, ...] = ()
    kwargs: dict[str, Any] = {}
    try:
        params = inspect.signature(status_fn).parameters
        takes_arg = any(
            p.kind in (
                inspect.Parameter.POSITIONAL_ONLY,
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
                inspect.Parameter.VAR_POSITIONAL,
            )
            and p.name != "via_mobile_gateway"
            for p in params.values()
        )
        has_var_kw = any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())
        if takes_arg:
            args = (user_id,)
        if has_var_kw or "via_mobile_gateway" in params:
            kwargs["via_mobile_gateway"] = via_mobile_gateway
    except (TypeError, ValueError):
        args = (user_id,)
        kwargs["via_mobile_gateway"] = via_mobile_gateway
    return status_fn(*args, **kwargs)


def _invoke_create(
    creator: Callable[..., Any],
    user_id: str,
    game_type: str,
    *,
    via_mobile_gateway: bool,
    request_id: str | None = None,
) -> Any:
    kwargs: dict[str, Any] = {}
    try:
        params = inspect.signature(creator).parameters
        has_var_kw = any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())
        if has_var_kw or "via_mobile_gateway" in params:
            kwargs["via_mobile_gateway"] = via_mobile_gateway
        if (has_var_kw or "request_id" in params) and request_id is not None:
            kwargs["request_id"] = request_id
    except (TypeError, ValueError):
        kwargs["via_mobile_gateway"] = via_mobile_gateway
    return creator(user_id, game_type, **kwargs)


def _sanitize_game_items(raw_games: Any, *, default_engine: str = "external_plugin") -> list[dict[str, Any]]:
    if not isinstance(raw_games, list):
        return []
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for entry in raw_games:
        if not isinstance(entry, dict) or entry.get("enabled") is False:
            continue
        game_type = str(entry.get("game_type") or entry.get("id") or entry.get("type") or "").strip()
        if not _GAME_TYPE_RE.fullmatch(game_type) or game_type in seen:
            continue
        seen.add(game_type)
        label = _clean_text(entry.get("label") or entry.get("title") or entry.get("name"), 80) or game_type
        description = _clean_text(entry.get("description"), 200)
        engine = _clean_text(entry.get("engine"), 48) or default_engine
        items.append({
            "game_type": game_type,
            "label": label,
            "title": label,
            "description": description,
            "enabled": True,
            "engine": engine,
            "source": _clean_text(entry.get("source"), 48) or "plugin",
        })
        if len(items) >= _MAX_GAMES:
            break
    return items


def _format_status(provider_id: str, raw: Any) -> dict[str, Any]:
    if type(raw) is not dict:
        return {
            "matched": True,
            "available": False,
            "enabled": False,
            "running": False,
            "ready": False,
            "providers": [],
            "games": [],
            "game_items": [],
            "blockers": ["外部游戏插件返回了无效状态"],
            "engine": "external_plugin",
            "reason": "mobile_game_unavailable",
        }
    default_engine = _clean_text(raw.get("engine"), 48) or "external_plugin"
    game_items = _sanitize_game_items(raw.get("games"), default_engine=default_engine)
    enabled = raw.get("enabled", True) is True
    ready = raw.get("ready") is True and bool(game_items)
    raw_blockers = raw.get("blockers") if isinstance(raw.get("blockers"), list) else []
    blockers = [text for entry in raw_blockers[:_MAX_BLOCKERS] if (text := _clean_text(entry, 120))]
    if not ready and not blockers:
        blockers = ["外部游戏房间服务未启用" if not enabled else "外部游戏插件暂无可用游戏"]
    provider_tag = _clean_text(raw.get("provider_id") or provider_id, 64) or "external_plugin"
    return {
        "matched": True,
        "available": raw.get("available", True) is True,
        "enabled": enabled,
        "running": raw.get("running", True) is True,
        "ready": ready,
        "providers": [provider_tag] if ready else [],
        "games": [item["game_type"] for item in game_items],
        "game_items": game_items,
        "blockers": [] if ready else blockers,
        "engine": default_engine,
        "reason": None if ready else ("mobile_game_disabled" if not enabled else "mobile_game_unavailable"),
    }


class MobileGameBridge(MobileTogetherBridge):
    """Delegate authenticated paired-phone game calls to the CEP v1 external game provider."""

    def __init__(
        self,
        controller: Any,
        *,
        extension_bus_getter: Callable[[], Any] | None = None,
    ) -> None:
        super().__init__(controller)
        self._extension_bus_getter = extension_bus_getter
        self._create_receipts: OrderedDict[tuple[str, str, str], tuple[str, Any, dict[str, Any]]] = OrderedDict()

    def _extension_bus(self) -> Any | None:
        if callable(self._extension_bus_getter):
            try:
                return self._extension_bus_getter()
            except Exception:
                return None
        registry = getattr(self.controller, "integration_registry", None)
        return getattr(registry, "_extension_bus", None) if registry is not None else None

    def _external_provider(self) -> tuple[str, Any] | None:
        if getattr(self.controller, "_terminated", False):
            return None
        return discover_external_game_provider(
            getattr(self.controller, "context", None),
            extension_bus=self._extension_bus(),
        )

    def available(self) -> bool:
        return self._external_provider() is not None

    def _recheck_external_target(
        self,
        session_token: str,
        user_id: str,
        session: Any,
        application: Any,
        context: Any,
        ext: Any,
    ) -> None:
        if self._mobile_user(session_token) != user_id:
            raise TaskError("mobile_v2_context_changed", "手机会话绑定已变更")
        current = self._target_context(user_id)
        if current is None or current[0] is not session or current[1] is not application or current[2] != context:
            raise TaskError("mobile_v2_context_changed", "当前私聊目标或角色已变更")
        discovered = self._external_provider()
        if discovered is None or discovered[1] is not ext:
            raise TaskError("mobile_v2_provider_changed", "外部游戏插件已重载或停用")

    def status(self, session_token: str) -> dict[str, Any]:
        user_id = self._mobile_user(session_token)
        if self._target_context(user_id) is None:
            return {"matched": False, "ready": False, "providers": [], "games": [], "engine": "external_plugin"}
        discovered = self._external_provider()
        if discovered is None:
            return {
                "matched": True,
                "available": False,
                "enabled": False,
                "running": False,
                "ready": False,
                "providers": [],
                "games": [],
                "game_items": [],
                "blockers": [f"请先安装并启用外部游戏插件 {EXTERNAL_GAME_PLUGIN_ID}"],
                "engine": "external_plugin",
                "reason": "external_game_plugin_missing",
            }
        provider_id, ext = discovered
        try:
            raw = _invoke_status(ext.mobile_status, user_id, via_mobile_gateway=True)
        except Exception:
            return _format_status(provider_id, None)
        if inspect.isawaitable(raw):
            async def _finish() -> dict[str, Any]:
                try:
                    resolved = await raw
                except Exception:
                    return _format_status(provider_id, None)
                return _format_status(provider_id, resolved)
            return _finish()  # type: ignore[return-value]
        return _format_status(provider_id, raw)

    async def create(
        self,
        session_token: str,
        request_id: str,
        kind: str,
        *,
        via_mobile_gateway: bool = False,
    ) -> dict[str, Any]:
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
        discovered = self._external_provider()
        if discovered is None:
            raise TaskError(
                "external_game_plugin_missing",
                f"请先安装并启用外部游戏插件 {EXTERNAL_GAME_PLUGIN_ID}",
            )
        _provider_id, ext = discovered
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
            raw = _invoke_create(
                ext.mobile_create_room,
                user_id,
                normalized_kind,
                via_mobile_gateway=bool(via_mobile_gateway),
                request_id=request_id,
            )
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
        self._recheck_external_target(session_token, user_id, session, application, context, ext)
        if type(raw) is not dict:
            raise TaskError("mobile_game_result_invalid", "外部游戏插件回执格式无效")
        ext_result = raw.get("result") if isinstance(raw.get("result"), dict) else raw
        room_id = _clean_text(ext_result.get("room_id") or ext_result.get("game_id"), 128)
        url = validated_external_room_url(
            ext_result.get("url") or ext_result.get("room_url"),
            require_loopback=bool(via_mobile_gateway),
        )
        returned_kind = str(ext_result.get("game_type") or normalized_kind).strip()
        if not room_id or not url or not _GAME_TYPE_RE.fullmatch(returned_kind):
            raise TaskError("mobile_game_result_invalid", "外部游戏插件没有返回有效房间链接")
        response = {
            "matched": True,
            "state": "succeeded",
            "result": {
                "url": url,
                "room_url": url,
                "room_id": room_id,
                "game_type": returned_kind,
                "engine": _clean_text(ext_result.get("engine"), 48) or "external_plugin",
                "reused_room": ext_result.get("reused_room") is True,
                "switched_game": ext_result.get("switched_game") is True,
            },
        }
        self._create_receipts[receipt_key] = (normalized_kind, ext, response)
        self._create_receipts.move_to_end(receipt_key)
        while len(self._create_receipts) > _MAX_IDEMPOTENCY_ENTRIES:
            self._create_receipts.popitem(last=False)
        return {**response, "result": dict(response["result"])}

    async def rematch(
        self,
        session_token: str,
        room_id: str,
        *,
        force: bool = False,
        via_mobile_gateway: bool = False,
    ) -> dict[str, Any]:
        if type(room_id) is not str or not room_id.strip() or len(room_id.strip()) > 128:
            raise TaskError("mobile_game_room_invalid", "游戏房间编号无效")
        cleaned_room_id = room_id.strip()
        user_id = self._mobile_user(session_token)
        resolved = self._target_context(user_id)
        if resolved is None:
            raise TaskError("mobile_v2_context_unavailable", "请先将手机用户绑定到 V2 私聊目标")
        session, application, context = resolved
        discovered = self._external_provider()
        ext = discovered[1] if discovered is not None else None
        rematcher = getattr(ext, "mobile_rematch_room", None) if ext is not None else None
        if not callable(rematcher):
            raise TaskError(
                "external_game_plugin_missing",
                f"请先安装并启用支持再来一局的外部游戏插件 {EXTERNAL_GAME_PLUGIN_ID}",
            )
        try:
            raw = rematcher(
                user_id,
                cleaned_room_id,
                force=bool(force),
                via_mobile_gateway=bool(via_mobile_gateway),
            )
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
        self._recheck_external_target(session_token, user_id, session, application, context, ext)
        if type(raw) is not dict:
            raise TaskError("mobile_game_result_invalid", "外部游戏插件回执格式无效")
        new_room_id = _clean_text(raw.get("room_id"), 128)
        url = validated_external_room_url(raw.get("url"), require_loopback=bool(via_mobile_gateway))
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
                "room_url": url,
                "room_id": new_room_id,
                "game_type": returned_kind,
                "engine": _clean_text(raw.get("engine"), 48) or "external_plugin",
            },
        }
