"""番剧与关注动态：查得到什么、怎么把结果裁到能塞进一次调用的尺寸。

镜像那边的 ``BangumiMixin`` / ``BilibiliAPIMixin`` 已经把 B 站返回压过一遍了，
但还带着不少调用方用不上的字段（封面 URL、staff、cv、各种 stat），而且没有上限。
这一层只做两件事：**挑出该给的字段**、**按上限截断**。

全是纯函数——传进去列表，拿回来列表。不读文件、不碰网络。
"""

from __future__ import annotations

from typing import Any, Iterable


MAX_TITLES = 8
"""一次搜索给几条。再多调用方也看不完。"""
MAX_EPISODES = 60
"""详情里最多列几集。长番上百集，列全了没意义。"""
MAX_TIMELINE_DAYS = 7
MAX_TIMELINE_PER_DAY = 12
MAX_DYNAMICS = 20
MAX_TEXT = 300


def _int(value: Any, default: int = 0) -> int:
    try:
        return int(value or default)
    except (TypeError, ValueError):
        return default


def _text(value: Any, limit: int = MAX_TEXT) -> str:
    return str(value or "").strip()[:limit]


def _score(value: Any) -> float:
    """评分。同族接口里有 ``"9.9分"`` 这种字符串，直接 float() 会抛。

    抛出去的话，异常消息会被塞进 ``NativeBiliError``，而宿主对错误码要求
    ``[a-z][a-z0-9_]{0,95}``——带空格和引号必然不匹配，整条响应构造会崩。
    所以这里一律降级成 0，不让它冒泡。
    """
    if isinstance(value, bool):
        return 0.0
    if isinstance(value, (int, float)):
        return round(float(value), 1)
    text = str(value or "").strip().rstrip("分")
    try:
        return round(float(text), 1)
    except (TypeError, ValueError):
        return 0.0


def search_results(items: Iterable[Any], *, limit: int = MAX_TITLES) -> list[dict]:
    """番剧搜索结果。``season_id`` 是后续查详情要用的那个 id。"""
    out = []
    for raw in items or ():
        if not isinstance(raw, dict):
            continue
        season_id = _int(raw.get("season_id") or raw.get("media_id"))
        title = _text(raw.get("title"), 120)
        if not season_id or not title:
            continue
        out.append({
            "season_id": season_id,
            "title": title,
            "type": _text(raw.get("season_type_name"), 16) or "番剧",
            "score": _score(raw.get("score")),
            "episodes": _int(raw.get("ep_size")),
            "area": _text(raw.get("areas"), 40),
            "style": _text(raw.get("styles"), 40),
            "summary": _text(raw.get("desc"), 150),
        })
        if len(out) >= max(1, int(limit or MAX_TITLES)):
            break
    return out


def trending(items: Iterable[Any], *, limit: int = MAX_TITLES) -> list[dict]:
    """番剧排行榜。与搜索结果同形，多个「更新到第几集」——选番时用来判断值不值得追。"""
    out = []
    for raw in items or ():
        if not isinstance(raw, dict):
            continue
        season_id = _int(raw.get("season_id"))
        title = _text(raw.get("title"), 120)
        if not season_id or not title:
            continue
        out.append({
            "season_id": season_id,
            "title": title,
            "score": _score(raw.get("score")),
            "badge": _text(raw.get("badge"), 16),
            "new_ep": _text(raw.get("new_ep_desc"), 32),
            "followers": _int(raw.get("stat_follow")),
            "views": _int(raw.get("stat_view")),
        })
        if len(out) >= max(1, int(limit or MAX_TITLES)):
            break
    return out


def detail_episodes(items: Iterable[Any], *, limit: int = MAX_EPISODES) -> list[dict]:
    out = []
    for raw in items or ():
        if not isinstance(raw, dict):
            continue
        ep_id = _int(raw.get("ep_id"))
        if not ep_id:
            continue
        out.append({
            "ep_id": ep_id,
            "index": _text(raw.get("ep_index"), 16),
            "title": _text(raw.get("long_title") or raw.get("title"), 60),
            "badge": _text(raw.get("badge"), 16),
            "minutes": _int(raw.get("duration")),
        })
        if len(out) >= max(1, int(limit or MAX_EPISODES)):
            break
    return out


