"""段分析的两段式输出：「印象」+「【时间线】」。

为什么不用上游那套严格 JSON：本机走截帧路径（`VIDEO_VISION_FORMAT=none`），
上游的 `{timeline:[{at,text}]}` 依赖三件事——`max_tokens` 至少 6000、段内偏移由程序
还原、解析失败整段作废。本机这三条都还没到位，直接上严格 JSON 的结果是「每段
invalid_json 且不重试」= 全线空手。

所以先做「结构化但不强制 JSON」这一档：模型输出两段，程序切开，
印象照旧进 `analysis`，时间线单独存缓存字段。等直读格式就位、token 上限放开之后，
再换成严格 JSON 只是把 `split_watch` 换成解析器。

依据：上游 #78 的 `format_watch` / `watch_digest` 语义（只把印象喂日志与记忆，
完整时间线留给追问），以及「多轮抽象每层都丢细节」这条。
"""

from __future__ import annotations

import re

TIMELINE_MARK = "【时间线】"

SEGMENT_IMPRESSION_HINT = 300
SEGMENT_TIMELINE_LINES = 12
SEGMENT_TEXT_LIMIT = 2500

TIMELINE_INSTRUCTION = f"""【输出格式（两段，不要用 markdown 标题）】
第一段是印象：200 到 300 字，按「可见事实 → 风格/记忆点 → 一句感想」成段，不要列表。
第二段以 {TIMELINE_MARK} 开头，之后每行一句，格式为「mm:ss 一句具体内容」：
- 只写你有把握说出时间点的事（画面变化、出现的东西、说出的关键句、情节转折）；
- 按时间从早到晚，最多 {SEGMENT_TIMELINE_LINES} 行；
- 说不准秒数就写整分（例如「3:00 …」），拿不准就少写，不要凑行数；
- 这一段里没有值得记的时刻就写「（本段无明确时间点）」。"""


TIMELINE_FILLER_PATTERNS = (
    "up主开始讲解", "视频开始", "画面切换", "镜头切换", "画面一转", "切换到",
    "进入正题", "bgm响起", "音乐响起", "字幕出现", "本段结束", "继续讲解",
    "开始介绍", "这里可以看到", "值得一提的是", "开始讲解", "正常播放",
)
"""时间线里只交代「视频在推进」而不交代内容的空话。

提示词已经要求「只写字幕里真出现过的事」，但模型仍会写这类填充行；
这里做出口闸门——提示词是请求，过滤才是保证（2026-12-08）。
"""


def is_filler_timeline(line):
    """判断一行时间线是不是空话。

    只按空话模式判，**不做「过短即空话」的推断**——「00:12 翻书」只有两个字，
    但它是有效内容；早先那版把 len<=3 也判掉，实测误杀（2026-12-08）。
    """
    body = re.sub(r"^[\d:\s.\-]+", "", str(line or "")).strip().lower()
    if not body:
        return True
    return any(pattern in body for pattern in TIMELINE_FILLER_PATTERNS)


def split_watch(text):
    """把「印象 + 【时间线】」切成两半。没有标记就整体当印象，时间线为空。"""
    body = str(text or "").strip()
    if TIMELINE_MARK not in body:
        return body, ""
    head, _, tail = body.partition(TIMELINE_MARK)
    return head.strip(), tail.strip()


def watch_digest(text, limit=1600):
    """只取印象：日志、记忆、评论上下文都用它，避免时间线把正文挤掉。"""
    impression, _ = split_watch(text)
    try:
        limit = max(0, int(limit))
    except (TypeError, ValueError):
        limit = 1600
    return impression[:limit]


def format_watch(impression, timeline):
    """把两段拼回去（存档用）。时间线为空时只返回印象。"""
    head = str(impression or "").strip()
    tail = str(timeline or "").strip()
    if not tail:
        return head
    if not head:
        return f"{TIMELINE_MARK}\n{tail}"
    return f"{head}\n\n{TIMELINE_MARK}\n{tail}"


def fit_segment_text(text, limit=SEGMENT_TEXT_LIMIT):
    """整段超长时保留印象、裁时间线的尾部，而不是把两边都截一半。"""
    impression, timeline = split_watch(text)
    try:
        limit = max(200, int(limit))
    except (TypeError, ValueError):
        limit = SEGMENT_TEXT_LIMIT
    if len(impression) >= limit:
        return impression[:limit]
    budget = limit - len(impression) - len(TIMELINE_MARK) - 2
    if budget <= 0 or not timeline:
        return impression
    lines = [line for line in timeline.splitlines() if line.strip()]
    kept = []
    used = 0
    for line in lines:
        if used + len(line) + 1 > budget:
            break
        kept.append(line)
        used += len(line) + 1
    return format_watch(impression, "\n".join(kept))
