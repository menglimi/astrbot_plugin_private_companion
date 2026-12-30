"""Paired phones create and rematch games via an active CEP mobile game provider."""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass
import asyncio
import inspect
import logging
import re
import threading
import time
from typing import Any, Awaitable
from urllib.parse import unquote, urlsplit, urlunsplit
from uuid import uuid4
import weakref

from companion_v2.execution.models import TaskError
from .activity_events import publish_activity
from .mobile_together import MobileTogetherBridge, REQUEST_ID

_LOG = logging.getLogger(__name__)
_MOBILE_GAME_BRIDGE_ATTR = "_shared_mobile_game_bridge"
_SHARED_BRIDGE_LOCK = threading.Lock()
_SHARED_BRIDGE_FALLBACK: weakref.WeakKeyDictionary[Any, "MobileGameBridge"] = weakref.WeakKeyDictionary()
_GAME_TYPE_RE = re.compile(r"^[a-z0-9_]{1,80}$")
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_MAX_GAMES = 192
_MAX_BLOCKERS = 4
_MAX_IDEMPOTENCY_ENTRIES = 64
_MAX_LABEL_CACHE = 512
_RECONCILE_INTERVAL_SECONDS = 15.0
_END_EVENT_KINDS = frozenset({
    "finished",
    "ended",
    "destroyed",
    "closed",
    "left",
    "end",
    "finish",
    "game_finished",
    "room_destroyed",
})
_UPDATE_EVENT_KINDS = frozenset({
    "updated",
    "switched",
    "game_switched",
    "update",
    "heartbeat",
    "progress",
})
_INACTIVE_ROOM_STATES = frozenset({
    "finished",
    "closed",
    "destroyed",
    "ended",
    "gone",
    "not_found",
    "missing",
    "inactive",
})


@dataclass
class _ActiveGameMatch:
    window_id: str
    role_id: str
    user_id: str
    match_id: str
    room_id: str
    access_token: str
    game_type: str
    game_label: str
    revision: int = 0
    started_at: float = 0.0
    last_seen_at: float = 0.0
    provider_id: str = ""


def _clean_text(value: Any, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.split()).strip()[:limit]


def _extract_access_token(raw_url_or_token: Any) -> str:
    if not isinstance(raw_url_or_token, str):
        return ""
    raw = raw_url_or_token.strip()
    if not raw:
        return ""
    candidate = raw
    if "://" in raw or raw.startswith("/"):
        try:
            path = urlsplit(raw).path
        except ValueError:
            return ""
        for prefix in ("/game-proxy/s", "/game-proxy"):
            if path.startswith(prefix + "/"):
                path = path[len(prefix):]
                break
        if path.startswith("/room/"):
            rest = path[len("/room/"):]
            candidate = rest.split("/", 1)[0]
        elif path.startswith("/api/room/"):
            rest = path[len("/api/room/"):]
            candidate = rest.split("/", 1)[0]
        else:
            return ""
    token = unquote(candidate).strip()
    if (
        not token
        or len(token) > 160
        or "/" in token
        or ".." in token
        or any(ord(ch) < 32 or ord(ch) == 127 or ch.isspace() for ch in token)
    ):
        return ""
    return token


def _normalize_mobile_user_id(value: Any) -> str:
    cleaned = _clean_text(value, 160)
    if cleaned.startswith("mobile:"):
        cleaned = cleaned[len("mobile:"):].strip()
    return cleaned


def _call_provider_close_room(
    callback: Any,
    *,
    user_id: str,
    room_id: str,
    access_token: str,
    reason: str,
) -> Any:
    values = {
        "user_id": user_id,
        "room_id": room_id,
        "access_token": access_token,
        "reason": reason,
    }
    try:
        parameters = inspect.signature(callback).parameters
    except (TypeError, ValueError):
        return callback(room_id=room_id, reason=reason)

    accepts_kwargs = any(
        parameter.kind is inspect.Parameter.VAR_KEYWORD
        for parameter in parameters.values()
    )
    args: list[Any] = []
    kwargs: dict[str, Any] = {}
    for name, parameter in parameters.items():
        if parameter.kind is inspect.Parameter.POSITIONAL_ONLY:
            if name in values:
                args.append(values[name])
            elif parameter.default is inspect.Parameter.empty:
                args.append(room_id if not args else "")
        elif parameter.kind in (
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
            inspect.Parameter.KEYWORD_ONLY,
        ):
            if name in values and (values[name] or parameter.default is inspect.Parameter.empty):
                kwargs[name] = values[name]
    if accepts_kwargs:
        for key, value in values.items():
            if value and key not in kwargs:
                kwargs[key] = value
    return callback(*args, **kwargs)


