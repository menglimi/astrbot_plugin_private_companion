"""她刷视频的口味：从看过的记录里归纳出「最近喜欢什么、厌倦什么」。

全部是纯函数——输入一串记录，输出能塞进提示词的文本或能参与排序的集合。
不读文件、不碰网络，所以既能在运行时用，也能在测试里直接喂构造数据。

两个口径要分清：

- **分区口味**（``partition_stats``）按平均值分档，用来告诉她「这类题材最近怎么样」；
- **偏好信号**（``preference_summary``）按半衰期加权，用来告诉她「某个具体作品、UP
  或主题让她喜欢/厌倦到什么程度」。前者是粗粒度观察，后者才是能驱动选片的那层。
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
import math
import re
from typing import Any, Iterable

TASTE_WINDOW_DAYS = 7
PREFERENCE_HALF_LIFE_DAYS = 7
EXPLORATION_RATIO = 0.3
MAX_TASTE_TIDS = 10
TASTE_TID_MIN_SCORE = 7
TASTE_TID_MIN_COUNT = 2

_SPACES = re.compile(r"\s+")
POLARITIES = ("like", "dislike", "fatigue", "curious")


def _clean(value: Any) -> str:
    return _SPACES.sub(" ", str(value or "")).strip()


def _score(record: Any) -> float | None:
    raw = getattr(record, "score", None)
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    number = float(raw)
    return number if 1.0 <= number <= 10.0 else None


def _stamp(record: Any) -> datetime | None:
    raw = getattr(record, "watched_at", None)
    if isinstance(raw, datetime):
        return raw if raw.tzinfo else raw.replace(tzinfo=timezone.utc)
    return None


def recent(records: Iterable[Any], *, days: int = TASTE_WINDOW_DAYS) -> list[Any]:
    """窗口内的记录，新的在前。"""
    window = max(1, int(days or TASTE_WINDOW_DAYS))
    cutoff = datetime.now(timezone.utc) - timedelta(days=window)
    kept = [record for record in records or ()
            if (stamp := _stamp(record)) is not None and stamp >= cutoff]
    kept.sort(key=lambda record: _stamp(record), reverse=True)
    return kept


def partition_stats(entries: Iterable[Any]) -> list[dict]:
    """按分区聚合：个数、平均分、高分（≥7）与低分（≤4）个数。"""
    buckets: dict[str, list[float]] = defaultdict(list)
    for record in entries or ():
        name = _clean(getattr(record, "tname", ""))
        score = _score(record)
        if not name or score is None:
            continue
        buckets[name].append(score)
    stats = []
    for name, scores in buckets.items():
        stats.append({
            "tname": name,
            "count": len(scores),
            "average": round(sum(scores) / len(scores), 3),
            "high_count": sum(1 for score in scores if score >= 7),
            "low_count": sum(1 for score in scores if score <= 4),
            "scores": scores,
        })
    return stats


def weighted_signals(entries: Iterable[Any], *,
                     half_life_days: int = PREFERENCE_HALF_LIFE_DAYS) -> list[dict]:
    """把偏好信号按半衰期加权，收敛成「这个东西她最近到底喜不喜欢」。

    衰减 ``0.5 ** (age_days / half_life)``：半衰期处的权重正好是一半，所以最近几天的
    信号压得过两周前的，但两周前的不至于清零。``count`` 不衰减，是原始出现次数。

    正负两边分开算：``positive = like + 0.6 * curious``、``negative = dislike + fatigue``。
    ``curious`` 折半计入正向，因为「好奇」比「喜欢」弱一档。

    返回按把握从大到小排好的列表，每项带 ``tendency``（``like`` / ``curious`` /
    ``dislike`` / ``fatigue``）——调用方直接按它决定放进「多看」还是「少看」。
    """
    half_life = max(1.0, float(half_life_days or PREFERENCE_HALF_LIFE_DAYS))
    now = datetime.now(timezone.utc)
    grouped: dict[tuple[str, str], dict[str, Any]] = defaultdict(
        lambda: {"like": 0.0, "dislike": 0.0, "fatigue": 0.0, "curious": 0.0, "count": 0})
    for record in entries or ():
        stamp = _stamp(record)
        age_days = 0.0 if stamp is None else max(
            0.0, (now - stamp).total_seconds() / 86400)
        decay = 0.5 ** (age_days / half_life)
        for signal in getattr(record, "preference_signals", ()) or ():
            if not isinstance(signal, dict):
                continue
            value = _clean(signal.get("value"))
            polarity = str(signal.get("polarity") or "").strip()
            if not value or polarity not in POLARITIES:
                continue
            try:
                strength = float(signal.get("strength") or 0.0)
            except (TypeError, ValueError):
                continue
            if math.isnan(strength):
                continue
            strength = min(1.0, max(0.0, strength))
            key = (str(signal.get("type") or "other"), value)
            grouped[key][polarity] += strength * decay
            grouped[key]["count"] += 1

    out = []
    for (kind, value), bucket in grouped.items():
        positive = bucket["like"] + 0.6 * bucket["curious"]
        negative = bucket["dislike"] + bucket["fatigue"]
        if negative > positive:
            tendency = "fatigue" if bucket["fatigue"] >= bucket["dislike"] else "dislike"
        elif bucket["curious"] > bucket["like"]:
            tendency = "curious"
        else:
            tendency = "like"
        out.append({"type": kind, "value": value, "tendency": tendency,
                    "positive": round(positive, 4), "negative": round(negative, 4),
                    "count": bucket["count"]})
    out.sort(key=lambda item: max(item["positive"], item["negative"]), reverse=True)
    return out


def exploration_ratio(config: Any = None) -> float:
    """探索比例：有多少概率把一个陌生方向放进来。"""
    try:
        value = float((config or {}).get("proactive_exploration_ratio",
                                         EXPLORATION_RATIO))
    except (TypeError, ValueError):
        return EXPLORATION_RATIO
    return min(1.0, max(0.0, value))


def taste_tids(entries: Iterable[Any], name_to_tid: dict[str, int], *,
               min_score: int = TASTE_TID_MIN_SCORE,
               min_count: int = TASTE_TID_MIN_COUNT) -> list[int]:
    """从「高分且不止一次」的分区里反推偏好 tid。

    排序用高分累加分——不是平均分。``min_count`` 是门槛，进门槛后 count 不再参与排序。
    """
    totals: dict[int, float] = defaultdict(float)
    counts: dict[int, int] = defaultdict(int)
    for item in partition_stats(entries):
        tid = name_to_tid.get(item["tname"])
        if tid is None:
            continue
        high = [score for score in item["scores"] if score >= min_score]
        if not high:
            continue
        counts[tid] += len(high)
        totals[tid] += sum(high)
    qualified = [tid for tid in counts if counts[tid] >= min_count]
    qualified.sort(key=lambda tid: totals[tid], reverse=True)
    return qualified[:MAX_TASTE_TIDS]
