"""New API / One API / VoAPI / Veloera / RixAPI / derivative relay station adapters.

Incorporates lessons from quota-watch (by mofei-114):
- Public /api/status metadata (currency display type, quota_per_unit, custom symbol, site logo)
- Independent /api/log/self?p=1&page_size=1&type=2 last-consumption probe with 1x transient retry
- Precise diagnosis of sk- channel keys (ACCESS_TOKEN_SCOPE_DENIED) and missing New-Api-User headers
- Optional one-time login token exchange that NEVER persists user passwords.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import math
import re
import time
from typing import Any
from urllib.parse import urlsplit

import aiohttp

from companion_v2.model_gateway.quota import (
    QuotaSnapshot,
    QuotaStationSpec,
    format_subscription_window_label,
    normalize_currency_symbol,
    normalize_subscription_item,
    normalize_subscription_window,
    redact_quota_text,
)

from .base import (
    AdapterCapabilities,
    AdapterDescriptor,
    AdapterProbeContext,
    FieldSpec,
    QuotaAdapter,
    QuotaHttpError,
    http_request_json,
    normalize_station_root,
    safe_number,
)

DEFAULT_NEWAPI_PER_UNIT = 500_000.0
_HEADER_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9-]{0,63}$")

_USER_HEADER_HINTS = (
    ("rix-api-user", "Rix-Api-User"),
    ("veloera-user", "Veloera-User"),
    ("new-api-user", "New-Api-User"),
)


def normalize_newapi_display_type(raw_display_type: object) -> str:
    """Normalize NewAPI /api/status quota_display_type without misclassifying CUSTOM points as USD."""
    raw = str(raw_display_type or "").strip().upper()
    if raw in ("CNY", "USD", "CREDIT", "TOKENS"):
        return raw
    if raw in ("CUSTOM", "POINTS", "POINT"):
        return "CREDIT"
    return ""


@dataclass(frozen=True)
class NewApiDisplayParams:
    """Resolved display mode, divisor, multiplier, and symbol for a NewAPI-family station."""

    display_type: str
    per_unit: float
    display_multiplier: float
    symbol: str
    site_raw_display_type: str = ""
    custom_rate: float | None = None
    site_price: float | None = None


def resolve_newapi_display_params(
    site_status: dict[str, Any] | None,
    *,
    override_display_type: str = "",
    override_per_unit: float = 0.0,
) -> NewApiDisplayParams:
    """Resolve NewAPI 4-mode conversion parameters with strict anti-crosstalk rules.

    Truth table on ``base_units = raw_quota / quota_per_unit``:
    - ``USD``: ``base_units * 1.0``
    - ``CNY``: ``base_units * usd_exchange_rate`` (ONLY when site itself reports CNY)
    - ``CUSTOM`` / ``POINTS`` -> ``CREDIT``: ``base_units * custom_currency_exchange_rate``
      (NEVER reads ``usd_exchange_rate``)
    - ``TOKENS`` (or ``display_in_currency=false`` without explicit display type): ``raw_quota``
    """
    status = site_status if isinstance(site_status, dict) else {}
    raw_site_dt = str(status.get("quota_display_type") or "").strip().upper()
    if raw_site_dt:
        site_dt = normalize_newapi_display_type(raw_site_dt)
    elif status.get("display_in_currency") is False:
        site_dt = "TOKENS"
    else:
        site_dt = ""

    override_dt = normalize_newapi_display_type(override_display_type)
    display_type = override_dt or site_dt or "USD"

    per_unit = (
        float(override_per_unit)
        if (isinstance(override_per_unit, (int, float)) and not isinstance(override_per_unit, bool) and math.isfinite(override_per_unit) and override_per_unit > 0)
        else 0.0
    )
    if per_unit <= 0:
        spu = safe_number(status.get("quota_per_unit"))
        per_unit = spu if (spu is not None and spu > 0) else DEFAULT_NEWAPI_PER_UNIT

    usd_rate = safe_number(status.get("usd_exchange_rate"))
    if usd_rate is not None and usd_rate <= 0:
        usd_rate = None
    custom_rate = safe_number(status.get("custom_currency_exchange_rate"))
    if custom_rate is not None and custom_rate <= 0:
        custom_rate = None
    site_price = safe_number(status.get("price"))
    if site_price is not None and site_price <= 0:
        site_price = None

    if display_type in ("USD", "TOKENS"):
        display_multiplier = 1.0
    elif display_type == "CNY":
        display_multiplier = usd_rate if (site_dt == "CNY" and usd_rate is not None) else 1.0
    elif display_type == "CREDIT":
        display_multiplier = custom_rate if (site_dt == "CREDIT" and custom_rate is not None) else 1.0
    else:
        display_multiplier = 1.0

    raw_symbol = str(status.get("custom_currency_symbol") or "") if display_type == "CREDIT" else ""
    symbol = normalize_currency_symbol(display_type, raw_symbol)

    return NewApiDisplayParams(
        display_type=display_type,
        per_unit=per_unit,
        display_multiplier=display_multiplier,
        symbol=symbol,
        site_raw_display_type=raw_site_dt,
        custom_rate=custom_rate,
        site_price=site_price,
    )


def convert_newapi_quota(
    raw_quota: float | None,
    *,
    per_unit: float,
    display_type: str,
    display_multiplier: float = 1.0,
) -> float | None:
    """Convert raw NewAPI integer quota into display units consistently for balance and logs."""
    if raw_quota is None:
        return None
    if display_type == "TOKENS":
        return max(0.0, float(raw_quota))
    if per_unit <= 0:
        return None
    mult = float(display_multiplier) if (math.isfinite(display_multiplier) and display_multiplier > 0) else 1.0
    return max(0.0, (float(raw_quota) / float(per_unit)) * mult)


_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_CNY_PAY_HINTS = ("alipay", "wxpay", "wechat", "epay", "支付宝", "微信", "易支付")
_USD_PAY_HINTS = ("stripe", "creem", "paypal")


def _has_cjk(text: str) -> bool:
    return bool(_CJK_RE.search(str(text or "")))


def _pay_methods_text(topup_info: dict[str, Any] | None) -> str:
    if not isinstance(topup_info, dict):
        return ""
    methods = topup_info.get("pay_methods")
    parts: list[str] = []
    if isinstance(methods, list):
        for item in methods:
            if isinstance(item, dict):
                parts.append(str(item.get("type") or ""))
                parts.append(str(item.get("name") or ""))
            elif isinstance(item, str):
                parts.append(item)
    return " ".join(parts).lower()


def infer_newapi_fiat_conversion(
    params: NewApiDisplayParams,
    site_status: dict[str, Any] | None,
    topup_info: dict[str, Any] | None = None,
    *,
    override_fiat_currency: str = "",
    override_fiat_per_base_unit: float | None = None,
) -> tuple[str, float | None, float | None]:
    """Return ``(inferred_fiat_currency, site_recharge_price, effective_fiat_per_base_unit)``.

    Zero false positives on genuine USD sites: only infers CNY on CUSTOM stations when
    confirmed by /api/user/topup/info CNY rails or unambiguous price + non-USD symbol/CJK signals.
    """
    status = site_status if isinstance(site_status, dict) else {}
    topup = topup_info if isinstance(topup_info, dict) else {}

    topup_price = safe_number(topup.get("price"))
    if topup_price is not None and topup_price <= 0:
        topup_price = None
    site_price = topup_price if topup_price is not None else params.site_price

    override_cur = str(override_fiat_currency or "").strip().upper()
    if override_cur not in ("CNY", "USD"):
        override_cur = ""

    override_pbu = (
        float(override_fiat_per_base_unit)
        if (
            override_fiat_per_base_unit is not None
            and not isinstance(override_fiat_per_base_unit, bool)
            and math.isfinite(override_fiat_per_base_unit)
            and override_fiat_per_base_unit > 0
        )
        else None
    )

    if params.display_type in ("CNY", "USD"):
        return params.display_type, site_price, params.display_multiplier

    if params.display_type != "CREDIT":
        return "", site_price, None

    inferred_cur = override_cur
    if not inferred_cur:
        methods_text = _pay_methods_text(topup)
        has_cny_pay = any(hint in methods_text for hint in _CNY_PAY_HINTS)
        has_usd_pay = (
            topup.get("enable_stripe_topup") is True
            or topup.get("enable_creem_topup") is True
            or any(hint in methods_text for hint in _USD_PAY_HINTS)
        )
        if has_cny_pay and not has_usd_pay:
            inferred_cur = "CNY"
        elif has_usd_pay and not has_cny_pay:
            inferred_cur = "USD"
        elif site_price is not None and 0 < site_price < 4.5:
            sym = params.symbol.strip()
            non_usd_symbol = bool(sym) and sym != "$" and (any(ord(ch) > 127 for ch in sym) or _has_cjk(sym))
            sys_name = str(status.get("system_name") or "")
            if non_usd_symbol or _has_cjk(sys_name):
                inferred_cur = "CNY"

    # NewAPI's status/topup `price` field is historically RMB per base unit (default 7.3).
    # Never apply it automatically as a USD rate on overseas Stripe/Creem CUSTOM stations.
    effective_pbu = override_pbu if override_pbu is not None else (site_price if inferred_cur == "CNY" else None)
    return inferred_cur, site_price, effective_pbu


def _format_newapi_custom_extra(
    params: NewApiDisplayParams,
    quota_raw: float,
    *,
    inferred_fiat_currency: str = "",
    effective_fiat_pbu: float | None = None,
) -> str:
    """Build subtle conversion reference metadata for non-fiat CUSTOM currency stations."""
    if params.display_type != "CREDIT":
        return ""
    if params.site_raw_display_type not in ("CUSTOM", "POINTS", "POINT", "CREDIT"):
        return ""
    parts: list[str] = []
    unit_label = params.symbol or "积分"
    fiat_sym = normalize_currency_symbol(inferred_fiat_currency) if inferred_fiat_currency in ("CNY", "USD") else "¥"
    pbu = (
        effective_fiat_pbu
        if (effective_fiat_pbu is not None and effective_fiat_pbu > 0)
        else (params.site_price if inferred_fiat_currency == "CNY" else None)
    )

    if params.custom_rate is not None and params.custom_rate > 0:
        if pbu is not None and pbu > 0:
            per_fiat = params.custom_rate / pbu
            rate_txt = str(int(per_fiat)) if abs(per_fiat - round(per_fiat)) < 1e-6 else f"{per_fiat:g}"
            parts.append(f"站内换算 {rate_txt} {unit_label} = {fiat_sym}1")
        elif params.custom_rate != 1.0:
            rate_txt = str(int(params.custom_rate)) if params.custom_rate.is_integer() else f"{params.custom_rate:g}"
            parts.append(f"站内换算 {rate_txt} {unit_label} = 1 基准单位")
    if pbu is not None and pbu > 0 and params.per_unit > 0:
        ref_recharge = max(0.0, (float(quota_raw) / float(params.per_unit)) * pbu)
        parts.append(f"参考充值约 {fiat_sym}{ref_recharge:,.2f}")
    return " · ".join(parts)


def _safe_user_id_header(header_name: object) -> str:
    candidate = str(header_name or "").strip()
    if candidate and _HEADER_NAME_RE.match(candidate):
        return candidate
    return "New-Api-User"


def _known_alias_roots(root: str) -> tuple[str, ...]:
    """Preserve syuan.org host-alias compatibility (aiapi/api/ai.syuan.org)."""
    try:
        parsed = urlsplit(root)
    except ValueError:
        return (root,)
    hostname = (parsed.hostname or "").lower()
    syuan_aliases = ("aiapi.syuan.org", "api.syuan.org", "ai.syuan.org")
    if hostname not in syuan_aliases:
        return (root,)
    roots = [root]
    for alt_host in syuan_aliases:
        if alt_host == hostname:
            continue
        netloc = f"{alt_host}:{parsed.port}" if parsed.port is not None else alt_host
        alt_root = parsed._replace(netloc=netloc).geturl().rstrip("/")
        if alt_root not in roots:
            roots.append(alt_root)
    return tuple(roots)


def detect_required_user_header(text: str) -> str:
    lower = str(text or "").lower()
    for needle, header_name in _USER_HEADER_HINTS:
        if needle in lower:
            return header_name
    if "user id" in lower and ("header" in lower or "未提供" in lower or "missing" in lower):
        return "New-Api-User"
    return ""


def _classify_newapi_auth_error(status: int, message: str, body_preview: str) -> tuple[str, str, str, str]:
    """Return ``(error_code, short_error, repair_hint, detected_header)``."""
    combined = f"{message} {body_preview}".strip()
    lower = combined.lower()

    if "access_token_scope_denied" in lower or "sk-" in lower and "token" in lower:
        return (
            "sk_key_rejected",
            "访问令牌权限不足（这是渠道 sk- 密钥，无法查账号余额）",
            "请改填站点「个人设置 → 系统访问令牌」，不要填写模型调用用的 sk- 密钥。",
            "",
        )
    header = detect_required_user_header(combined)
    if header:
        return (
            "requires_user_id",
            f"该站点要求携带请求头 {header}（缺少用户 ID）",
            f"请在「用户 ID」栏填写站点数字 UID（请求头已自动匹配为 {header}）。",
            header,
        )
    if status in (401, 403) or any(
        kw in lower for kw in ("unauthorized", "invalid access token", "not logged in", "auth_unauthorized", "无权")
    ):
        msg = message.strip() or f"令牌校验失败 (HTTP {status or 401})"
        return (
            "auth_failed",
            msg,
            "请核对系统访问令牌是否有效或已过期；如该站是 NewAPI 衍生站，也可检查是否需补充用户 ID。",
            "",
        )
    return (
        "http_error" if status >= 400 else "invalid_response",
        message.strip() or (f"上游返回 HTTP {status}" if status >= 400 else "站点返回 success=false"),
        "请核对站点地址、访问令牌或代理配置后重试。",
        "",
    )


async def fetch_newapi_status(
    root: str,
    *,
    allow_http: bool = False,
    proxy_url: str = "",
    timeout_seconds: float = 6.0,
    session_factory: Any = None,
) -> dict[str, Any] | None:
    """Read public GET /api/status metadata (never sends credentials)."""
    try:
        status, _headers, payload, _preview = await http_request_json(
            "GET",
            f"{root}/api/status",
            allow_http=allow_http,
            proxy_url=proxy_url,
            timeout_seconds=timeout_seconds,
            session_factory=session_factory,
        )
    except QuotaHttpError:
        return None
    if status != 200 or not isinstance(payload, dict) or payload.get("success") is not True:
        return None
    data = payload.get("data")
    return data if isinstance(data, dict) else None


async def _fetch_last_consumption(
    root: str,
    *,
    token: str,
    user_id: str,
    user_id_header: str,
    per_unit: float,
    display_type: str = "USD",
    display_multiplier: float = 1.0,
    allow_http: bool,
    proxy_url: str,
    timeout_seconds: float,
    session_factory: Any,
) -> tuple[str, str, float | None, float | None, str]:
    """Read newest consumption log (type=2); returns ``(used_at, model, cost, raw_quota, error)``."""
    headers = {"Authorization": f"Bearer {token}"}
    if user_id:
        headers[_safe_user_id_header(user_id_header)] = user_id
    url = f"{root}/api/log/self?p=1&page_size=1&type=2"
    secrets = (token,)

    last_exc: QuotaHttpError | None = None
    status, payload, preview = 0, None, ""
    for attempt in range(2):
        try:
            status, _resp_headers, payload, preview = await http_request_json(
                "GET",
                url,
                headers=headers,
                allow_http=allow_http,
                proxy_url=proxy_url,
                timeout_seconds=min(timeout_seconds, 8.0),
                secrets=secrets,
                session_factory=session_factory,
            )
            last_exc = None
            break
        except QuotaHttpError as exc:
            last_exc = exc
            if attempt == 0 and exc.code in ("network_error", "timeout"):
                await asyncio.sleep(0.3)
                continue
            break

    if last_exc is not None:
        return "", "", None, None, str(last_exc)
    if status < 200 or status >= 300:
        return "", "", None, None, f"HTTP {status}"
    if not isinstance(payload, dict):
        return "", "", None, None, f"日志返回非 JSON：{preview[:60]}"
    if payload.get("success") is not True:
        msg = str(payload.get("message") or "").strip()
        return "", "", None, None, msg or "日志接口返回失败"

    data = payload.get("data")
    items: list[Any] = []
    if isinstance(data, dict) and isinstance(data.get("items"), list):
        items = data["items"]
    elif isinstance(data, list):
        items = data
    if not items or not isinstance(items[0], dict):
        return "", "", None, None, ""

    item = items[0]
    ts = safe_number(item.get("created_at"))
    if ts is None or ts <= 0:
        return "", "", None, None, ""
    if ts > 1e12:
        ts = ts / 1000.0
    used_at = datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()
    model_name = str(item.get("model_name") or "").strip()
    raw_quota = safe_number(item.get("quota"))
    cost = convert_newapi_quota(
        raw_quota,
        per_unit=per_unit,
        display_type=display_type,
        display_multiplier=display_multiplier,
    )
    return used_at, model_name, cost, raw_quota, ""


async def fetch_newapi_topup_info(
    root: str,
    *,
    token: str,
    user_id: str = "",
    user_id_header: str = "New-Api-User",
    allow_http: bool = False,
    proxy_url: str = "",
    timeout_seconds: float = 5.0,
    session_factory: Any = None,
) -> dict[str, Any] | None:
    """Read optional authenticated GET /api/user/topup/info to confirm fiat currency and price."""
    if not token:
        return None
    headers = {"Authorization": f"Bearer {token}"}
    if user_id:
        headers[_safe_user_id_header(user_id_header)] = user_id
    try:
        status, _h, payload, _p = await http_request_json(
            "GET",
            f"{root}/api/user/topup/info",
            headers=headers,
            allow_http=allow_http,
            proxy_url=proxy_url,
            timeout_seconds=min(timeout_seconds, 5.0),
            secrets=(token,),
            session_factory=session_factory,
        )
    except QuotaHttpError:
        return None
    if status != 200 or not isinstance(payload, dict) or payload.get("success") is not True:
        return None
    data = payload.get("data")
    return data if isinstance(data, dict) else None


def _parse_timestamp_iso(raw_ts: Any) -> tuple[float | None, str]:
    num = safe_number(raw_ts)
    if num is not None and num > 0:
        if num > 1e12:
            num = num / 1000.0
        try:
            return num, datetime.fromtimestamp(num, tz=timezone.utc).isoformat()
        except (OSError, OverflowError, ValueError):
            return num, ""
    if isinstance(raw_ts, str) and raw_ts.strip():
        text = raw_ts.strip()
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.timestamp(), dt.isoformat()
        except ValueError:
            return None, ""
    return None, ""


@dataclass(frozen=True)
class SubscriptionFetchResult:
    """Structured outcome for optional GET /api/subscription/self probes.

    ``status`` distinguishes authoritative responses (``"ok"`` including confirmed empty lists,
    and ``"unsupported"`` for 404/405/501) from ``"transient_error"`` (timeouts, network resets,
    HTTP 408/429/5xx, malformed non-JSON gateway pages) so callers never wipe cached subscriptions
    on slow or flaky refreshes.
    """

    items: tuple[dict[str, Any], ...] = ()
    status: str = "ok"  # "ok" | "unsupported" | "transient_error"
    error: str = ""


_TRANSIENT_SUBSCRIPTION_MSG_HINTS = (
    "timeout",
    "timed out",
    "too many",
    "rate limit",
    "busy",
    "temporarily",
    "overloaded",
    "unavailable",
    "超时",
    "繁忙",
    "频繁",
    "限流",
)


async def fetch_newapi_subscriptions_detailed(
    root: str,
    *,
    token: str,
    user_id: str = "",
    user_id_header: str = "New-Api-User",
    allow_http: bool = False,
    proxy_url: str = "",
    timeout_seconds: float = 8.0,
    max_retries: int = 1,
    session_factory: Any = None,
) -> SubscriptionFetchResult:
    """Read optional GET /api/subscription/self with bounded retry and transient-error classification."""
    if not token:
        return SubscriptionFetchResult(items=(), status="unsupported", error="")
    headers = {"Authorization": f"Bearer {token}"}
    if user_id:
        headers[_safe_user_id_header(user_id_header)] = user_id

    budget = max(1.0, float(timeout_seconds))
    attempts = 1 + max(0, min(int(max_retries), 2))
    last_error = ""

    for attempt in range(attempts):
        attempt_timeout = min(budget, 8.0) if attempt == 0 else max(1.0, min(budget * 0.5, 4.0))
        if attempt > 0 and session_factory is None:
            await asyncio.sleep(0.15)
        try:
            status, _h, payload, _p = await http_request_json(
                "GET",
                f"{root}/api/subscription/self",
                headers=headers,
                allow_http=allow_http,
                proxy_url=proxy_url,
                timeout_seconds=attempt_timeout,
                secrets=(token,),
                session_factory=session_factory,
            )
        except QuotaHttpError as exc:
            if exc.code in ("timeout", "network_error"):
                last_error = "订阅接口请求超时" if exc.code == "timeout" else "订阅接口网络波动"
                continue
            return SubscriptionFetchResult(items=(), status="unsupported", error="")

        if status in (404, 405, 501):
            return SubscriptionFetchResult(items=(), status="unsupported", error="")
        if status in (408, 429) or (500 <= status <= 599):
            last_error = f"订阅接口暂时不可用 (HTTP {status})"
            continue
        if status != 200:
            return SubscriptionFetchResult(items=(), status="unsupported", error="")
        if not isinstance(payload, dict):
            last_error = "订阅接口响应格式异常"
            continue
        if payload.get("success") is not True:
            msg_lower = str(payload.get("message") or payload.get("error") or "").strip().lower()
            if any(hint in msg_lower for hint in _TRANSIENT_SUBSCRIPTION_MSG_HINTS):
                last_error = "订阅接口暂时繁忙"
                continue
            return SubscriptionFetchResult(items=(), status="unsupported", error="")

        data = payload.get("data")
        raw_items: list[Any] = []
        if isinstance(data, list):
            raw_items = data
        elif isinstance(data, dict):
            for key in ("subscriptions", "items", "list", "active_subscriptions"):
                if isinstance(data.get(key), list):
                    raw_items = data[key]
                    break
        return SubscriptionFetchResult(
            items=tuple(item for item in raw_items if isinstance(item, dict)),
            status="ok",
            error="",
        )

    return SubscriptionFetchResult(
        items=(),
        status="transient_error",
        error=last_error or "订阅接口暂时不可用",
    )


async def fetch_newapi_subscriptions(
    root: str,
    *,
    token: str,
    user_id: str = "",
    user_id_header: str = "New-Api-User",
    allow_http: bool = False,
    proxy_url: str = "",
    timeout_seconds: float = 8.0,
    session_factory: Any = None,
) -> list[dict[str, Any]]:
    """Read optional GET /api/subscription/self; returns [] when unsupported or transiently unavailable."""
    res = await fetch_newapi_subscriptions_detailed(
        root,
        token=token,
        user_id=user_id,
        user_id_header=user_id_header,
        allow_http=allow_http,
        proxy_url=proxy_url,
        timeout_seconds=timeout_seconds,
        session_factory=session_factory,
    )
    return list(res.items)


_SUBSCRIPTION_INACTIVE_STATES = frozenset(
    {"expired", "cancelled", "canceled", "inactive", "disabled", "revoked", "0", "false"}
)
_NAMED_RESET_PERIODS: dict[str, tuple[str, int | None, int | None]] = {
    "daily": ("每日额度", 86_400, 1),
    "day": ("每日额度", 86_400, 1),
    "1d": ("每日额度", 86_400, 1),
    "weekly": ("每7天额度", 604_800, 7),
    "week": ("每7天额度", 604_800, 7),
    "7d": ("每7天额度", 604_800, 7),
    "monthly": ("月额度", 2_592_000, 30),
    "month": ("月额度", 2_592_000, 30),
    "30d": ("月额度", 2_592_000, 30),
    "hourly": ("每小时额度", 3_600, None),
    "hour": ("每小时额度", 3_600, None),
    "1h": ("每小时额度", 3_600, None),
}


def _normalize_plan_id(raw_id: Any) -> str:
    if raw_id is None or isinstance(raw_id, bool):
        return ""
    if isinstance(raw_id, (int, float)):
        if not math.isfinite(raw_id) or raw_id <= 0:
            return ""
        return str(int(raw_id)) if float(raw_id).is_integer() else str(raw_id)
    text = str(raw_id).strip()
    if not text or text == "0":
        return ""
    return text


async def fetch_newapi_subscription_plans(
    root: str,
    *,
    token: str = "",
    user_id: str = "",
    user_id_header: str = "New-Api-User",
    allow_http: bool = False,
    proxy_url: str = "",
    timeout_seconds: float = 4.0,
    session_factory: Any = None,
) -> dict[str, str]:
    """Read optional GET /api/subscription/plans catalog to map ``plan_id`` -> real plan title."""
    headers: dict[str, str] = {}
    secrets: tuple[str, ...] = ()
    if token:
        headers["Authorization"] = f"Bearer {token}"
        secrets = (token,)
    if user_id:
        headers[_safe_user_id_header(user_id_header)] = user_id
    try:
        status, _h, payload, _p = await http_request_json(
            "GET",
            f"{root}/api/subscription/plans",
            headers=headers or None,
            allow_http=allow_http,
            proxy_url=proxy_url,
            timeout_seconds=min(timeout_seconds, 4.0),
            secrets=secrets,
            session_factory=session_factory,
        )
    except QuotaHttpError:
        return {}
    if status != 200 or not isinstance(payload, dict) or payload.get("success") is not True:
        return {}

    data = payload.get("data")
    raw_entries: list[Any] = []
    if isinstance(data, list):
        raw_entries = data
    elif isinstance(data, dict):
        for key in ("plans", "items", "list"):
            if isinstance(data.get(key), list):
                raw_entries = data[key]
                break

    titles: dict[str, str] = {}
    for entry in raw_entries:
        if not isinstance(entry, dict):
            continue
        plan_obj = entry.get("plan") if isinstance(entry.get("plan"), dict) else entry
        pid = _normalize_plan_id(plan_obj.get("id") if plan_obj.get("id") is not None else entry.get("id"))
        if not pid:
            continue
        title = str(
            plan_obj.get("title")
            or plan_obj.get("name")
            or plan_obj.get("display_name")
            or entry.get("title")
            or entry.get("name")
            or ""
        ).strip()[:80]
        if title:
            titles[pid] = title
    return titles


def _extract_inline_subscription_name(item: dict[str, Any], sub_obj: dict[str, Any], plan_obj: dict[str, Any]) -> str:
    for candidate in (
        plan_obj.get("title"),
        plan_obj.get("name"),
        plan_obj.get("display_name"),
        item.get("plan_title"),
        item.get("plan_name"),
        item.get("display_name"),
        item.get("title"),
        item.get("name"),
        sub_obj.get("plan_title"),
        sub_obj.get("plan_name"),
        sub_obj.get("display_name"),
        sub_obj.get("title"),
        sub_obj.get("name"),
    ):
        text = str(candidate or "").strip()
        if text:
            return text[:80]

    tier = str(sub_obj.get("membership_tier_name") or item.get("membership_tier_name") or "").strip()
    if tier:
        src = str(sub_obj.get("source") or item.get("source") or "").strip().lower()
        if src == "membership" and not tier.startswith("会员"):
            return f"会员·{tier}"[:80]
        return tier[:80]
    return ""


def _subscription_needs_plan_catalog(raw_items: list[dict[str, Any]], *, now_ts: float) -> bool:
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        sub_obj = item.get("subscription") if isinstance(item.get("subscription"), dict) else item
        plan_obj = item.get("plan") if isinstance(item.get("plan"), dict) else {}
        status_raw = sub_obj.get("status")
        if status_raw is not None and str(status_raw).strip().lower() in _SUBSCRIPTION_INACTIVE_STATES:
            continue
        if sub_obj.get("is_active") is False or sub_obj.get("active") is False:
            continue
        end_ts, _ = _parse_timestamp_iso(
            sub_obj.get("end_time") or sub_obj.get("expired_time") or sub_obj.get("expires_at")
        )
        if end_ts is not None and end_ts > 0 and end_ts < now_ts:
            continue
        if _extract_inline_subscription_name(item, sub_obj, plan_obj):
            continue
        pid = _normalize_plan_id(sub_obj.get("plan_id") if sub_obj.get("plan_id") is not None else item.get("plan_id"))
        if pid:
            return True
    return False


def _resolve_period_meta(
    *,
    period_seconds: float | None = None,
    reset_period: object = "",
    custom_seconds: float | None = None,
    period_days: float | None = None,
    explicit_label: object = "",
) -> tuple[str, int | None, int | float | None]:
    clean_label = str(explicit_label or "").strip()[:48]
    if period_seconds is not None and period_seconds > 0:
        sec = int(round(period_seconds))
        days: int | float | None = None
        if sec >= 86_400:
            d = sec / 86_400.0
            days = int(round(d)) if abs(d - round(d)) < 1e-6 else round(d, 2)
        return (
            clean_label or format_subscription_window_label(period_seconds=sec, period_days=days),
            sec,
            days,
        )

    period_key = str(reset_period or "").strip().lower()
    if period_key in _NAMED_RESET_PERIODS:
        lbl, sec, days = _NAMED_RESET_PERIODS[period_key]
        return (clean_label or lbl, sec, days)

    # Only read quota_reset_custom_seconds when quota_reset_period is "custom" or empty;
    # named periods like "monthly" often carry a non-zero default stub (e.g. 86400).
    if period_key in ("", "custom") and custom_seconds is not None and custom_seconds > 0:
        sec = int(round(custom_seconds))
        days = None
        if sec >= 86_400:
            d = sec / 86_400.0
            days = int(round(d)) if abs(d - round(d)) < 1e-6 else round(d, 2)
        return (
            clean_label or format_subscription_window_label(period_seconds=sec, period_days=days),
            sec,
            days,
        )

    if period_days is not None and period_days > 0:
        d_val = int(round(period_days)) if abs(period_days - round(period_days)) < 1e-6 else round(period_days, 2)
        sec = int(round(period_days * 86_400))
        return (
            clean_label or format_subscription_window_label(period_seconds=sec, period_days=d_val),
            sec,
            d_val,
        )

    return (clean_label or format_subscription_window_label(period_key=period_key), None, None)


def _extract_newapi_windows(
    item: dict[str, Any],
    sub_obj: dict[str, Any],
    *,
    per_unit: float,
    display_type: str,
    display_multiplier: float,
    effective_fiat_pbu: float | None,
) -> list[dict[str, Any]]:
    """Extract rolling/periodic quota windows from NewAPI-family subscription payloads."""

    def _build_window(
        *,
        raw_total: float | None,
        raw_used: float | None,
        raw_rem: float | None,
        label: str,
        period_seconds: int | None,
        period_days: int | float | None,
        reset_at: str,
        explicit_exhausted: bool = False,
    ) -> dict[str, Any] | None:
        if raw_total is None and raw_rem is None:
            return None
        if raw_total is not None and raw_total <= 0 and (raw_rem is None or raw_rem <= 0):
            return None
        used_raw = raw_used
        rem_raw = raw_rem
        if used_raw is None and raw_total is not None and rem_raw is not None:
            used_raw = max(0.0, raw_total - rem_raw)
        if rem_raw is None and raw_total is not None:
            rem_raw = max(0.0, raw_total - (used_raw or 0.0))
        exhausted = bool(
            explicit_exhausted
            or (
                raw_total is not None
                and raw_total > 0
                and ((rem_raw is not None and rem_raw <= 0) or (used_raw is not None and used_raw >= raw_total))
            )
        )
        if exhausted and raw_total is not None and raw_total > 0:
            rem_raw = 0.0

        rem_disp = convert_newapi_quota(rem_raw, per_unit=per_unit, display_type=display_type, display_multiplier=display_multiplier)
        used_disp = convert_newapi_quota(used_raw, per_unit=per_unit, display_type=display_type, display_multiplier=display_multiplier)
        total_disp = convert_newapi_quota(raw_total, per_unit=per_unit, display_type=display_type, display_multiplier=display_multiplier)

        fiat_rem = None
        fiat_used = None
        fiat_total = None
        if display_type in ("CNY", "USD"):
            fiat_rem = rem_disp
            fiat_used = used_disp
            fiat_total = total_disp
        elif effective_fiat_pbu is not None and effective_fiat_pbu > 0 and per_unit > 0 and display_type != "TOKENS":
            fiat_rem = max(0.0, (rem_raw / per_unit) * effective_fiat_pbu) if rem_raw is not None else None
            fiat_used = max(0.0, (used_raw / per_unit) * effective_fiat_pbu) if used_raw is not None else None
            fiat_total = max(0.0, (raw_total / per_unit) * effective_fiat_pbu) if raw_total is not None else None

        return normalize_subscription_window({
            "label": label,
            "period_seconds": period_seconds,
            "period_days": period_days,
            "used": used_disp,
            "total": total_disp,
            "remaining": rem_disp,
            "fiat_remaining": fiat_rem,
            "fiat_used": fiat_used,
            "fiat_total": fiat_total,
            "reset_at": reset_at,
            "exhausted": exhausted,
        })

    windows: list[dict[str, Any]] = []

    # 1) Multi-window rolling limits array (e.g. `quota_limits` with `period_seconds`, `amount_total`, `amount_used`, `last_reset_time`)
    raw_limits = sub_obj.get("quota_limits")
    if not isinstance(raw_limits, list):
        raw_limits = item.get("quota_limits")
    if isinstance(raw_limits, list) and raw_limits:
        _, sub_next_quota_reset = _parse_timestamp_iso(
            sub_obj.get("next_quota_reset_time") or sub_obj.get("next_reset_time")
        )
        dict_limits = [entry for entry in raw_limits if isinstance(entry, dict)]
        for entry in dict_limits:
            w_total = None
            for k in ("amount_total", "total_amount", "total_quota", "limit", "total"):
                w_total = safe_number(entry.get(k))
                if w_total is not None:
                    break
            w_used = None
            for k in ("amount_used", "used_amount", "used_quota", "used"):
                w_used = safe_number(entry.get(k))
                if w_used is not None:
                    break
            w_rem = None
            for k in ("amount_remaining", "remaining_quota", "remain_quota", "remaining"):
                w_rem = safe_number(entry.get(k))
                if w_rem is not None:
                    break
            p_sec = safe_number(entry.get("period_seconds") or entry.get("window_seconds") or entry.get("reset_seconds"))
            p_days = safe_number(entry.get("period_days") or entry.get("window_days") or entry.get("cycle_days"))
            lbl, sec_int, days_val = _resolve_period_meta(
                period_seconds=p_sec,
                reset_period=entry.get("period") or entry.get("reset_period") or "",
                period_days=p_days,
                explicit_label=entry.get("label") or entry.get("name") or entry.get("title") or "",
            )
            _, reset_iso = _parse_timestamp_iso(
                entry.get("next_reset_time")
                or entry.get("next_quota_reset_time")
                or entry.get("reset_at")
                or entry.get("reset_time")
            )
            if not reset_iso and len(dict_limits) == 1 and sub_next_quota_reset:
                reset_iso = sub_next_quota_reset
            if not reset_iso and sec_int:
                last_ts, _ = _parse_timestamp_iso(entry.get("last_reset_time"))
                if last_ts is not None and last_ts > 0:
                    _, reset_iso = _parse_timestamp_iso(last_ts + sec_int)

            built = _build_window(
                raw_total=w_total,
                raw_used=w_used,
                raw_rem=w_rem,
                label=lbl,
                period_seconds=sec_int,
                period_days=days_val,
                reset_at=reset_iso,
                explicit_exhausted=entry.get("exhausted") is True or entry.get("is_exhausted") is True,
            )
            if built is not None:
                windows.append(built)

    # 2) Single periodic window fields on subscription (e.g. `period_amount`, `period_used`, `quota_reset_period`, `next_reset_time`)
    if not windows:
        p_total = None
        for k in ("period_amount", "period_quota", "period_limit", "cycle_quota", "window_quota"):
            p_total = safe_number(sub_obj.get(k))
            if p_total is not None:
                break
        if p_total is not None and p_total > 0:
            p_used = None
            for k in ("period_used", "period_used_amount", "cycle_used", "window_used"):
                p_used = safe_number(sub_obj.get(k))
                if p_used is not None:
                    break
            p_rem = None
            for k in ("period_remaining", "period_remain", "window_remaining"):
                p_rem = safe_number(sub_obj.get(k))
                if p_rem is not None:
                    break
            if p_used is None and p_rem is None:
                p_used = 0.0
            reset_period_raw = (
                sub_obj.get("quota_reset_period")
                or sub_obj.get("reset_period")
                or sub_obj.get("period_type")
                or ""
            )
            custom_sec = safe_number(
                sub_obj.get("quota_reset_custom_seconds")
                or sub_obj.get("period_seconds")
                or sub_obj.get("window_seconds")
            )
            p_days = safe_number(sub_obj.get("period_days") or sub_obj.get("window_days") or sub_obj.get("cycle_days"))
            lbl, sec_int, days_val = _resolve_period_meta(
                reset_period=reset_period_raw,
                custom_seconds=custom_sec,
                period_days=p_days,
            )
            _, reset_iso = _parse_timestamp_iso(
                sub_obj.get("next_reset_time")
                or sub_obj.get("next_quota_reset_time")
                or sub_obj.get("period_reset_time")
                or sub_obj.get("reset_at")
            )
            if not reset_iso and sec_int:
                last_ts, _ = _parse_timestamp_iso(sub_obj.get("last_reset_time"))
                if last_ts is not None and last_ts > 0:
                    _, reset_iso = _parse_timestamp_iso(last_ts + sec_int)

            built = _build_window(
                raw_total=p_total,
                raw_used=p_used,
                raw_rem=p_rem,
                label=lbl,
                period_seconds=sec_int,
                period_days=days_val,
                reset_at=reset_iso,
                explicit_exhausted=sub_obj.get("period_exhausted") is True,
            )
            if built is not None:
                windows.append(built)

    # 3) Generic derivative window arrays (`windows`, `usage_windows`, `sub_quotas`)
    if not windows:
        for list_key in ("windows", "usage_windows", "sub_quotas"):
            raw_list = sub_obj.get(list_key)
            if not isinstance(raw_list, list):
                raw_list = item.get(list_key)
            if not isinstance(raw_list, list) or not raw_list:
                continue
            for entry in raw_list:
                if not isinstance(entry, dict):
                    continue
                w_total = None
                for k in ("amount_total", "total_amount", "total_quota", "limit", "total"):
                    w_total = safe_number(entry.get(k))
                    if w_total is not None:
                        break
                w_used = None
                for k in ("amount_used", "used_amount", "used_quota", "used"):
                    w_used = safe_number(entry.get(k))
                    if w_used is not None:
                        break
                w_rem = None
                for k in ("amount_remaining", "remaining_quota", "remain_quota", "remaining"):
                    w_rem = safe_number(entry.get(k))
                    if w_rem is not None:
                        break
                p_sec = safe_number(entry.get("period_seconds") or entry.get("window_seconds"))
                p_days = safe_number(entry.get("period_days") or entry.get("window_days") or entry.get("cycle_days"))
                lbl, sec_int, days_val = _resolve_period_meta(
                    period_seconds=p_sec,
                    reset_period=entry.get("period") or entry.get("reset_period") or "",
                    period_days=p_days,
                    explicit_label=entry.get("label") or entry.get("name") or entry.get("title") or "",
                )
                _, reset_iso = _parse_timestamp_iso(
                    entry.get("reset_at") or entry.get("next_reset_time") or entry.get("reset_time")
                )
                built = _build_window(
                    raw_total=w_total,
                    raw_used=w_used,
                    raw_rem=w_rem,
                    label=lbl,
                    period_seconds=sec_int,
                    period_days=days_val,
                    reset_at=reset_iso,
                    explicit_exhausted=entry.get("exhausted") is True or entry.get("is_exhausted") is True,
                )
                if built is not None:
                    windows.append(built)
            if windows:
                break

    return windows


def _normalize_subscriptions(
    raw_items: list[dict[str, Any]],
    *,
    now_ts: float,
    per_unit: float,
    display_type: str,
    display_multiplier: float,
    effective_fiat_pbu: float | None,
    symbol: str = "",
    inferred_fiat_currency: str = "",
    plan_titles: dict[str, str] | None = None,
) -> tuple[dict[str, Any], ...]:
    normalized: list[dict[str, Any]] = []
    fiat_cur = display_type if display_type in ("CNY", "USD") else inferred_fiat_currency
    catalog = plan_titles or {}
    for item in raw_items:
        sub_obj = item.get("subscription") if isinstance(item.get("subscription"), dict) else item
        plan_obj = item.get("plan") if isinstance(item.get("plan"), dict) else {}

        status_raw = sub_obj.get("status")
        if status_raw is not None and str(status_raw).strip().lower() in _SUBSCRIPTION_INACTIVE_STATES:
            continue
        if sub_obj.get("is_active") is False or sub_obj.get("active") is False:
            continue

        end_ts, end_iso = _parse_timestamp_iso(
            sub_obj.get("end_time") or sub_obj.get("expired_time") or sub_obj.get("expires_at")
        )
        if end_ts is not None and end_ts > 0 and end_ts < now_ts:
            continue

        raw_total = None
        for key in ("amount_total", "total_amount", "total_quota", "quota", "limit"):
            raw_total = safe_number(sub_obj.get(key))
            if raw_total is not None:
                break
        raw_used = None
        for key in ("amount_used", "used_amount", "used_quota", "used"):
            raw_used = safe_number(sub_obj.get(key))
            if raw_used is not None:
                break
        raw_rem = None
        for key in ("amount_remaining", "remaining_quota", "remain_quota", "remaining"):
            raw_rem = safe_number(sub_obj.get(key))
            if raw_rem is not None:
                break
        if raw_rem is None and raw_total is not None:
            raw_rem = max(0.0, raw_total - (raw_used or 0.0))
        if raw_used is None and raw_total is not None and raw_rem is not None:
            raw_used = max(0.0, raw_total - raw_rem)

        windows = _extract_newapi_windows(
            item,
            sub_obj,
            per_unit=per_unit,
            display_type=display_type,
            display_multiplier=display_multiplier,
            effective_fiat_pbu=effective_fiat_pbu,
        )
        if raw_rem is None and raw_total is None and not windows:
            continue

        total_exhausted = bool(
            (raw_rem is not None and raw_rem <= 0 and (raw_total is None or raw_total > 0))
            or (raw_total is not None and raw_total > 0 and raw_used is not None and raw_used >= raw_total)
        )
        if total_exhausted and raw_total is not None and raw_total > 0:
            raw_rem = 0.0
        window_exhausted = any(w["exhausted"] for w in windows)

        inline_name = _extract_inline_subscription_name(item, sub_obj, plan_obj)
        if inline_name:
            name = inline_name
        else:
            pid = _normalize_plan_id(sub_obj.get("plan_id") if sub_obj.get("plan_id") is not None else item.get("plan_id"))
            name = (
                (catalog.get(pid) if pid else "")
                or str(sub_obj.get("upgrade_group") or plan_obj.get("upgrade_group") or "").strip()[:80]
                or "订阅套餐"
            )

        rem_disp = convert_newapi_quota(raw_rem, per_unit=per_unit, display_type=display_type, display_multiplier=display_multiplier)
        used_disp = convert_newapi_quota(raw_used, per_unit=per_unit, display_type=display_type, display_multiplier=display_multiplier)
        total_disp = convert_newapi_quota(raw_total, per_unit=per_unit, display_type=display_type, display_multiplier=display_multiplier)

        fiat_rem = None
        fiat_used = None
        fiat_total = None
        if display_type in ("CNY", "USD"):
            fiat_rem = rem_disp
            fiat_used = used_disp
            fiat_total = total_disp
        elif effective_fiat_pbu is not None and effective_fiat_pbu > 0 and per_unit > 0 and display_type != "TOKENS":
            fiat_rem = max(0.0, (raw_rem / per_unit) * effective_fiat_pbu) if raw_rem is not None else None
            fiat_used = max(0.0, (raw_used / per_unit) * effective_fiat_pbu) if raw_used is not None else None
            fiat_total = max(0.0, (raw_total / per_unit) * effective_fiat_pbu) if raw_total is not None else None

        pct = (
            round(max(0.0, min(100.0, (rem_disp / total_disp) * 100.0)), 2)
            if (rem_disp is not None and total_disp is not None and total_disp > 0)
            else None
        )
        explicit_status = "exhausted" if total_exhausted else ("window_exhausted" if window_exhausted else "")

        norm_item = normalize_subscription_item(
            {
                "name": name,
                "remaining": round(rem_disp, 6) if rem_disp is not None else None,
                "used": round(used_disp, 6) if used_disp is not None else None,
                "total": round(total_disp, 6) if total_disp is not None else None,
                "remaining_percent": pct,
                "display_type": display_type,
                "currency": display_type,
                "symbol": symbol,
                "fiat_remaining": round(fiat_rem, 6) if fiat_rem is not None else None,
                "fiat_used": round(fiat_used, 6) if fiat_used is not None else None,
                "fiat_total": round(fiat_total, 6) if fiat_total is not None else None,
                "fiat_currency": fiat_cur,
                "expires_at": end_iso,
                "status": explicit_status,
                "window_exhausted": window_exhausted,
                "windows": windows,
                "source": "newapi_subscription",
            },
            default_display_type=display_type,
            default_symbol=symbol,
            default_fiat_currency=fiat_cur,
            default_source="newapi_subscription",
        )
        if norm_item is not None:
            normalized.append(norm_item)
    return tuple(normalized[:12])


def _parse_log_other(raw_other: Any) -> dict[str, Any]:
    if isinstance(raw_other, dict):
        return raw_other
    if isinstance(raw_other, str) and raw_other.strip():
        try:
            parsed = json.loads(raw_other)
            if isinstance(parsed, dict):
                return parsed
        except ValueError:
            return {}
    return {}


async def fetch_recent_consumption_logs(
    root: str,
    *,
    token: str,
    user_id: str = "",
    user_id_header: str = "New-Api-User",
    per_unit: float = DEFAULT_NEWAPI_PER_UNIT,
    display_type: str = "USD",
    display_multiplier: float = 1.0,
    symbol: str = "",
    inferred_fiat_currency: str = "",
    effective_fiat_pbu: float | None = None,
    max_pages: int = 5,
    page_size: int = 40,
    start_timestamp: int | None = None,
    allow_http: bool = False,
    proxy_url: str = "",
    timeout_seconds: float = 10.0,
    session_factory: Any = None,
) -> dict[str, Any]:
    """Read-only paginated fetch of NewAPI consumption logs (type=2, bounded <=5 pages / <=200 rows)."""
    clean_root = normalize_station_root(root)
    if not clean_root or not token:
        raise QuotaHttpError("missing_credentials", "缺少站点地址或系统访问令牌")

    pages_cap = max(1, min(int(max_pages), 5))
    size_cap = max(1, min(int(page_size), 50))
    total_cap = min(200, pages_cap * size_cap)

    headers = {"Authorization": f"Bearer {token}"}
    if user_id:
        headers[_safe_user_id_header(user_id_header)] = user_id

    rows: list[dict[str, Any]] = []
    pages_fetched = 0
    truncated = False

    for page in range(1, pages_cap + 1):
        query = f"p={page}&page_size={size_cap}&type=2"
        if start_timestamp is not None and start_timestamp > 0:
            query += f"&start_timestamp={int(start_timestamp)}"
        status, _h, payload, preview = await http_request_json(
            "GET",
            f"{clean_root}/api/log/self?{query}",
            headers=headers,
            allow_http=allow_http,
            proxy_url=proxy_url,
            timeout_seconds=min(timeout_seconds, 8.0),
            secrets=(token,),
            session_factory=session_factory,
        )
        if status < 200 or status >= 300 or not isinstance(payload, dict):
            if page == 1:
                raise QuotaHttpError("http_error", f"上游日志接口返回异常 (HTTP {status})：{preview[:80]}", status=status)
            break
        if payload.get("success") is not True:
            if page == 1:
                msg = redact_quota_text(str(payload.get("message") or "").strip(), (token,))
                raise QuotaHttpError("invalid_response", msg or "上游日志接口返回失败")
            break

        pages_fetched += 1
        data = payload.get("data")
        items: list[Any] = []
        if isinstance(data, dict) and isinstance(data.get("items"), list):
            items = data["items"]
        elif isinstance(data, list):
            items = data
        if not items:
            break

        reached_older = False
        for item in items:
            if not isinstance(item, dict):
                continue
            ts_val, used_at = _parse_timestamp_iso(item.get("created_at"))
            if start_timestamp is not None and start_timestamp > 0 and ts_val is not None and ts_val < start_timestamp:
                reached_older = True
                continue

            other = _parse_log_other(item.get("other"))
            raw_quota = safe_number(item.get("quota")) or 0.0
            cost = convert_newapi_quota(
                raw_quota,
                per_unit=per_unit,
                display_type=display_type,
                display_multiplier=display_multiplier,
            ) or 0.0
            fiat_cost: float | None = None
            if display_type in ("CNY", "USD"):
                fiat_cost = cost
            elif effective_fiat_pbu is not None and effective_fiat_pbu > 0 and per_unit > 0 and display_type != "TOKENS":
                fiat_cost = max(0.0, (raw_quota / per_unit) * effective_fiat_pbu)

            wallet_ded = safe_number(other.get("wallet_quota_deducted"))
            sub_ded = safe_number(other.get("subscription_quota_deducted"))
            raw_source = str(other.get("billing_source") or "").strip().lower()
            if raw_source == "subscription" or other.get("use_subscription") is True or (sub_ded is not None and sub_ded > 0):
                billing_source = "subscription"
            elif wallet_ded == 0 and raw_quota > 0 and "subscription" in str(other).lower():
                billing_source = "subscription"
            else:
                billing_source = "wallet"

            prompt_tokens = int(max(0.0, safe_number(item.get("prompt_tokens")) or 0.0))
            completion_tokens = int(max(0.0, safe_number(item.get("completion_tokens")) or 0.0))
            cache_tokens = int(
                max(
                    0.0,
                    safe_number(other.get("cache_tokens"))
                    or safe_number(other.get("cached_tokens"))
                    or safe_number(other.get("cache_read_tokens"))
                    or 0.0,
                )
            )
            group_name = str(item.get("group") or other.get("group") or "").strip()[:64]
            user_group_ratio = safe_number(other.get("user_group_ratio"))
            base_group_ratio = safe_number(other.get("group_ratio"))
            effective_group_ratio = (
                user_group_ratio
                if (user_group_ratio is not None and user_group_ratio > 0)
                else (base_group_ratio if (base_group_ratio is not None and base_group_ratio > 0) else None)
            )

            rows.append({
                "created_at": used_at,
                "timestamp": int(ts_val) if ts_val is not None else 0,
                "model_name": str(item.get("model_name") or "").strip()[:160],
                "token_name": str(item.get("token_name") or "").strip()[:120],
                "group": group_name,
                "group_ratio": round(effective_group_ratio, 6) if effective_group_ratio is not None else None,
                "billing_source": billing_source,
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "cache_tokens": cache_tokens,
                "cost": round(cost, 6),
                "fiat_cost": round(fiat_cost, 6) if fiat_cost is not None else None,
            })
            if len(rows) >= total_cap:
                truncated = True
                break

        if len(rows) >= total_cap or reached_older or len(items) < size_cap:
            if len(items) >= size_cap and page == pages_cap:
                truncated = True
            break

    return {
        "display_type": display_type,
        "symbol": symbol,
        "inferred_fiat_currency": inferred_fiat_currency,
        "fiat_per_base_unit": effective_fiat_pbu,
        "pages_fetched": pages_fetched,
        "truncated": truncated,
        "rows": rows,
        "counted_in_private_companion_budget": False,
    }


async def exchange_newapi_login_for_token(
    base_url: str,
    username: str,
    password: str,
    *,
    user_id_header: str = "New-Api-User",
    allow_http: bool = False,
    proxy_url: str = "",
    timeout_seconds: float = 10.0,
    session_factory: Any = None,
) -> dict[str, Any]:
    """One-time password login -> session cookie -> read/generate access token + numeric UID.

    Passwords are used strictly in memory for this single call and MUST NEVER be persisted.
    """
    root = normalize_station_root(base_url)
    if not root:
        raise QuotaHttpError("invalid_url", "请先填写站点地址")
    if not str(username or "").strip() or not str(password or ""):
        raise QuotaHttpError("missing_credentials", "请填写站点用户名与密码")

    jar = aiohttp.CookieJar(unsafe=True)
    secrets = (password, username)
    status, _headers, login_data, preview = await http_request_json(
        "POST",
        f"{root}/api/user/login",
        json_body={"username": username.strip(), "password": password},
        allow_http=allow_http,
        proxy_url=proxy_url,
        timeout_seconds=timeout_seconds,
        secrets=secrets,
        session_factory=session_factory,
        cookie_jar=jar,
    )
    if status < 200 or status >= 300 or not isinstance(login_data, dict):
        raise QuotaHttpError("login_failed", f"登录请求失败 (HTTP {status})：{preview[:100]}", status=status)
    data_obj = login_data.get("data") if isinstance(login_data.get("data"), dict) else {}
    if data_obj.get("require_2fa") is True:
        raise QuotaHttpError("login_2fa_required", "该站点开启了两步验证 (2FA)，请在浏览器登录后手动复制系统访问令牌")
    if login_data.get("success") is not True:
        msg = redact_quota_text(str(login_data.get("message") or "").strip(), secrets) or "用户名或密码错误"
        raise QuotaHttpError("login_failed", msg)

    uid_num = data_obj.get("id")
    uid_str = str(int(uid_num)) if isinstance(uid_num, (int, float)) and not isinstance(uid_num, bool) and uid_num > 0 else ""

    safe_uid_header = _safe_user_id_header(user_id_header)
    tok_headers: dict[str, str] = {}
    if uid_str:
        tok_headers[safe_uid_header] = uid_str

    # Prefer reading existing token from /api/user/self if exposed; otherwise call /api/user/token.
    token = ""
    regenerated = False
    self_status, _h, self_data, _p = await http_request_json(
        "GET",
        f"{root}/api/user/self",
        headers=tok_headers,
        allow_http=allow_http,
        proxy_url=proxy_url,
        timeout_seconds=timeout_seconds,
        secrets=secrets,
        session_factory=session_factory,
        cookie_jar=jar,
    )
    if self_status == 200 and isinstance(self_data, dict) and self_data.get("success") is True:
        sd = self_data.get("data")
        if isinstance(sd, dict):
            if not uid_str and isinstance(sd.get("id"), int) and sd["id"] > 0:
                uid_str = str(sd["id"])
                tok_headers[safe_uid_header] = uid_str
            existing_tok = str(sd.get("access_token") or "").strip()
            if existing_tok:
                token = existing_tok

    if not token:
        t_status, _th, tok_data, t_preview = await http_request_json(
            "GET",
            f"{root}/api/user/token",
            headers=tok_headers,
            allow_http=allow_http,
            proxy_url=proxy_url,
            timeout_seconds=timeout_seconds,
            secrets=secrets,
            session_factory=session_factory,
            cookie_jar=jar,
        )
        if t_status < 200 or t_status >= 300 or not isinstance(tok_data, dict):
            raise QuotaHttpError("token_exchange_failed", f"换取访问令牌失败 (HTTP {t_status})：{t_preview[:100]}")
        if tok_data.get("success") is not True or not str(tok_data.get("data") or "").strip():
            msg = redact_quota_text(str(tok_data.get("message") or "").strip(), secrets) or "站点未返回访问令牌"
            raise QuotaHttpError("token_exchange_failed", msg)
        token = str(tok_data["data"]).strip()
        regenerated = True

    return {
        "access_token": token,
        "user_id": uid_str,
        "regenerated": regenerated,
    }


def _common_newapi_advanced_fields() -> tuple[FieldSpec, ...]:
    return (
        FieldSpec(
            name="display_type",
            label="底层币种类型覆写",
            kind="select",
            group="advanced",
            default="",
            options=(("", "自动从站点读取"), ("CNY", "人民币 (CNY)"), ("USD", "美元 (USD)"), ("CREDIT", "站内自定义单位 (CREDIT)"), ("TOKENS", "原始 Token")),
            hint="正常站点请留空自动读取；强制覆盖币种类型会关闭自动汇率识别。",
        ),
        FieldSpec(
            name="quota_per_unit",
            label="底层额度除数（quota_per_unit）",
            kind="number",
            group="advanced",
            placeholder="留空自动读取（常见 500000）",
            hint="仅当站点 /api/status 返回的除数异常时手动覆写，正常留空即可。",
        ),
    )


class _BaseNewApiAdapter(QuotaAdapter):
    """Shared implementation for standard NewAPI/OneAPI and derivative User-ID stations."""

    requires_user_id: bool = False

    async def probe(self, spec: QuotaStationSpec, ctx: AdapterProbeContext) -> QuotaSnapshot:
        started = time.monotonic()
        checked_at = ctx.now_iso()
        root = normalize_station_root(ctx.base_url)
        if not root:
            return QuotaSnapshot(
                station_id=spec.id,
                ok=False,
                error="未配置站点地址",
                error_code="invalid_url",
                repair_hint="请填写站点根地址（例如 https://api.example.com）。",
                checked_at=checked_at,
                latency_ms=ctx.elapsed_ms(started),
            )

        # Step 1: Public /api/status (populates currency, divisor, multiplier, logo even before auth!)
        site_status_found: dict[str, Any] | None = None
        published_logo = ""
        active_root = root

        for candidate_root in _known_alias_roots(root):
            site_status = await fetch_newapi_status(
                candidate_root,
                allow_http=ctx.allow_http,
                proxy_url=ctx.proxy_url,
                timeout_seconds=min(ctx.timeout_seconds, 6.0),
                session_factory=ctx.session_factory,
            )
            if site_status is not None:
                active_root = candidate_root
                site_status_found = site_status
                published_logo = str(site_status.get("logo") or "")
                break

        params = resolve_newapi_display_params(
            site_status_found,
            override_display_type=ctx.display_type,
            override_per_unit=ctx.quota_per_unit,
        )
        display_type = params.display_type
        per_unit = params.per_unit
        display_multiplier = params.display_multiplier
        symbol = params.symbol

        server_address = str((site_status_found or {}).get("server_address") or "").strip()
        logo_extra_roots = [r for r in (server_address, *_known_alias_roots(active_root)) if r]

        logo_version, logo_error = "", ""
        if ctx.logo_cache is not None:
            logo_version, logo_error = await ctx.logo_cache.refresh(
                spec.id,
                active_root,
                published_logo,
                extra_roots=logo_extra_roots,
                allow_http=ctx.allow_http,
                proxy_url=ctx.proxy_url,
                session_factory=ctx.session_factory,
            )

        token = ctx.auth_token.strip()
        user_id = ctx.user_id.strip()
        user_id_header = ctx.user_id_header.strip() or "New-Api-User"

        if not token:
            return QuotaSnapshot(
                station_id=spec.id,
                ok=False,
                error="尚未填写用户系统访问令牌",
                error_code="missing_credentials",
                repair_hint="请在站点「个人设置 → 系统访问令牌」复制令牌（不是 sk- 渠道密钥）。",
                display_type=display_type,
                symbol=symbol,
                quota_per_unit=per_unit,
                checked_at=checked_at,
                latency_ms=ctx.elapsed_ms(started),
                logo_version=logo_version,
                logo_error=logo_error,
            )
        if self.requires_user_id and not user_id:
            return QuotaSnapshot(
                station_id=spec.id,
                ok=False,
                error=f"该站类型需要填写用户 ID（{user_id_header}）",
                error_code="requires_user_id",
                repair_hint=f"请在站点个人中心查看数字 UID 并填入「用户 ID」栏。",
                detected_header=user_id_header,
                display_type=display_type,
                symbol=symbol,
                quota_per_unit=per_unit,
                checked_at=checked_at,
                latency_ms=ctx.elapsed_ms(started),
                logo_version=logo_version,
                logo_error=logo_error,
            )

        # Step 2: Run /api/user/self and /api/log/self concurrently & independently.
        req_headers = {"Authorization": f"Bearer {token}"}
        if user_id:
            req_headers[user_id_header] = user_id

        async def _probe_balance():
            last_error: tuple[str, str, str, str] | None = None
            for candidate_root in _known_alias_roots(active_root):
                try:
                    status, _hdrs, payload, preview = await http_request_json(
                        "GET",
                        f"{candidate_root}/api/user/self",
                        headers=req_headers,
                        allow_http=ctx.allow_http,
                        proxy_url=ctx.proxy_url,
                        timeout_seconds=ctx.timeout_seconds,
                        secrets=(token,),
                        session_factory=ctx.session_factory,
                    )
                except QuotaHttpError as exc:
                    last_error = (exc.code, str(exc), "请检查站点连通性、HTTPS 证书或代理配置。", "")
                    continue

                if status < 200 or status >= 300:
                    msg = ""
                    if isinstance(payload, dict):
                        msg = str(payload.get("message") or payload.get("error") or "")
                    last_error = _classify_newapi_auth_error(status, msg, preview)
                    if last_error[0] in ("requires_user_id", "sk_key_rejected", "auth_failed"):
                        return None, last_error
                    continue

                if not isinstance(payload, dict):
                    last_error = ("invalid_response", "余额接口未返回合法 JSON", "请确认站点地址是否为中转站根地址。", "")
                    continue

                if payload.get("success") is not True:
                    msg = str(payload.get("message") or "")
                    last_error = _classify_newapi_auth_error(status, msg, preview)
                    return None, last_error

                data = payload.get("data")
                if not isinstance(data, dict):
                    last_error = ("invalid_response", "余额响应缺少 data 字段", "站点返回格式异常，可尝试切换为自定义脚本。", "")
                    continue
                return data, None

            return None, last_error or ("network_error", "无法连接中转站余额接口", "请检查网络或代理设置。", "")

        balance_task = asyncio.create_task(_probe_balance())
        log_task = asyncio.create_task(
            _fetch_last_consumption(
                active_root,
                token=token,
                user_id=user_id,
                user_id_header=user_id_header,
                per_unit=per_unit,
                display_type=display_type,
                display_multiplier=display_multiplier,
                allow_http=ctx.allow_http,
                proxy_url=ctx.proxy_url,
                timeout_seconds=ctx.timeout_seconds,
                session_factory=ctx.session_factory,
            )
        )
        sub_task = asyncio.create_task(
            fetch_newapi_subscriptions_detailed(
                active_root,
                token=token,
                user_id=user_id,
                user_id_header=user_id_header,
                allow_http=ctx.allow_http,
                proxy_url=ctx.proxy_url,
                timeout_seconds=ctx.timeout_seconds,
                session_factory=ctx.session_factory,
            )
        )

        async def _noop_topup() -> dict[str, Any] | None:
            return None

        topup_task = asyncio.create_task(
            fetch_newapi_topup_info(
                active_root,
                token=token,
                user_id=user_id,
                user_id_header=user_id_header,
                allow_http=ctx.allow_http,
                proxy_url=ctx.proxy_url,
                timeout_seconds=min(ctx.timeout_seconds, 5.0),
                session_factory=ctx.session_factory,
            )
            if display_type == "CREDIT"
            else _noop_topup()
        )
        (
            (user_data, bal_err),
            (last_at, last_model, last_cost, last_raw_quota, last_err),
            sub_res,
            topup_info,
        ) = await asyncio.gather(
            balance_task,
            log_task,
            sub_task,
            topup_task,
        )

        if bal_err is not None or user_data is None:
            err_code, err_msg, repair_hint, detected_header = bal_err or (
                "invalid_response",
                "余额读取失败",
                "",
                "",
            )
            return QuotaSnapshot(
                station_id=spec.id,
                ok=False,
                error=err_msg,
                error_code=err_code,
                repair_hint=repair_hint,
                detected_header=detected_header,
                display_type=display_type,
                symbol=symbol,
                quota_per_unit=per_unit,
                server_address=server_address,
                checked_at=checked_at,
                latency_ms=ctx.elapsed_ms(started),
                last_used_at=last_at,
                last_used_model=last_model,
                last_used_cost=last_cost,
                last_used_error=last_err,
                logo_version=logo_version,
                logo_error=logo_error,
            )

        quota_raw = safe_number(user_data.get("quota"))
        used_raw = safe_number(user_data.get("used_quota"))
        if quota_raw is None:
            return QuotaSnapshot(
                station_id=spec.id,
                ok=False,
                error="站点返回缺少 quota 数值",
                error_code="invalid_response",
                repair_hint="该站点响应字段与标准 NewAPI 不同，可切换「自定义脚本」模式提取。",
                display_type=display_type,
                symbol=symbol,
                quota_per_unit=per_unit,
                server_address=server_address,
                checked_at=checked_at,
                latency_ms=ctx.elapsed_ms(started),
                last_used_at=last_at,
                last_used_model=last_model,
                last_used_cost=last_cost,
                last_used_error=last_err,
                logo_version=logo_version,
                logo_error=logo_error,
            )

        remaining = convert_newapi_quota(
            quota_raw,
            per_unit=per_unit,
            display_type=display_type,
            display_multiplier=display_multiplier,
        )
        assert remaining is not None
        used = convert_newapi_quota(
            used_raw,
            per_unit=per_unit,
            display_type=display_type,
            display_multiplier=display_multiplier,
        )
        # NewAPI account balance is a rechargeable pay-as-you-go wallet:
        # `used_quota` is lifetime cumulative spend, NOT a fixed quota ceiling.
        total = None

        inferred_fiat_cur, site_recharge_price, effective_fiat_pbu = infer_newapi_fiat_conversion(
            params,
            site_status_found,
            topup_info,
            override_fiat_currency=ctx.fiat_currency or spec.fiat_currency,
            override_fiat_per_base_unit=(
                ctx.fiat_per_base_unit if ctx.fiat_per_base_unit is not None else spec.fiat_per_base_unit
            ),
        )

        fiat_remaining: float | None = None
        fiat_used: float | None = None
        fiat_total: float | None = None
        fiat_last_cost: float | None = None
        if display_type in ("CNY", "USD"):
            fiat_remaining = remaining
            fiat_used = used
            fiat_last_cost = last_cost
        elif (
            display_type == "CREDIT"
            and inferred_fiat_cur in ("CNY", "USD")
            and effective_fiat_pbu is not None
            and effective_fiat_pbu > 0
            and per_unit > 0
        ):
            fiat_remaining = max(0.0, (quota_raw / per_unit) * effective_fiat_pbu)
            fiat_used = max(0.0, (used_raw / per_unit) * effective_fiat_pbu) if used_raw is not None else None
            fiat_last_cost = (
                max(0.0, (last_raw_quota / per_unit) * effective_fiat_pbu) if last_raw_quota is not None else None
            )

        now_dt = ctx.now()
        if now_dt.tzinfo is None:
            now_dt = now_dt.replace(tzinfo=timezone.utc)
        now_ts = now_dt.timestamp()
        raw_subs = list(sub_res.items)
        subscriptions_stale = sub_res.status == "transient_error"
        subscriptions_error = sub_res.error if subscriptions_stale else ""
        plan_titles: dict[str, str] = {}
        if raw_subs and _subscription_needs_plan_catalog(raw_subs, now_ts=now_ts):
            plan_titles = await fetch_newapi_subscription_plans(
                active_root,
                token=token,
                user_id=user_id,
                user_id_header=user_id_header,
                allow_http=ctx.allow_http,
                proxy_url=ctx.proxy_url,
                timeout_seconds=min(ctx.timeout_seconds, 6.0),
                session_factory=ctx.session_factory,
            )
        subscriptions = _normalize_subscriptions(
            raw_subs,
            now_ts=now_ts,
            per_unit=per_unit,
            display_type=display_type,
            display_multiplier=display_multiplier,
            effective_fiat_pbu=effective_fiat_pbu,
            symbol=symbol,
            inferred_fiat_currency=inferred_fiat_cur,
            plan_titles=plan_titles,
        )

        account_name = str(user_data.get("display_name") or user_data.get("username") or "").strip()
        group_name = str(user_data.get("group") or "").strip()
        extra = _format_newapi_custom_extra(
            params,
            quota_raw,
            inferred_fiat_currency=inferred_fiat_cur,
            effective_fiat_pbu=effective_fiat_pbu,
        )

        return QuotaSnapshot(
            station_id=spec.id,
            ok=True,
            remaining=round(remaining, 6),
            used=round(used, 6) if used is not None else None,
            total=total,
            quota_model="wallet",
            display_type=display_type,
            symbol=symbol,
            quota_per_unit=per_unit,
            custom_exchange_rate=params.custom_rate if display_type == "CREDIT" else None,
            site_recharge_price=site_recharge_price,
            inferred_fiat_currency=inferred_fiat_cur,
            fiat_remaining=round(fiat_remaining, 6) if fiat_remaining is not None else None,
            fiat_used=round(fiat_used, 6) if fiat_used is not None else None,
            fiat_total=fiat_total,
            fiat_last_used_cost=round(fiat_last_cost, 6) if fiat_last_cost is not None else None,
            subscriptions=subscriptions,
            subscriptions_stale=subscriptions_stale,
            subscriptions_error=subscriptions_error,
            server_address=server_address,
            account_name=account_name,
            group_name=group_name,
            extra=extra,
            checked_at=checked_at,
            latency_ms=ctx.elapsed_ms(started),
            last_used_at=last_at,
            last_used_model=last_model,
            last_used_cost=round(last_cost, 6) if last_cost is not None else None,
            last_used_error=last_err,
            logo_version=logo_version,
            logo_error=logo_error,
        )


class NewApiAdapter(_BaseNewApiAdapter):
    requires_user_id = False

    @property
    def descriptor(self) -> AdapterDescriptor:
        return AdapterDescriptor(
            id="newapi",
            name="New API / One API 标准中转站",
            short_name="NewAPI / OneAPI",
            category="relay",
            summary="支持 One API、New API、One Hub、Done Hub、VoAPI 等标准中转站，自动读取币种、换算比例、头像与最近消费。",
            auth_guide="请登录站点 → 个人设置 → 复制「系统访问令牌（Access Token）」。注意：不要填模型调用用的 sk- 密钥，也不要频繁访问 /api/user/token 以免重置旧令牌。",
            capabilities=AdapterCapabilities(
                supports_provider_reuse=False,
                supports_last_usage=True,
                supports_logo=True,
                supports_group_plan=True,
                supports_one_time_login=True,
                supports_custom_divisor=True,
            ),
            fields=(
                FieldSpec(
                    name="auth_token",
                    label="系统访问令牌（Access Token）",
                    kind="password",
                    required=True,
                    group="primary",
                    placeholder="填写个人设置里的系统访问令牌（不是 sk- 密钥）",
                    hint="保存后留空表示保持原有令牌；也可点下方「账号密码一次性获取」自动换取（不保存密码）。",
                ),
                FieldSpec(
                    name="user_id",
                    label="用户 ID（可选）",
                    kind="text",
                    required=False,
                    group="advanced",
                    placeholder="如站点报错缺少 New-Api-User 再填写",
                    hint="纯数字 UID；标准站通常可留空。",
                ),
                *_common_newapi_advanced_fields(),
            ),
            default_user_id_header="New-Api-User",
            default_quota_per_unit=DEFAULT_NEWAPI_PER_UNIT,
            order=10,
        )


class NewApiUserIdAdapter(_BaseNewApiAdapter):
    requires_user_id = True

    @property
    def descriptor(self) -> AdapterDescriptor:
        return AdapterDescriptor(
            id="newapi_user_id",
            name="New API 衍生站（需用户 ID / 神人站 / Veloera / RixAPI）",
            short_name="NewAPI 衍生站",
            category="relay",
            summary="适配要求携带 New-Api-User / Rix-Api-User / Veloera-User 请求头的中转站（俗称神人站或新版衍生站）。",
            auth_guide="登录站点个人中心查看纯数字「用户 ID」，并复制「系统访问令牌（Access Token / nap_）」。如未开启 2FA，也可用一次性登录自动获取令牌和用户 ID。",
            capabilities=AdapterCapabilities(
                supports_provider_reuse=False,
                supports_last_usage=True,
                supports_logo=True,
                supports_group_plan=True,
                supports_one_time_login=True,
                supports_custom_divisor=True,
            ),
            fields=(
                FieldSpec(
                    name="auth_token",
                    label="系统访问令牌（Access Token）",
                    kind="password",
                    required=True,
                    group="primary",
                    placeholder="填写系统访问令牌（如 nap_ 开头，非 sk- 密钥）",
                    hint="留空保留已保存令牌；支持下方一次性登录换取（密码绝不落盘）。",
                ),
                FieldSpec(
                    name="user_id",
                    label="站点用户 ID（必填）",
                    kind="text",
                    required=True,
                    group="primary",
                    placeholder="例如 12345（站点个人中心数字 UID）",
                    hint="随令牌一起通过下方请求头发送，缺失会报 New-Api-User header not provided。",
                ),
                FieldSpec(
                    name="user_id_header",
                    label="用户 ID 请求头名称",
                    kind="select",
                    required=False,
                    group="advanced",
                    default="New-Api-User",
                    options=(
                        ("New-Api-User", "New-Api-User（新版 NewAPI / 神人站）"),
                        ("Rix-Api-User", "Rix-Api-User（RixAPI）"),
                        ("Veloera-User", "Veloera-User（Veloera）"),
                    ),
                    hint="通常自动识别，绝大多数衍生站为 New-Api-User。",
                ),
                *_common_newapi_advanced_fields(),
            ),
            default_user_id_header="New-Api-User",
            default_quota_per_unit=DEFAULT_NEWAPI_PER_UNIT,
            order=15,
        )