def _call_provider_room_status(callback: Any, room_id: str) -> Any:
    try:
        parameters = inspect.signature(callback).parameters
    except (TypeError, ValueError):
        return callback(room_id)
    room_param = parameters.get("room_id")
    if room_param is not None and room_param.kind is inspect.Parameter.KEYWORD_ONLY:
        return callback(room_id=room_id)
    return callback(room_id)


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


def _is_unexpected_optional_kwarg_error(exc: TypeError, optional_keys: tuple[str, ...]) -> bool:
    """Return True only when ``exc`` rejects one of ``optional_keys`` as an unexpected keyword arg."""
    message = str(exc)
    if "unexpected keyword argument" not in message:
        return False
    return any(f"'{key}'" in message or f'"{key}"' in message for key in optional_keys)


async def _invoke_with_optional_kwargs(
    callback: Any,
    positional_args: tuple[Any, ...],
    base_opts: dict[str, Any],
    optional_opts: dict[str, Any],
) -> Any:
    """Invoke a provider callback with optional identity kwargs and safe fallback.

    Filters kwargs via ``inspect.signature`` first; if a ``**kwargs`` wrapper
    forwards to an older inner signature that rejects one of ``optional_opts``
    with ``TypeError("... got an unexpected keyword argument '<key>'")``,
    retries cleanly with only ``base_opts``. Arbitrary internal ``TypeError``s
    always propagate immediately so side-effecting room operations are never
    retried blindly.
    """
    combined = {**base_opts, **optional_opts} if optional_opts else dict(base_opts)
    kwargs = _supported_kwargs(callback, combined)
    passed_optional = tuple(key for key in optional_opts if key in kwargs)
    try:
        raw = callback(*positional_args, **kwargs)
        if inspect.isawaitable(raw):
            raw = await raw
        return raw
    except TypeError as exc:
        if not passed_optional or not _is_unexpected_optional_kwarg_error(exc, passed_optional):
            raise
        fallback_kwargs = _supported_kwargs(callback, base_opts)
        raw = callback(*positional_args, **fallback_kwargs)
        if inspect.isawaitable(raw):
            raw = await raw
        return raw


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
        self._matches_lock = threading.RLock()
        self._active_matches: dict[str, _ActiveGameMatch] = {}
        self._token_to_room: dict[str, str] = {}
        self._ended_room_ids: OrderedDict[str, None] = OrderedDict()
        self._game_labels: OrderedDict[str, str] = OrderedDict()
        self._reconciler_task: asyncio.Task[Any] | None = None
        self._reconcile_interval_seconds: float = _RECONCILE_INTERVAL_SECONDS
        self._hooked_registry_ids: set[int] = set()

    def _host_context(self) -> Any:
        return getattr(self.controller, "context", None)

    def _ensure_unregister_hook(self) -> None:
        try:
            from .extension_bus import extension_bus_for

            bus = extension_bus_for(self._host_context())
            registry = getattr(bus, "mobile_game_providers", None) if bus is not None else None
            if registry is None or not callable(getattr(registry, "add_unregister_listener", None)):
                return
            reg_id = id(registry)
            with self._matches_lock:
                if reg_id in self._hooked_registry_ids:
                    return
                self._hooked_registry_ids.add(reg_id)
            bridge_ref = weakref.ref(self)

            def _on_provider_removed(removed_provider_id: str) -> None:
                bridge = bridge_ref()
                if bridge is not None:
                    bridge.flush_active_matches(
                        provider_id=removed_provider_id,
                        reason="provider_unregistered",
                    )

            registry.add_unregister_listener(_on_provider_removed)
        except Exception:
            pass

    def _cache_game_labels(self, status_payload: Any) -> None:
        if not isinstance(status_payload, Mapping):
            return
        items = status_payload.get("game_items")
        if not isinstance(items, list):
            return
        with self._matches_lock:
            for item in items:
                if not isinstance(item, Mapping):
                    continue
                game_type = str(item.get("game_type") or "").strip()
                label = _clean_text(item.get("label") or item.get("title"), 40)
                if game_type and label and label != game_type:
                    self._game_labels[game_type] = label
                    self._game_labels.move_to_end(game_type)
                    while len(self._game_labels) > _MAX_LABEL_CACHE:
                        self._game_labels.popitem(last=False)

    def _resolve_game_label(
        self,
        game_type: str,
        raw: Mapping[str, Any] | None = None,
        *,
        fallback_label: str = "",
        provider: Any = None,
    ) -> str:
        explicit = ""
        if isinstance(raw, Mapping):
            explicit = _clean_text(
                raw.get("game_title")
                or raw.get("game_label")
                or raw.get("activity_label")
                or raw.get("label")
                or raw.get("title"),
                40,
            )
        label = explicit or _clean_text(fallback_label, 40)
        if not label and game_type:
            with self._matches_lock:
                label = self._game_labels.get(game_type, "")
        if not label and game_type and provider is not None:
            label_fn = getattr(provider, "game_label", None)
            if callable(label_fn) and not inspect.iscoroutinefunction(label_fn):
                try:
                    candidate = label_fn(game_type)
                    if isinstance(candidate, str):
                        label = _clean_text(candidate, 40)
                except Exception:
                    label = ""
        if label and game_type and label != game_type:
            with self._matches_lock:
                self._game_labels[game_type] = label
                self._game_labels.move_to_end(game_type)
                while len(self._game_labels) > _MAX_LABEL_CACHE:
                    self._game_labels.popitem(last=False)
        return label

    def _find_match_locked(
        self,
        *,
        room_id: str = "",
        access_token: str = "",
        user_id: str = "",
    ) -> _ActiveGameMatch | None:
        clean_room = _clean_text(room_id, 128)
        clean_token = _extract_access_token(access_token)
        clean_user = _normalize_mobile_user_id(user_id)
        match = self._active_matches.get(clean_room) if clean_room else None
        if match is None and clean_token:
            mapped_room = self._token_to_room.get(clean_token, "")
            if mapped_room:
                match = self._active_matches.get(mapped_room)
        if match is None:
            return None
        if clean_user and match.user_id and match.user_id != clean_user:
            return None
        return match

    def _remove_match_locked(self, match: _ActiveGameMatch) -> None:
        self._active_matches.pop(match.room_id, None)
        if match.access_token and self._token_to_room.get(match.access_token) == match.room_id:
            self._token_to_room.pop(match.access_token, None)
        for token, mapped_room in tuple(self._token_to_room.items()):
            if mapped_room == match.room_id:
                self._token_to_room.pop(token, None)

    def _ensure_reconciler_running(self) -> None:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        with self._matches_lock:
            if not self._active_matches:
                return
            if self._reconciler_task is not None and not self._reconciler_task.done():
                return
            self._reconciler_task = loop.create_task(self._reconcile_loop())

    def _cancel_reconciler(self) -> None:
        with self._matches_lock:
            task = self._reconciler_task
            self._reconciler_task = None
        if task is not None and not task.done():
            try:
                task.cancel()
            except Exception:
                pass

    async def _reconcile_loop(self) -> None:
        try:
            while True:
                interval = max(0.05, float(self._reconcile_interval_seconds))
                await asyncio.sleep(interval)
                with self._matches_lock:
                    has_active = bool(self._active_matches)
                if not has_active:
                    return
                await self.reconcile_active_matches_async()
                with self._matches_lock:
                    if not self._active_matches:
                        return
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            _LOG.debug("[MobileGameBridge] 活跃对局巡检异常: %s", type(exc).__name__)
        finally:
            current = asyncio.current_task()
            with self._matches_lock:
                if self._reconciler_task is current:
                    self._reconciler_task = None

    def _publish_match(
        self,
        context: Any,
        user_id: str,
        raw: Mapping[str, Any],
        result: Mapping[str, Any],
        *,
        provider_id: str = "",
        provider: Any = None,
    ) -> None:
        self._ensure_unregister_hook()
        room_id = _clean_text(result.get("room_id"), 128)
        if not room_id:
            return
        game_type = str(result.get("game_type") or "").strip()
        access_token = _extract_access_token(raw.get("access_token") or result.get("url"))
        game_label = self._resolve_game_label(game_type, raw, provider=provider)
        now = time.time()
        window_id = str(getattr(context, "key", "") or "")
        role_id = str(getattr(getattr(getattr(context, "role_binding", None), "role", None), "subject_id", "") or "")

        if result.get("reused_room") and not result.get("switched_game") and not result.get("rematched"):
            with self._matches_lock:
                existing = self._active_matches.get(room_id)
                if existing is not None:
                    existing.last_seen_at = now
                    if access_token:
                        existing.access_token = access_token
                        self._token_to_room[access_token] = room_id
                    if game_label:
                        existing.game_label = game_label
            return

        prior_to_end: list[tuple[_ActiveGameMatch, int, str]] = []
        prev_room_id = _clean_text(result.get("previous_room_id"), 128)
        candidate_prior_ids = [rid for rid in dict.fromkeys((prev_room_id, room_id)) if rid]
        prior_same_room = False

        with self._matches_lock:
            for prior_id in candidate_prior_ids:
                prior = self._active_matches.get(prior_id)
                if prior is None:
                    continue
                if prior_id == room_id:
                    prior_same_room = True
                prior.revision += 1
                prior.last_seen_at = now
                self._remove_match_locked(prior)
                end_reason = "rematch" if result.get("rematched") else "switched_game"
                prior_to_end.append((prior, prior.revision, end_reason))

            match_id = _clean_text(raw.get("match_id") or raw.get("session_id"), 128)
            if not match_id:
                recycled_room = room_id in self._ended_room_ids
                match_id = (
                    uuid4().hex
                    if (result.get("rematched") or result.get("switched_game") or prior_same_room or recycled_room)
                    else room_id
                )
            active = _ActiveGameMatch(
                window_id=window_id,
                role_id=role_id,
                user_id=_normalize_mobile_user_id(user_id),
                match_id=match_id,
                room_id=room_id,
                access_token=access_token,
                game_type=game_type,
                game_label=game_label,
                revision=0,
                started_at=now,
                last_seen_at=now,
                provider_id=provider_id,
            )
            self._active_matches[room_id] = active
            if access_token:
                self._token_to_room[access_token] = room_id

        host = self._host_context()
        for prior, rev, end_reason in prior_to_end:
            publish_activity(
                host,
                source="game",
                extension_id=prior.provider_id,
                window_id=prior.window_id,
                role_id=prior.role_id,
                user_id=prior.user_id,
                session_id=prior.match_id,
                room_id=prior.room_id,
                phase="end",
                revision=rev,
                game_type=prior.game_type,
                activity_label=prior.game_label,
                result={"reason": end_reason},
            )
        publish_activity(
            host,
            source="game",
            extension_id=active.provider_id,
            window_id=active.window_id,
            role_id=active.role_id,
            user_id=active.user_id,
            session_id=active.match_id,
            room_id=active.room_id,
            phase="start",
            revision=0,
            game_type=active.game_type,
            activity_label=active.game_label,
        )
        self._ensure_reconciler_running()

    def end_match(
        self,
        *,
        room_id: str = "",
        access_token: str = "",
        user_id: str = "",
        reason: str = "",
        result: Mapping[str, Any] | None = None,
        game_label: str = "",
        immediate: bool = False,
    ) -> dict[str, Any]:
        with self._matches_lock:
            match = self._find_match_locked(
                room_id=room_id,
                access_token=access_token,
                user_id=user_id,
            )
            if match is None:
                return {"ok": True, "handled": False, "ended": False, "reason": "not_active"}
            match.revision += 1
            match.last_seen_at = time.time()
            final_label = _clean_text(game_label, 40) or match.game_label
            revision = match.revision
            self._remove_match_locked(match)
            self._ended_room_ids[match.room_id] = None
            self._ended_room_ids.move_to_end(match.room_id)
            while len(self._ended_room_ids) > _MAX_IDEMPOTENCY_ENTRIES * 2:
                self._ended_room_ids.popitem(last=False)
            no_more_active = not self._active_matches

        if no_more_active:
            self._cancel_reconciler()

        merged_result: dict[str, Any] = dict(result) if isinstance(result, Mapping) else {}
        clean_reason = _clean_text(reason, 48)
        if clean_reason and not merged_result.get("reason"):
            merged_result["reason"] = clean_reason

        published = publish_activity(
            self._host_context(),
            source="game",
            extension_id=match.provider_id,
            window_id=match.window_id,
            role_id=match.role_id,
            user_id=match.user_id,
            session_id=match.match_id,
            room_id=match.room_id,
            phase="end",
            revision=revision,
            game_type=match.game_type,
            activity_label=final_label,
            result=merged_result or None,
            immediate=immediate,
        )
        return {
            "ok": True,
            "handled": True,
            "ended": True,
            "phase": "end",
            "room_id": match.room_id,
            "match_id": match.match_id,
            "revision": revision,
            "activity_label": final_label,
            "published": published,
        }

    def notify_match_event(
        self,
        event_kind: str,
        payload: Mapping[str, Any] | None = None,
        *,
        room_id: str = "",
        access_token: str = "",
        user_id: str = "",
        game_type: str = "",
        game_label: str = "",
        game_title: str = "",
        match_id: str = "",
        result: Any = None,
        reason: str = "",
    ) -> dict[str, Any]:
        data: Mapping[str, Any] = payload if isinstance(payload, Mapping) else {}
        resolved_room_id = _clean_text(room_id or data.get("room_id") or data.get("game_id"), 128)
        resolved_token = _extract_access_token(
            access_token or data.get("access_token") or data.get("token") or data.get("url")
        )
        resolved_user_id = _normalize_mobile_user_id(user_id or data.get("user_id"))
        resolved_game_type = str(game_type or data.get("game_type") or "").strip()
        resolved_label = _clean_text(
            game_title
            or game_label
            or data.get("game_title")
            or data.get("game_label")
            or data.get("activity_label"),
            40,
        )
        resolved_reason = _clean_text(reason or data.get("reason"), 48)
        raw_result = result if result is not None else data.get("result")
        normalized_result: dict[str, Any] | None = None
        if isinstance(raw_result, Mapping):
            normalized_result = dict(raw_result)
        elif isinstance(raw_result, str) and raw_result.strip():
            normalized_result = {"outcome": _clean_text(raw_result, 32)}

        kind = _clean_text(event_kind, 32).lower()
        if kind in _END_EVENT_KINDS:
            return self.end_match(
                room_id=resolved_room_id,
                access_token=resolved_token,
                user_id=resolved_user_id,
                reason=resolved_reason or kind,
                result=normalized_result,
                game_label=resolved_label,
            )

        if kind in _UPDATE_EVENT_KINDS:
            provider_ref = self._external_provider()
            provider = provider_ref[1] if provider_ref is not None else None
            with self._matches_lock:
                match = self._find_match_locked(
                    room_id=resolved_room_id,
                    access_token=resolved_token,
                    user_id=resolved_user_id,
                )
                if match is None:
                    return {"ok": True, "handled": False, "updated": False, "reason": "not_active"}
                prev_game_type = match.game_type
                match.revision += 1
                match.last_seen_at = time.time()
                if resolved_game_type and _GAME_TYPE_RE.fullmatch(resolved_game_type):
                    match.game_type = resolved_game_type
                if resolved_token and resolved_token != match.access_token:
                    if match.access_token and self._token_to_room.get(match.access_token) == match.room_id:
                        self._token_to_room.pop(match.access_token, None)
                    match.access_token = resolved_token
                    self._token_to_room[resolved_token] = match.room_id
                next_label = resolved_label
                if not next_label and match.game_type:
                    next_label = self._game_labels.get(match.game_type, "")
                if next_label:
                    match.game_label = next_label
                elif match.game_type != prev_game_type:
                    match.game_label = ""
                snapshot = (
                    match.window_id,
                    match.role_id,
                    match.user_id,
                    match.match_id,
                    match.room_id,
                    match.revision,
                    match.game_type,
                    match.game_label,
                    match.provider_id,
                )

            window_id, role_id, uid, sid, rid, revision, current_type, current_label, owner_pid = snapshot
            if not current_label and current_type and provider is not None:
                fallback = self._resolve_game_label(current_type, data, provider=provider)
                if fallback:
                    current_label = fallback
                    with self._matches_lock:
                        live = self._active_matches.get(rid)
                        if live is not None and live.game_type == current_type:
                            live.game_label = fallback

            published = publish_activity(
                self._host_context(),
                source="game",
                extension_id=owner_pid,
                window_id=window_id,
                role_id=role_id,
                user_id=uid,
                session_id=sid,
                room_id=rid,
                phase="update",
                revision=revision,
                game_type=current_type,
                activity_label=current_label,
            )
            return {
                "ok": True,
                "handled": True,
                "updated": True,
                "phase": "update",
                "room_id": rid,
                "match_id": sid,
                "revision": revision,
                "game_type": current_type,
                "activity_label": current_label,
                "published": published,
            }

        return {"ok": False, "handled": False, "reason": "unsupported_event_kind"}

    async def close_room(
        self,
        *,
        session_token: str = "",
        room_id: str = "",
        access_token: str = "",
        user_id: str = "",
        reason: str = "mobile_leave",
    ) -> dict[str, Any]:
        resolved_user_id = _normalize_mobile_user_id(user_id)
        if session_token:
            resolved_user_id = _normalize_mobile_user_id(self._mobile_user(session_token))
        clean_room_id = _clean_text(room_id, 128)
        clean_token = _extract_access_token(access_token)
        clean_reason = _clean_text(reason, 48) or "mobile_leave"
        if not clean_room_id and not clean_token:
            raise TaskError("mobile_game_room_invalid", "游戏房间编号无效")

        with self._matches_lock:
            unfiltered = self._active_matches.get(clean_room_id) if clean_room_id else None
            if unfiltered is None and clean_token:
                mapped_id = self._token_to_room.get(clean_token, "")
                unfiltered = self._active_matches.get(mapped_id) if mapped_id else None
            if (
                unfiltered is not None
                and resolved_user_id
                and unfiltered.user_id
                and unfiltered.user_id != resolved_user_id
            ):
                raise TaskError("mobile_game_not_authorized", "无权操作其他用户的游戏房间")
            if unfiltered is not None:
                clean_room_id = clean_room_id or unfiltered.room_id
                clean_token = clean_token or unfiltered.access_token
                resolved_user_id = resolved_user_id or unfiltered.user_id

        provider_notified = False
        provider_ref = self._external_provider()
        provider = provider_ref[1] if provider_ref is not None else None
        closer = getattr(provider, "mobile_close_room", None) if provider is not None else None
        if callable(closer):
            try:
                raw = _call_provider_close_room(
                    closer,
                    user_id=resolved_user_id,
                    room_id=clean_room_id,
                    access_token=clean_token,
                    reason=clean_reason,
                )
                if inspect.isawaitable(raw):
                    await raw
                provider_notified = True
            except Exception as exc:
                _LOG.debug(
                    "[MobileGameBridge] 通知外部游戏插件关闭房间失败 room=%s error=%s",
                    clean_room_id,
                    type(exc).__name__,
                )

        end_info = self.end_match(
            room_id=clean_room_id,
            access_token=clean_token,
            user_id=resolved_user_id,
            reason=clean_reason,
        )
        return {
            "matched": True,
            "closed": True,
            "room_id": clean_room_id,
            "provider_notified": provider_notified,
            "activity_ended": bool(end_info.get("ended")),
            "revision": end_info.get("revision"),
        }

    def _is_provider_status_inactive(self, status_value: Any) -> tuple[bool, Mapping[str, Any] | None]:
        if status_value is None or status_value is False:
            return True, None
        if not isinstance(status_value, Mapping):
            return False, None
        for flag in ("alive", "active", "exists", "found"):
            if flag in status_value and status_value.get(flag) is False:
                return True, status_value
        state = _clean_text(status_value.get("status") or status_value.get("state"), 32).lower()
        if state in _INACTIVE_ROOM_STATES:
            return True, status_value
        return False, status_value

    def _reconcile_provider_prefix(
        self,
    ) -> tuple[list[_ActiveGameMatch], list[dict[str, Any]], Any]:
        with self._matches_lock:
            tracked = list(self._active_matches.values())
        if not tracked:
            return [], [], None
        provider_ref = self._external_provider()
        if provider_ref is None:
            ended = [
                self.end_match(room_id=match.room_id, reason="provider_unavailable")
                for match in tracked
            ]
            return [], ended, None
        active_provider_id, provider = provider_ref
        ended: list[dict[str, Any]] = []
        remaining: list[_ActiveGameMatch] = []
        for match in tracked:
            if match.provider_id and match.provider_id != active_provider_id:
                ended.append(self.end_match(room_id=match.room_id, reason="provider_changed"))
            else:
                remaining.append(match)
        return remaining, ended, provider

    def _apply_reconcile_active_ids(
        self,
        remaining: list[_ActiveGameMatch],
        raw_ids: Any,
        ended: list[dict[str, Any]],
    ) -> list[_ActiveGameMatch]:
        if not isinstance(raw_ids, (set, frozenset, list, tuple)):
            return remaining
        alive_ids = {str(item).strip() for item in raw_ids if str(item).strip()}
        still_remaining: list[_ActiveGameMatch] = []
        for match in remaining:
            if match.room_id not in alive_ids:
                ended.append(self.end_match(room_id=match.room_id, reason="reconciled_gone"))
            else:
                still_remaining.append(match)
        return still_remaining

    def _apply_reconcile_room_status(
        self,
        match: _ActiveGameMatch,
        raw_status: Any,
        ended: list[dict[str, Any]],
    ) -> None:
        is_dead, status_map = self._is_provider_status_inactive(raw_status)
        if is_dead:
            raw_result = status_map.get("result") if isinstance(status_map, Mapping) else None
            ended.append(
                self.end_match(
                    room_id=match.room_id,
                    reason="reconciled_gone",
                    result=raw_result if isinstance(raw_result, Mapping) else None,
                )
            )
            return
        if isinstance(status_map, Mapping):
            reported_type = str(status_map.get("game_type") or "").strip()
            if (
                reported_type
                and _GAME_TYPE_RE.fullmatch(reported_type)
                and reported_type != match.game_type
            ):
                self.notify_match_event("updated", status_map, room_id=match.room_id)
            else:
                with self._matches_lock:
                    live = self._active_matches.get(match.room_id)
                    if live is not None:
                        live.last_seen_at = time.time()

    def reconcile_active_matches(self) -> list[dict[str, Any]]:
        """Synchronously sweep tracked mobile matches that are no longer alive on provider."""
        remaining, ended, provider = self._reconcile_provider_prefix()
        if not remaining or provider is None:
            return ended

        active_ids_fn = getattr(provider, "active_mobile_room_ids", None)
        if callable(active_ids_fn) and not inspect.iscoroutinefunction(active_ids_fn):
            try:
                remaining = self._apply_reconcile_active_ids(remaining, active_ids_fn(), ended)
            except Exception as exc:
                _LOG.debug("[MobileGameBridge] active_mobile_room_ids 巡检失败: %s", type(exc).__name__)

        status_fn = getattr(provider, "mobile_room_status", None)
        if remaining and callable(status_fn) and not inspect.iscoroutinefunction(status_fn):
            for match in remaining:
                try:
                    raw_status = _call_provider_room_status(status_fn, match.room_id)
                except Exception as exc:
                    _LOG.debug(
                        "[MobileGameBridge] mobile_room_status 巡检失败 room=%s error=%s",
                        match.room_id,
                        type(exc).__name__,
                    )
                    continue
                self._apply_reconcile_room_status(match, raw_status, ended)
        return ended

    async def reconcile_active_matches_async(self) -> list[dict[str, Any]]:
        """Async reconciler supporting both sync and async provider liveness probes."""
        remaining, ended, provider = self._reconcile_provider_prefix()
        if not remaining or provider is None:
            return ended

        active_ids_fn = getattr(provider, "active_mobile_room_ids", None)
        if callable(active_ids_fn):
            try:
                raw_ids = active_ids_fn()
                if inspect.isawaitable(raw_ids):
                    raw_ids = await raw_ids
                remaining = self._apply_reconcile_active_ids(remaining, raw_ids, ended)
            except Exception as exc:
                _LOG.debug("[MobileGameBridge] active_mobile_room_ids 异步巡检失败: %s", type(exc).__name__)

        status_fn = getattr(provider, "mobile_room_status", None)
        if remaining and callable(status_fn):
            for match in remaining:
                try:
                    raw_status = _call_provider_room_status(status_fn, match.room_id)
                    if inspect.isawaitable(raw_status):
                        raw_status = await raw_status
                except Exception as exc:
                    _LOG.debug(
                        "[MobileGameBridge] mobile_room_status 异步巡检失败 room=%s error=%s",
                        match.room_id,
                        type(exc).__name__,
                    )
                    continue
                self._apply_reconcile_room_status(match, raw_status, ended)
        return ended

    def flush_active_matches(
        self,
        *,
        provider_id: str = "",
        reason: str = "shutdown",
        immediate: bool = False,
    ) -> list[dict[str, Any]]:
        """Emit phase='end' for tracked matches matching provider_id (or all when empty)."""
        clean_pid = _clean_text(provider_id, 128)
        with self._matches_lock:
            target_rooms = [
                match.room_id
                for match in self._active_matches.values()
                if not clean_pid or not match.provider_id or match.provider_id == clean_pid
            ]
        ended = [
            self.end_match(room_id=rid, reason=reason, immediate=immediate)
            for rid in target_rooms
        ]
        if not clean_pid:
            self._cancel_reconciler()
        return ended

    def _external_provider(self) -> tuple[str, Any] | None:
        if getattr(self.controller, "_terminated", False):
            return None
        return discover_mobile_game_provider(getattr(self.controller, "context", None))

    def _resolve_bound_identity(self, session: Any, context: Any) -> dict[str, str]:
        """Resolve bound role_id, persona_id, and origin_session_id for external game providers."""
        identity: dict[str, str] = {}
        role_binding = getattr(context, "role_binding", None)
        role_obj = getattr(role_binding, "role", None)
        role_id = _clean_text(getattr(role_obj, "subject_id", ""), 128)
        if role_id:
            identity["role_id"] = role_id

        scope_obj = getattr(context, "scope", None)
        bot_id = _clean_text(getattr(scope_obj, "bot_id", ""), 128)

        persona_id = _clean_text(getattr(role_binding, "persona_id", ""), 128)
        if persona_id == "[%None]":
            persona_id = ""
        if not persona_id and role_id:
            settings = getattr(self.controller, "settings", None)
            if settings is not None:
                candidates: list[str] = []
                if hasattr(settings, "all_targets"):
                    for item in getattr(settings, "personas", ()) or ():
                        if (not bot_id or getattr(item, "bot_id", "") == bot_id) and getattr(item, "role_id", "") == role_id:
                            pid = _clean_text(getattr(item, "persona_id", ""), 128)
                            if pid and pid != "[%None]":
                                candidates.append(pid)
                else:
                    if (not bot_id or getattr(settings, "bot_id", "") == bot_id) and getattr(settings, "role_id", "") == role_id:
                        pid = _clean_text(getattr(settings, "persona_id", ""), 128)
                        if pid and pid != "[%None]":
                            candidates.append(pid)
                if candidates:
                    persona_id = sorted(set(candidates))[0]
        if persona_id:
            identity["persona_id"] = persona_id

        platform = _clean_text(getattr(scope_obj, "platform", ""), 64)
        session_id = _clean_text(
            getattr(scope_obj, "session_id", "") or getattr(scope_obj, "native_scope_id", ""),
            160,
        )
        origin_session_id = ""
        bridge = getattr(session, "bridge", None)
        umo_fn = getattr(bridge, "_umo", None) if bridge is not None else None
        if callable(umo_fn) and platform and session_id:
            try:
                origin_session_id = _clean_text(umo_fn(platform, session_id), 256)
            except Exception:
                origin_session_id = ""
        if not origin_session_id and platform and session_id:
            origin_session_id = _clean_text(f"{platform}:FriendMessage:{session_id}", 256)
        if origin_session_id:
            identity["origin_session_id"] = origin_session_id
        return identity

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
        if self._active_matches:
            self.reconcile_active_matches()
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
            formatted = _format_game_status(provider_ref[0], raw)
            self._cache_game_labels(formatted)
            return formatted

        async def resolve_status():
            session, application, context = target
            try:
                value = await raw
                self._recheck_external_target(
                    session_token, user_id, session, application, context, provider_ref
                )
            except Exception:
                return _unavailable_game_status("外部游戏插件状态暂时不可读取")
            formatted = _format_game_status(provider_ref[0], value)
            self._cache_game_labels(formatted)
            return formatted

        return resolve_status()

    async def create(self, session_token: str, request_id: str, kind: str,
                     *, via_mobile_gateway: bool = False,
                     side: str = "", difficulty: str = "",
                     ai_fill: bool | None = None,
                     options: Mapping[str, Any] | None = None) -> dict[str, Any]:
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
            merged_options: dict[str, Any] = dict(options) if isinstance(options, Mapping) else {}
            if isinstance(ai_fill, bool):
                merged_options.setdefault("fill_ai", ai_fill)
                call_opts["ai_fill"] = ai_fill
            if merged_options:
                call_opts["options"] = merged_options
            identity_opts = self._resolve_bound_identity(session, context)
            raw = await _invoke_with_optional_kwargs(
                creator,
                (user_id, normalized_kind),
                call_opts,
                identity_opts,
            )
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
        game_label = self._resolve_game_label(returned_kind, raw, provider=provider)
        result_payload: dict[str, Any] = {
            "url": url,
            "room_id": room_id,
            "game_type": returned_kind,
            "engine": "external_game_companion",
            "reused_room": raw.get("reused_room") is True,
            "switched_game": raw.get("switched_game") is True,
        }
        if game_label:
            result_payload["game_label"] = game_label
        raw_round = raw.get("round_number")
        if isinstance(raw_round, int) and not isinstance(raw_round, bool) and raw_round > 0:
            result_payload["round_number"] = raw_round
        response = {
            "matched": True,
            "state": "succeeded",
            "result": result_payload,
        }
        self._publish_match(
            context,
            user_id,
            raw,
            response["result"],
            provider_id=provider_ref[0],
            provider=provider,
        )
        self._create_receipts[receipt_key] = (normalized_kind, provider_ref, response)
        self._create_receipts.move_to_end(receipt_key)
        while len(self._create_receipts) > _MAX_IDEMPOTENCY_ENTRIES:
            self._create_receipts.popitem(last=False)
        return {**response, "result": dict(response["result"])}

    async def rematch(self, session_token: str, room_id: str, *, force: bool = False,
                      via_mobile_gateway: bool = False,
                      side: str = "", difficulty: str = "",
                      ai_fill: bool | None = None,
                      options: Mapping[str, Any] | None = None) -> dict[str, Any]:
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
            merged_options: dict[str, Any] = dict(options) if isinstance(options, Mapping) else {}
            if isinstance(ai_fill, bool):
                merged_options.setdefault("fill_ai", ai_fill)
                call_opts["ai_fill"] = ai_fill
            if merged_options:
                call_opts["options"] = merged_options
            identity_opts = self._resolve_bound_identity(session, context)
            raw = await _invoke_with_optional_kwargs(
                rematcher,
                (user_id, cleaned_room_id),
                call_opts,
                identity_opts,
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
        game_label = self._resolve_game_label(returned_kind, raw, provider=provider)
        result_payload: dict[str, Any] = {
            "rematched": True,
            "previous_room_id": cleaned_room_id,
            "url": url,
            "room_id": new_room_id,
            "game_type": returned_kind,
            "engine": "external_game_companion",
        }
        if game_label:
            result_payload["game_label"] = game_label
        raw_round = raw.get("round_number")
        if isinstance(raw_round, int) and not isinstance(raw_round, bool) and raw_round > 0:
            result_payload["round_number"] = raw_round
        response = {
            "matched": True,
            "state": "succeeded",
            "result": result_payload,
        }
        self._publish_match(
            context,
            user_id,
            raw,
            response["result"],
            provider_id=provider_ref[0],
            provider=provider,
        )
        return response


def shared_mobile_game_bridge(controller: Any) -> MobileGameBridge:
    """Return the single canonical MobileGameBridge bound to ``controller``."""
    if controller is None:
        return MobileGameBridge(controller)
    with _SHARED_BRIDGE_LOCK:
        existing = getattr(controller, _MOBILE_GAME_BRIDGE_ATTR, None)
        if isinstance(existing, MobileGameBridge) and existing.controller is controller:
            return existing
        try:
            fallback = _SHARED_BRIDGE_FALLBACK.get(controller)
        except TypeError:
            fallback = None
        if isinstance(fallback, MobileGameBridge) and fallback.controller is controller:
            return fallback
        bridge = MobileGameBridge(controller)
        try:
            setattr(controller, _MOBILE_GAME_BRIDGE_ATTR, bridge)
        except Exception:
            try:
                _SHARED_BRIDGE_FALLBACK[controller] = bridge
            except TypeError:
                pass
        return bridge
