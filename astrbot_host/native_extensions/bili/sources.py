"""她能从哪些地方挑到视频看。

每个来源都是「一次 HTTP 调用 + 字段映射 + 过滤」，不依赖任何 mixin——传进来的
``host`` 只需要有 ``_http_get``、``_get_up_latest_video``、``search_bilibili_videos``、
``get_followings`` 和 ``config``。这样它们既能在宿主里跑，也能在测试里用桩跑。

来源分五类，对应配额里的 fav / follow / search / pool：
- **fav**  她被人投喂的收藏夹，按收藏顺序，优先级最高
- **follow** 特关 UP 的最新一条（不看日期）+ 关注里今天更新的
- **search** 按搜索词搜，词由模型或兜底逻辑给
- **pool**  公开池：热门 / 每周必看 / 入站必刷 / 排行榜 / 首页推荐 / 分区最新
"""

from __future__ import annotations

import asyncio
import random
import re
from typing import Any, Iterable

from .source.core.config import BILI_ZONES


MIN_VIEWS = 10000
"""热门与分区最新只收播放量过万的，避免把刚发布的零播放推上来。"""

RCmd_PAGE_SIZE = 12
"""首页推荐接口 ps 超过 14 直接返 -400，取 12 留余量。"""

TITLE_SIMILAR = 0.75
"""标题去重阈值。故意取高——宁可漏合并，不误删。"""

MAX_TITLE_COMPARE = 200
"""标题相似度是 O(n²)，只比前 200 条，其余原样保留。"""

FOLLOW_THROTTLE = (0.5, 1.5)
"""逐个查关注 UP 时的间隔。"""

FOLLOW_BUDGET_SECONDS = 20.0
"""扫关注的硬预算。50 个 UP × 1 秒能拖掉近一分钟，选片不该等那么久。"""

VIDEO_POOL_ALIASES = {
    "popular": "popular", "hot": "popular", "热门": "popular", "综合热门": "popular",
    "rcmd": "rcmd", "recommend": "rcmd", "推荐": "rcmd",
    "首页推荐": "rcmd", "个性推荐": "rcmd",
    "weekly": "weekly", "每周必看": "weekly", "周必看": "weekly",
    "precious": "precious", "入站必刷": "precious", "必刷": "precious",
    "ranking": "ranking", "rank": "ranking", "排行": "ranking",
    "排行榜": "ranking", "分区排行": "ranking",
    "newlist": "newlist", "new": "newlist", "最新": "newlist",
    "新稿件": "newlist", "分区最新": "newlist",
}

FALLBACK_TIDS = (17, 160, 211, 3, 13, 167, 36, 129)
"""口味不足时用来兜底的分区：单机游戏、生活、美食、音乐、番剧、国创、知识、舞蹈。"""

_HTML = re.compile(r"<[^>]+>")
_SPACES = re.compile(r"\s+")
_ZONE_NOISE = re.compile(r"[\s_\-·・/\\]+")
_FAV_ID = re.compile(r"(?:fid|media_id)=(\d+)")


# ── 分区表 ────────────────────────────────────────────────────────────────

def normalize_zone(name: Any) -> str:
    return _ZONE_NOISE.sub("", str(name or "").strip().lower())


def zone_maps() -> tuple[dict, dict]:
    """主分区名 → tid，子分区名 → tid。平铺，子分区覆盖同名键。"""
    main, child = {}, {}
    for tid, zone in BILI_ZONES.items():
        main[normalize_zone(zone["name"])] = int(tid)
        for sub, label in (zone.get("children") or {}).items():
            child[normalize_zone(label)] = int(sub)
    main[normalize_zone("全站")] = 0
    return main, child


def zone_names() -> dict[int, str]:
    """tid → 中文名。「全站」恒为 0。"""
    names = {0: "全站"}
    for tid, zone in BILI_ZONES.items():
        names[int(tid)] = zone["name"]
        for sub, label in (zone.get("children") or {}).items():
            names[int(sub)] = label
    return names


