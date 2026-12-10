"""给候选视频打分排序：让「她大概会喜欢的」排在前面。

打分的依据只有两样东西——**分区口味**（她最近对这类题材的平均分）和**具体信号**
（某个作品、UP、主题让她喜欢或厌倦）。两者都是观察出来的，不是硬编码的偏好表。

探索位是另一回事：不管分数多低，总有一小部分候选被固定抬到可接受的分数，
让新方向有机会出现。抽签用 bvid 的哈希而不是随机数，所以同一个视频每轮判定一致。
"""

from __future__ import annotations

import hashlib
from typing import Any, Iterable

WEIGHT_PARTITION = 0.35
"""命中口味分区。"""
WEIGHT_INTEREST = 0.25
"""标题或 UP 命中某个具体喜欢的东西。最多加一次。"""
PENALTY_DISLIKE = 0.50
"""命中「不喜欢」。"""
PENALTY_FATIGUE = 0.30
"""命中「厌倦 / 看腻」。"""
EXPLORATION_FLOOR = 0.15
"""探索位的分数下限——低到保住机会，又不会压过真正对口的。"""

FATIGUE_WORDS = ("疲劳", "看腻", "厌")


def exploration_slot(bvid: Any, ratio: float) -> bool:
    """这个视频是否落在探索位。同一个 bvid 恒定落在同一侧。"""
    if ratio <= 0:
        return False
    if ratio >= 1:
        return True
    slot = int(hashlib.sha256(str(bvid or "").encode()).hexdigest()[:8], 16) / 2 ** 32
    return slot < ratio


def build_index(entries: Iterable[Any], name_to_tid: dict[str, int], *,
                liked: Iterable[str] = (), disliked: Iterable[str] = ()) -> dict:
    """把口味收敛成一张查表。

    ``liked`` / ``disliked`` 由调用方从最近记录的偏好信号里取；取不到就是空集合，
    退化成「只看分区」——不会因为缺画像而报错。
    """
    from .taste import taste_tids

    tids = set(taste_tids(entries, name_to_tid))
    return {
        "tids": tids,
        "tname_to_tid": dict(name_to_tid),
        "interests": [str(topic) for topic in liked or () if str(topic).strip()],
        "negative": {str(topic).lower() for topic in disliked or () if str(topic).strip()},
    }


def score_video(video: dict, index: dict) -> tuple[float, str]:
    """返回 ``(分数, 理由)``。分数区间是 -0.50 至 +0.60。"""
    score = 0.0
    reasons: list[str] = []
    tname = str(video.get("tname") or "").strip()
    tids = index.get("tids") or set()
    mapping = index.get("tname_to_tid") or {}
    if tname and tids and mapping.get(tname) in tids:
        score += WEIGHT_PARTITION
        reasons.append(f"分区:{tname}")
    haystack = f"{video.get('title', '')} {video.get('up_name', '')}".lower()
    for topic in index.get("interests") or ():
        if topic.lower() in haystack:
            score += WEIGHT_INTEREST
            reasons.append(f"画像:{topic}")
            break
    for topic in index.get("negative") or ():
        if topic in haystack:
            if any(word in topic for word in FATIGUE_WORDS):
                score -= PENALTY_FATIGUE
                reasons.append(f"疲劳:{topic}")
            else:
                score -= PENALTY_DISLIKE
                reasons.append(f"避开:{topic}")
            break
    return score, "、".join(reasons)


def rank_candidates(candidates: Iterable[dict], index: dict,
                    exploration_ratio: float = 0.3) -> list[dict]:
    """按分数稳定排序，并给探索位打标。

    只调顺序不过滤——低分候选仍留在队列里，前面的被拒了还能继续往下挑。
    """
    scored = []
    for position, video in enumerate(candidates or ()):
        if not isinstance(video, dict):
            continue
        score, reason = score_video(video, index)
        if exploration_slot(video.get("bvid"), exploration_ratio):
            video["_exploration"] = True
            score = max(score, EXPLORATION_FLOOR)
            reason = f"{reason}、探索位" if reason else "探索位"
        if reason:
            video["_rank_reason"] = reason
        scored.append((-score, position, video))
    scored.sort(key=lambda item: (item[0], item[1]))
    return [video for _, _, video in scored]
