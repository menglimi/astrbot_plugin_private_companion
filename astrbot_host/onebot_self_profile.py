"""OneBot v11 / NapCat / SnowLuma adapter implementing companion_v2 SelfProfilePort.

Strictly routes each self-profile action (``set_qq_avatar``, ``set_self_longnick``,
``set_qq_profile``, ``set_group_card``) to the matching QQ account, and degrades
cleanly to ``unsupported`` on non-OneBot platforms.

AstrBot's ``AiocqhttpAdapter`` exposes its ``aiocqhttp.CQHttp`` reverse-WebSocket
client through ``get_client()`` / ``.bot``. That one client may serve several QQ
accounts at once (one reverse connection per ``X-Self-ID``), and its
``call_action`` only routes to the right connection when ``self_id`` is passed
explicitly or when called from inside that account's event handler. Tool calls run
outside the event handler, so every action here is sent with the numeric QQ UIN as
``self_id``. The platform's configuration id (``meta().id``, e.g. ``"qq_main"``)
identifies the adapter instance only and is never sent as a QQ ``user_id``.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Callable

try:
    from companion_v2.foundation.async_work import run_sync_work_shielded
except ImportError:
    async def run_sync_work_shielded(fn, /, *args, **kwargs):
        return await asyncio.to_thread(fn, *args, **kwargs)
from companion_v2.ports.self_profile import (
    AVATAR_SOURCE_KINDS,
    SELF_PROFILE_ACTIONS,
    SelfProfileCapabilities,
    SelfProfileResult,
    default_avatar_http_get_probe,
    validate_avatar_http_redirects,
    validate_avatar_ref,
)

_ONEBOT_PLATFORM_NAMES = frozenset({"aiocqhttp", "onebot", "onebot_v11", "napcat", "snowluma", "qq"})
_ONEBOT_CLASS_TOKENS = ("aiocqhttp", "onebot", "cqhttp", "napcat", "snowluma")


def _check_onebot_response(response: Any) -> tuple[bool, str]:
    """Verify OneBot v11 response payload for non-zero retcode or failed status."""
    if not isinstance(response, Mapping):
        return True, ""
    status = str(response.get("status") or "").strip().lower()
    retcode = response.get("retcode")
    failed_status = status in ("failed", "error")
    failed_retcode = isinstance(retcode, int) and not isinstance(retcode, bool) and retcode != 0
    if failed_status or failed_retcode:
        msg = str(response.get("wording") or response.get("msg") or response.get("message") or "").strip()
        detail = f"OneBot failed (status={status or 'unknown'}, retcode={retcode})"
        if msg:
            detail += f": {msg}"
        return False, detail
    return True, ""


def _response_data(response: Any) -> Mapping[str, Any]:
    if not isinstance(response, Mapping):
        return {}
    data = response.get("data")
    return data if isinstance(data, Mapping) else response


def _numeric_uin(value: Any) -> str:
    text = str(value if value is not None else "").strip()
    return text if text.isdigit() else ""


def _platform_meta(candidate: Any) -> Any:
    meta = getattr(candidate, "meta", None)
    if callable(meta):
        try:
            return meta()
        except Exception:
            return None
    return meta if meta is not None else getattr(candidate, "metadata", None)


def _native_client(candidate: Any) -> Any:
    """The OneBot client behind an AstrBot platform instance (``get_client()`` / ``.bot``)."""
    getter = getattr(candidate, "get_client", None)
    if callable(getter):
        try:
            client = getter()
        except Exception:
            client = None
        if client is not None:
            return client
    return getattr(candidate, "bot", None)


def _extract_call_action(candidate: Any) -> Callable[..., Any] | None:
    for obj in (candidate, _native_client(candidate), getattr(candidate, "client", None)):
        if obj is None:
            continue
        for holder in (obj, getattr(obj, "api", None), getattr(obj, "_api", None)):
            fn = getattr(holder, "call_action", None)
            if callable(fn):
                return fn
    return None


def _client_uins(candidate: Any) -> tuple[str, ...]:
    """Numeric QQ UINs served by a OneBot client; platform configuration ids never qualify."""
    uins: list[str] = []
    for obj in (candidate, _native_client(candidate)):
        if obj is None:
            continue
        for attr in ("self_id", "uin"):
            uin = _numeric_uin(getattr(obj, attr, None))
            if uin and uin not in uins:
                uins.append(uin)
        connections = getattr(obj, "_wsr_api_clients", None)
        if isinstance(connections, Mapping):
            for key in connections:
                uin = _numeric_uin(key)
                if uin and uin not in uins:
                    uins.append(uin)
    return tuple(uins)


def _platform_name(candidate: Any) -> str:
    explicit = str(getattr(candidate, "platform_name", "") or "").strip()
    if explicit:
        return explicit
    meta = _platform_meta(candidate)
    name = str(getattr(meta, "name", "") or "").strip()
    return name or type(candidate).__name__


def _platform_config_id(candidate: Any) -> str:
    return str(getattr(_platform_meta(candidate), "id", "") or "").strip()


def _is_onebot_platform(platform: str, candidate: Any = None) -> bool:
    if str(platform or "").strip().lower() in _ONEBOT_PLATFORM_NAMES:
        return True
    name = type(candidate).__name__.lower() if candidate is not None else ""
    return any(tok in name for tok in _ONEBOT_CLASS_TOKENS)


class _ResolvedClient:
    __slots__ = ("candidate", "call_action", "platform", "uin", "route_by_self_id")

    def __init__(
        self,
        candidate: Any,
        call_action: Callable[..., Any],
        platform: str,
        uin: str,
        *,
        route_by_self_id: bool = False,
    ) -> None:
        self.candidate = candidate
        self.call_action = call_action
        self.platform = platform
        self.uin = uin
        self.route_by_self_id = route_by_self_id

    async def call(self, action: str, **params: Any) -> Any:
        if self.route_by_self_id and self.uin and "self_id" not in params:
            params["self_id"] = int(self.uin)
        return await self.call_action(action, **params)


def _uses_wsr_routing(candidate: Any) -> bool:
    for obj in (candidate, _native_client(candidate)):
        if obj is not None and isinstance(getattr(obj, "_wsr_api_clients", None), Mapping):
            return True
    return False


class OneBotSelfProfilePort:
    """Host adapter routing SelfProfilePort calls to the matching OneBot client."""

    def __init__(
        self,
        *,
        client_resolver: Callable[[str], Any] | None = None,
        context: Any = None,
        event: Any = None,
        platform_id: str = "",
        allowed_media_roots: Sequence[str | Path] = (),
        http_redirect_probe: Callable[[str], tuple[int, str]] | None = default_avatar_http_get_probe,
    ) -> None:
        self._client_resolver = client_resolver
        self._context = context
        self._event = event
        self._platform_id = str(platform_id or "").strip()
        self._allowed_media_roots: tuple[Path, ...] = tuple(
            Path(r).resolve(strict=False) for r in allowed_media_roots if str(r or "").strip()
        )
        self._http_redirect_probe = http_redirect_probe

    def _platform_candidates(self) -> tuple[Any, ...]:
        ctx = self._context
        if ctx is None:
            return ()
        manager = getattr(ctx, "platform_manager", None)
        platforms = getattr(manager, "platform_insts", None) or ()
        return tuple(platforms)

    def _resolve(self, account_id: str) -> _ResolvedClient | None:
        """Match the OneBot client strictly owning ``account_id`` (the numeric QQ UIN)."""
        target = str(account_id or "").strip()
        target_uin = _numeric_uin(target)
        if self._client_resolver is not None:
            candidate = self._client_resolver(target)
            if candidate is not None:
                call_action = _extract_call_action(candidate)
                if call_action is None:
                    return None
                served = _client_uins(candidate)
                if target_uin and served and target_uin not in served:
                    return None
                uin = target_uin or (served[0] if len(served) == 1 else "")
                return _ResolvedClient(
                    candidate,
                    call_action,
                    _platform_name(candidate) or "onebot",
                    uin,
                    route_by_self_id=_uses_wsr_routing(candidate),
                )

        # Direct inbound AiocqhttpMessageEvent.bot shortcut ONLY when its served UIN matches target_uin!
        if self._event is not None:
            ev_plat = str(getattr(getattr(self._event, "platform_meta", None), "name", "") or "").strip()
            ev_bot = getattr(self._event, "bot", None)
            ev_call = _extract_call_action(ev_bot) if ev_bot is not None else None
            if ev_call is not None and _is_onebot_platform(ev_plat or _platform_name(ev_bot), ev_bot):
                served = _client_uins(ev_bot)
                ev_msg_uin = _numeric_uin(getattr(getattr(self._event, "message_obj", None), "self_id", None))
                owns_target = (
                    not target_uin
                    or (bool(served) and target_uin in served)
                    or (not served and ev_msg_uin == target_uin)
                )
                if owns_target:
                    uin = target_uin or ev_msg_uin or (served[0] if len(served) == 1 else "")
                    return _ResolvedClient(
                        ev_bot,
                        ev_call,
                        ev_plat or "aiocqhttp",
                        uin,
                        route_by_self_id=_uses_wsr_routing(ev_bot),
                    )

        # Direct context.get_platform_inst(platform_id) lookup ONLY when UIN ownership matches!
        ctx = self._context
        getter = getattr(ctx, "get_platform_inst", None) if ctx is not None else None
        if callable(getter) and self._platform_id:
            try:
                inst = getter(self._platform_id)
            except Exception:
                inst = None
            if inst is not None:
                call_action = _extract_call_action(inst)
                name = _platform_name(inst)
                if call_action is not None and _is_onebot_platform(name, inst):
                    served = _client_uins(inst)
                    wsr = _uses_wsr_routing(inst)
                    owns_target = (
                        not target_uin
                        or (bool(served) and target_uin in served)
                        or (not served and wsr)
                    )
                    if owns_target:
                        uin = target_uin or (served[0] if len(served) == 1 else "")
                        return _ResolvedClient(
                            inst,
                            call_action,
                            name,
                            uin,
                            route_by_self_id=wsr,
                        )

        fallback: _ResolvedClient | None = None
        fallback_served: tuple[str, ...] = ()
        onebot_count = 0
        for inst in self._platform_candidates():
            call_action = _extract_call_action(inst)
            if call_action is None:
                continue
            name = _platform_name(inst)
            if not _is_onebot_platform(name, inst):
                continue
            onebot_count += 1
            served = _client_uins(inst)
            wsr = _uses_wsr_routing(inst)
            if target_uin and target_uin in served:
                return _ResolvedClient(inst, call_action, name, target_uin, route_by_self_id=wsr)
            if self._platform_id and _platform_config_id(inst) == self._platform_id:
                if not target_uin or (not served and wsr):
                    return _ResolvedClient(
                        inst, call_action, name, target_uin or (served[0] if len(served) == 1 else ""), route_by_self_id=wsr,
                    )
            if target and not target_uin and _platform_config_id(inst) == target:
                return _ResolvedClient(
                    inst, call_action, name, served[0] if len(served) == 1 else "", route_by_self_id=wsr,
                )
            if fallback is None and (not target_uin or not served or target_uin in served):
                fallback = _ResolvedClient(
                    inst, call_action, name, target_uin or (served[0] if len(served) == 1 else ""), route_by_self_id=wsr,
                )
                fallback_served = served
        # A lone reverse-WS OneBot adapter with no observed peers yet can still route by self_id.
        if (
            onebot_count == 1
            and fallback is not None
            and (not target_uin or not fallback_served or target_uin in fallback_served)
            and (not target_uin or fallback.route_by_self_id or target_uin in fallback_served)
        ):
            return fallback
        return None

    def _require_onebot_client(self, account_id: str) -> _ResolvedClient | None:
        resolved = self._resolve(account_id)
        if resolved is None or not _is_onebot_platform(resolved.platform, resolved.candidate):
            return None
        return resolved

    @staticmethod
    async def _ensure_uin(client: _ResolvedClient) -> str:
        """Learn the QQ UIN from ``get_login_info`` when routing data did not carry it."""
        if client.uin:
            return client.uin
        try:
            resp = await client.call_action("get_login_info")
        except Exception:
            return ""
        ok_resp, _ = _check_onebot_response(resp)
        uin = _numeric_uin(_response_data(resp).get("user_id")) if ok_resp else ""
        client.uin = uin
        return uin

    @staticmethod
    async def _probe_previous_value(
        client: _ResolvedClient,
        *,
        action: str,
        group_id: str = "",
    ) -> str:
        """Best-effort snapshot lookup before mutation so rollback has a previous_value."""
        uin = client.uin
        try:
            if action == "nickname":
                resp = await client.call("get_login_info")
                ok_resp, _ = _check_onebot_response(resp)
                if ok_resp:
                    return str(_response_data(resp).get("nickname") or "").strip()
            elif action == "signature" and uin:
                resp = await client.call("get_stranger_info", user_id=int(uin))
                ok_resp, _ = _check_onebot_response(resp)
                if ok_resp:
                    data = _response_data(resp)
                    return str(data.get("longNick") or data.get("long_nick") or data.get("sign") or "").strip()
            elif action == "group_card" and uin and group_id:
                gid_param: int | str = int(group_id) if group_id.isdigit() else group_id
                resp = await client.call("get_group_member_info", group_id=gid_param, user_id=int(uin))
                ok_resp, _ = _check_onebot_response(resp)
                if ok_resp:
                    data = _response_data(resp)
                    return str(data.get("card") or data.get("nickname") or "").strip()
        except Exception:
            return ""
        return ""

    @staticmethod
    def _unsupported(action: str) -> SelfProfileResult:
        return SelfProfileResult(
            ok=False,
            status="unsupported",
            action=action,
            detail="no matching OneBot client for account_id",
        )

    async def _submit(
        self,
        client: _ResolvedClient,
        *,
        action: str,
        onebot_action: str,
        params: dict[str, Any],
        new_value: str,
        previous_value: str = "",
    ) -> SelfProfileResult:
        try:
            resp = await client.call(onebot_action, **params)
        except Exception as exc:
            return SelfProfileResult(ok=False, status="failed", action=action, detail=f"{type(exc).__name__}: {exc}")
        ok_resp, detail = _check_onebot_response(resp)
        if not ok_resp:
            return SelfProfileResult(ok=False, status="failed", action=action, detail=detail)
        return SelfProfileResult(
            ok=True, status="applied", action=action, new_value=new_value, previous_value=previous_value,
        )

    async def capabilities(self, *, account_id: str, platform: str = "") -> SelfProfileCapabilities:
        if platform and not _is_onebot_platform(platform):
            return SelfProfileCapabilities(platform=platform)
        resolved = self._resolve(account_id)
        if resolved is None or not _is_onebot_platform(platform or resolved.platform, resolved.candidate):
            return SelfProfileCapabilities(platform=platform or "unsupported")
        return SelfProfileCapabilities(
            platform="onebot",
            avatar=True,
            signature=True,
            nickname=True,
            group_card=True,
        )

    async def update_avatar(
        self,
        *,
        account_id: str,
        file_ref: str,
        _redirect_verified: bool = False,
    ) -> SelfProfileResult:
        client = self._require_onebot_client(account_id)
        if client is None:
            return self._unsupported("avatar")
        if client.route_by_self_id and not client.uin:
            await self._ensure_uin(client)

        def _validate_ref_and_redirects():
            ok_ref, safe_ref, err_detail = validate_avatar_ref(
                file_ref,
                allowed_media_roots=self._allowed_media_roots,
            )
            if not ok_ref:
                return False, "", err_detail
            if not _redirect_verified and safe_ref.lower().startswith(("http://", "https://")):
                probe = self._http_redirect_probe or default_avatar_http_get_probe
                ok_redir, final_ref, redir_err = validate_avatar_http_redirects(
                    safe_ref,
                    head_probe=probe,
                )
                if not ok_redir:
                    return False, "", redir_err
                safe_ref = final_ref
            return True, safe_ref, ""

        ok_ref, safe_ref, err_detail = await run_sync_work_shielded(_validate_ref_and_redirects)
        if not ok_ref:
            return SelfProfileResult(ok=False, status="invalid", action="avatar", detail=err_detail)
        return await self._submit(
            client, action="avatar", onebot_action="set_qq_avatar", params={"file": safe_ref}, new_value=safe_ref,
        )

    async def update_signature(self, *, account_id: str, long_nick: str) -> SelfProfileResult:
        client = self._require_onebot_client(account_id)
        if client is None:
            return self._unsupported("signature")
        await self._ensure_uin(client)
        prev = await self._probe_previous_value(client, action="signature")
        try:
            resp = await client.call("set_self_longnick", longNick=long_nick)
            ok_resp, detail = _check_onebot_response(resp)
            if ok_resp:
                return SelfProfileResult(
                    ok=True, status="applied", action="signature", new_value=long_nick, previous_value=prev,
                )
            # Retry with snake_case ``long_nick`` when protocol end rejects ``longNick`` parameter name.
            retry = await self._submit(
                client,
                action="signature",
                onebot_action="set_self_longnick",
                params={"long_nick": long_nick},
                new_value=long_nick,
                previous_value=prev,
            )
            return retry if retry.ok else SelfProfileResult(ok=False, status="failed", action="signature", detail=detail)
        except Exception as exc:
            # Handle both TypeError (typed stubs) and aiocqhttp ActionFailed on ``longNick`` rejection.
            if isinstance(exc, TypeError) or type(exc).__name__ == "ActionFailed":
                retry = await self._submit(
                    client,
                    action="signature",
                    onebot_action="set_self_longnick",
                    params={"long_nick": long_nick},
                    new_value=long_nick,
                    previous_value=prev,
                )
                if retry.ok:
                    return retry
            return SelfProfileResult(
                ok=False, status="failed", action="signature", detail=f"{type(exc).__name__}: {exc}",
            )

    async def update_nickname(
        self,
        *,
        account_id: str,
        nickname: str,
        personal_note: str | None = None,
    ) -> SelfProfileResult:
        client = self._require_onebot_client(account_id)
        if client is None:
            return self._unsupported("nickname")
        await self._ensure_uin(client)
        prev = await self._probe_previous_value(client, action="nickname")
        params: dict[str, Any] = {"nickname": nickname}
        if personal_note is not None:
            params["personal_note"] = str(personal_note)
        return await self._submit(
            client,
            action="nickname",
            onebot_action="set_qq_profile",
            params=params,
            new_value=nickname,
            previous_value=prev,
        )

    async def update_group_card(
        self,
        *,
        account_id: str,
        group_id: str,
        card: str,
    ) -> SelfProfileResult:
        client = self._require_onebot_client(account_id)
        if client is None:
            return self._unsupported("group_card")
        clean_group_id = str(group_id or "").strip()
        if not clean_group_id:
            return SelfProfileResult(ok=False, status="invalid", action="group_card", detail="group_id is required")
        uin = await self._ensure_uin(client)
        if not uin:
            return SelfProfileResult(
                ok=False,
                status="invalid",
                action="group_card",
                detail="a numeric QQ account id is required for group_card",
            )
        prev = await self._probe_previous_value(client, action="group_card", group_id=clean_group_id)
        gid_param: int | str = int(clean_group_id) if clean_group_id.isdigit() else clean_group_id
        return await self._submit(
            client,
            action="group_card",
            onebot_action="set_group_card",
            params={"group_id": gid_param, "user_id": int(uin), "card": card},
            new_value=card,
            previous_value=prev,
        )


def self_profile_tool_schema() -> dict[str, Any]:
    """Structured LLM tool specification for ``companion_update_qq_profile``."""
    return {
        "name": "companion_update_qq_profile",
        "description": (
            "主动更新角色自己的 QQ 头像、个性签名、QQ 昵称或某群群名片（需主人开启对应自主开关）。"
            "换头像可自由选用头像衣橱（wardrobe）、自拍生图（selfie）或对话中共同挑中的图（user_image）。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": list(SELF_PROFILE_ACTIONS)},
                "value": {"type": "string", "description": "新头像文件/URL、新签名、新昵称或新群名片"},
                "source_kind": {"type": "string", "enum": list(AVATAR_SOURCE_KINDS)},
                "group_id": {"type": "string", "description": "仅 action=group_card 时填写目标群号"},
                "reason": {"type": "string", "description": "简短说明想换资料的心境或契机"},
            },
            "required": ["action", "value"],
        },
    }
