"""B 站私信的一轮处理：看有没有人找她、值得回就回一句。

和评论那条链路（``reply_service``）共用过滤与输出契约，但不共用编排——私信有
会话与游标，评论是全局通知流，两者形状不同。

这个模块只拿 ``runtime`` 的四样东西：``ensure_host`` / ``records`` / ``config`` /
``enabled``。判定与解析在 ``companion_v2/bili/inbox``。
"""

from __future__ import annotations

from datetime import datetime, timezone
import time
from typing import Any

from companion_v2.bili import inbox, replies
# 接口地址从客户端常量里取，不在这里另抄一份——抄了就会各自漂移。
from .source.core.config import (
    BILI_PRIVATE_MESSAGES_URL as MESSAGES_URL,
    BILI_PRIVATE_SESSIONS_URL as SESSIONS_URL,
)

DEFAULT_DAILY_LIMIT = 10
"""每天最多回几条私信。配 0 表示一条都不回。"""


def _code_tag(code: Any) -> str:
    """B 站返回码转成能进错误码的后缀。

    宿主对 error_code 的约束是 ``[a-z][a-z0-9_]{0,95}``（见
    ``companion_v2/conversation/external_tools.py``）。B 站的码是负数，
    直接拼进去会带减号，整条响应构造会被拒。所以负号写成 n。
    """
    tag = str(code or "").strip().replace("-", "n").replace(".", "_")
    return "".join(ch for ch in tag if ch.isalnum() or ch == "_") or "unknown"


