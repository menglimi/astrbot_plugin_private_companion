"""B站字幕轨道的确定性守卫。

为什么需要这一层（2026-12-08 复核）：现有 `core/video.py:_validate_video_subtitle`
把字幕**文本**丢给模型判「是否明显属于这个视频」，它有两个结构性盲区：

1. **它看不到时间**。时间戳倒序、`from > to`、时间戳超出视频时长，这些是解析层
   的损坏，模型只看文本永远发现不了；而这些时间戳正是 `_pick_frame_moments` 挑帧、
   `_slice_video_segments` 配段字幕、`_build_video_timeline` 生成 mm:ss 的地基。
2. **它是 fail-open 的**。信息不足就保留，所以「坏轨」会被放行。

这里补三道确定性闸（纯函数、零依赖、零 token）：

- 轨道归属：AI 字幕的 URL 形如 ``.../ai_subtitle/prod/{aid}{cid}...``，stem 里
  必须含**当前 cid**。B站 2026 年有「返回别条视频 AI 字幕」的 bug，这条是最便宜
  的第一道防线。
- 时间戳健全性：倒序比例、`from > to` 比例、最大时间戳是否超出视频时长。
- 文本健全性：替换符（U+FFFD）占比过高说明编码损坏。

设计原则：**只在能确定性判废时才判废**，宁可放行交给下游 LLM 校验，也不误伤。
"""

from __future__ import annotations

MAX_DESCENT_RATIO = 0.35
"""时间戳倒序条目占比超过这个值判废。"""

MAX_INVALID_RANGE_RATIO = 0.50
"""``from > to`` 条目占比超过这个值判废。"""

MAX_REPLACEMENT_RATIO = 0.15
"""U+FFFD 占比超过这个值判废。"""

DURATION_TOLERANCE_SECONDS = 15.0
DURATION_TOLERANCE_RATIO = 0.35
"""允许时间戳超出时长 ``duration * 0.35 + 15`` 秒；超出判废。"""

MIN_STEM_LENGTH_FOR_OWNER_CHECK = 20
"""stem 太短时不做归属校验——短随机串里查 cid 没有意义，容易误伤。

实测 B站 AI 字幕文件名是 ``{aid}{cid}.json``，aid 与 cid 各约 10 位，
加上扩展名约 25 字符；原先定 32 会把真实文件名全部跳过（等于这道闸形同不存在）。
定 20 既能覆盖真实文件名，又能放过 ``abc.json`` 这类短串。
"""


def parse_subtitle_url(sub_url):
    """把 ``//`` 协议相对地址补成 https，并剥掉查询串。"""
    url = str(sub_url or "").strip()
    if not url:
        return ""
    if url.startswith("//"):
        url = "https:" + url
    return url.split("?", 1)[0].split("#", 1)[0]


def subtitle_url_belongs_to(sub_url, cid):
    """AI 字幕 URL 是否属于当前 cid。

    返回 ``(判定, 原因)``：

    - ``True``  确定属于（stem 里含 cid）
    - ``None``  无法判定（stem 太短、没有 cid、URL 为空）——**放行**
    - ``False`` 确定不属于（长 stem 里找不到 cid）
    """
    url = parse_subtitle_url(sub_url)
    if not url or not str(cid or "").strip():
        return None, "no_url_or_cid"
    stem = url.rsplit("/", 1)[-1]
    if len(stem) < MIN_STEM_LENGTH_FOR_OWNER_CHECK:
        return None, "stem_too_short"
    # B站 AI 字幕文件名是 aid+cid 直接拼接，cid 一定出现在 stem 里。
    if str(cid).strip() in stem:
        return True, "cid_in_stem"
    return False, "cid_missing_in_stem"


def track_priority(lan):
    """轨道优先级：数值越小越优先。

    ``zh-CN`` / ``zh-Hans`` 这类简体手工字幕最可信；``ai-zh`` 是机器生成；
    其它 ``zh*``（繁体等）再次；最后才是兜底。
    """
    value = str(lan or "").strip().lower().replace("_", "-")
    if not value:
        return 90
    if value in {"zh-cn", "zh-hans", "zh-hans-cn"}:
        return 0
    if "ai" in value and ("zh" in value or "cn" in value):
        return 10
    if value.startswith("zh") or value.startswith("cn"):
        return 20
    if "zh" in value or "cn" in value:
        return 30
    return 90


def order_tracks(subtitles):
    """按优先级稳定排序（同档保持原始顺序）。"""
    rows = [s for s in (subtitles or []) if isinstance(s, dict)]
    return sorted(rows, key=lambda s: track_priority(s.get("lan")))


def _replacement_ratio(text):
    if not text:
        return 0.0
    bad = text.count("\ufffd")
    return bad / max(1, len(text))


def validate_segments(segments, duration=0.0):
    """校验时间轴与文本健全性。返回 ``(是否通过, 原因)``。

    只在**确定性**判废时才返回 False；数据不足一律通过。
    """
    rows = [s for s in (segments or []) if isinstance(s, dict)]
    if not rows:
        return False, "empty_segments"

    total = len(rows)
    descents = 0
    invalid_ranges = 0
    max_end = 0.0
    previous_begin = None
    text_parts = []

    for row in rows:
        try:
            begin = float(row.get("from") or 0.0)
            end = float(row.get("to") or 0.0)
        except (TypeError, ValueError):
            invalid_ranges += 1
            continue
        if begin < 0 or end < 0:
            invalid_ranges += 1
        if end < begin:
            invalid_ranges += 1
        if previous_begin is not None and begin < previous_begin:
            descents += 1
        previous_begin = begin
        max_end = max(max_end, end)
        text_parts.append(str(row.get("text") or ""))

    if invalid_ranges / total > MAX_INVALID_RANGE_RATIO:
        return False, "invalid_time_range"
    if descents / total > MAX_DESCENT_RATIO:
        return False, "timestamps_out_of_order"

    try:
        total_seconds = float(duration or 0.0)
    except (TypeError, ValueError):
        total_seconds = 0.0
    if total_seconds > 0:
        ceiling = total_seconds * (1.0 + DURATION_TOLERANCE_RATIO) + DURATION_TOLERANCE_SECONDS
        if max_end > ceiling:
            return False, "timestamps_exceed_duration"

    if _replacement_ratio("".join(text_parts)) > MAX_REPLACEMENT_RATIO:
        return False, "text_encoding_broken"

    return True, "ok"
