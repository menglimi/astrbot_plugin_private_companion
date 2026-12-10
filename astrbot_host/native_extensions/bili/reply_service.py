"""别人回复她、或者在评论里 @ 她——要不要回、回什么、怎么记账。

这个模块不继承任何 mixin，只拿一个 ``runtime`` 用它的四样东西：

- ``runtime.ensure_host()`` —— 拿 HTTP 与模型入口，以及发回复的 ``_send_reply``
- ``runtime.records()`` —— 记录库，存「哪些回过了」
- ``runtime.config`` —— 开关、阈值
- ``runtime.enabled()`` —— 总开关

判定与解析在 ``companion_v2/bili/replies.py``（纯函数），这里负责把它们串起来。
"""

from __future__ import annotations

from datetime import datetime, timezone
import random
import re
from typing import Any

from companion_v2.bili import replies


NOTIFY_REPLY = "https://api.bilibili.com/x/msgfeed/reply"
NOTIFY_AT = "https://api.bilibili.com/x/msgfeed/at"

DEFAULT_DAILY_LIMIT = 20
"""每天最多回几条。配 0 表示一条都不回——不是不限。"""


class CommentReplies:
    def __init__(self, runtime: Any) -> None:
        self.runtime = runtime

    # ── 开关与阈值 ────────────────────────────────────────────────────────

    @property
    def config(self) -> dict:
        return getattr(self.runtime, "config", {}) or {}

    def enabled(self) -> bool:
        if not self.runtime.enabled():
            return False
        return bool(self.config.get("reply_comments_enabled", False))

    def writes_enabled(self) -> bool:
        return bool(self.config.get("enabled_write_actions", False))

    def daily_limit(self) -> int:
        raw = self.config.get("reply_comments_daily_limit")
        try:
            return max(0, int(DEFAULT_DAILY_LIMIT if raw is None else raw))
        except (TypeError, ValueError):
            return DEFAULT_DAILY_LIMIT

    def probability(self) -> int:
        raw = self.config.get("reply_comments_probability")
        try:
            return min(100, max(0, int(100 if raw is None else raw)))
        except (TypeError, ValueError):
            return 100

    def filter_flags(self) -> dict:
        return {
            "low_value": bool(self.config.get("reply_comments_filter_low_value", True)),
            "ads": bool(self.config.get("reply_comments_filter_ads", True)),
            "duplicates": bool(self.config.get("reply_comments_filter_duplicates", True)),
        }

    # ── 拉通知 ────────────────────────────────────────────────────────────

    async def poll(self) -> list[dict]:
        """拉两个通知接口，去掉处理过的。

        第一次运行会把现有通知全部标成已处理——否则一开开关就对着历史积压连回一串。
        """
        host = self.runtime.ensure_host()
        found: list[dict] = []
        for url, parser in ((NOTIFY_REPLY, replies.parse_reply_notifications),
                            (NOTIFY_AT, replies.parse_at_notifications)):
            try:
                payload, _ = await host._http_get(url, params={"ps": 10, "pn": 1})
            except Exception:  # noqa: BLE001 - 一个接口失败还有另一个
                continue
            if not isinstance(payload, dict) or payload.get("code") != 0:
                continue
            found.extend(parser(payload))

        records = self.runtime.records()
        done = records.replied_keys()
        if not done and found:
            for item in found:
                self._mark(records, item, "first_poll")
            return []
        return replies.unreplied(found, done)

    # ── 决定与发送 ────────────────────────────────────────────────────────

    # ── 引文校验 ──────────────────────────────────────────────────────────

    QUOTE = re.compile(r"[「\u201c\"]([^「」\u201c\u201d\"]{2,40})[」\u201d\"]")
    """引号里的 2–40 字。只在这个范围里判，太短太长都不当引用。"""

    def _strip_unbacked_quotes(self, text: str, material: str) -> tuple[str, int]:
        """把引号里「在材料中找不到出处」的片段改写掉。

        评论里引用台词必须能在字幕或热评里找到，否则就是编的。材料为空就一律
        不动——没材料没法判，宁可放过。
        """
        body = str(text or "")
        source = str(material or "")
        if not body or not source:
            return body, 0
        source_l = source.lower()
        source_plain = re.sub(r"[\s，。！？、,.!?：:；;]+", "", source_l)
        removed = 0

        def _replace(match):
            nonlocal removed
            inner = match.group(1).strip()
            if not inner:
                return match.group(0)
            if inner.lower() in source_l:
                return match.group(0)
            plain = re.sub(r"[\s，。！？、,.!?：:；;]+", "", inner.lower())
            if plain and plain in source_plain:
                return match.group(0)
            removed += 1
            return "某句话"

        return self.QUOTE.sub(_replace, body), removed

    def _verify_quoted(self, decided: dict, trace: object) -> dict:
        """发送前校验引号里的话有没有出处。没取过材料就不动。"""
        if not isinstance(decided, dict) or decided.get("decision") != "reply":
            return decided
        material = " ".join(
            str(item.get("detail") or "")
            for item in (trace or ()) if isinstance(item, dict))
        text, removed = self._strip_unbacked_quotes(decided.get("reply", ""), material)
        if removed:
            decided = {**decided, "reply": text}
        return decided

    def history_enabled(self) -> bool:
        return bool(self.config.get("reply_history_enabled", False))

    def history_context(self, item: dict) -> str:
        """这条评论线、以及这个人，之前跟她说过什么。

        只用她自己的台账（``bili_reply_log``），不去调 PC 的记忆召回——那条路要
        会话层的上下文对象，provider 拿不到；而接一套独立记忆又等于第二份真相。
        台账里的东西虽然浅，但都是真发生过的。
        """
        if not self.history_enabled():
            return ""
        mid = str(item.get("sender") or item.get("mid") or "")
        if not mid:
            return ""
        try:
            day = datetime.now(timezone.utc).date().isoformat()
            rows = list(self.runtime.records().replied_on(day))
        except Exception:  # noqa: BLE001 - 读不到历史就不当依据
            return ""
        mine_to_them: list[str] = []
        them_to_me: list[str] = []
        for row in rows:
            if str(row.get("kind") or "") == "private":
                continue
            if str(row.get("mid") or "") != mid:
                continue
            said = str(row.get("content") or "").strip()
            if not said:
                continue
            outcome = str(row.get("outcome") or "")
            if outcome == "replied":
                mine_to_them.append(said[:80])
            else:
                them_to_me.append(said[:80])
        if not mine_to_them and not them_to_me:
            return ""
        parts = []
        if mine_to_them:
            parts.append("今天你已经回过他：" + "／".join(mine_to_them[-3:]))
        if them_to_me:
            parts.append("他今天还发过：" + "／".join(them_to_me[-3:]))
        return "\n【这个人在评论区跟你聊过（同一天）】\n" + "\n".join(parts) + "\n"

    def similarity_threshold(self) -> float:
        """相似到多少就算「说过了」。0 表示不检查。"""
        # 未配置等于关闭，与 schema 默认一致。别在代码里另用一个「更合理」的默认值——
        # 那样配置页显示 0（关），实际却在按 0.85 判定。
        raw = self.config.get("reply_similarity_threshold")
        try:
            value = float(0.0 if raw is None else raw)
        except (TypeError, ValueError):
            return 0.0
        return 0.0 if value <= 0 else min(1.0, value)

    def too_similar(self, text: str, recent: list[str]) -> str:
        """和当天已经说过的某句太像，就返回那句；否则空串。

        字符级比较，不是语义级——一次 embedding 调用比这条回复本身还贵，
        而回复只有一到两句，字面重叠已经能抓到大部分复读。
        """
        threshold = self.similarity_threshold()
        if threshold <= 0:
            return ""
        from difflib import SequenceMatcher

        mine = replies.normalize(text)
        if not mine:
            return ""
        for old in recent or ():
            other = replies.normalize(old)
            if not other:
                continue
            if SequenceMatcher(None, mine, other).ratio() >= threshold:
                return str(old)[:60]
        return ""

    def context_enabled(self) -> bool:
        return bool(self.config.get("reply_context_enabled", False))

    async def decide(self, item: dict) -> dict | None:
        """让模型判断值不值得回。``None`` 表示不回。

        只重试一次，且只在「根本不是 JSON」时重试——决策非法、回复里带内部字段
        这些，再问一遍也还是错。
        """
        host = self.runtime.ensure_host()
        caller = getattr(host, "_llm_call", None)
        if caller is None:
            return None
        prompt = replies.build_prompt(
            item, now=datetime.now().strftime("%Y-%m-%d %H:%M"))
        history = self.history_context(item)
        if history:
            prompt = prompt + "\n" + history
        prompt = prompt + "\n\n" + replies.SCHEMA
        try:
            system_prompt = await host._get_system_prompt()
        except Exception:  # noqa: BLE001 - 没有系统提示词也能回
            system_prompt = ""
        if self.context_enabled():
            got = await self._decide_with_context(item, prompt, system_prompt)
            if got is not None:
                return got
            # 工具循环不可用或出错，退回单次调用——开着开关不该因为查询失败就不回
        raw = str(await caller(prompt, system_prompt=system_prompt, max_tokens=300) or "")
        for attempt in range(2):
            try:
                return replies.parse_decision(raw, channel="comment")
            except replies.ReplyProtocolError as error:
                if attempt or not replies.needs_retry(error):
                    return None
                raw = str(await caller(replies.retry_prompt(prompt, raw),
                                       system_prompt=system_prompt,
                                       max_tokens=300) or "")
        return None

    async def _decide_with_context(self, item: dict, prompt: str,
                                   system_prompt: str) -> dict | None:
        """先查资料再决定。最多几轮由 COMMENT_CONTEXT_MAX_CALLS 控制。

        这里拿到的结果是 7 键契约（含 signals / score_delta），而本链路只用
        decision 与 reply——压回两键，下游不用知道上面那套。
        """
        host = self.runtime.ensure_host()
        flow = getattr(host, "_run_comment_reply_flow", None)
        if not callable(flow):
            return None
        try:
            result = await flow(
                prompt, system_prompt, int(item.get("oid") or 0),
                int(item.get("comment_type") or 1), str(item.get("thread_id") or ""))
        except Exception:  # noqa: BLE001 - 工具循环出错就退回单次调用
            return None
        if not isinstance(result, dict):
            return None
        if result.get("decision") != "reply":
            return {"decision": "ignore", "reply": ""}
        decided = {"decision": "reply",
                   "reply": str(result.get("reply") or "").strip()}
        decided["reply"] = decided["reply"][:replies.REPLY_MAX_LENGTH]
        return self._verify_quoted(decided, result.get("_context_trace"))

    async def send(self, item: dict, text: str) -> bool:
        """发出去；发送瞬间再检查总闸，避免配置在轮询期间被关闭。"""
        if not self.writes_enabled():
            return False
        host = self.runtime.ensure_host()
        try:
            sent = await host._send_reply(
                item.get("oid") or 0, str(item.get("rpid") or ""),
                item.get("comment_type") or 1, text)
        except Exception:  # noqa: BLE001 - 一次发送失败不该让整轮崩
            return False
        return bool(sent)

    # ── 记账 ──────────────────────────────────────────────────────────────

    @staticmethod
    def _mark(records: Any, item: dict, outcome: str) -> None:
        records.mark_replied(key=replies.reply_key(item),
                             rpid=str(item.get("rpid") or ""),
                             kind=str(item.get("kind") or ""),
                             mid=str(item.get("mid") or ""),
                             username=str(item.get("username") or ""),
                             content=str(item.get("content") or ""),
                             outcome=outcome)

    def _today(self) -> tuple[list[str], int]:
        """今天回过的正文（判复读用）与条数（判日限额用）。"""
        # 落库用 UTC（repository.mark_replied 存的是 UTC ISO），这里查的日子也得是 UTC，
        # 否则本地 00:00–08:00 查到的是「昨天的行」，额度要到早上八点才重置。
        day = datetime.now(timezone.utc).date().isoformat()
        try:
            rows = self.runtime.records().replied_on(day)
        except Exception:  # noqa: BLE001
            rows = ()
        # 只算评论这一档。私信写的是 kind="private"，混进来会互相吃额度。
        sent = [row for row in rows
                if str(row.get("outcome") or "") == "replied"
                and str(row.get("kind") or "") != "private"]
        return [str(row.get("content") or "") for row in sent], len(sent)

    # ── 一轮 ──────────────────────────────────────────────────────────────

    async def run_once(self) -> dict:
        """拉通知 → 过滤 → 决定 → 发 → 记账。一轮只处理第一条可回的。

        任何一步失败都安静收场——这不是错误，只是这一轮没有可回的。
        """
        if not self.enabled():
            return {"status": "disabled"}
        if not self.writes_enabled():
            return {"status": "write_disabled"}
        pending = await self.poll()
        if not pending:
            return {"status": "nothing_new"}

        recent, sent_today = self._today()
        limit = self.daily_limit()
        # 注意 0 的语义：这里是「一条都不回」，不是「不限」——配 0 想表达的是
        # 静默，而静默要靠它，不是靠 sent_today >= limit 里的 falsy 短路。
        if sent_today >= limit:
            return {"status": "daily_limit", "limit": limit}

        records = self.runtime.records()
        flags = self.filter_flags()
        for item in pending:
            reason = replies.filter_reason(item.get("content"), recent=recent, **flags)
            if reason is not None:
                self._mark(records, item, reason)
                continue
            if self.probability() < 100 and random.randint(1, 100) > self.probability():
                self._mark(records, item, "skipped_by_dice")
                continue
            decided = await self.decide(item)
            if not decided or decided.get("decision") != "reply":
                # ignore 也记账：不回也是一次决定，别让它下一轮又冒出来
                self._mark(records, item, "model_ignore")
                return {"status": "ignored", "reason": "model_ignore"}
            body = str(decided.get("reply") or "")
            worth_repeating = self.too_similar(body, recent)
            if worth_repeating:
                # 说过了就不再说一遍——比换个说法更省事，也更像人
                self._mark(records, item, "similar_to_previous")
                return {"status": "ignored", "reason": "similar_to_previous",
                        "previous": worth_repeating}
            sent = await self.send(item, body)
            self._mark(records, item, "replied" if sent else "send_failed")
            return {"status": "replied" if sent else "send_failed",
                    "rpid": str(item.get("rpid") or ""),
                    "username": str(item.get("username") or ""),
                    "reply": body}
        return {"status": "all_filtered", "checked": len(pending)}
