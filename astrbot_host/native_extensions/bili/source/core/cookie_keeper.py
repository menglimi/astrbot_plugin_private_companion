"""登录态守卫：写操作频率闸门 + 风控熔断 + 定时续期节流。

三件事过去都没有：

1. **SESSDATA 静默过期**：只靠人想起才刷，过期后表现为「什么视频都拿不到」，
   而插件会把它记成「未取得可用字幕」这类**内容断点**，排查方向整个跑偏；
2. **写操作没有按类别的频次上限**：评论/回复/动态/点赞各自能发多少没有闸门，
   撞到 -352/-412 才知道；
3. **撞了风控没有冷却窗口**：下一轮立刻继续撞，风控越撞越严。

这里只放纯逻辑与轻封装，不碰网络细节——写入点各自决定何时 `record` / `trip`。
"""

# 每天各类写操作的默认上限。刻意宽松：只在明显异常（比如循环里连发）时拦住。
DEFAULT_LIMITS = {
    "comment": 10,
    "reply": 30,
    "dynamic": 3,
    "like": 50,
}

WINDOW_SECONDS = 86400
DEFAULT_COOLDOWN_SECONDS = 3600

_KIND_NAMES = {
    "comment": "发评论",
    "reply": "回复",
    "dynamic": "发动态",
    "like": "点赞投币",
}


