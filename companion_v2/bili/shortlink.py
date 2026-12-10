"""B 站短链展开：把 b23.tv 那一类分享链接还原成带 BV 号的地址。

短链里看不到视频号，必须跟着重定向走一遍。走法有硬约束：**逐跳校验**——
每拿到一个 ``Location`` 先验目标主机，合格才发下一次请求，全程
``allow_redirects=False``。

让 HTTP 客户端自己跟重定向等于把「跳到哪」交给对方决定：``b23.tv.evil.com``、
``http://127.0.0.1:8080/b23.tv/x``、``https://user:pass@b23.tv`` 这几种都能借
一次 302 把请求引到内网、或把请求头带到别人家里。所以这里只认三个主机
（短链服务本身与 bilibili.com 的各级子域），拒绝带用户名密码与非常规端口，
最多 5 跳、单跳 5 秒，独立 session、不带任何 Cookie。
"""

from __future__ import annotations

import re
from typing import Awaitable, Callable
from urllib.parse import urljoin, urlsplit

ALLOWED_HOSTS = frozenset({"b23.tv", "bili2233.cn", "bilibili.com"})
BASE_HOST = "bilibili.com"
"""bilibili.com 的任意子域都算自家；其余主机必须精确匹配。"""

MAX_HOPS = 5
TIMEOUT_SECONDS = 5.0
ALLOWED_PORTS = frozenset({None, 80, 443})
USER_AGENT = "Mozilla/5.0 (compatible; CompanionV2 shortlink resolver)"

VIDEO_PATH = re.compile(r"/video/(BV[0-9A-Za-z]{10}|av\d+)", re.IGNORECASE)

Fetch = Callable[[str], Awaitable[tuple[int, str]]]


def split_url(url: str):
    """拆成 (scheme, host, port)；拆不出形状就返回 None。"""
    try:
        parts = urlsplit(str(url or "").strip())
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https"):
        return None
    # netloc 里有 '@' 就是带用户名密码的写法，一律不认。
    if "@" in parts.netloc:
        return None
    host = (parts.hostname or "").lower()
    if not host:
        return None
    try:
        port = parts.port
    except ValueError:  # 端口不是数字
        return None
    return parts.scheme.lower(), host, port


def host_allowed(host: str) -> bool:
    host = str(host or "").lower().rstrip(".")
    if not host:
        return False
    if host in ALLOWED_HOSTS:
        return True
    return host.endswith("." + BASE_HOST)


def allowed_url(url: str) -> bool:
    """这个地址能不能请求：协议、主机、端口、userinfo 四项全过才行。"""
    parts = split_url(url)
    if parts is None:
        return False
    _, host, port = parts
    return port in ALLOWED_PORTS and host_allowed(host)


def video_id(url: str) -> str:
    """从地址里取视频号；不是视频页就返回空串。"""
    try:
        path = urlsplit(str(url or "").strip()).path
    except ValueError:
        return ""
    found = VIDEO_PATH.search(path or "")
    return found.group(1) if found else ""


async def _fetch(url: str) -> tuple[int, str]:
    """发一次不跟随重定向的 GET，只回状态码与 Location。"""
    import aiohttp

    timeout = aiohttp.ClientTimeout(total=TIMEOUT_SECONDS)
    headers = {"User-Agent": USER_AGENT}
    # 不信任环境代理：这一路的跳转已经逐跳校验，若再让系统代理代跑，
    # 校验的是 URL、真正请求的却是代理，信任边界就模糊了。
    async with aiohttp.ClientSession(timeout=timeout, trust_env=False) as session:
        async with session.get(url, allow_redirects=False, headers=headers) as response:
            return response.status, response.headers.get("Location", "")


async def expand_short_link(url: str, *, fetch: Fetch | None = None,
                            max_hops: int = MAX_HOPS) -> str:
    """把一条短链还原成视频号；还原不出来返回空串。

    还原失败不是错误：链接坏了、跳去了不认识的地方、跳太多层，都只是一条
    看不见的链接，调用方当没看见即可。
    """
    current = str(url or "").strip()
    if not allowed_url(current):
        return ""
    hop = fetch or _fetch
    for _ in range(max(1, max_hops)):
        found = video_id(current)
        if found:
            return found
        try:
            _, location = await hop(current)
        except Exception:  # noqa: BLE001 - 网络问题按「看不见」处理
            return ""
        if not location:
            return ""
        target = urljoin(current, location)
        if not allowed_url(target):
            return ""
        current = target
    return video_id(current)