def tname_to_tid() -> dict[str, int]:
    """口味判定用的中文分区名 → tid。"""
    main, child = zone_maps()
    mapping = {name: tid for name, tid in main.items()}
    mapping.update(child)
    return mapping


# ── 视频池配置解析 ────────────────────────────────────────────────────────

def parse_pool_ids(raw: Any, *, prefer: str = "main") -> list[int]:
    """把「游戏 / 17 / 单机游戏,电子竞技」这类值解析成 tid 列表。"""
    if raw in (None, ""):
        return []
    main, child = zone_maps()
    first, second = (main, child) if prefer == "main" else (child, main)
    ids: list[int] = []
    for item in re.split(r"[,，、\s]+", str(raw)):
        item = item.strip()
        if not item:
            continue
        if item.isdigit():
            ids.append(int(item))
            continue
        key = normalize_zone(item)
        found = first.get(key)
        if found is None:
            found = second.get(key)
        if found is not None:
            ids.append(found)
    return ids


def resolve_pool_spec(raw: Any) -> tuple[str, list[int]]:
    """把一条池配置解析成 ``(池名, tid 列表)``。

    支持 ``popular`` / ``热门`` / ``ranking:游戏`` / ``171`` 这几种写法；
    认不出来的返回 ``("unknown", [])``，由调用方跳过并记日志。
    """
    text = str(raw or "").strip()
    if not text:
        return "popular", []
    head, _, value = text.partition(":") if ":" in text else text.partition("：")
    alias = VIDEO_POOL_ALIASES.get(normalize_zone(head))
    if alias in ("popular", "rcmd", "weekly", "precious"):
        return alias, []
    if alias == "ranking":
        return "ranking", parse_pool_ids(value, prefer="main") or [0]
    if alias == "newlist":
        return "newlist", parse_pool_ids(value, prefer="child")
    if head.isdigit():
        return "ranking", [int(head)]
    main, child = zone_maps()
    key = normalize_zone(head)
    if key in main:
        return "ranking", [main[key]]
    if key in child:
        return "newlist", [child[key]]
    return "unknown", []


def parse_fav_folders(raw: Any) -> list[str]:
    """收藏夹配置：纯数字 media_id，或带 ``fid=`` / ``media_id=`` 的分享链接。"""
    ids: list[str] = []
    for item in raw or ():
        text = str(item or "").strip()
        if not text:
            continue
        if text.isdigit():
            ids.append(text)
            continue
        found = _FAV_ID.search(text)
        if found:
            ids.append(found.group(1))
    return list(dict.fromkeys(ids))


# ── 去重 ──────────────────────────────────────────────────────────────────

def _popularity(item: dict) -> int:
    for key in ("view", "play"):
        try:
            return int(item.get(key) or 0)
        except (TypeError, ValueError):
            continue
    return 0


def dedupe_by_bvid(items: Iterable[dict]) -> list[dict]:
    """同一 BV 只留播放量最高的那份，按首次出现顺序输出。"""
    order: list[str] = []
    best: dict[str, dict] = {}
    loose: list[dict] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        bvid = str(item.get("bvid") or "").strip()
        if not bvid:
            loose.append(item)
            continue
        if bvid not in best:
            order.append(bvid)
            best[bvid] = item
        elif _popularity(item) > _popularity(best[bvid]):
            best[bvid] = item
    return [best[bvid] for bvid in order] + loose


def _title_key(title: Any) -> str:
    return re.sub(r"[\s\W_]+", "", str(title or "")).lower()


def _title_similarity(left: str, right: str) -> float:
    if not left or not right:
        return 0.0
    a = {left[i:i + 2] for i in range(max(1, len(left) - 1))}
    b = {right[i:i + 2] for i in range(max(1, len(right) - 1))}
    if not a or not b:
        return 1.0 if left == right else 0.0
    return len(a & b) / len(a | b)


