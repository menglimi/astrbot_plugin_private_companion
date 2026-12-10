"""她刷到一条视频、想跟你说说的时候。

这个事件源不 import B 站能力：看视频那边只往 V2 的 ``runtime_metadata`` 发一条
有界回执，这里按前缀扫出来。方向是单向的——能力发布，日程读取，谁也不依赖
谁，删掉这个文件也不会让 B 站能力坏掉。

**「不说」是一等公民。** 照着 `meal_events` 的形状做：每天先掷一次「今天想不想
提这件事」，只有想提的日子才进候选；一天最多一次机会；只提当天最喜欢的那条，
且分数不够就不提。少了这几层，看视频事件会变成「看一条播报一条」，那是最像机器
人的地方——问题不在定时，而在没有「不做」的档位。

时机与配额仍归 PC：``preferences.reason("life")`` 管免打扰与总开关，
``_known`` 管「今天已经提过了」，``ContactRhythm`` 管节奏。
"""

from __future__ import annotations

import json
import math
from datetime import datetime, timedelta

from ..execution.models import TaskError, digest
from .contact_models import ContactIntent
from .models import EvidenceSnapshot, Opportunity, Thought, ThoughtKind


RECEIPT_PREFIX = "bili.watch-receipt.v1:"
PURPOSE = "life"
# 回执只在这段时间内算「刚看完」：隔了一整天的视频再提就像在补作业。
RECEIPT_LIFETIME = timedelta(hours=8)
MAX_RECEIPTS = 20
MAX_TITLE = 200
MAX_EXCERPT = 1200
# 低于这个分数她自己都没什么感觉，不必拿来当话题。
MIN_SCORE_TO_SHARE = 6.0
# 不同角度的开场，避免每次都用同一句话。
ANGLES = (
    "可以从视频里那个具体细节说起，像随口提一句刚看到的东西。",
    "可以说说自己当时的反应——好笑、意外、没意思，都可以。",
    "可以只分享一个你想记住的点，不评价整条视频。",
    "如果对方最近没兴致或你已经提过类似的，直接让这次机会沉默。",
    "可以说你看完还在想的那半句，不必给结论。",
)


def _roll(*parts) -> int:
    return int(digest(list(parts))[:8], 16)


