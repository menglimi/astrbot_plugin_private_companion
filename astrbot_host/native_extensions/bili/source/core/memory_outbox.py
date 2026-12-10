"""记忆推送外发件箱（P1）。

``core/mc_bridge.py`` 的降级原则是「失败即放弃、不缓冲不重试」——对「别把一轮
看视频搞挂」是对的，对「她记得看过什么」是错的：记忆插件那次不在 / 超时 / 抛异常，
这条观看就**永久缺失**，而 ``watch_log.json`` 里只剩一条没有记忆的空壳。
更麻烦的是 ``proactive.py`` 与 ``mc_bridge`` 是双写，谁成功谁失败没有账。

这里补的是**投递记账**，不是第二个真源：记忆插件仍是权威，outbox 只把
「本该送到但没送到」的条目补投一次，并在放弃时留下可查的痕迹。

状态（照 MaiBot 插件 cateye 的 ``video_watch/integrations/video_completion.py:13-74``
与陪伴插件的 ``bot_personal_outbox.py:23``）：

    pending      待投递
    retry        上次失败，等下次
    sent         已送达
    deduplicated 记忆插件侧已有同 id（幂等命中，等同送达）
    dead_letter  超过重试上限，放弃；原文保留供人工查
    invalid      本地就判定无效（缺必填），不投

硬上限：条目 400 条、单条重试 5 次。dead_letter 不自动清，由人看。
"""

from __future__ import annotations

import json
import os
import time
from typing import Any, Callable

from .config import MEMORY_OUTBOX_FILE
from .safe_logger import logger

MAX_ENTRIES = 400
MAX_ATTEMPTS = 5
MAX_DEAD_LETTERS = 120
"""超过这个数就把最老的 dead_letter 丢掉——它们是证据，不是档案。"""

PENDING_STATES = ("pending", "retry")
"""flush 只碰这两种。"""


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


class MemoryOutbox:
    """一个朴素的 JSON 落盘队列。单进程单线程写，不做锁。"""

    def __init__(self, path: str = MEMORY_OUTBOX_FILE):
        self.path = path

    # ── 读 ──
    def _load(self) -> dict:
        try:
            with open(self.path, encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            return {"entries": []}
        if not isinstance(data, dict) or not isinstance(data.get("entries"), list):
            return {"entries": []}
        return data

    def _save(self, data: dict) -> None:
        try:
            os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as handle:
                json.dump(data, handle, ensure_ascii=False, indent=1)
            os.replace(tmp, self.path)
        except OSError as exc:
            logger.debug(f"[BiliBot] 记忆外发件箱写盘失败: {exc}")

    # ── 写 ──
    def enqueue(self, kind: str, payload: dict, *, key: str = "", error: str = "") -> bool:
        """把一条没送到的记忆记下来。同 key 已在队列里就只更新错误信息。"""
        if not isinstance(payload, dict) or not payload.get("content"):
            return False
        data = self._load()
        entries = data["entries"]
        key = str(key or payload.get("memory_id") or "").strip()
        for item in entries:
            if key and str(item.get("key") or "") == key and item.get("state") in PENDING_STATES:
                item["state"] = "retry"
                item["attempts"] = int(item.get("attempts") or 0) + 1
                item["last_error"] = str(error)[:200]
                item["updated"] = _now()
                self._save(data)
                return True
        entries.append({
            "key": key,
            "kind": str(kind or "persona_life"),
            "payload": payload,
            "state": "pending",
            "attempts": 0,
            "last_error": str(error)[:200],
            "created": _now(),
            "updated": _now(),
        })
        self._trim(data)
        self._save(data)
        return True

    def _trim(self, data: dict) -> None:
        entries = data["entries"]
        live = [item for item in entries if item.get("state") in PENDING_STATES]
        dead = [item for item in entries if item.get("state") not in PENDING_STATES]
        if len(live) > MAX_ENTRIES:
            live = live[-MAX_ENTRIES:]
        if len(dead) > MAX_DEAD_LETTERS:
            dead = dead[-MAX_DEAD_LETTERS:]
        data["entries"] = live + dead

    def stats(self) -> dict:
        counts: dict[str, int] = {}
        for item in self._load()["entries"]:
            state = str(item.get("state") or "unknown")
            counts[state] = counts.get(state, 0) + 1
        return counts

    def pending(self) -> list[dict]:
        return [item for item in self._load()["entries"] if item.get("state") in PENDING_STATES]

    def mark(self, key: str, state: str, error: str = "") -> None:
        data = self._load()
        for item in data["entries"]:
            if str(item.get("key") or "") != str(key or ""):
                continue
            item["state"] = state
            item["updated"] = _now()
            if error:
                item["last_error"] = str(error)[:200]
        self._save(data)

    async def flush(self, sender: Callable[[str, dict], Any], *, limit: int = 20) -> dict:
        """把待投的条目逐条补送一次。``sender(kind, payload)`` 返回是否送到。"""
        data = self._load()
        targets = [i for i in data["entries"] if i.get("state") in PENDING_STATES][:limit]
        result = {"tried": 0, "sent": 0, "failed": 0, "dead": 0}
        if not targets:
            return result
        for item in targets:
            key = str(item.get("key") or "")
            result["tried"] += 1
            try:
                ok = await sender(str(item.get("kind") or "persona_life"), dict(item.get("payload") or {}))
            except Exception as exc:
                ok = False
                item["last_error"] = str(exc)[:200]
            item["attempts"] = int(item.get("attempts") or 0) + 1
            item["updated"] = _now()
            if ok:
                item["state"] = "sent"
                result["sent"] += 1
            elif item["attempts"] >= MAX_ATTEMPTS:
                item["state"] = "dead_letter"
                result["dead"] += 1
                logger.info(f"[BiliBot] 记忆补投放弃（{item['attempts']} 次）: {key or '无 id'}")
            else:
                item["state"] = "retry"
                result["failed"] += 1
        self._trim(data)
        self._save(data)
        return result


OUTBOX = MemoryOutbox()
"""模块级单例：mc_bridge 的失败点直接往里丢，main.py 的循环负责补投。"""