def dedupe_similar_titles(items: Iterable[dict],
                          threshold: float = TITLE_SIMILAR) -> list[dict]:
    """标题过像的只留播放量高的那条，其余不动。"""
    kept: list[dict] = []
    compared = 0
    for item in sorted(items, key=_popularity, reverse=True):
        if not isinstance(item, dict):
            continue
        title = _title_key(item.get("title"))
        if title and compared < MAX_TITLE_COMPARE:
            compared += 1
            if any(_title_similarity(title, _title_key(other.get("title"))) >= threshold
                   for other in kept):
                continue
        kept.append(item)
    return kept


def apply_pool_weights(buckets: dict[str, list[dict]], weights: Any) -> list[dict]:
    """按 ``"popular:3"`` 这类配置裁剪每个池的数量，每池至少留 1 条。"""
    parsed: dict[str, float] = {}
    for item in weights or ():
        name, _, value = str(item or "").partition(":")
        if not name:
            continue
        try:
            number = float(value)
        except (TypeError, ValueError):
            number = 1.0
        parsed[normalize_zone(name)] = max(0.0, number)
    if not parsed or not buckets:
        return [item for items in buckets.values() for item in items]
    scale = max(parsed.values()) or 1.0
    merged: list[dict] = []
    for name, items in buckets.items():
        keep = max(1, round(len(items) * parsed.get(normalize_zone(name), 1.0) / scale))
        merged.extend(items[:keep])
    return merged


# ── 单次抓取 ──────────────────────────────────────────────────────────────

async def _data(host: Any, url: str, params: dict) -> dict:
    """取一次接口数据；任何失败都当空结果，不让一个源拖垮整轮。"""
    try:
        payload, _ = await host._http_get(url, params=params)
    except Exception:  # noqa: BLE001 - 单个源失败不影响其余
        return {}
    if not isinstance(payload, dict) or payload.get("code") != 0:
        return {}
    return payload.get("data") or {}


def _video(raw: dict, *, up: str = "owner", title: str = "title") -> dict[str, Any]:
    return {
        "bvid": str(raw.get("bvid") or "").strip(),
        "title": raw.get(title, ""),
        "desc": raw.get("desc", "") or "",
        "up_name": (raw.get(up) or {}).get("name", ""),
        "up_mid": (raw.get(up) or {}).get("mid", 0),
        "pubdate": raw.get("pubdate", 0) or 0,
        "pic": raw.get("pic", "") or "",
        "view": int((raw.get("stat") or {}).get("view", 0) or 0),
        "tname": raw.get("tname", "") or "",
    }


async def hot(host: Any, min_pubdate: int = 0) -> list[dict]:
    data = await _data(host, "https://api.bilibili.com/x/web-interface/popular",
                       {"ps": 50, "pn": random.randint(1, 5)})
    items = []
    for raw in data.get("list") or ():
        video = _video(raw)
        if video["view"] >= MIN_VIEWS and int(video["pubdate"] or 0) >= min_pubdate:
            items.append(video)
    return items


async def newlist(host: Any, tid: int, min_pubdate: int = 0) -> list[dict]:
    data = await _data(host, "https://api.bilibili.com/x/web-interface/newlist",
                       {"rid": tid, "ps": 50, "pn": 1, "type": 0})
    items = []
    for raw in data.get("archives") or ():
        if not isinstance(raw, dict) or "owner" not in raw:
            continue
        video = _video(raw)
        if video["view"] >= MIN_VIEWS and int(video["pubdate"] or 0) >= min_pubdate:
            items.append(video)
    unique = dedupe_by_bvid(items)
    unique.sort(key=lambda item: item.get("view", 0), reverse=True)
    return unique


async def weekly(host: Any) -> list[dict]:
    series = await _data(host, "https://api.bilibili.com/x/web-interface/popular/series/list",
                         {"page_size": 1, "page_number": 1})
    listing = series.get("list") or []
    if not listing:
        return []
    number = listing[0].get("number", 1)
    data = await _data(host, "https://api.bilibili.com/x/web-interface/popular/series/one",
                       {"number": number})
    return [_video(raw) for raw in data.get("list") or () if isinstance(raw, dict)]