def detail(raw: Any, *, episode_limit: int = MAX_EPISODES) -> dict | None:
    """番剧详情。缺 ``season_id`` 就当没查到——那种结果调用方没法继续用。"""
    if not isinstance(raw, dict):
        return None
    season_id = _int(raw.get("season_id"))
    if not season_id:
        return None
    return {
        "season_id": season_id,
        "title": _text(raw.get("title"), 120),
        "score": _score(raw.get("score")),
        "total_episodes": _int(raw.get("total_ep")),
        "new_episode": _text(raw.get("new_ep_desc"), 40),
        "area": _text(raw.get("areas"), 40),
        "style": _text(raw.get("styles"), 40),
        "summary": _text(raw.get("evaluate"), 300),
        "views": _int(raw.get("stat_views")),
        "episodes": detail_episodes(raw.get("episodes"), limit=episode_limit),
    }


def timeline(rows: Iterable[Any], *, max_days: int = MAX_TIMELINE_DAYS,
             per_day: int = MAX_TIMELINE_PER_DAY) -> list[dict]:
    """放送表，按天归拢。

    上游两个接口（v1/v2）都返回**扁平行，一行一集**，``date`` 在每行上重复；
    这里按第一次出现的顺序分组，不是读嵌套的 ``episodes``。
    """
    order: list[str] = []
    grouped: dict[str, list[dict]] = {}
    day_cap = max(1, int(max_days or MAX_TIMELINE_DAYS))
    per_cap = max(1, int(per_day or MAX_TIMELINE_PER_DAY))
    for entry in rows or ():
        if not isinstance(entry, dict):
            continue
        date = _text(entry.get("date"), 16)
        if not date:
            continue
        if date not in grouped:
            if len(order) >= day_cap:
                continue  # 天数已经满了，后面即使有新日期也不再收
            order.append(date)
            grouped[date] = []
        bucket = grouped[date]
        if len(bucket) >= per_cap:
            continue
        title = _text(entry.get("title"), 80)
        if not title:
            continue
        bucket.append({
            "title": title,
            "index": _text(entry.get("ep_index"), 16),
            "published": bool(entry.get("published")),
        })
    return [{"date": date, "episodes": grouped[date]}
            for date in order if grouped[date]]


def followed(items: Iterable[Any], *, limit: int = MAX_TITLES) -> list[dict]:
    """追番列表里「有新一集」的那些。

    只留 ``new_ep_index`` 非空的——「在追」不等于「更新了」，全量返回等于没筛。
    上游条目里没有 ``score``，所以这里也不给，别拿一个恒 0 的字段糊弄调用方。
    """
    out = []
    for raw in items or ():
        if not isinstance(raw, dict):
            continue
        season_id = _int(raw.get("season_id"))
        if not season_id:
            continue
        new_episode = _text(raw.get("new_ep_index") or raw.get("new_ep_desc")
                            or raw.get("index_show"), 40)
        if not new_episode:
            continue  # 没有新一集就不占位置
        out.append({
            "season_id": season_id,
            "title": _text(raw.get("title"), 120),
            "new_episode": new_episode,
        })
        if len(out) >= max(1, int(limit or MAX_TITLES)):
            break
    return out


def dynamics(items: Iterable[Any], *, limit: int = MAX_DYNAMICS) -> list[dict]:
    """关注的人今天发了什么。

    视频投稿带上 bvid——她如果感兴趣可以直接顺着看；纯文字动态只留正文。
    """
    out = []
    for raw in items or ():
        if not isinstance(raw, dict):
            continue
        up_name = _text(raw.get("up_name"), 40)
        if not up_name:
            continue
        text = _text(raw.get("text"))
        video = _text(raw.get("video_title"), 120)
        live = _text(raw.get("live_title"), 80)
        if not (text or video or live):
            continue  # 没内容（纯图片/转发）就不占位置
        out.append({
            "up_name": up_name,
            "up_mid": _text(raw.get("up_mid"), 24),
            "text": text,
            "video_title": video,
            "video_bvid": _text(raw.get("video_bvid"), 24),
            "live_title": live,
            "posted": _text(raw.get("pub_time"), 24),
            "images": len(raw.get("image_urls") or ()),
        })
        if len(out) >= max(1, int(limit or MAX_DYNAMICS)):
            break
    return out


def describe(dynamics_list: Iterable[dict]) -> str:
    """把动态列表压成一句可读的摘要，给她自己的话当素材。"""
    parts = []
    for item in dynamics_list or ():
        who = item.get("up_name") or ""
        if item.get("video_title"):
            parts.append(f"{who} 发了视频《{item['video_title']}》")
        elif item.get("live_title"):
            parts.append(f"{who} 开播了：{item['live_title']}")
        elif item.get("text"):
            parts.append(f"{who}：{item['text'][:60]}")
    return "；".join(parts)