class BiliContactEvents:
    def __init__(self, contacts):
        self.contacts = contacts
        self.runtime = contacts.runtime

    # ── 今天的档位 ────────────────────────────────────────────────────────

    @staticmethod
    def _wants_to_share(context, day) -> bool:
        """今天想不想提。约三成的日子她压根不提——不是每天都有话想说。"""
        return _roll("bili-cadence-v1", context.key, day.isoformat()) % 100 >= 30

    @staticmethod
    def _angle(context, day) -> str:
        return ANGLES[_roll("bili-angle-v1", context.key, day.isoformat()) % len(ANGLES)]

    # ── 读回执 ────────────────────────────────────────────────────────────

    def _receipts(self, at):
        """最近发布过来的看视频回执，新的在前。

        用范围比较而不是 ``LIKE``：``key`` 是主键，范围条件走索引，``LIKE`` 会
        每次把整张 ``runtime_metadata`` 扫一遍——这个函数在每次规划里都会被调用。
        """
        rows = self.runtime.read_all(
            "SELECT key, value FROM runtime_metadata WHERE key >= ? AND key < ? "
            "ORDER BY key DESC LIMIT ?",
            (RECEIPT_PREFIX, RECEIPT_PREFIX + "\uffff", MAX_RECEIPTS))
        items = []
        for row in rows:
            try:
                payload = json.loads(row["value"])
            except (TypeError, ValueError):
                continue
            if not isinstance(payload, dict):
                continue
            try:
                stamp = datetime.fromisoformat(str(payload.get("watched_at") or ""))
            except (TypeError, ValueError):
                continue
            if stamp.tzinfo is None or stamp.utcoffset() is None:
                continue
            if stamp > at or at - stamp > RECEIPT_LIFETIME:
                continue
            bvid = str(payload.get("bvid") or "").strip()
            if not bvid:
                continue
            items.append((stamp, bvid, payload, str(row["key"])))
        # 先按时间排再截断：键是 ``bvid``，按它排序等于按字典序丢视频。
        items.sort(key=lambda item: item[0], reverse=True)
        return items[:MAX_RECEIPTS]

    # ── 候选 ──────────────────────────────────────────────────────────────

    @staticmethod
    def _share_score(payload: dict) -> float | None:
        """能拿来当话题的分数：必须是有限数字。

        评价模型没跑通时收据里没有分数（或只有标题兜底），那种内容不许进入主动
        联系——她连自己怎么看这条都没形成判断，说出来只会像播报。
        """
        raw = payload.get("score")
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            return None
        value = float(raw)
        if not math.isfinite(value):
            return None
        return value

    def select(self, context, preferences, at, *, purpose=None):
        if purpose is not None and purpose != PURPOSE:
            return None
        if preferences.reason(PURPOSE):
            return None
        day = at.date()
        if not self._wants_to_share(context, day):
            return None
        # 只留下有有效评分的收据：缺分数的不参与竞争，也不占掉当天的机会。
        scored = [item for item in self._receipts(at)
                  if self._share_score(item[2]) is not None]
        if not scored:
            return None
        # 一天只提一条，提她当天最喜欢的那条。
        stamp, bvid, payload, key = max(
            scored, key=lambda item: (self._share_score(item[2]) or 0.0, item[0]))
        score = self._share_score(payload)
        if score is None or score < MIN_SCORE_TO_SHARE:
            return None

        # 机会按「天」而不是按视频编号：今天提过一次就没了，不会因为她又看了
        # 四条就再拿四次机会。
        opportunity = Opportunity("bili-watch-" + day.isoformat(), context.scope,
                                  stamp, stamp + RECEIPT_LIFETIME)
        if self._known(context, opportunity):
            return None
        title = str(payload.get("title") or "").strip()[:MAX_TITLE]
        excerpt = str(payload.get("summary") or "").strip()[:MAX_EXCERPT]
        thought = Thought(
            "bili-watch-" + day.isoformat(), opportunity, ThoughtKind.CONVERSATION,
            "她刚自己看了一条 B 站视频"
            + (f"《{title}》" if title else "")
            + (f"，内容是：{excerpt}" if excerpt else "")
            + "。" + self._angle(context, day)
            + "如果此刻不适合说话就跳过。不要像汇报观看记录，不要要求对方也去看，"
            "也不要把视频里的内容说成她自己经历过的事。",
            EvidenceSnapshot(context.scope, stamp), 1.0)
        marker = {"bvid": bvid, "key": key, "day": day.isoformat(),
                  "watched_at": payload.get("watched_at"),
                  "expires_at": opportunity.expires_at.isoformat()}
        return opportunity, (ContactIntent(PURPOSE, thought),), marker

    def _known(self, context, opportunity):
        identifier = self.contacts.task_id(context, opportunity)
        return bool(self.runtime.read_one(
            "SELECT 1 FROM execution_tasks WHERE task_id = ?", (identifier,))
            or self.runtime.read_one(
                "SELECT 1 FROM proactive_contacts WHERE task_id = ?", (identifier,)))

    def validate(self, context, marker, at):
        if (type(marker) is not dict
                or set(marker) != {"bvid", "key", "day", "watched_at", "expires_at"}):
            raise TaskError("contact_bili_invalid", "bili opportunity needs its original receipt")
        try:
            expires_at = datetime.fromisoformat(str(marker["expires_at"]))
        except (TypeError, ValueError) as error:
            raise TaskError("contact_bili_invalid", "bili opportunity lost its expiry") from error
        if at > expires_at:
            raise TaskError("contact_bili_expired", "this watch receipt already went stale")
        live = {item[1] for item in self._receipts(at)}
        if str(marker["bvid"]) not in live:
            raise TaskError("contact_bili_expired", "the original watch receipt is gone")
        return True
