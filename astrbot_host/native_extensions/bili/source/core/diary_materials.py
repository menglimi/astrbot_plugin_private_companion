"""日记素材目录（P6）。

原先的日总结只吃 ``_build_structured_activity_summary`` 的结构化摘要——那是**压缩后的
成品**（评分、标题、分区），模型只能复述评分，写不出「她那天为什么点开这条」。

这里把「今天发生过的事」摊成素材目录，每条带来源与证据档，再由一次单独的选材轮
挑出该写的几条。三条纪律照陪伴插件的 journal 管线
（``companion_v2/role_work/journal/materials.py`` + ``selection.py``）：

1. 素材带 ``origin``（哪个数据源）与 ``tier``（证据档），写作时按档措辞；
2. 选材轮明写「本轮不要写正文」，只输出编号，且只能是候选集子集；
3. 素材不足（``MIN_MATERIALS``）就退化回原逻辑，不带病写。

证据档为什么重要（见 T175 前的调研结论）：``verify.py`` 已经有 7 个状态，但日记里
「发出去了」和「真被看见」一直当成同一件事。这里把无法确认可见的写入标成
``own_unverified``，写日记时按「发出去了，不确定有没有人看到」措辞。
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta

from .config import DYNAMIC_LOG_FILE, REPLY_LOG_FILE, WATCH_LOG_FILE
from .safe_logger import logger

MIN_MATERIALS = 3
"""少于这个数就不跑选材轮，直接退化回原来的结构化摘要。"""

MAX_MATERIALS = 64
"""与陪伴插件的单篇上限一致：再多的素材模型也读不完。"""

SELECT_LIMIT = 8
MAX_TEXT = 180

TIER_OWN = "own"
TIER_OWN_UNVERIFIED = "own_unverified"
TIER_INBOUND = "inbound"

_TIER_LABEL = {
    TIER_OWN: "她自己的动作",
    TIER_OWN_UNVERIFIED: "发出去了但没确认是否可见",
    TIER_INBOUND: "别人说的",
}

SELECT_PROMPT = """下面是今天可以写进日记的素材，每条前面是编号。
挑出最多 {limit} 条最值得写进今天日记的（宁少不滥），按重要性排序。
本轮**不要写正文**，也不要改写、合并或重新分类素材，只输出编号。
属于同一件事的素材只选一条。
只输出 JSON：{{"picks": ["编号", ...]}}