async def precious(host: Any) -> list[dict]:
    data = await _data(host, "https://api.bilibili.com/x/web-interface/popular/precious",
                       {"page_size": 50, "page": 1})
    return [_video(raw) for raw in data.get("list") or () if isinstance(raw, dict)]


async def ranking(host: Any, rid: int = 0) -> list[dict]:
    data = await _data(host, "https://api.bilibili.com/x/web-interface/ranking/v2",
                       {"rid": rid, "type": "all"})
    return [_video(raw) for raw in data.get("list") or () if isinstance(raw, dict)]


async def rcmd(host: Any) -> list[dict]:
    data = await _data(host, "https://api.bilibili.com/x/web-interface/index/top/rcmd",
                       {"fresh_type": 4, "ps": RCmd_PAGE_SIZE,
                        "fresh_idx": random.randint(1, 20),
                        "fresh_idx_1h": random.randint(1, 10), "version": 1})
    items = []
    for raw in data.get("item") or ():
        if not isinstance(raw, dict) or raw.get("goto") != "av":
            continue  # 广告、直播、番剧混在这个列表里
        items.append(_video(raw))
    return items


async def pool(host: Any, specs: Any = None, min_pubdate: int = 0) -> list[dict]:
    """公开池：按配置分派到各个接口，再按权重裁剪、去重。"""
    config = getattr(host, "config", {}) or {}
    raw_specs = specs if specs is not None else config.get("proactive_video_pools",
                                                           ["popular"])
    if not raw_specs:
        raw_specs = ["popular"]
    buckets: dict[str, list[dict]] = {}
    for spec in raw_specs:
        name, ids = resolve_pool_spec(spec)
        if name == "unknown":
            continue
        bucket = buckets.setdefault(name, [])
        if name == "popular":
            bucket.extend(await hot(host, min_pubdate))
        elif name == "weekly":
            bucket.extend(await weekly(host))
        elif name == "precious":
            bucket.extend(await precious(host))
        elif name == "rcmd":
            bucket.extend(await rcmd(host))
        elif name == "ranking":
            for rid in (ids or [0]):
                bucket.extend(await ranking(host, rid))
        elif name == "newlist":
            for tid in ids:
                bucket.extend(await newlist(host, tid, min_pubdate))
    merged = apply_pool_weights(buckets, config.get("proactive_pool_weights"))
    merged = dedupe_by_bvid(merged)
    if config.get("dedupe_similar_titles", False):
        merged = dedupe_similar_titles(merged)
    return merged


async def fav(host: Any, folders: Any = None) -> list[dict]:
    """被人投喂的收藏夹：只取第 1 页 20 条，保持收藏顺序。"""
    config = getattr(host, "config", {}) or {}
    media_ids = parse_fav_folders(
        folders if folders is not None else config.get("proactive_fav_folders"))
    items: list[dict] = []
    for media_id in media_ids:
        data = await _data(host, "https://api.bilibili.com/x/v3/fav/resource/list",
                           {"media_id": media_id, "pn": 1, "ps": 20, "platform": "web"})
        for raw in data.get("medias") or ():
            if not isinstance(raw, dict):
                continue
            # attr 非 0 是失效视频，留着只会让后面下载全 404
            if int(raw.get("attr") or 0):
                continue
            bvid = str(raw.get("bvid") or "").strip()
            if not bvid:
                continue
            upper = raw.get("upper") or {}
            items.append({
                "bvid": bvid,
                "title": raw.get("title", ""),
                "desc": raw.get("intro", "") or "",
                "up_name": upper.get("name", ""),
                "up_mid": upper.get("mid", 0),
                "pubdate": raw.get("pubtime", 0) or 0,
                "pic": raw.get("cover", "") or "",
                "view": int((raw.get("cnt_info") or {}).get("play", 0) or 0),
                "tname": "",
            })
    return dedupe_by_bvid(items)