class PrivateMessages:
    def __init__(self, runtime: Any) -> None:
        # 把账号级冷却放在 runtime 生命周期中，轮询服务每轮新建也不能清掉它。
        self.runtime = runtime
        self._cooldown_until = float(getattr(runtime, "_private_cooldown_until", 0.0) or 0.0)

    # ── 开关与阈值 ────────────────────────────────────────────────────────

    @property
    def config(self) -> dict:
        return getattr(self.runtime, "config", {}) or {}

    def enabled(self) -> bool:
        if not self.runtime.enabled():
            return False
        return bool(self.config.get("private_messages_enabled", False))

    def writes_enabled(self) -> bool:
        return bool(self.config.get("enabled_write_actions", False))

    def daily_limit(self) -> int:
        raw = self.config.get("private_messages_daily_limit")
        try:
            return max(0, int(DEFAULT_DAILY_LIMIT if raw is None else raw))
        except (TypeError, ValueError):
            return DEFAULT_DAILY_LIMIT

    def per_poll(self) -> int:
        raw = self.config.get("private_messages_per_poll")
        try:
            return max(1, min(20, int(inbox.MAX_PER_POLL if raw is None else raw)))
        except (TypeError, ValueError):
            return inbox.MAX_PER_POLL

    def filter_flags(self) -> dict:
        return {
            "low_value": bool(self.config.get("private_messages_filter_low_value", True)),
            "ads": bool(self.config.get("private_messages_filter_ads", True)),
            "duplicates": bool(self.config.get("private_messages_filter_duplicates", True)),
        }

    def backoff_seconds(self) -> int:
        raw = self.config.get("private_messages_backoff_minutes")
        try:
            minutes = int(30 if raw is None else raw)
        except (TypeError, ValueError):
            minutes = 30
        return max(0, minutes) * 60

    def cooling_down(self) -> bool:
        return time.time() < self._cooldown_until

    def _enter_backoff(self, error: str) -> None:
        """撞到账号级频控就停一会儿。其它失败（单会话坏数据）不进退避。"""
        seconds = self.backoff_seconds()
        if not seconds:
            return
        text = str(error or "")
        if "n509" in text or "n352" in text or "n412" in text:
            self._cooldown_until = time.time() + seconds
            # 轮询每轮都会新建本对象；冷却必须写回 runtime，否则下一轮就归零。
            try:
                self.runtime._private_cooldown_until = self._cooldown_until
            except Exception:  # noqa: BLE001 - 桩对象可能不允许赋值
                pass

    async def _lookup_context(self, item: dict) -> str:
        """私信里提到 BV 号就先查一眼这条视频，回的时候有话说。

        只查详情，不下载不分析——私信是聊天，不是看视频的入口。
        """
        if not bool(self.config.get("private_bili_lookup_enabled", False)):
            return ""
        found = inbox._BVID.search(str(item.get("content") or ""))
        if not found:
            return ""
        host = self.runtime.ensure_host()
        getter = getattr(host, "_resolve_video_aid", None)
        info_getter = getattr(host, "_get_video_info", None)
        if not callable(getter) or not callable(info_getter):
            return ""
        try:
            aid, _ = await getter(found.group(0))
            if not aid:
                return ""
            info = await info_getter(aid)
        except Exception:  # noqa: BLE001 - 查不到就不带资料
            return ""
        if not isinstance(info, dict):
            return ""
        title = str(info.get("title") or "").strip()[:120]
        owner = str(info.get("owner_name") or "").strip()[:40]
        if not title:
            return ""
        extra = "\nUP主：" + owner if owner else ""
        return ("\n【这条私信里提到的视频】\n标题：" + title + extra
                + "\n（你只知道标题与 UP，没看过内容，不要假装看过）\n")

    async def _self_uid(self) -> str:
        """Bot 自己的 UID。用来过滤「自己发的」消息。

        配置里没有专门的键可读（扩展的配置表里没有 uid 这一项），所以走客户端
        那条 nav 兜底：它本来就要带 Cookie，不引入新的凭据要求，结果缓存在实例上。
        """
        configured = str(self.config.get("dede_user_id", "") or "").strip()
        if configured.isdigit():
            return configured
        resolver = getattr(self.runtime.ensure_host(), "_resolve_self_mid", None)
        if not callable(resolver):
            return ""
        try:
            return str(await resolver() or "").strip()
        except Exception:  # noqa: BLE001 - 拿不到就当没有，别让整轮崩
            return ""

    def _headers(self) -> dict:
        base = {}
        getter = getattr(self.runtime.ensure_host(), "_headers", None)
        if callable(getter):
            try:
                base = dict(getter() or {})
            except Exception:  # noqa: BLE001 - 拿不到就用空的，接口多半会拒但不会崩
                base = {}
        return {**base,
                "Referer": "https://message.bilibili.com/",
                "Origin": "https://message.bilibili.com"}

    # ── 拉取 ──────────────────────────────────────────────────────────────

    async def _get(self, url: str, params: dict) -> dict:
        host = self.runtime.ensure_host()
        payload, _ = await host._http_get(url, headers=self._headers(), params=params)
        return payload if isinstance(payload, dict) else {}

    async def sessions(self, *, limit: int = inbox.MAX_SESSIONS) -> list[dict]:
        payload = await self._get(SESSIONS_URL, {
            "session_type": 1, "group_fold": 1, "unfollow_fold": 0,
            "sort_rule": 2, "size": 100, "build": 0, "mobi_app": "web"})
        if payload.get("code") != 0:
            raise LookupError(
                f"bili_private_sessions_failed_{_code_tag(payload.get('code'))}")
        return inbox.parse_sessions(payload.get("data") or {}, limit=limit)

    async def messages(self, talker_id: int, session_type: int,
                       begin_seqno: int) -> dict:
        payload = await self._get(MESSAGES_URL, {
            "talker_id": talker_id, "session_type": session_type,
            "begin_seqno": begin_seqno, "size": 20,
            "sender_device_id": 1, "build": 0, "mobi_app": "web"})
        if payload.get("code") != 0:
            # -509 是账号级请求频控：继续遍历别的会话只会撞得更狠
            raise LookupError(
                f"bili_private_messages_failed_{_code_tag(payload.get('code'))}")
        return payload.get("data") or {}

    # ── 决定与发送 ────────────────────────────────────────────────────────

    async def decide(self, item: dict) -> dict | None:
        host = self.runtime.ensure_host()
        caller = getattr(host, "_llm_call", None)
        if caller is None:
            return None
        prompt = inbox.build_prompt(
            item, now=datetime.now().strftime("%Y-%m-%d %H:%M"))
        material = await self._lookup_context(item)
        if material:
            prompt = prompt + "\n" + material
        prompt = prompt + "\n\n" + replies.SCHEMA
        try:
            system_prompt = await host._get_system_prompt()
        except Exception:  # noqa: BLE001
            system_prompt = ""
        raw = str(await caller(prompt, system_prompt=system_prompt, max_tokens=300) or "")
        for attempt in range(2):
            try:
                return replies.parse_decision(raw, channel="private")
            except replies.ReplyProtocolError as error:
                if attempt or not replies.needs_retry(error):
                    return None
                raw = str(await caller(replies.retry_prompt(prompt, raw),
                                       system_prompt=system_prompt,
                                       max_tokens=300) or "")
        return None

    async def send(self, talker_id: int, text: str) -> bool:
        if not self.writes_enabled():
            return False
        host = self.runtime.ensure_host()
        try:
            sent = await host._send_bili_private_message(talker_id, text)
        except Exception:  # noqa: BLE001 - 一次发送失败不该让整轮崩
            return False
        return bool(sent)

    # ── 记账 ──────────────────────────────────────────────────────────────

    def _mark(self, item: dict, outcome: str) -> None:
        """记一条的处理结果，并把该会话的游标推到这条上。

        游标只在这里推进：真的处理过才前移。收集阶段推的话，一轮只处理一条，
        剩下的消息游标已越过、下一轮直接 skip，等于永久丢失。
        """
        records = self.runtime.records()
        records.mark_replied(
            key=inbox.key_of(item), rpid=str(item.get("key") or ""),
            kind="private", mid=str(item.get("sender") or ""),
            username=str(item.get("username") or ""),
            content=str(item.get("content") or ""), outcome=outcome)
        seqno = int(item.get("seqno") or 0)
        if seqno:
            records.set_private_cursor(int(item["talker_id"]), seqno)

    def _today(self) -> tuple[list[str], int]:
        # 落库用 UTC（repository.mark_replied），这里也得用 UTC 的日子，
        # 否则本地 00:00–08:00 之间查到的是「昨天的行」，额度在早上八点才重置。
        day = datetime.now(timezone.utc).date().isoformat()
        try:
            rows = self.runtime.records().replied_on(day)
        except Exception:  # noqa: BLE001
            rows = ()
        sent = [row for row in rows
                if str(row.get("kind") or "") == "private"
                and str(row.get("outcome") or "") == "replied"]
        return [str(row.get("content") or "") for row in sent], len(sent)

    # ── 一轮 ──────────────────────────────────────────────────────────────

    async def run_once(self) -> dict:
        """拉会话 → 按游标拉新消息 → 过滤 → 决定 → 发 → 记账。

        首次启用会把现有会话的游标全部对齐并直接返回，不回任何历史消息。
        """
        if not self.enabled():
            return {"status": "disabled"}
        if not self.writes_enabled():
            return {"status": "write_disabled"}
        if self.cooling_down():
            return {"status": "backoff",
                    "seconds_left": int(self._cooldown_until - time.time())}
        self_uid = await self._self_uid()
        if not self_uid:
            return {"status": "missing_account"}

        records = self.runtime.records()
        cursors = records.private_cursors()
        first_run = not cursors

        found: list[dict] = []
        now = int(time.time())
        cap = self.per_poll()
        # 首轮要把请求里拿到的会话**全部**对齐。只对齐前几个的话，剩下的
        # 下一轮 seen=0 会走全量拉取，一小时内的旧消息会被当成新消息回掉。
        sessions = await self.sessions(limit=100)
        for session in sessions:
            talker = int(session["talker_id"])
            seen = int(cursors.get(talker, 0))
            if first_run or not seen:
                # 首轮与「新出现的会话」都只对齐游标、不产生候选
                records.set_private_cursor(talker, int(session.get("max_seqno") or 0))
                continue
            if int(session.get("max_seqno") or 0) <= seen:
                continue
            try:
                payload = await self.messages(talker, int(session["session_type"]), seen)
            except LookupError as error:
                # -509 是账号级频控：记下来，下一轮先停一会儿。其它错误跳过即可。
                self._enter_backoff(str(error))
                continue
            # 这里**不推游标**。推了却只处理一条的话，剩下的消息就永远没人管了
            # （游标已越过，下一轮直接 skip）。等真的处理过再推。
            for item in inbox.parse_messages(payload, self_uid=self_uid,
                                             since_seqno=seen, now=now):
                item["talker_id"] = talker
                item["username"] = session.get("name") or ""
                found.append(item)
            if len(found) >= cap:
                break

        if first_run:
            return {"status": "first_run", "sessions": len(sessions)}
        if not found:
            return {"status": "nothing_new"}

        # 再过一道台账：游标没推进时同一批消息会重复出现，已处理过的不该再进决策
        done = records.replied_keys()
        found = [item for item in found if inbox.key_of(item) not in done]
        if not found:
            return {"status": "nothing_new"}

        recent, sent_today = self._today()
        limit = self.daily_limit()
        if sent_today >= limit:
            return {"status": "daily_limit", "limit": limit}

        flags = self.filter_flags()
        for item in found:
            reason = replies.filter_reason(item.get("content"), recent=recent, **flags)
            if reason is not None:
                self._mark(item, reason)
                continue
            decided = await self.decide(item)
            if not decided or decided.get("decision") != "reply":
                self._mark(item, "model_ignore")
                return {"status": "ignored", "reason": "model_ignore"}
            body = str(decided.get("reply") or "")
            sent = await self.send(int(item["talker_id"]), body)
            self._mark(item, "replied" if sent else "send_failed")
            return {"status": "replied" if sent else "send_failed",
                    "talker_id": int(item["talker_id"]),
                    "username": str(item.get("username") or ""),
                    "reply": body}
        return {"status": "all_filtered", "checked": len(found)}

    async def unread(self) -> dict:
        """只看不回：哪些会话有新消息。给只读 action 用。"""
        if not self.runtime.enabled():
            raise LookupError("bili_disabled")
        self_uid = await self._self_uid()
        records = self.runtime.records()
        cursors = records.private_cursors()
        rows = []
        for session in await self.sessions():
            talker = int(session["talker_id"])
            seen = int(cursors.get(talker, 0))
            # 只认游标。B 站那边的 unread_count 可能滞后（比如网页端已读但没同步），
            # 用它判断会反复报同一个会话。
            # seen==0 表示还没跟踪过这个会话，那它里面确实可能有没读过的消息。
            ahead = int(session.get("max_seqno") or 0) > seen
            if ahead:
                rows.append({"talker_id": talker,
                             "name": session.get("name") or "",
                             "unread": int(session.get("unread") or 0)})
        return {"sessions": rows, "count": len(rows),
                "account_configured": bool(self_uid)}
