"""B 站扫码登录：面板上那两个管理动作。

协议那半边已经随包了（坐标在 ``source/core/bilibili.py`` 的 ``_qr_login_generate``
与 ``_qr_login_poll``），宿主侧缺的是三件小事：把二维码变成看得见的东西、把轮询
结果写回配置、以及把「现在登没登录」讲清楚。

**不做成 native action**：扫码必须由人来点，模型既拿不到图片，也不该拿到登录票据。
这条只走设置面板那条人来点的通道，和其他扩展的管理动作同一个形状。

登录票据不落在响应里：``login_start`` 只把 ``qrcode_key`` 留在服务对象上，
``login_poll`` 自己去取。前端拿不到那份 key，就没法重放一次过期的登录。
"""

from __future__ import annotations

import asyncio
import base64
import io
import time
from typing import Any

from companion_v2.execution.models import TaskError

LOGIN_ACTIONS = ("login_start", "login_poll", "bili_login_start", "bili_login_poll")
"""扫码登录的动作。前端发的是带能力前缀的 bili_login_*，后端内部按本名分支。"""


def _normalize_login_action(name: str) -> str:
    return {"bili_login_start": "login_start", "bili_login_poll": "login_poll"}.get(
        name, name)


MANAGED_ACTIONS = LOGIN_ACTIONS + ("environment_install",)
"""宿主受理的全部管理动作。补装工具也走这里——它和登录一样是「人点一下才做」的事。"""
LOGIN_TTL_SECONDS = 180
"""二维码有效期。B 站那边约三分钟失效，这里按同一量级作废，免得面板对着一个
死了的码一直轮询，还以为在等确认。"""

# 轮询状态码 → 给用户看的话。0 成功、86038 过期、86090 已扫码待确认、86101 未扫码。
_STATUS_TEXT = {
    0: "登录成功",
    86038: "二维码已过期，请重新生成",
    86090: "已扫码，请在手机上确认",
    86101: "等待扫码",
}

# 登录成功后要落盘的键：B 站返回的字段名 → 配置里的键名。
_COOKIE_KEYS = {
    "SESSDATA": "sessdata",
    "bili_jct": "bili_jct",
    "DedeUserID": "dede_user_id",
    "REFRESH_TOKEN": "refresh_token",
}


def _qr_data_uri(content: str) -> str:
    """把登录地址编码成本地 PNG 二维码，不经过第三方服务。

    前端只认 png/jpeg/webp 的 data URI；缺 ``qrcode`` 就返回空串，让面板退回
    显示链接。二维码内容是一次性登录票据，不进日志。
    """
    if not content:
        return ""
    try:
        import qrcode

        image = qrcode.make(content)
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
        return "data:image/png;base64," + encoded
    except Exception:  # noqa: BLE001 - 缺依赖或编码失败都只是「没有图」
        return ""


def _pending(service: Any) -> dict | None:
    """还没过期的待确认登录；没有或不新鲜就返回 None。"""
    value = getattr(service, "_bili_login", None)
    if not isinstance(value, dict):
        return None
    try:
        started = float(value.get("at") or 0.0)
    except (TypeError, ValueError):
        return None
    if time.monotonic() - started > LOGIN_TTL_SECONDS:
        return None
    return value


def snapshot(service: Any) -> dict[str, Any]:
    """面板要的状态：登没登录、能不能自动续期、以及待确认的那次登录。"""
    config = getattr(service, "config", None) or {}
    session = str(config.get("sessdata", "") or "").strip()
    refresh = str(config.get("refresh_token", "") or "").strip()
    mid = str(config.get("dede_user_id", "") or "").strip()
    return {
        "logged_in": bool(session),
        "self_mid": mid,
        # 没有 refresh_token 就只能等凭据过期后重新扫码——这不该让人猜。
        "can_refresh": bool(session and refresh),
        "pending": _pending(service) is not None,
    }


def _store(service: Any, cookies: dict) -> dict[str, str]:
    """把登录结果写回配置。返回真正写进去的那几个键。"""
    config = getattr(service, "config", None)
    if config is None:
        raise TaskError("bili_login_unwritable", "这个能力还没有可写的配置")
    written: dict[str, str] = {}
    for source, target in _COOKIE_KEYS.items():
        value = str(cookies.get(source) or "").strip()
        if not value:
            continue
        config[target] = value
        written[target] = value
    if "sessdata" not in written:
        raise TaskError("bili_login_incomplete", "B 站没有返回登录态，请重新扫码")
    save = getattr(config, "save_config", None)
    if callable(save):
        save()
    # 立刻按新凭据挂上续期；没有 refresh_token 时那一步自己会跳过。
    starter = getattr(service, "start_cookie_maintenance", None)
    if callable(starter):
        starter()
    return written


async def _install_command(host: Any, payload: dict) -> dict[str, Any]:
    """补装一个外部命令。

    只接 ``yt-dlp``：它是纯 Python 包，``pip install`` 不会和系统包管理器打架。
    ffmpeg / ffprobe 是系统级依赖，插件代装等于偷偷改用户的系统环境——那份决定
    留给用户自己做，界面只负责把「缺了会怎样」和「去哪装」说清楚。
    """
    tool = str((payload or {}).get("tool") or "").strip()
    if tool != "yt-dlp":
        raise TaskError("bili_tool_not_installable",
                        "只能由插件补装 yt-dlp；ffmpeg 与 ffprobe 请用系统包管理器装进 PATH")
    await host._ensure_external_tools()
    status = await asyncio.to_thread(host._get_environment_status)
    commands = dict(status.get("external_commands") or {})
    return {"tool": tool,
            "ready": commands.get(tool) is True,
            "commands": commands,
            "missing": [name for name, ok in commands.items() if not ok]}


async def action(service: Any, name: str, payload: dict, current) -> dict[str, Any]:
    """执行一个管理动作。``current`` 是宿主给的「还是同一个运行实例」检查。"""
    if name not in MANAGED_ACTIONS:
        raise ValueError("unsupported native bili action")
    # 前端发的是带能力前缀的名字；后端内部只按动作本名分支。
    name = _normalize_login_action(name)
    current()
    host = service.ensure_host()
    if name == "environment_install":
        return await _install_command(host, payload)
    if name == "login_start":
        url, key = await host._qr_login_generate()
        if not url or not key:
            raise TaskError("bili_login_unavailable", "没能向 B 站要到登录二维码，稍后再试")
        service._bili_login = {"key": key, "at": time.monotonic()}
        return {"status": 86101, "message": "用手机 B 站扫这个码，扫完点「检查登录」",
                "url": url, "qr": _qr_data_uri(url), "expires_in": LOGIN_TTL_SECONDS}
    pending = _pending(service)
    if pending is None:
        raise TaskError("bili_login_not_started", "二维码已过期，请重新生成")
    code, message, cookies = await host._qr_login_poll(pending["key"])
    if code == 0 and isinstance(cookies, dict) and cookies:
        _store(service, cookies)
        service._bili_login = None
        return {"status": 0, "message": "登录成功", "qr": "", **snapshot(service)}
    if code == 86038:
        service._bili_login = None
    return {"status": code, "message": str(message or _STATUS_TEXT.get(code, "等待扫码")),
            "qr": "", **snapshot(service)}