async def search(host: Any, keywords: Iterable[str], limit: int,
                 seen: Iterable[str] = ()) -> list[dict]:
    """按多个搜索词搜，轮转合并——任何单一关键词都不能先占满候选。"""
    queries = list(dict.fromkeys(
        str(word).strip() for word in keywords or () if str(word).strip()))[:3]
    if limit <= 0 or not queries:
        return []
    per_query = min(20, max(6, (limit // len(queries) + 1) * 2))
    known = {str(bvid) for bvid in seen or ()}
    buckets: list[list[dict]] = []
    for index, keyword in enumerate(queries):
        try:
            results = await host.search_bilibili_videos(keyword, ps=per_query)
        except Exception:  # noqa: BLE001 - 一个词失败继续其余
            results = []
        bucket: list[dict] = []
        for raw in (results or ())[:per_query]:
            if not isinstance(raw, dict):
                continue
            bvid = str(raw.get("bvid") or "").strip()
            if not bvid or bvid in known:
                continue
            known.add(bvid)
            bucket.append({
                "bvid": bvid,
                "title": _HTML.sub("", str(raw.get("title") or "")),
                "desc": str(raw.get("desc") or "")[:100],
                "up_name": raw.get("up_name") or raw.get("author") or "",
                "up_mid": raw.get("up_mid") or raw.get("mid") or 0,
                "pubdate": raw.get("pubdate") or 0,
                "pic": raw.get("pic") or "",
                "view": int(raw.get("view") or raw.get("play") or 0),
                "tname": raw.get("tname") or "",
                "_search_keyword": keyword,
            })
        random.shuffle(bucket)
        buckets.append(bucket)
        if index + 1 < len(queries):
            await asyncio.sleep(random.uniform(0.2, 0.5))
    merged: list[dict] = []
    for index in range(max((len(bucket) for bucket in buckets), default=0)):
        for bucket in buckets:
            if index < len(bucket):
                merged.append(bucket[index])
                if len(merged) >= limit:
                    return merged
    return merged


async def follow(host: Any, special_mids: Any = None, target: int = 6,
                 seen: Iterable[str] = ()) -> list[dict]:
    """特关的最新一条（不看日期）+ 关注里今天更新的。

    特关先跑并从关注里剔掉，避免对同一个 UP 请求两遍。
    """
    config = getattr(host, "config", {}) or {}
    raw_special = special_mids if special_mids is not None else config.get(
        "proactive_follow_uids", [])
    specials = [str(mid).strip() for mid in raw_special or () if str(mid).strip()]
    known = {str(bvid) for bvid in seen or ()}
    picked: list[dict] = []

    async def take(mid: str, *, today_only: bool) -> dict | None:
        try:
            video = await host._get_up_latest_video(mid)
        except Exception:  # noqa: BLE001 - 单个 UP 失败继续
            return None
        if not isinstance(video, dict):
            return None
        bvid = str(video.get("bvid") or "").strip()
        if not bvid or bvid in known:
            return None
        if today_only:
            try:
                pubdate = int(video.get("pubdate") or 0)
            except (TypeError, ValueError):
                pubdate = 0
            from datetime import datetime

            if not pubdate or datetime.fromtimestamp(pubdate).date() != datetime.now().date():
                return None
        known.add(bvid)
        video.setdefault("view", 0)
        video.setdefault("tname", "")
        return video

    for mid in specials:
        if len(picked) >= target:
            return picked
        video = await take(mid, today_only=False)
        if video is not None:
            picked.append(video)

    try:
        following = await host.get_followings()
    except Exception:  # noqa: BLE001 - 拿不到关注列表就当没有
        following = []
    remaining = [str(mid) for mid in following or ()
                 if str(mid) not in set(specials)]
    random.shuffle(remaining)
    deadline = asyncio.get_running_loop().time() + FOLLOW_BUDGET_SECONDS
    for mid in remaining:
        if len(picked) >= target:
            break
        if asyncio.get_running_loop().time() >= deadline:
            break  # 时间预算用完就停，剩下的下一轮再说
        video = await take(mid, today_only=True)
        if len(picked) < target and asyncio.get_running_loop().time() < deadline:
            await asyncio.sleep(random.uniform(*FOLLOW_THROTTLE))
        if video is not None:
            picked.append(video)
    return picked
