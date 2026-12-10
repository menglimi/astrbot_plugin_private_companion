"""历史记录查询：把 ``watch_log.json`` 的条目过滤、分页、统计。

纯函数，不读文件、不碰插件实例 —— 便于单测，也让 ``webui_bridge`` 只负责搬数据。

数据来源是 ``core/watch_log.py``：主文件保留最近窗口，更早的条目按月归档在
``data/watch_log_archive/YYYY-MM.json``。调用方用 ``load_watch_entries()`` 取全量再传进来。
"""

from __future__ import annotations

from typing import Any, Iterable

MAX_LIMIT = 100
"""单页上限，防止前端一次拉太多。"""

_DEFAULT_LIMIT = 24

# 展示用字段：不把 preference_signals / diagnostic 这类长字段塞进列表
_LIST_FIELDS = (
    "time",
    "bvid",
    "title",
    "up_name",
    "up_mid",
    "score",
    "score_reason",
    "mood",
    "comment",
    "review",
    "pic",
    "tname",
    "source",
    "source_detail",
    "manual",
    "content_summary",
    "analysis_basis",
    "recommend_reason",
    "recommended_at",
)


def is_recommended(entry: dict) -> bool:
    """是否真的推荐过给主人（三种渠道任一）。"""
    actions = entry.get("actions")
    if not isinstance(actions, list):
        return False
    return any("推荐给主人" in str(action or "") for action in actions)


# 「拿不到内容」这一类：视频本身没字幕也没画面，重试注定一样。
# 它们不该占用 PROACTIVE_FAILED_WATCH_MAX 的额度，也不该给重试按钮。
_UNUSABLE_STAGES = {"content", "video_id", "frames"}


def failure_stage(entry: dict) -> str:
    """失败发生在哪一环（content / evaluation_schema / model_request …）。"""
    diagnostic = entry.get("diagnostic") or {}
    return str(diagnostic.get("stage") or "") if isinstance(diagnostic, dict) else ""


def is_failed(entry: dict) -> bool:
    """这一条是不是「评价失败」——失败条目没有可信分数，列表里要能区分出来。"""
    return str(entry.get("evaluation_status") or "") == "failed"


_ENV_FAILURE_STAGES = {"vision_config", "frame_model", "vision", "download", "frames", "summary"}
"""这些是「环境/配置」造成的断点：配好视觉模型、等额度恢复、网络好了就能重试。"""


def _has_env_failure(entry: dict) -> bool:
    errors = (entry.get("diagnostic") or {}).get("media_errors") or []
    return any(
        isinstance(err, dict) and str(err.get("stage") or "") in _ENV_FAILURE_STAGES
        for err in errors
    )


def is_unusable(entry: dict) -> bool:
    """失败原因是「这条视频没有可分析的内容」，且不是环境问题造成的。

    配了视觉模型时，无字幕也能靠画面——只要画面侧是环境类失败（没配、
    模型报错、下载失败），就仍有救，不能标成「不可重试」。
    """
    if not is_failed(entry) or failure_stage(entry) not in _UNUSABLE_STAGES:
        return False
    return not _has_env_failure(entry)


def is_retryable(entry: dict) -> bool:
    """值不值得给一个重试按钮。"""
    if not is_failed(entry):
        return False
    stage = failure_stage(entry)
    if stage in ("content", "frames"):
        return _has_env_failure(entry)
    if stage == "video_id":
        return False
    return True


_MEDIA_STAGE_LABELS = {
    "subtitles": "未取得可用字幕",
    "download": "视频下载失败",
    "frames": "未截取到画面",
    "vision_config": "视觉模型不可用",
    "frame_model": "视觉模型调用失败",
    "vision": "画面分析失败",
    "summary": "内容概括失败",
    "video_id": "缺少视频编号",
}


def _media_failure_summary(entry: dict, limit: int = 3) -> str:
    """从 media_errors 里提炼断点，例如「未取得可用字幕、视频下载失败」。"""
    errors = (entry.get("diagnostic") or {}).get("media_errors") or []
    labels: list[str] = []
    for err in errors:
        if not isinstance(err, dict):
            continue
        label = _MEDIA_STAGE_LABELS.get(str(err.get("stage") or ""))
        if label and label not in labels:
            labels.append(label)
        if len(labels) >= limit:
            break
    return "、".join(labels)


def failure_hint(entry: dict) -> str:
    """把 diagnostic 翻成一句可读的失败说明，直接显示在卡片上。

    只陈述实际断点，不预设「没有画面」——配了视觉模型却调用失败时，
    要能看出是模型的问题还是素材的问题。
    """
    if not is_failed(entry):
        return ""
    stage = failure_stage(entry)
    reason = str((entry.get("diagnostic") or {}).get("reason") or "")
    if stage in ("content", "frames"):
        detail = _media_failure_summary(entry)
        suffix = f"（{detail}）" if detail else ""
        tail = "可重试" if _has_env_failure(entry) else "重试结果预计相同"
        return f"未取得可用内容{suffix}，{tail}"
    if stage == "video_id":
        return "缺少视频编号，无法重新分析"
    if stage == "evaluation_schema":
        if reason == "invalid_json":
            return "模型输出无法解析为 JSON，可重试"
        return "评价字段不符合协议，可重试"
    if stage == "model_request":
        return "模型调用失败（额度或冷却），可稍后重试"
    if stage == "summary":
        return "内容概括未返回，可重试"
    return "可重试" if is_retryable(entry) else "不建议重试"


