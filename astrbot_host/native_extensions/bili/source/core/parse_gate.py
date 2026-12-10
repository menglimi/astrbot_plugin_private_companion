"""解析门禁：按调用方身份决定「这条链接要不要解析」。

与 ``core/affection`` 的「B站用户拉黑」不是一回事，别混：

- **拉黑**（``bili拉黑``）管的是 *B站用户*：调 B站 API 拉黑、好感度清零，
  作用于评论区与私信的**互动**，语义是「不搭理这个人」。
- **门禁**（``bili禁用``）管的是 *调用方*：决定谁发的链接会被处理，
  作用于解析链路，语义是「不让这个人用这个功能」。

为什么需要它：``core/share.py:_handle_bili_share`` 是消息事件入口，不经过
``security/toolgate``，所以 ``BLOCKED_UIDS`` 那套名单**挡不住自动解析**。

判定顺序（显式拒绝优先于允许）：

1. 身份或名单为空 → 放行（不误伤）
2. 命中黑名单 → 拒绝
3. 白名单非空且未命中 → 拒绝
4. 否则放行

默认不启用（``PARSE_GATE_ENABLE=False``）、白名单默认为空，
升级后不改变现网行为。管理员始终放行，避免把自己锁死。
"""

from __future__ import annotations

import re

PLATFORM_QQ = "qq"
PLATFORM_BILI = "bili"

_ID_SAFE = re.compile(r"[^0-9A-Za-z_\-]")
_PURE_DIGITS = re.compile(r"^\d+$")


def normalize_entry(entry) -> str:
    """把一条名单项规范化成 ``平台:UID``；非法返回空串。

    - ``123456789``      → ``qq:123456789``（纯数字默认按 QQ 号）
    - ``qq:123456789``   → 原样
    - ``bili:374757``    → 原样（B站 私信场景用）
    - 其他平台前缀/空值   → 空串（不进名单，避免写出无效项）
    """
    text = str(entry or "").strip()
    if not text:
        return ""
    if ":" in text:
        platform, _, raw = text.partition(":")
        platform = _ID_SAFE.sub("", platform).lower()
        if platform not in (PLATFORM_QQ, PLATFORM_BILI):
            return ""
        safe = _ID_SAFE.sub("", raw)
        return f"{platform}:{safe}" if safe else ""
    if _PURE_DIGITS.match(text):
        return f"{PLATFORM_QQ}:{text}"
    return ""


def _as_iterable(entries):
    """名单既可能是 list，也可能是逗号分隔的字符串（WebUI 手填）。

    字符串不能直接迭代——那样会逐字符切，"123，456" 会变成单个字符，
    等于整张名单失效。
    """
    if isinstance(entries, str):
        return [x for x in entries.replace("，", ",").split(",")]
    return list(entries or [])


def normalize_list(entries) -> set[str]:
    """规范化一整张名单，丢掉非法项。"""
    out = set()
    for item in _as_iterable(entries):
        safe = normalize_entry(item)
        if safe:
            out.add(safe)
    return out


def collect_identities(event, *, extra=None) -> set[str]:
    """取这个事件发送者的全部可用身份。

    QQ 消息只能拿到 QQ 号；B站 私信事件能拿到 mid。拿不到就不产出，
    交给 ``decide`` 放行——宁可放过，也别因为取不到身份把正常用户挡掉。
    """
    identities = set()
    getter = getattr(event, "get_sender_id", None)
    if callable(getter):
        try:
            sender = str(getter() or "").strip()
        except Exception:
            sender = ""
        if sender:
            safe = _ID_SAFE.sub("", sender)
            if safe:
                identities.add(f"{PLATFORM_QQ}:{safe}")
    for item in extra or []:
        safe = normalize_entry(item)
        if safe:
            identities.add(safe)
    return identities


def decide(blocked, allowed, identities):
    """返回 ``(是否放行, 原因)``。原因用于日志，不给用户看。"""
    who = {str(x) for x in (identities or set()) if str(x)}
    if not who:
        return True, "no_identity"

    blocked_set = normalize_list(blocked)
    allowed_set = normalize_list(allowed)

    if blocked_set and (who & blocked_set):
        return False, "blocked"
    if allowed_set and not (who & allowed_set):
        return False, "not_in_allowlist"
    return True, "ok"


def is_admin_event(event) -> bool:
    """管理员判定：优先用 AstrBot 的 role 字段，拿不到就当不是。

    门禁只用来挡普通调用方，管理员不该被自己写的名单锁死。
    """
    getter = getattr(event, "get_sender_role", None)
    if callable(getter):
        try:
            return str(getter() or "").lower() == "admin"
        except Exception:
            return False
    return False


def allows_event(plugin, event) -> bool:
    """插件侧统一入口：开关 → 管理员豁免 → 名单判定。"""
    if not bool(plugin.config.get("PARSE_GATE_ENABLE", False)):
        return True
    if is_admin_event(event):
        return True
    identities = collect_identities(event)
    ok, reason = decide(
        plugin.config.get("PARSE_GATE_BLOCKED", []),
        plugin.config.get("PARSE_GATE_ALLOWED", []),
        identities,
    )
    if not ok:
        from .safe_logger import logger

        logger.info(
            f"[BiliBot] 解析被门禁拦下：原因={reason} 身份={sorted(identities) or '无'}"
        )
    return ok
