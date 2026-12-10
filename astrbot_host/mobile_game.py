"""Paired phones create games through the current V2 private capability."""

from __future__ import annotations

import contextvars
import json
from urllib.parse import quote

_MOBILE_GATEWAY_GAME_CTX: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "companion_mobile_gateway_game_ctx", default=False
)


def is_mobile_gateway_game_context() -> bool:
    return bool(_MOBILE_GATEWAY_GAME_CTX.get())

from companion_v2.execution.models import TaskError, encode
from .mobile_together import MobileTogetherBridge, REQUEST_ID

GAME_KINDS = ("tictactoe", "gomoku", "pig_dice", "blackjack", "xiangqi", "turtle_soup", "draw_guess")


class MobileGameBridge(MobileTogetherBridge):
    @staticmethod
    def _native_error(registry, operation_id):
        if not operation_id:
            return ""
        try:
            getter = getattr(registry, "active_service", None)
            service = getter("game") if callable(getter) else None
            store = getattr(getattr(service, "_native_provider", None), "store", None)
            operations = getattr(store, "data", {}).get("operations", {})
            found = next(
                (item for item in operations.values()
                 if isinstance(item, dict) and item.get("id") == operation_id),
                None,
            )
        except Exception:
            return ""
        error = found.get("error") if isinstance(found, dict) else None
        return error[:100] if isinstance(error, str) and error else ""
    def status(self, session_token):
        user_id = self._mobile_user(session_token)
        resolved = self._target_context(user_id)
        if resolved is None:
            return {"matched": False, "ready": False, "games": []}
        _, application, context = resolved
        registry = self.controller.native_extensions
        service = registry.active_service("game")
        if registry.application is not application or service is None:
            return {"matched": True, "available": False, "ready": False, "games": [],
                    "reason": "mobile_game_unavailable"}
        enabled = bool(service.server_enabled)
        games = [kind for kind in GAME_KINDS if getattr(service, "native_v2_" + kind + "_enabled", False)
                 and enabled and self._admitted(registry, application, context, "game." + kind + ".create") is not None]
        return {"matched": True, "available": True, "enabled": enabled,
                "running": bool(service.room_server.running), "ready": bool(games), "games": games,
                "reason": None if games else "mobile_game_not_authorized" if enabled else "mobile_game_disabled"}

    async def create(self, session_token, request_id, kind, *, via_mobile_gateway=False):
        if type(request_id) is not str or not REQUEST_ID.fullmatch(request_id):
            raise TaskError("mobile_request_id_required", "创建游戏需要保持不变的 request_id")
        kind = str(kind or "").removeprefix("native_v2:")
        if kind not in GAME_KINDS:
            raise TaskError("mobile_game_invalid", "游戏类型不可用")
        user_id = self._mobile_user(session_token)
        resolved = self._target_context(user_id)
        if resolved is None:
            raise TaskError("mobile_v2_context_unavailable", "请先将手机用户绑定到 V2 私聊目标")
        session, application, context = resolved
        registry = self.controller.native_extensions
        service = registry.active_service("game")
        if registry.application is not application or service is None or not service.server_enabled:
            raise TaskError("mobile_game_unavailable", "V2 游戏房间服务未启用")
        declaration = self._admitted(registry, application, context, "game." + kind + ".create")
        if declaration is None:
            raise TaskError("mobile_game_not_authorized", "当前 V2 私聊目标尚未授权此游戏")
        arguments = {} if kind == "turtle_soup" else {"difficulty": "normal"}
        if kind == "xiangqi":
            arguments["human_side"] = "red"
        ctx_token = _MOBILE_GATEWAY_GAME_CTX.set(bool(via_mobile_gateway))
        try:
            response = await self._invoke_native(session_token, user_id, session, application, context,
                registry, declaration, request_id, arguments)
        finally:
            _MOBILE_GATEWAY_GAME_CTX.reset(ctx_token)
        if response.get("state") != "succeeded":
            return response
        game = response.get("result", {}).get("game")
        if type(game) is not dict or not game.get("game_id"):
            raise TaskError("mobile_game_result_invalid", "V2 游戏回执没有可用房间")
        if via_mobile_gateway:
            if not service.room_server.running:
                await service.room_server.start()
            base = service.room_server.local_base_url
        else:
            base = await service._ensure_mobile_room_access()
        self._recheck(session_token, user_id, context, application, registry, declaration)
        if registry.active_service("game") is not service:
            raise TaskError("mobile_v2_provider_changed", "游戏模块已重新配置")
        binder = getattr(service._native_provider, "bind_game_context", None)
        if callable(binder):
            binder(game["game_id"], context)
        ticket = service._native_provider.issue_web_ticket(game["game_id"])
        return {**response, "result": {"url": base.rstrip("/") + "/native/" + quote(ticket, safe=""),
            "room_id": game["game_id"], "game_type": kind, "engine": "native_v2"}}

    async def rematch(self, session_token, room_id, *, force=False, via_mobile_gateway=False):
        if type(room_id) is not str or not room_id.strip() or len(room_id.strip()) > 128:
            raise TaskError("mobile_game_room_invalid", "游戏房间编号无效")
        user_id = self._mobile_user(session_token)
        resolved = self._target_context(user_id)
        if resolved is None:
            raise TaskError("mobile_v2_context_unavailable", "请先将手机用户绑定到 V2 私聊目标")
        _session, application, context = resolved
        registry = self.controller.native_extensions
        service = registry.active_service("game")
        if registry.application is not application or service is None or not service.server_enabled:
            raise TaskError("mobile_game_unavailable", "V2 游戏房间服务未启用")
        provider = getattr(service, "_native_provider", None)
        if provider is None or not callable(getattr(provider, "rematch_by_game_id", None)):
            raise TaskError("mobile_game_unavailable", "V2 原生游戏执行端不可用")
        from companion_v2.games.native.provider import NativeGameError, _context as _game_ctx, _hash as _game_hash
        expected_scope = _game_hash(_game_ctx(json.loads(encode(context))))
        with provider.store.lock:
            existing = provider.store.data["scopes"].get(expected_scope, {}).get(room_id.strip())
        if existing is None:
            raise TaskError("game_not_found_in_scope", "找不到当前会话对应的游戏房间")
        kind = str(existing.get("game_type") or "tictactoe")
        if kind not in GAME_KINDS:
            raise TaskError("mobile_game_invalid", "游戏类型不可用")
        declaration = self._admitted(registry, application, context, "game." + kind + ".create")
        if declaration is None:
            raise TaskError("mobile_game_not_authorized", "当前 V2 私聊目标尚未授权此游戏")

        def verify_current():
            self._recheck(session_token, user_id, context, application, registry, declaration)
            if registry.active_service("game") is not service:
                raise TaskError("mobile_v2_provider_changed", "游戏模块已重新配置")

        if via_mobile_gateway:
            if not service.room_server.running:
                await service.room_server.start()
            base = service.room_server.local_base_url
        else:
            base = await service._ensure_mobile_room_access()
        try:
            rematched = await provider.rematch_by_game_id(
                room_id.strip(),
                {"force": bool(force)},
                expected_scope=expected_scope,
                before_dispatch=verify_current,
            )
        except NativeGameError as exc:
            raise TaskError(exc.code, str(exc)) from exc
        verify_current()
        new_game = rematched["game"]
        ticket = rematched["ticket"]
        binder = getattr(provider, "bind_game_context", None)
        if callable(binder):
            binder(new_game["game_id"], context, scope=expected_scope)
        return {
            "matched": True,
            "state": "succeeded",
            "result": {
                "rematched": True,
                "previous_room_id": room_id.strip(),
                "url": base.rstrip("/") + "/native/" + quote(ticket, safe=""),
                "room_id": new_game["game_id"],
                "game_type": new_game["game_type"],
                "engine": "native_v2",
                "game": new_game,
            },
        }