def _to_float(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _norm(text) -> str:
    return str(text or "").strip().lower()


def _matches(entry: dict, *, min_score, max_score, mood, source, recommended, failed, q, since, until) -> bool:
    if min_score is not None or max_score is not None:
        score = _to_float(entry.get("score"))
        if score is None:
            return False
        if min_score is not None and score < min_score:
            return False
        if max_score is not None and score > max_score:
            return False

    if mood and _norm(entry.get("mood")) != _norm(mood):
        return False
    if source and _norm(entry.get("source")) != _norm(source):
        return False
    if recommended is not None and is_recommended(entry) != recommended:
        return False
    if failed is not None and is_failed(entry) != failed:
        return False

    time_text = str(entry.get("time") or "")
    if since and time_text < since:
        return False
    if until and time_text > until:
        return False

    if q:
        needle = _norm(q)
        haystack = " ".join(
            _norm(entry.get(key))
            for key in ("title", "up_name", "comment", "review", "score_reason", "tname")
        )
        if needle not in haystack:
            return False
    return True


def _public_entry(entry: dict) -> dict:
    item = {key: entry.get(key) for key in _LIST_FIELDS}
    item["recommended"] = is_recommended(entry)
    item["failed"] = is_failed(entry)
    # 前端靠这三项决定：显示什么原因、给不给重试按钮
    item["failure_stage"] = failure_stage(entry)
    item["failure_hint"] = failure_hint(entry)
    item["retryable"] = is_retryable(entry)
    # 分数统一成数字，前端不必再判空
    item["score"] = _to_float(entry.get("score")) or 0.0
    return item


def summarize(entries: Iterable[dict], *, today_prefix: str = "") -> dict:
    """给筛选后的结果算几个数字，用于页面顶部概览。"""
    items = list(entries)
    scores = [_to_float(e.get("score")) for e in items]
    scores = [s for s in scores if s is not None and s > 0]
    return {
        "total": len(items),
        "average_score": round(sum(scores) / len(scores), 2) if scores else 0.0,
        "today": sum(1 for e in items if str(e.get("time") or "").startswith(today_prefix))
        if today_prefix
        else 0,
        "recommended": sum(1 for e in items if is_recommended(e)),
        "failed": sum(1 for e in items if is_failed(e)),
    }


def query_history(
    entries: Any,
    *,
    offset: int = 0,
    limit: int = _DEFAULT_LIMIT,
    min_score=None,
    max_score=None,
    mood: str = "",
    source: str = "",
    recommended: bool | None = None,
    failed: bool | None = None,
    q: str = "",
    since: str = "",
    until: str = "",
    today_prefix: str = "",
) -> dict:
    """过滤 + 排序 + 分页。

    排序按 ``time`` 字符串倒序（格式固定为 ``YYYY-MM-DD HH:MM``，字典序即时间序）。
    """
    rows = [e for e in (entries if isinstance(entries, list) else []) if isinstance(e, dict)]

    filtered = [
        e
        for e in rows
        if _matches(
            e,
            min_score=min_score,
            max_score=max_score,
            mood=mood,
            source=source,
            recommended=recommended,
            failed=failed,
            q=q,
            since=since,
            until=until,
        )
    ]
    filtered.sort(key=lambda e: str(e.get("time") or ""), reverse=True)

    try:
        offset = max(0, int(offset))
    except (TypeError, ValueError):
        offset = 0
    # 注意：不能用 `limit or 默认值`——limit=0 是合法输入，意图是「只要 1 条」，
    # 而 `0 or 24` 会静默变成 24。
    try:
        limit = _DEFAULT_LIMIT if limit is None else int(limit)
    except (TypeError, ValueError):
        limit = _DEFAULT_LIMIT
    limit = max(1, min(MAX_LIMIT, limit))
    page = filtered[offset : offset + limit]

    return {
        "total": len(filtered),
        "offset": offset,
        "limit": limit,
        "stats": summarize(filtered, today_prefix=today_prefix),
        "items": [_public_entry(e) for e in page],
    }


def find_entry(entries: Any, bvid: str) -> dict | None:
    """按 BV 号取单条（重复出现时取最新那条）。"""
    target = str(bvid or "").strip()
    if not target:
        return None
    rows = [
        e
        for e in (entries if isinstance(entries, list) else [])
        if isinstance(e, dict) and str(e.get("bvid") or "") == target
    ]
    if not rows:
        return None
    rows.sort(key=lambda e: str(e.get("time") or ""), reverse=True)
    latest = rows[0]
    detail = dict(latest)
    detail["recommended"] = is_recommended(latest)
    detail["failed"] = is_failed(latest)
    detail["score"] = _to_float(latest.get("score")) or 0.0
    detail["seen_times"] = len(rows)
    return detail