class WriteGuard:
    """写操作限额 + 风控熔断的纯状态机（不依赖插件、可单测）。"""

    def __init__(self, limits=None, cooldown_seconds=DEFAULT_COOLDOWN_SECONDS, window_seconds=WINDOW_SECONDS):
        self.limits = dict(DEFAULT_LIMITS)
        if limits:
            for key, value in limits.items():
                try:
                    self.limits[str(key)] = max(0, int(value))
                except (TypeError, ValueError):
                    continue
        self.cooldown_seconds = max(0, int(cooldown_seconds))
        self.window_seconds = max(60, int(window_seconds))
        self._counts = {}
        self._cooling_until = 0.0

    # ── 熔断 ──
    def cooling_remaining(self, now=None):
        """还要冷却多少秒；0 表示没在冷却。"""
        now = float(now if now is not None else __import__("time").time())
        return max(0, int(self._cooling_until - now))

    def trip(self, now=None, seconds=None):
        """撞上风控：进入冷却窗口，返回冷却秒数。"""
        import time

        now = float(now if now is not None else time.time())
        span = self.cooldown_seconds if seconds is None else max(0, int(seconds))
        self._cooling_until = max(self._cooling_until, now + span)
        return span

    # ── 限额 ──
    def _prune(self, now):
        for kind, stamps in list(self._counts.items()):
            kept = [ts for ts in stamps if now - ts < self.window_seconds]
            if kept:
                self._counts[kind] = kept
            else:
                self._counts.pop(kind, None)

    def used(self, kind, now=None):
        import time

        now = float(now if now is not None else time.time())
        self._prune(now)
        return len(self._counts.get(str(kind), []))

    def allowed(self, kind, now=None):
        """返回 ``(是否放行, 面向用户的一句话原因)``。"""
        kind = str(kind or "")
        remain = self.cooling_remaining(now)
        if remain > 0:
            minutes = max(1, remain // 60)
            return False, f"刚被B站限流，先停 {minutes} 分钟再说"
        limit = self.limits.get(kind, 0)
        if limit and self.used(kind, now) >= limit:
            name = _KIND_NAMES.get(kind, kind)
            return False, f"今天{name}已经 {limit} 次了，先停一会儿"
        return True, ""

    def record(self, kind, now=None):
        import time

        now = float(now if now is not None else time.time())
        self._counts.setdefault(str(kind or ""), []).append(now)

    def reset(self):
        self._counts.clear()
        self._cooling_until = 0.0


class CookieKeeper:
    """续期节流 + 失败告警。

    原先失败只 ``logger.warning``——而本模块 docstring 的第一条就是「SESSDATA 静默
    过期会被记成内容断点，排查方向整个跑偏」。诊断结论一直是对的，通知那半没做（P2）。
    """

    ALERT_AT_STREAKS = (1, 2, 5, 10, 20, 50)
    """连续失败到第几次时告警：1 次立刻响，之后 2/5/10/20/50 次各响一次。

    跨档才响，同一档里重复失败不再刷屏；连续失败说明这不是抖动，而是真坏了。
    """

    def __init__(self, plugin):
        self.plugin = plugin
        self._fail_streak = 0
        self._alerted_tier = -1

    def _alert_umo(self):
        """告警往哪发：优先专用键，退到恶意告警与主人会话。"""
        for key in ("COOKIE_ALERT_QQ_UMO", "ABUSE_ALERT_QQ_UMO", "OWNER_QQ_UMO"):
            value = str(self.plugin.config.get(key, "") or "").strip()
            if value:
                return value
        return ""

    async def _notify(self, text):
        """私聊管理员一句话。发不出去就只记日志，绝不影响续期主流程。"""
        from .safe_logger import logger

        umo = self._alert_umo()
        if not umo:
            logger.debug("[BiliBot] 登录态告警没有可用的 UMO，跳过发送")
            return False
        try:
            from astrbot.api.event import MessageChain

            await self.plugin.context.send_message(umo, MessageChain().message(text))
            return True
        except Exception as exc:
            logger.debug(f"[BiliBot] 登录态告警发送失败: {exc}")
            return False

    def _alert_tier(self, streak):
        """连续失败次数落在梯子的第几档；没到第一档返回 -1。"""
        tier = -1
        for index, threshold in enumerate(self.ALERT_AT_STREAKS):
            if int(streak) >= threshold:
                tier = index
        return tier

    async def _report_failure(self, detail):
        """失败：先记日志，跨档才私聊；同一档里重复失败不再刷。"""
        from .safe_logger import logger
        from .video_diagnostics import safe_detail

        self._fail_streak += 1
        tier = self._alert_tier(self._fail_streak)
        if tier <= self._alerted_tier:
            return
        self._alerted_tier = tier
        reason = safe_detail(detail, self.plugin.config, 120)
        text = (
            f"B站登录态刷新失败了（连续 {self._fail_streak} 次）。"
            f"现在看视频可能拿不到字幕或画面，日志里会显示成内容类问题。原因：{reason}"
        )
        if await self._notify(text):
            logger.info(f"[BiliBot] 🔑 已私聊管理员：登录态连续失败 {self._fail_streak} 次")

    async def _report_success(self, detail):
        """成功：之前失败过就补一句「已恢复」，让管理员知道不用管了。"""
        from .safe_logger import logger

        if self._fail_streak <= 0:
            return
        streak = self._fail_streak
        self._fail_streak = 0
        self._alerted_tier = -1
        if await self._notify(f"B站登录态已恢复（之前连续失败 {streak} 次），可以不用管了。"):
            logger.info(f"[BiliBot] 🔑 已私聊管理员：登录态恢复（此前 {streak} 次失败）")


    def _min_hours(self):
        try:
            return max(1, int(self.plugin.config.get("COOKIE_REFRESH_MIN_HOURS", 6) or 6))
        except (TypeError, ValueError):
            return 6

    def due(self, now=None):
        """距上次检查是否已经够久。"""
        import time

        now = float(now if now is not None else time.time())
        last = float(getattr(self.plugin, "_last_cookie_refresh_at", 0.0) or 0.0)
        return last <= 0 or (now - last) >= self._min_hours() * 3600

    async def maybe_refresh(self, force=False):
        """节流后调用既有的 ``refresh_cookie``；任何失败都只记日志。"""
        import time

        from .safe_logger import logger

        if not force and not self.due():
            return False, "还没到检查时间"
        refresh = getattr(self.plugin, "refresh_cookie", None)
        if not callable(refresh):
            return False, "没有可用的续期实现"
        try:
            ok, msg = await refresh()
        except Exception as exc:  # 续期失败不能影响主流程
            logger.warning(f"[BiliBot] 🔑 登录态续期异常：{exc}")
            self.plugin._last_cookie_refresh_at = time.time()
            await self._report_failure(exc)
            return False, str(exc)
        self.plugin._last_cookie_refresh_at = time.time()
        if ok:
            logger.info(f"[BiliBot] 🔑 登录态检查完成：{msg}")
            await self._report_success(msg)
        else:
            logger.warning(f"[BiliBot] 🔑 登录态需要处理：{msg}")
            await self._report_failure(msg)

        return ok, msg


# 读接口按 endpoint 分组的冷却阶梯（秒）。只在出问题的那一组生效。
READ_RISK_LADDER = (30, 60, 120, 300)


def classify_endpoint_group(url):
    """把接口 URL 归到一个风控组，返回组名。

    分组的目的是让一次读接口风控**只停那一组**：字幕挂了不影响热门榜，
    搜索挂了不影响看视频详情。
    """
    path = str(url or "").lower()
    if not path:
        return "other"
    if "search" in path:
        return "search"
    if "/x/space" in path or "space/wbi" in path:
        return "space"
    if "popular" in path or "ranking" in path:
        return "popular"
    if "subtitle" in path:
        return "subtitle"
    if "playurl" in path:
        return "playurl"
    if "danmaku" in path:
        return "danmaku"
    if "/x/web-interface/view" in path or "/x/player" in path:
        return "view"
    if "/x/v2/reply" in path or "/x/v2/feed" in path:
        return "reply"
    if "/im/" in path or "/x/dm" in path or "msg" in path:
        return "dm"
    if "/x/web-interface/nav" in path:
        return "nav"
    return "other"


class EndpointRiskGate:
    """读接口的分组递进熔断（纯状态机，可单测）。

    与 ``WriteGuard`` 的分工：那个管**写**操作的每日条数与全局冷却，这个管
    **读**接口的分组冷却。两者互不影响——读接口风控不该让评论停摆，反之亦然。

    阶梯 30 → 60 → 120 → 300 秒；任何一次成功把该组身份清零，回到第一档。
    加这一层的原因：原先读接口**完全没有熔断**，412 之后下一次立刻重试，
    反复撞只会加重风控（2026-12-08 复核）。
    """

    def __init__(self, ladder=READ_RISK_LADDER):
        self._ladder = tuple(int(x) for x in ladder) or READ_RISK_LADDER
        self._strikes = {}
        self._until = {}

    def strikes(self, group):
        return int(self._strikes.get(str(group or "other"), 0))

    def blocked_for(self, group, now=None):
        """该组还要冷却多少秒；0 表示放行。"""
        import time

        now = float(now if now is not None else time.time())
        until = float(self._until.get(str(group or "other"), 0.0) or 0.0)
        return max(0, int(until - now))

    def trip(self, group, now=None):
        """记一次风控，返回本次冷却秒数。"""
        import time

        now = float(now if now is not None else time.time())
        key = str(group or "other")
        strikes = int(self._strikes.get(key, 0)) + 1
        self._strikes[key] = strikes
        span = self._ladder[min(strikes - 1, len(self._ladder) - 1)]
        self._until[key] = max(float(self._until.get(key, 0.0) or 0.0), now + span)
        return span

    def record_success(self, group):
        """成功即清零该组身份，下一轮风控从第一档重新开始。"""
        key = str(group or "other")
        self._strikes.pop(key, None)
        self._until.pop(key, None)

    def reset(self):
        self._strikes.clear()
        self._until.clear()