素材：
{lines}"""


def _clip(value, limit=MAX_TEXT):
    text = " ".join(str(value or "").split())
    return text[: max(0, int(limit))]


def _recent_rows(plugin, path, cutoff):
    rows = plugin._load_json(path, [])
    if not isinstance(rows, list):
        return []
    out = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        when = str(row.get("time") or "")[:10]
        # 没时间字段的老数据也算进来：宁可多一条，别把今天的记录漏掉。
        if when and when < cutoff:
            continue
        out.append(row)
    return out


def collect_diary_materials(plugin, days=1):
    """把今天（或近 N 天）发生过的事摊成素材目录。"""
    cutoff = (datetime.now() - timedelta(days=max(1, int(days)))).strftime("%Y-%m-%d")
    materials = []

    # ① 看视频：她自己的动作，最可信
    for row in _recent_rows(plugin, WATCH_LOG_FILE, cutoff):
        title = _clip(row.get("title"), 40)
        if not title:
            continue
        try:
            score = float(row.get("score") or 0)
        except (TypeError, ValueError):
            score = 0.0
        if score <= 0:
            # 评价失败的记录：她确实点开过，但没形成观感，单列一档。
            materials.append({
                "id": f"watch_raw:{row.get('bvid') or title[:10]}",
                "kind": "watch_raw",
                "origin": "watch_log",
                "when": _clip(row.get("time"), 16),
                "tier": TIER_OWN,
                "text": f"点开了《{title}》，但没看进去/没形成评价",
            })
            continue
        detail = [f"看了《{title}》，{score:g} 分"]
        if _clip(row.get("tname"), 16):
            detail.append(f"分区{_clip(row.get('tname'), 16)}")
        if _clip(row.get("mood"), 8):
            detail.append(f"心情{_clip(row.get('mood'), 8)}")
        if _clip(row.get("review")):
            detail.append(f"当时想的是：{_clip(row.get('review'), 100)}")
        materials.append({
            "id": f"watch:{row.get('bvid') or title[:10]}",
            "kind": "watch",
            "origin": "watch_log",
            "when": _clip(row.get("time"), 16),
            "tier": TIER_OWN,
            "text": "，".join(detail),
        })

    # ② 评论 / 私信：她跟人说过的话
    for row in _recent_rows(plugin, REPLY_LOG_FILE, cutoff):
        reply = _clip(row.get("reply"), 90)
        if not reply:
            continue
        channel = str(row.get("channel") or "comment")
        if channel == "private":
            kind, tier, head = "dm", TIER_INBOUND, "私信里跟人聊到"
        else:
            kind, tier, head = "comment", TIER_OWN_UNVERIFIED, "在评论区回了"
        who = _clip(row.get("username"), 20) or "一个网友"
        said = _clip(row.get("content"), 60)
        text = f"{head}{who}"
        if said:
            text += f"（对方说「{said}」）"
        text += f"，我回的是「{reply}」"
        key = str(row.get("rpid") or row.get("time") or len(materials))
        materials.append({
            "id": f"{kind}:{key}",
            "kind": kind,
            "origin": "reply_log",
            "when": _clip(row.get("time"), 16),
            "tier": tier,
            "text": text,
        })

    # ③ 自己发的动态
    for row in _recent_rows(plugin, DYNAMIC_LOG_FILE, cutoff):
        text = _clip(row.get("text"), 120)
        if not text:
            continue
        materials.append({
            "id": f"dynamic:{_clip(row.get('time'), 20)}",
            "kind": "dynamic",
            "origin": "dynamic_log",
            "when": _clip(row.get("time"), 16),
            "tier": TIER_OWN_UNVERIFIED,
            "text": f"发了条动态：「{text}」",
        })

    materials.sort(key=lambda item: str(item.get("when") or ""))
    return materials[:MAX_MATERIALS]


def format_materials(materials):
    """把素材排成编号清单，交给写作端。"""
    lines = []
    for index, item in enumerate(materials, 1):
        label = _TIER_LABEL.get(str(item.get("tier")), "素材")
        lines.append(f"{index}. [{label}] {item.get('text')}")
    if not lines:
        return ""
    return (
        "\n今天发生过的具体事情（编号素材，括号里标明可信程度）：\n"
        + "\n".join(lines)
        + "\n只写这些素材里有的内容；标「没确认是否可见」的，写成「发出去了」而不是「有人看到了」。"
    )


def _loads_first_object(raw):
    text = str(raw or "")
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        return json.loads(text[start:end + 1])
    except (TypeError, ValueError):
        return None


async def select_diary_materials(plugin, materials, *, limit=SELECT_LIMIT):
    """让模型从候选里挑该写的几条。失败返回空列表，由调用方决定退化方式。"""
    if not materials:
        return []
    lines = "\n".join(
        f"{index}. {_clip(item.get('text'), MAX_TEXT)}"
        for index, item in enumerate(materials, 1)
    )
    prompt = SELECT_PROMPT.format(limit=int(limit), lines=lines[:48000])
    try:
        raw = await getattr(plugin, "_summary_llm_call", plugin._llm_call)(prompt, max_tokens=300)
    except Exception as exc:
        logger.debug(f"[BiliBot] 日记选材调用失败，退化用前几条: {exc}")
        return []
    data = _loads_first_object(raw)
    if not isinstance(data, dict):
        return []
    picked = []
    seen = set()
    for item in data.get("picks") or []:
        token = str(item).strip()
        if not token.isdigit():
            continue
        index = int(token) - 1
        if index < 0 or index >= len(materials) or index in seen:
            continue
        seen.add(index)
        picked.append(materials[index])
    return picked[: int(limit)]
