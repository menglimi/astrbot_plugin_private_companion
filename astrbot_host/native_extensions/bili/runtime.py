"""V2-owned bili capability lifecycle; no Star registration.

P1 adds the host adapter: the mirrored ``core`` package is imported lazily so
its module-level ``DATA_DIR`` can be pointed at this extension's own data root
first. Nothing else about the lifecycle changes.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import time
from pathlib import Path
from typing import Any

from ..service import NativeService


COOKIE_CHECK_SECONDS = 3600
"""登录态检查的唤醒间隔；真正要不要刷新由 `CookieKeeper` 按小时节流。"""

WATCH_RECEIPT_PREFIX = "bili.watch-receipt.v1:"
WATCH_RECEIPT_KEEP = 200
"""回执最多留多少条。读侧只看最近 8 小时的，但写侧从不清理就等于无上限增长。"""
"""看视频回执在 V2 ``runtime_metadata`` 里的键前缀，主动联系侧按它扫描。"""

SHARED_LINK_COOLDOWN_HOURS = 12
"""同一条分享链接在这个窗口内不重复看。"""
SHARED_LINK_DAILY_LIMIT = 3
"""每天最多看几条分享链接；防的是连着丢十个链接把额度烧光。"""

PRIVATE_POLL_SECONDS = 1800
"""多久看一次有没有人给她发私信。私信量小、接口还有账号级频控，比评论放得更宽。"""

RECOMMEND_PREFIX = "bili.recommend.v1:"
"""「这条值得跟主人提一句」的回执前缀。与看视频回执分开，读侧各扫各的。"""

DYNAMIC_CHECK_SECONDS = 3600
"""多久看一次该不该发动态。是否真的发由间隔、日额与素材有没有变决定。"""

DYNAMIC_IMAGE_DIR = "dynamic_images"
"""配图落盘目录，相对能力数据根。存相对路径，整个目录搬走也不会失效。"""

DYNAMIC_MAX_CHARS = 300
"""一条动态的正文上限。B 站允许更多，这里限的是「像人随手写一段」。"""

REPLY_POLL_SECONDS = 900
"""多久看一眼有没有人回复她。15 分钟——比人刷评论区慢，比一整天快。"""

MAX_LOCAL_VIDEO_BYTES = 4 * 1024 * 1024 * 1024
"""本地视频的大小上限。只挡明显的误用——分析走 ffmpeg 按需读，不会整份进内存。"""


def _parse_dynamic_draft(raw: Any) -> dict | None:
    """解析「发不发动态」的那次回答。宽松一点：只认两个字段，其余丢掉。

    模型的输出常带 Markdown 围栏或前后解释，这里只取第一个花括号块；
    解析不出来就当它没说——宁可不发，也不猜它想发什么。
    """
    text = str(raw or "").strip()
    if not text:
        return None
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        payload = json.loads(text[start:end + 1])
    except (TypeError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    decision = str(payload.get("decision") or "").strip().lower()
    if decision not in ("post", "skip"):
        return None
    # need_image 只认真正的布尔；写成 "true" / 1 一律当不带图——宁可少一张图，
    # 也不要因为一次类型误写就去跑一遍生图。
    need_image = payload.get("need_image") is True
    image_prompt = str(payload.get("image_prompt") or "").strip()[:500] if need_image else ""
    return {"decision": decision, "text": str(payload.get("text") or ""),
            "reason": str(payload.get("reason") or ""),
            "need_image": need_image and bool(image_prompt),
            "image_prompt": image_prompt}


class BiliRuntime(NativeService):
    def __init__(self, context, config, data_root, controller):
        self.context = context
        self.controller = controller
        self.data_dir = Path(data_root)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.config = config or {}
        self._native_provider = None
        self._host = None
        self._records = None
        self._accounts = None
        self._closed = False
        self._environment_missing: tuple[str, ...] = ()
        self._reply_task = None
        self._private_task = None
        self._cookie_task = None
        self._dynamic_task = None
        self._install_task = None
        self._private_cooldown_until = 0.0
        self._dynamic_publish_lock = None

    async def initialize(self) -> None:
        """启动期：看外部工具够不够，按开关挂上评论与私信的轮询。

        工具缺失只记日志并暴露在 status 里——**不自动 pip install**：装依赖是
        该由用户决定的事，`auto_install_tools` 打开才会动手。
        """
        if not self.enabled():
            return
        try:
            host = self.ensure_host()
        except Exception:  # noqa: BLE001 - 起不来就等第一次调用再说
            return
        self._prepare_environment(host)
        self.start_cookie_maintenance()
        if self._reply_task is None and bool(
                (self.config or {}).get("reply_comments_enabled", False)):
            self._reply_task = asyncio.create_task(self._reply_maintenance())
        if self._private_task is None and bool(
                (self.config or {}).get("private_messages_enabled", False)):
            self._private_task = asyncio.create_task(self._private_maintenance())
        if self._dynamic_task is None and bool(
                (self.config or {}).get("auto_dynamic_enabled", False)):
            self._dynamic_task = asyncio.create_task(self._dynamic_maintenance())

    def _prepare_environment(self, host: Any) -> None:
        """检查 yt-dlp/ffmpeg/ffprobe；开了开关才补装。"""
        from .source.core.safe_logger import logger

        try:
            status = host._get_environment_status()
        except Exception:  # noqa: BLE001 - 环境探测失败不该挡住启动
            return
        missing = [name for name, ready in (status.get("external_commands") or {}).items()
                   if not ready]
        self._environment_missing = tuple(missing)
        if not missing:
            return
        logger.warning("[Bili] 外部工具缺失：%s（画面分析需要 ffmpeg/ffprobe，下载需要 yt-dlp）",
                       ", ".join(missing))
        if bool((self.config or {}).get("auto_install_tools", False)):
            if self._install_task is None or self._install_task.done():
                self._install_task = asyncio.create_task(self._install_tools(host))

    async def _install_tools(self, host: Any) -> None:
        """补装外部工具。只试一次，失败只告警。"""
        from .source.core.safe_logger import logger

        try:
            await host._ensure_external_tools()
        except Exception as exc:  # noqa: BLE001 - 装不上就退回字幕模式
            logger.warning("[Bili] 外部工具补装失败：%s", exc)

    def start_cookie_maintenance(self) -> None:
        """按小时给登录态续期；没有 refresh_token 就什么都不挂。

        续期用的 refresh_token 只在扫码登录那一刻由 B 站给出，别处猜不出来。所以
        缺它的时候干脆不起这个循环——一小时一次的空转只会往日志里丢「没有
        REFRESH_TOKEN」，反倒让人以为续期已经接好了。
        """
        if self._closed or self._cookie_task is not None:
            return
        if not str((self.config or {}).get("refresh_token", "") or "").strip():
            return
        try:
            host = self.ensure_host()
        except Exception:  # noqa: BLE001 - 起不来就等下一次扫码
            return
        self._cookie_task = asyncio.create_task(self._cookie_maintenance(host))

    async def _cookie_maintenance(self, host: Any) -> None:
        """定时给登录态续期。`CookieKeeper` 自己按小时节流，这里只负责醒过来。"""
        from .source.core.cookie_keeper import CookieKeeper
        from .source.core.safe_logger import logger

        keeper = CookieKeeper(host)
        while not self._closed:
            try:
                await keeper.maybe_refresh()
            except Exception as exc:  # noqa: BLE001 - 续期失败只记日志
                logger.warning("[Bili] 登录态续期失败：%s", exc)
            await asyncio.sleep(COOKIE_CHECK_SECONDS)

    async def _dynamic_maintenance(self) -> None:
        """定时看该不该发一条动态。失败只记日志，不退出循环。"""
        from .source.core.safe_logger import logger

        while not self._closed:
            try:
                await self.publish_dynamic()
            except Exception as exc:  # noqa: BLE001 - 一轮失败不该停掉循环
                logger.warning("[Bili] 发动态失败：%s", exc)
            await asyncio.sleep(DYNAMIC_CHECK_SECONDS)

    def _dynamic_budget(self) -> tuple[int, int]:
        config = self.config or {}
        raw = config.get("auto_dynamic_daily_limit")
        try:
            limit = max(0, int(1 if raw is None else raw))
        except (TypeError, ValueError):
            limit = 1
        raw = config.get("auto_dynamic_min_interval_hours")
        try:
            hours = max(1, int(4 if raw is None else raw))
        except (TypeError, ValueError):
            hours = 4
        return limit, hours

    def _dynamic_materials(self, records: Any, now: Any, *, hours: int = 24) -> list[dict]:
        """最近看过的视频与她当时的感想，做成指纹与提示词共用的形状。"""
        from datetime import timedelta

        try:
            rows = records.recent(days=max(1, (hours // 24) + 1), limit=12)
        except Exception:  # noqa: BLE001 - 读不到就当没有素材
            return []
        floor = now - timedelta(hours=hours)
        materials = []
        for record in rows:
            watched = getattr(record, "watched_at", None)
            if watched is not None and watched < floor:
                continue
            materials.append({
                "description": str(getattr(record, "title", "") or "")[:120],
                "checkpoint": str(getattr(record, "review", "") or "")[:160],
                "state": str(getattr(record, "mood", "") or "completed")[:24],
                "updated_at": watched.isoformat() if watched is not None else "",
            })
        return materials

    async def _dynamic_draft(self, materials: list[dict], *, recent: str = "",
                             allow_image: bool = False) -> dict | None:
        """让她自己决定发不发、发什么、要不要配一张图。只一次调用，失败就当没写。"""
        host = self.ensure_host()
        caller = getattr(host, "_summary_llm_call", None) or getattr(host, "_llm_call", None)
        if caller is None:
            return None
        lines = "\n".join(
            "- 《{0}》：{1}".format(item.get("description", ""), item.get("checkpoint", ""))
            for item in materials[:6])
        prompt = (
            "你刚看过的视频和当时的感想：\n" + lines + "\n\n"
            + ("你上一条动态是：「" + recent + "」\n" if recent else "")
            + "现在想在自己的主页写一条动态。要求：只写这一刻真在想的事，"
              "可以是看完的余味、也可以和视频无关的日常；不要总结视频、不要推荐、"
              "不要客套、不要排比和总结句，不要加话题标签。\n"
            + ("想配一张图就把 need_image 设成 true，并在 image_prompt 里写下要画什么"
               "（写画面与氛围，不要写成一句感想）；不想配就保持 false 且 image_prompt 留空。\n"
               if allow_image else "这次不配图，need_image 一律 false、image_prompt 留空。\n")
            + "如果现在没有具体想说的，就选择不发——宁可不发，也别写一条空的。\n"
              '只输出 JSON：{"decision":"post","text":"不超过 120 字",'
              '"need_image":false,"image_prompt":""}\n'
              '或 {"decision":"skip","reason":"一句短理由","need_image":false,"image_prompt":""}'
        )
        try:
            raw = await caller(prompt, system_prompt="用第一人称，像随手打字，不要解释你在做什么。",
                               max_tokens=400)
        except Exception:  # noqa: BLE001 - 写不出来就不发
            return None
        return _parse_dynamic_draft(raw)

    async def publish_dynamic(self, *, now: Any = None, task_context: Any = None,
                              force_text: str = "") -> dict:
        """自己发一条动态。宁可不发，也不发空话。

        五道门从最便宜的一道开始：开关 → 日额 → 间隔 → 素材有没有变 →
        模型自己判断要不要发。发之前还要过写闸门；失败不重发。
        """
        from datetime import datetime, timedelta, timezone

        from companion_v2.qzone.life_publish import has_material_delta, material_fingerprint

        if not self.enabled():
            return {"status": "disabled"}
        if not bool((self.config or {}).get("auto_dynamic_enabled", False)):
            return {"status": "switch_off"}
        now = now or datetime.now(timezone.utc)
        day = now.astimezone().date().isoformat()
        limit, interval_hours = self._dynamic_budget()
        if limit <= 0:
            return {"status": "limit_zero"}
        records = self.records()
        try:
            if records.dynamics_on_day(day) >= limit:
                return {"status": "daily_limit", "limit": limit}
            last = records.last_dynamic()
        except Exception:  # noqa: BLE001 - 台账读不到按「没发过」处理
            last = None
        if last:
            try:
                posted = datetime.fromisoformat(str(last.get("posted_at")))
            except (TypeError, ValueError):
                posted = None
            if posted is not None and now - posted < timedelta(hours=interval_hours):
                return {"status": "interval", "hours": interval_hours}
        materials = self._dynamic_materials(records, now)
        fingerprint = material_fingerprint(activities=materials)
        if not force_text and last and not has_material_delta(
                fingerprint, str(last.get("fingerprint") or "")):
            return {"status": "no_new_material"}
        # 配图要上下文才能生（生图走的是角色上下位那条链路），没有就只发文字。
        image_ready, image_limit, allow_character = self._dynamic_image_budget()
        allow_image = bool(image_ready and task_context is not None
                           and self._images_today() < image_limit)
        draft = await self._dynamic_draft(materials,
                                          recent=str((last or {}).get("text") or "")[:80],
                                          allow_image=allow_image)
        if draft is None:
            return {"status": "no_draft"}
        if str(draft.get("decision") or "").strip().lower() != "post":
            return {"status": "skipped", "reason": str(draft.get("reason") or "")[:80]}
        text = " ".join(str(draft.get("text") or "").split())[:DYNAMIC_MAX_CHARS]
        if not text:
            return {"status": "empty_text"}
        image = None
        wanted_image = bool(allow_image and draft.get("need_image"))
        if wanted_image:
            image = await self._dynamic_image(
                str(draft.get("image_prompt") or ""), task_context=task_context,
                operation_key="bili.dynamic:" + fingerprint,
                allow_character=allow_character)
        result = await self.post_dynamic_text(text, fingerprint=fingerprint, now=now,
                                              image=image, task_context=task_context)
        if wanted_image and image is None:
            # 图没生成出来：文字照发，但把这件事说出来——不然她会以为配了图。
            result["image_skipped"] = "image_unavailable"
        return result

    def _dynamic_image_budget(self) -> tuple[bool, int, bool]:
        """(能不能配图, 每天最多几张, 允不允许画她本人)。

        配图默认关：它要多一次生图调用、多一次 B 站上传，而且要占公开主页的版面。
        """
        config = self.config or {}
        enabled = bool(config.get("auto_dynamic_image_enabled", False))
        raw = config.get("auto_dynamic_image_daily_limit")
        try:
            limit = max(0, int(1 if raw is None else raw))
        except (TypeError, ValueError):
            limit = 1
        allow_character = bool(config.get("auto_dynamic_image_allow_character", False))
        return enabled and limit > 0, limit, allow_character

    def _images_today(self) -> int:
        records = self.records()
        counter = getattr(records, "dynamics_with_image_on_day", None)
        if not callable(counter):
            return 0
        from datetime import datetime, timezone

        day = datetime.now(timezone.utc).astimezone().date().isoformat()
        try:
            return int(counter(day) or 0)
        except Exception:  # noqa: BLE001 - 数不出来按 0 处理
            return 0

    async def _dynamic_image(self, prompt: str, *, task_context: Any,
                             operation_key: str, allow_character: bool):
        """按提示词生成一张图。拿不到上下文或生不出来就返回 None。

        走的是 PC 自己那套生活生图（``qzone_life_images``）：路由、额度、格式与
        体积校验都在它里面，失败一律返回 None，不需要在这里重写一遍。
        """
        if not prompt or task_context is None:
            return None
        application = self.application()
        generator = getattr(application, "qzone_life_images", None) if application else None
        if generator is None:
            return None
        try:
            return await generator.generate(
                task_context, prompt, operation_key=operation_key,
                include_character=allow_character)
        except Exception:  # noqa: BLE001 - 配图失败只影响这一张图
            return None

    # ── 动态配图落盘 ─────────────────────────────────────────────────────
    # 以前配图传给 B站 图床后就删掉本地临时文件，`bili_dynamic_log.image_path`
    # 永远是空的——所以历史动态里的图一张都看不到。这三步补上：存、用完清理、留最近 N 张。

    def _store_dynamic_image(self, content: bytes, mime_type: str) -> str:
        """把配图存进能力目录，返回相对路径（失败返回空串，不影响发动态）。"""
        if not content:
            return ""
        from datetime import datetime, timezone
        from uuid import uuid4

        from .source.core.safe_logger import logger

        suffix = {"image/png": ".png", "image/jpeg": ".jpg",
                  "image/webp": ".webp", "image/gif": ".gif"}.get(
                      str(mime_type or "").lower(), ".png")
        folder = self.data_dir / DYNAMIC_IMAGE_DIR
        try:
            folder.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
            name = f"{stamp}-{uuid4().hex[:8]}{suffix}"
            (folder / name).write_bytes(content)
            return f"{DYNAMIC_IMAGE_DIR}/{name}"
        except OSError as error:
            # 存不下只是少一张历史图，不该让这条动态发不出去。
            logger.warning("[Bili] 动态配图落盘失败：%s", error)
            return ""

    def _discard_dynamic_image(self, relative: str) -> None:
        """动态没发出去时把刚存的图删掉，别留孤儿文件。"""
        if not relative:
            return
        try:
            (self.data_dir / relative).unlink()
        except OSError:
            pass

    def _prune_dynamic_images(self) -> None:
        """只留最近 N 张配图；配 0 表示不限。按修改时间倒序，超出的删掉。"""
        try:
            keep = int((self.config or {}).get("auto_dynamic_image_keep", 20))
        except (TypeError, ValueError):
            keep = 20
        if keep <= 0:
            return
        folder = self.data_dir / DYNAMIC_IMAGE_DIR
        try:
            # 文件名里带时间戳，拿它做次级键：同一秒内落盘的多张图 mtime 可能相同，
            # 只按 mtime 排会随机删错。
            files = sorted((p for p in folder.glob("*.*") if p.is_file()),
                           key=lambda p: (p.stat().st_mtime, p.name), reverse=True)
        except OSError:
            return
        for stale in files[keep:]:
            try:
                stale.unlink()
            except OSError:
                pass
    async def post_dynamic_text(self, text: Any, *, fingerprint: str = "",
                                now: Any = None, human: bool = False,
                                image: Any = None,
                                task_context: Any = None) -> dict:
        """把一条动态真的发出去。工具与后台循环共用这一步。

        ``human=True`` 表示是主人明确要求发的：这时不看每日条数限制（他说了就发），
        但写闸门与风控冷却照旧——那道闸门防的是账号被风控，不是防他多嘴。
        """
        from datetime import datetime, timezone

        if not self.enabled():
            return {"status": "disabled"}
        if not self.write_actions_enabled():
            return {"status": "write_disabled"}
        # 主人给了原文就按原文发（保留换行与缩进）；她自己写的那条才折叠成一段。
        raw_text = str(text or "")
        body = raw_text if human else " ".join(raw_text.split())
        if not body.strip():
            return {"status": "empty_text"}
        limit, _interval = self._dynamic_budget()
        if not human and limit <= 0:
            return {"status": "limit_zero"}
        now = now or datetime.now(timezone.utc)
        day = now.astimezone().date().isoformat()
        records = self.records()
        host = self.ensure_host()
        # 额度检查、外发、记账必须在同一个临界区里：并发时两边都读到「还差一条」，
        # 就会各自发出去，日额被突破。锁只护这一步，模型调用留在锁外。
        async with self._dynamic_lock():
            if not human:
                try:
                    if records.dynamics_on_day(day) >= limit:
                        return {"status": "daily_limit", "limit": limit}
                except Exception:  # noqa: BLE001 - 台账读不到就不拦
                    pass
            # 发动态和发评论一样是公开发言，共用同一类额度与风控冷却。
            if not host._screen_write("comment"):
                return {"status": "refused",
                        "reason": str(getattr(host, "last_write_refusal", ""))[:120]}
            body = body[:DYNAMIC_MAX_CHARS]
            posted_with_image = False
            # 带图那条遇到「图被拒」会退回纯文字——那也算发出去了，但**不是**带图。
            # 让客户端把真实结果写进 image_state，别拿返回值猜。
            image_state: dict = {}
            info = None
            # 配图先落盘再上传：发出之后页面要能看到这张图，不能再像以前那样用完即删。
            image_path = ""
            if image is not None:
                content = getattr(image, "content", b"")
                mime = getattr(image, "mime_type", "image/png")
                image_path = self._store_dynamic_image(content, mime)
                info = await host._upload_dynamic_image(content, mime)
            if info:
                try:
                    posted = bool(await host._post_dynamic_with_image(body, info, image_state))
                except Exception:  # noqa: BLE001 - 异常也意味着这条可能已经发出去了
                    posted = False
                if not posted:
                    host._note_write_result("comment", -1)
                    # 没发出去，刚存的那张也没人看得到了，删掉别留孤儿。
                    self._discard_dynamic_image(image_path)
                    return {"status": "failed"}
                posted_with_image = bool(image_state.get("sent") is True)
                if not posted_with_image:
                    # 图被拒、退回纯文字：这张图没被用上，别让台账里挂一个没发出去的图。
                    self._discard_dynamic_image(image_path)
                    image_path = ""
                ok = True
            else:
                # 没有图，或者图没传上去：发纯文字。纯文字动态不该挂一张图。
                self._discard_dynamic_image(image_path)
                image_path = ""
                try:
                    ok = bool(await host._post_dynamic_text(body))
                except Exception:  # noqa: BLE001 - 一次发送失败不该让调用方崩
                    ok = False
            host._note_write_result("comment", 0 if ok else -1)
            if not ok:
                return {"status": "failed"}
            try:
                records.record_dynamic(text=body, fingerprint=fingerprint,
                                       posted_at=now, image_count=1 if posted_with_image else 0,
                                       image_path=image_path)
            except Exception:  # noqa: BLE001 - 记不上账不等于没发出去
                pass
            else:
                # 记账成功才清老图：删早了会让刚记下那条的图变成死链。
                self._prune_dynamic_images()
        # 发动态同样是她做过的事：落一条生活操作，进得了她的回忆与日记素材。
        if task_context is not None:
            try:
                self.record_role_activity(
                    task_context, activity_id=f"bili-dynamic:{day}",
                    title="在 B 站发了一条动态", summary=body, watched_at=now,
                    request_id=f"dynamic:{day}")
            except Exception:  # noqa: BLE001 - 记不上账不该让发出去的动态变成失败
                pass
        return {"status": "posted", "text": body, "with_image": posted_with_image}

    async def _reply_maintenance(self) -> None:
        """定时看一眼有没有人回复她。失败只记日志，不退出循环。"""
        from .source.core.safe_logger import logger

        while not self._closed:
            try:
                await self.reply_to_comments()
            except Exception as exc:  # noqa: BLE001 - 一轮失败不该停掉轮询
                logger.warning("[Bili] 评论回复轮询失败：%s", exc)
            await asyncio.sleep(REPLY_POLL_SECONDS)

    async def _private_maintenance(self) -> None:
        """定时看一眼有没有人给她发私信。失败只记日志，不退出循环。"""
        from .source.core.safe_logger import logger

        while not self._closed:
            try:
                await self.reply_to_private_messages()
            except Exception as exc:  # noqa: BLE001 - 一轮失败不该停掉轮询
                logger.warning("[Bili] 私信轮询失败：%s", exc)
            await asyncio.sleep(PRIVATE_POLL_SECONDS)

    async def terminate(self) -> None:
        self._closed = True
        for name in ("_reply_task", "_private_task", "_cookie_task", "_dynamic_task",
                     "_install_task"):
            task = getattr(self, name, None)
            setattr(self, name, None)
            if task is not None:
                task.cancel()
                try:
                    await task
                except (asyncio.CancelledError, Exception):  # noqa: BLE001
                    pass
        provider = self._native_provider
        self._native_provider = None
        if provider is not None:
            await provider.close()
        host = self._host
        self._host = None
        close = getattr(host, "close_plugin_clients", None)
        if callable(close):
            await close()

    def environment(self) -> dict:
        """外部工具与凭据的就绪情况，供 status 暴露给调用方。"""
        missing = list(self._environment_missing)
        return {"enabled": self.enabled(),
                "credential_configured": bool(str((self.config or {}).get("sessdata", "") or "").strip()),
                "missing_tools": missing,
                "visual_ready": self.vision_ready(),
                "write_actions_enabled": bool((self.config or {}).get("enabled_write_actions", False))}

    def ensure_host(self) -> Any:
        """Build the mirrored mixins' host, pointing their data root at this extension."""
        if self._host is None:
            # core.config 在导入时固化 DATA_DIR，且它落在 os.getcwd() 之下；
            # 必须在导入前把根指到本能力目录，否则测试会污染仓库根。
            os.environ.setdefault("ASTRBOT_BILI_DATA_DIR", str(self.data_dir))
            from .host import BiliHost

            self._host = BiliHost(self)
        return self._host

    def records(self) -> Any:
        """The watch-record store, opened on first use."""
        if self._records is None:
            from companion_v2.bili.repository import BiliRecordRepository

            self._records = BiliRecordRepository(self.data_dir)
        return self._records

    def application(self) -> Any:
        """The running V2 application, or None before a profile is loaded."""
        controller = self.controller
        if controller is None:
            return None
        session = getattr(controller, "session", None) or getattr(controller, "last_session", None)
        return getattr(session, "application", None)

    def record_role_activity(self, task_context, *, activity_id: str, title: str,
                             summary: str, watched_at, request_id: str = "") -> Any:
        """File one watch as a real life operation of hers, so it lands in her day.

        Returns the ledger's activity, or ``None`` when the profile is not
        loaded — a watch still succeeds in that case, it just has no role to
        belong to. The activity id is derived from the video and the local day,
        so re-watching the same video on the same day replays instead of
        creating a second entry.

        两跳而不是直接写一条 completed：先 ACTIVE 再推进到 COMPLETED。这不只是
        状态机好看——``transition_activity`` 才会写 ``role_life_operations`` 那张
        收据表，而 ``memory/activity_ingestion`` 只认收据。直接插一条 completed
        的活动，她的记忆面就永远看不到「她昨天刷了什么」，只有日记素材看得到。

        The work kind is ``external``: that is what makes the existing contact
        planner able to project this completion into a conversation candidate,
        so she can bring up what she watched without a second event source.
        """
        application = self.application()
        if application is None or task_context is None:
            return None
        from companion_v2.role_work.models import RoleActivity, RoleActivityState
        from companion_v2.role_work.work_models import RoleWorkSpec

        activity = RoleActivity(
            activity_id=activity_id,
            role_id=task_context.role_binding.role.subject_id,
            scope=task_context.scope,
            started_at=watched_at,
            state=RoleActivityState.ACTIVE,
            description=title[:16384],
            work=RoleWorkSpec("external", task_context.key, (request_id or activity_id)[:256]),
            updated_at=watched_at,
            checkpoint=summary[:16384],
        )
        try:
            current = application.role_life.activity(activity_id, owner=activity.owner)
        except KeyError:
            application.role_life.add_activity(activity)
            current = activity
        if current.state is RoleActivityState.COMPLETED:
            # 同一天重看同一条：收据已经在，重复推进会被状态机拒绝。
            return current
        if current.state not in (RoleActivityState.ACTIVE, RoleActivityState.PAUSED):
            # 已取消的活动不再改写；看视频照常完成，只是这条不记进她的生活。
            return current
        updated = application.role_life.transition_activity(
            activity_id, owner=activity.owner, expected_revision=current.revision,
            state=RoleActivityState.COMPLETED,
            operation_id=activity_id + ":completed",
            checkpoint=summary[:16384], observed_at=watched_at)
        application.notify()
        return updated

    def accounts(self) -> Any:
        """B站账号与 V2 人物的绑定表，打开一次即可。"""
        if self._accounts is None:
            from companion_v2.bili.accounts import ExternalAccounts

            self._accounts = ExternalAccounts(self.data_dir)
        return self._accounts

    def publish_watch_receipt(self, *, bvid: str, title: str, summary: str,
                              watched_at, source: str, score: float | None = None) -> bool:
        """Mirror one watch into V2's ``runtime_metadata`` so the contact planner sees it.

        The planner works off the application's own store and never reaches into
        a native extension. Writing a bounded receipt here keeps that direction:
        the capability publishes, the planner reads, and neither imports the other.

        ``score`` 一并发布：主动联系那边靠它判断「这条值不值得拿出来聊」，
        没有分数的看视频应该安静地留在记录里。
        """
        application = self.application()
        if application is None:
            return False
        store = getattr(getattr(application, "runtime", None), "configuration_store", None)
        if store is None:
            return False
        import json

        payload = json.dumps({"bvid": bvid, "title": title[:200], "summary": summary[:1600],
                              "watched_at": watched_at.isoformat(timespec="seconds"),
                              "source": source, "score": score},
                             ensure_ascii=False, sort_keys=True)
        try:
            with store.transaction() as connection:
                connection.execute(
                    "INSERT INTO runtime_metadata(key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (WATCH_RECEIPT_PREFIX + bvid, payload))
                # 读侧只认最近 8 小时，写侧却从不删——不剪这张表会一直长。
                connection.execute(
                    "DELETE FROM runtime_metadata WHERE key IN ("
                    "  SELECT key FROM runtime_metadata WHERE key >= ? AND key < ? "
                    "  ORDER BY key DESC LIMIT -1 OFFSET ?)",
                    (WATCH_RECEIPT_PREFIX, WATCH_RECEIPT_PREFIX + chr(0xFFFF),
                     WATCH_RECEIPT_KEEP))
        except Exception:
            return False
        return True

    async def record_watch_memory(self, entry: dict, *, generated_text: str = "") -> bool:
        """把一次看视频写进「我会牢牢记住你」的记忆仓（第二轨）。

        **两轨分工**：她自己的经历走 PC 记忆面（`record_role_activity` 产出的收据 →
        `memory/activity_ingestion`），内容是她看的时候写下的内容摘要；这里是另一轨，
        写进外部记忆仓，内容是她自己的那句话（评分 + 当时的感想），适合被「上次看的
        什么」这类检索捞出来。两边说法不同是**有意的**：一个记内容，一个记她的态度。

        Returns ``False`` when the memory plugin is absent or refused the write;
        the mirrored bridge already parks the payload in its outbox so nothing
        is lost while it is missing.
        """
        if self.context is None:
            return False
        from .source.core.mc_bridge import remember_watch_entry

        return await remember_watch_entry(self.context, entry, generated_text=generated_text)

    @property
    def watch_keyword(self) -> str:
        """日程触发刷视频时用的搜索方向；空串由调用方兜底。"""
        return str((self.config or {}).get("watch_keyword", "") or "").strip()

    def enabled(self) -> bool:
        """能力总开关。

        注意日程链路（`_run_bili_watch`）不走 provider，provider 的
        `_require_enabled()` 管不到它，所以这几个入口必须自己问一次——否则
        `enabled=false` 时日程照样发模型调用、照样请求 B 站。
        """
        return bool((self.config or {}).get("enabled", False))

    def write_actions_enabled(self) -> bool:
        """所有对 B 站账号产生外部写入的路径共用此总闸。"""
        return self.enabled() and bool((self.config or {}).get("enabled_write_actions", False))

    def _dynamic_lock(self):
        lock = self._dynamic_publish_lock
        if lock is None:
            lock = self._dynamic_publish_lock = asyncio.Lock()
        return lock

    def vision_ready(self) -> bool:
        """视觉分析够不够用：AstrBot 里有没有能看图的模型。

        不再要求单独配 provider id 或独立端点——同一个模型配两遍没有意义。
        没有能看图的模型就退回字幕模式：看画面是增强，不是看视频的前提。
        """
        return bool(self.ensure_host()._vision_provider_id())

    def _recent_taste(self) -> str:
        """最近几天她自己的观感，喂给评价模型判断这次是厌倦还是好奇。"""
        try:
            rows = self.records().recent(days=7, limit=8)
        except Exception:  # noqa: BLE001 - 读不到就当没有
            return "（还没有记录）"
        lines = []
        for record in rows:
            title = str(getattr(record, "title", "") or "")[:30]
            score = getattr(record, "score", None)
            review = str(getattr(record, "review", "") or "")[:40]
            if score is None:
                lines.append(f"- {title}（没打分）")
            else:
                lines.append(f"- {title}：{score}/10" + (f"，{review}" if review else ""))
        return "\n".join(lines) or "（还没有记录）"

    async def evaluate_video(self, *, info: dict, material: str,
                             basis: str = "subtitles") -> dict | None:
        """看完之后的评价：打分、写感想、提取偏好与下次想看的方向。

        只凭标题/简介不给分——那是编造。这条沿用上游的判断：``metadata`` 与
        ``seen_only`` 直接跳过。评价失败返回 None，看视频本身不受影响。

        心情与主人画像两处有意不接：前者来自好感度系统（本能力不继承），
        后者来自记忆插件。缺了它们评分依据变窄，但不会引入没有的东西。
        """
        if basis in ("metadata", "seen_only"):
            return None
        host = self.ensure_host()
        from .source.core.video_evaluation import (
            VIDEO_EVALUATION_SCHEMA_PROMPT, VideoEvaluationError, parse_video_evaluation)

        system_prompt = ""
        try:
            system_prompt = str(await host._get_system_prompt() or "")
        except Exception:  # noqa: BLE001 - 没有人设也照样能评
            system_prompt = ""
        prompt = f"""你刚看完一个B站视频：
标题：{info.get('title', '')}
UP主：{info.get('owner_name') or info.get('up_name', '')}
分区：{info.get('tname', '')}
内容：{material}

你最近的真实观感（用来判断这次是厌倦、好奇还是其他）：
{self._recent_taste()}

评分说明：
- 1-3：看不下去、内容很差或无聊到想退出
- 4-5：一般般，没什么感觉，打发时间
- 6-7：还行，有点意思，正常水平的视频
- 8-9：很好看，会想点赞收藏的程度
- 10：封神，看完想二刷或者到处安利
不要预设大部分视频应该落在哪个分数，也不要为了拉开差距硬造低分或高分。
评分理由至少指出一个具体亮点或问题，说明这次的实际体验与自己投入的程度，
控制在 120 字以内；同类视频的制作与内容差异必须反映到评分。
人设用来表达感受，不能成为固定加减分表。

review 要提到一个本视频具体内容及自己的反应，不复读标题、
不只写“挺有意思”“一般般”，控制在 180 字以内。
comment 要求：像真人随手在评论区打的字，只回应一个具体细节，不超过 80 字；
不要概括视频、客套、夸UP辛苦，也不要以“期待下一期”收尾。
人设影响表达与感受，但不要只因“我不玩/不吃/不熟悉”就压低评分，
也不要只因题材像角色背景就加分。偏好可以变化：近期厌倦、负面体验或
新题材的吸引力都能推翻旧倾向；单次喜欢不等于稳定爱好。

{VIDEO_EVALUATION_SCHEMA_PROMPT}"""
        try:
            caller = getattr(host, "_summary_llm_call", None) or getattr(host, "_llm_call", None)
            if caller is None:
                return None
            raw = await caller(prompt, system_prompt=system_prompt, max_tokens=1200)
        except Exception:  # noqa: BLE001 - 评价失败不该让看视频失败
            return None
        if not raw:
            return None
        try:
            evaluation = parse_video_evaluation(raw)
        except VideoEvaluationError:
            return None
        if isinstance(evaluation, dict) and not evaluation.get("partition"):
            evaluation["partition"] = str(info.get("tname") or "")[:30]
        return evaluation

    def _today_watch_line(self) -> str:
        """今天看了多少、看的什么，喂给节奏判断。"""
        from datetime import datetime, timezone

        day = datetime.now(timezone.utc).astimezone().date().isoformat()
        try:
            rows = self.records().watched_on(day)
        except Exception:  # noqa: BLE001 - 读不到就当没看过
            return "今天还没看过。"
        if not rows:
            return "今天还没看过。"
        titles = "、".join(str(getattr(r, "title", "") or "")[:20] for r in rows[:3])
        return f"今天已经看了 {len(rows)} 个（{titles}）。"

    async def wants_to_watch_now(self) -> bool:
        """日程排到刷视频时，先问她一句「现在想不想刷」。

        日程只说明「这个时段是空的」，不等于她此刻有兴致。少了这一问，她会变成
        「到点就刷」的机器——困了、刚看过、正想干别的，都该能说不。判断失败一律
        放行，宁可多刷一次也不要因为模型抽风让日程空转。
        """
        if not self.enabled():
            return False
        if not bool((self.config or {}).get("enable_watch_pace", True)):
            return True
        host = self.ensure_host()
        caller = getattr(host, "_summary_llm_call", None) or getattr(host, "_llm_call", None)
        if caller is None:
            return True
        prompt = (
            "你要决定现在要不要去B站刷一会儿视频。\n"
            f"{self._today_watch_line()}\n"
            "只输出一个 JSON 对象："
            '{"should": true 或 false, "reason": "一句像人话的理由"}\n'
            "理由要具体、像人说话（困了、刚看过、没兴趣、想干点别的），"
            "不要提系统、额度、任务或日程。"
        )
        try:
            raw = await caller(prompt, max_tokens=120)
            data = json.loads(str(raw or "").strip()[str(raw or "").find("{"):str(raw or "").rfind("}") + 1]
                              or "{}")
            should = data.get("should") if isinstance(data, dict) else None
            return should is True or should == "true"
        except Exception:  # noqa: BLE001 - 抽风就放行
            return True

    async def analyze_local_video(self, path: str, *, title: str = "",
                                  task_context: Any = None,
                                  from_group: bool = False) -> dict[str, Any]:
        """分析一个本地视频文件：看画面、写评价、落活动与记忆。

        本地文件没有 BV 号，所以**不进看视频台账**（那是按 `(bvid, local_day)` 记的
        有号账）。记录用 `bili_local_<hash>` 占位，这样记忆与去重仍然成立。

        宿主没有 `ProactiveMixin` 与 `MemoryMixin`（评价与记忆那两半留在 V2），
        所以这里用 runtime 自己的评价与记忆写入，而不是那套 mixin 的调用。
        """
        target = Path(str(path or "")).expanduser()
        if not target.is_file():
            raise LookupError("bili_local_video_missing")
        if target.stat().st_size > MAX_LOCAL_VIDEO_BYTES:
            raise LookupError("bili_local_video_too_large")
        host = self.ensure_host()
        info = {
            "_local_key": "", "bvid": "", "title": str(title or target.name),
            "desc": "", "up_name": "", "up_mid": "", "tname": "",
            "duration": 0.0, "pic": "", "cid": 0, "oid": 0,
            # 这两个键是本地视频的全部接线点：`_media_path` 让分析跳过 B 站下载，
            # `_depth_source` 让档位走「本地视频」那一档。
            "_media_path": str(target), "_depth_source": "local",
        }
        description = " ".join(str(
            await host._analyze_video_with_vision(info) or "").split())[:1600]
        basis = str(info.get("analysis_basis") or "")
        if basis in ("metadata", "seen_only") or not description:
            raise LookupError("bili_local_video_unreadable")
        evaluation = await self.evaluate_video(info=info, material=description, basis=basis)
        from datetime import datetime, timezone

        now = datetime.now(timezone.utc)
        day = now.astimezone().date().isoformat()
        placeholder = "bili_local_" + hashlib.sha256(str(target).encode()).hexdigest()[:12]
        record = self.records().record(
            bvid=placeholder, title=info["title"], author="本地文件",
            duration_seconds=int(info.get("duration") or 0), local_day=day,
            source=("local_group" if from_group else "local"), note=description,
            watched_at=now,
            evaluation=evaluation, analysis_basis=basis)
        activity = self.record_role_activity(
            task_context, activity_id=f"bili-local:{placeholder}:{day}",
            title=f"看了《{record.title}》", summary=record.note,
            watched_at=record.watched_at)
        remembered = await self.record_watch_memory(
            self._memory_entry(record, up_name="本地文件", tname=""))
        return {"record": record, "analysis": description, "basis": basis,
                "evaluation": evaluation or {},
                "role_activity": getattr(activity, "activity_id", None),
                "remembered": bool(remembered)}

    def _local_file_limit(self) -> int:
        raw = (self.config or {}).get("watch_local_files_daily_limit")
        try:
            return max(0, int(2 if raw is None else raw))
        except (TypeError, ValueError):
            return 2

    def _group_local_file_limit(self) -> int:
        """群聊里每天最多看几个视频文件。默认 1——群里的文件不是她想看的，只是顺带。"""
        raw = (self.config or {}).get("group_local_file_daily_limit")
        try:
            return max(0, int(1 if raw is None else raw))
        except (TypeError, ValueError):
            return 1

    def _group_shared_link_limit(self) -> int:
        """群聊里每天最多看几条链接。默认 1。

        和私聊分开算：群聊的链接密度高，共用额度会被刷光，私聊就轮不到了。
        """
        raw = (self.config or {}).get("group_shared_link_daily_limit")
        try:
            return max(0, int(1 if raw is None else raw))
        except (TypeError, ValueError):
            return 1
    def local_file_allowed(self, *, from_group: bool = False) -> bool:
        """这条消息里的视频文件该不该看：总开关 + 独立开关 + 当日额度。

        群聊走另一套额度（``group_local_file_daily_limit``），记号也分开记
        （``local_group``）。不共用是因为群里文件密度高，共用一个池会被刷光，
        私聊就轮不到了。

        和分析本身失败无关——那一步在后台任务里，失败了只记日志。
        """
        if not self.enabled():
            return False
        if not bool((self.config or {}).get("watch_local_files", False)):
            return False
        if from_group:
            # 群聊要额外一道闸：不开这个开关就只在私聊里看。
            if not bool((self.config or {}).get("watch_in_groups", False)):
                return False
            limit = self._group_local_file_limit()
            marker = "local_group"
        else:
            limit = self._local_file_limit()
            marker = "local"
        if limit <= 0:
            return False
        from datetime import datetime, timezone

        day = datetime.now(timezone.utc).astimezone().date().isoformat()
        try:
            rows = self.records().watched_on(day)
        except Exception:  # noqa: BLE001 - 台账读不到不该阻止她看
            return True
        used = sum(1 for row in rows
                   if str(getattr(row, "source", "") or "") == marker)
        return used < limit

    def shared_link_allowed(self, bvid: str, *, from_group: bool = False) -> bool:
        """这条分享链接该不该看：开关、日限、12 小时内看过就跳过。

        三层都过才看。日限防的是「连着丢十个链接」，冷却防的是「同一条反复发」。

        群聊与私聊的额度分开算：群聊用 ``group_shared_link_daily_limit``（默认 1），
        记号是 ``shared_group``。共用一套会被群里的链接刷光。
        """
        if not self.enabled():
            return False
        if not bool((self.config or {}).get("watch_shared_links", False)):
            return False
        if from_group:
            if not bool((self.config or {}).get("watch_in_groups", False)):
                return False
            limit = self._group_shared_link_limit()
            marker = "shared_group"
        else:
            # 注意别写成 `value or DEFAULT`：配 0 是「禁止」而不是「没配」。
            raw_limit = (self.config or {}).get("shared_link_daily_limit")
            try:
                limit = (SHARED_LINK_DAILY_LIMIT
                         if raw_limit is None or str(raw_limit).strip() == ""
                         else int(raw_limit))
            except (TypeError, ValueError):
                limit = SHARED_LINK_DAILY_LIMIT
            marker = "shared"
        if limit <= 0:
            return False
        from datetime import datetime, timedelta, timezone

        try:
            records = self.records()
            existing = records.latest(bvid)
            if existing is not None:
                if datetime.now(timezone.utc) - existing.watched_at < timedelta(
                        hours=SHARED_LINK_COOLDOWN_HOURS):
                    return False
            today = datetime.now(timezone.utc).astimezone().date().isoformat()
            used_today = sum(1 for item in records.watched_on(today)
                             if getattr(item, "source", "") == marker)
        except Exception:  # noqa: BLE001 - 存储读不到就不看，宁缺勿滥
            return False
        return used_today < limit

    async def watch_shared_link(self, bvid: str, *, from_group: bool = False) -> Any:
        """看一条别人发来的链接。

        没有 `TaskContext`——分享是被动的，不该凭空造一个角色上下位去记活动。
        记录、记忆与回执照常走，所以她仍然「记得自己看过」。

        群聊来的记成 ``shared_group``：额度按这个记号分开数，私聊不吃群聊的额。
        """
        return await self.watch_video(
            bvid, source="shared_group" if from_group else "shared")

    async def resolve_video_ref(self, raw: Any) -> tuple[Any, str]:
        """把工具收到的视频标识解析成 aid；常见的分享短链先展开。

        工具文档承诺「BV 号、av 号、aid 或完整链接」，而 b23.tv 这类短分享链接里
        看不到视频号，必须先跟一次重定向。以前只有聊天旁听入口会展开，工具入口
        拿着同一条链接会直接报 unresolved。
        """
        text = str(raw or "").strip()
        if "b23.tv" in text or "bili2233" in text:
            try:
                from companion_v2.bili.shortlink import expand_short_link

                expanded = await expand_short_link(text)
            except Exception:  # noqa: BLE001 - 展开失败按原样解析
                expanded = ""
            if expanded:
                text = expanded
        return await self.ensure_host()._resolve_video_aid(text)

    async def watch_video(self, raw: str, *, source: str = "shared",
                          task_context: Any = None, bucket: str = "") -> dict[str, Any]:
        """完整看一条：详情 → 字幕与观众反响 → 模型摘要 → 记录 / 活动 / 记忆 / 回执。

        这条链路挂在 runtime 而不是 provider，是为了让两个入口共用：模型的
        `bili.video.watch` 工具，以及日程排到刷视频时段时的调度器。两边拿到的是
        同一个结果字典，差别只在谁触发。
        """
        if not self.enabled():
            raise LookupError("bili_disabled")
        host = self.ensure_host()
        aid, _ = await self.resolve_video_ref(raw)
        if not aid:
            raise LookupError("bili_video_unresolved")
        info = await host._get_video_info(aid)
        if not info:
            raise LookupError("bili_video_unavailable")
        bvid = str(info.get("bvid") or raw).strip()[:24]
        analysis_info = {
            "bvid": bvid, "title": info.get("title", ""), "desc": info.get("desc", ""),
            "up_name": info.get("owner_name", ""), "up_mid": info.get("owner_mid", ""),
            "tname": info.get("tname", ""), "duration": info.get("duration", 0),
            "pic": info.get("pic", ""), "cid": info.get("cid", 0), "oid": aid,
            "_depth_source": source,
        }
        joint: dict = {}
        # 「曾经看过」：同一条视频分析过就不再重跑模型。上游靠 video_memory.json
        # 的缓存做这件事，这里用记录库兼作缓存——语义一样，少一份要同步的状态。
        # 先查缓存再取材料：复用旧摘要时不该再抓字幕与热评，也不该白跑一次总结模型。
        existing = self.records().latest(bvid)
        # 旧分析若已暴露「字幕串了视频源」，复用等于把错的东西当真事记住。
        # 命中这类标记就当没缓存，重新看一遍。
        stale = existing is not None and host._analysis_has_subtitle_mismatch(existing.note)
        reusable = (existing is not None and existing.note and not stale
                    and existing.analysis_basis not in ("", "metadata", "seen_only"))
        if reusable:
            analysis = existing.note
            basis = existing.analysis_basis
            evaluation = {"score": existing.score,
                          "score_reason": existing.score_reason,
                          "review": existing.review, "mood": existing.mood,
                          "preference_signals": list(existing.preference_signals),
                          "search_keywords": list(existing.search_keywords)}
        else:
            joint = await host._build_joint_context(analysis_info)
            # 开了视觉且配置够用才走画面分析；否则退回字幕与观众反响。视觉是增强，
            # 不是看视频的前提——缺配置时不该让整条链路失败。
            if bool((self.config or {}).get("enable_visual", False)) and self.vision_ready():
                try:
                    analysis = " ".join(str(
                        await host._analyze_video_with_vision(analysis_info) or "").split())[:1600]
                except Exception:  # noqa: BLE001 - 视觉失败必须退回字幕
                    analysis = " ".join(str(
                        await host._analyze_video_text(analysis_info, joint) or "").split())[:1600]
            else:
                analysis = " ".join(str(
                    await host._analyze_video_text(analysis_info, joint) or "").split())[:1600]
            # 依据以「确实拿到什么」为准：没有字幕、也没有画面时，标题兜底的摘要
            # 不能标成 subtitles——那会让下面的评分与推荐建立在不可信的料上。
            basis = str(analysis_info.get("analysis_basis") or "")
            if not basis:
                basis = "subtitles" if str(joint.get("subtitle") or "").strip() else "metadata"
            if basis == "subtitles" and not str(joint.get("subtitle") or "").strip():
                basis = "metadata"
            analysis_info["analysis_basis"] = basis
            evaluation = await self.evaluate_video(
                info={**analysis_info}, material=analysis, basis=basis)

        from datetime import datetime, timezone

        now = datetime.now(timezone.utc)
        record = self.records().record(
            bvid=bvid, title=info.get("title", ""), author=info.get("owner_name", ""),
            duration_seconds=info.get("duration", 0),
            local_day=now.astimezone().date().isoformat(),
            source=source, note=analysis, watched_at=now,
            evaluation=evaluation, analysis_basis=basis,
            tname=info.get("tname", ""), up_mid=info.get("owner_mid", ""),
            source_detail=bucket)
        # 反哺角色生活：落一条已完成活动，进得了她的日常与日记素材。重复看同一条
        # 视频时 record() 已经把首次的摘要还回来，活动内容天然一致。
        activity = self.record_role_activity(
            task_context, activity_id=f"bili-watch:{record.local_day}:{record.bvid}",
            title=f"看了 B 站视频《{record.title}》", summary=record.note,
            watched_at=record.watched_at)
        remembered = await self.record_watch_memory(
            self._memory_entry(record, up_name=record.author,
                               tname=str(info.get("tname") or "")))
        published = self.publish_watch_receipt(
            bvid=record.bvid, title=record.title, summary=analysis,
            watched_at=record.watched_at, source=record.source, score=record.score)
        # 看完之后按分数决定要不要点赞/投币/收藏/关注。默认关；只对第一次看生效。
        # 互动要的是「这条视频的 id」：详情接口本身不返回 oid，必须在这里补上，
        # 否则赞/币/藏/关注与自动评论都会因为拿不到 aid 而静默跳过。
        interacted = await self.interact_after_watch(
            record=record, info={**info, "oid": aid}, first_time=existing is None,
            task_context=task_context)

        return {"record": record, "analysis": analysis, "info": info, "joint": joint,
                "basis": basis,
                "role_activity": getattr(activity, "activity_id", None),
                "remembered": bool(remembered), "published": bool(published),
                "interacted": interacted}

    # ── 看完之后留下痕迹 ──────────────────────────────────────────────────

    INTERACT_THRESHOLDS = {"like": 6.0, "favorite": 8.0,
                           "coin": 8.0, "follow": 9.0}
    RECOMMEND_MIN_SCORE = 7.0
    """觉得好到值得跟你说的那条线。比点赞高——点赞是她的态度，推荐是占你的时间。"""
    """各动作要多少分才做。默认只开了点赞，其余要另外配置。"""

    async def interact_after_watch(self, *, record: Any, info: dict,
                                   first_time: bool,
                                   task_context: Any = None) -> dict:
        """看完一条之后，按评分决定要不要留下痕迹。

        只对**第一次看**生效：同一条视频重复看不再点一遍。分数是模型看完内容后
        给的，不是标题猜的——凭标题打分去点赞等于乱点。
        """
        if not self.enabled():
            return {"status": "disabled"}
        if not first_time:
            return {"status": "seen_before", "suggested": None}
        score = getattr(record, "score", None)
        if score is None or float(score) <= 0:
            return {"status": "no_score", "suggested": None}
        # 推荐是独立开关：它不写 B 站、不发消息，所以不该被「允许写操作」或
        # 「自动互动」任一开关连带关掉。
        suggested = None
        if bool((self.config or {}).get("recommend_owner_enabled", False)):
            suggested = await self._recommend_owner(
                record=record, info=info, score=float(score))
        # 评论是公开发言，与点赞不是一回事：它有自己的开关，不跟着「自动互动」走。
        commented = await self._comment_after_watch(
            record, info, score=float(score), task_context=task_context)
        if not bool((self.config or {}).get("auto_interact_enabled", False)):
            return {"status": "disabled", "suggested": suggested, "comment": commented}
        aid = int(info.get("oid") or 0)
        if not aid:
            return {"status": "no_aid", "suggested": suggested}
        raw = (self.config or {}).get("auto_interact_actions")
        wanted = [str(item).strip().lower() for item in (raw or ["like"]) if str(item).strip()]
        host = self.ensure_host()
        acted: list[str] = []
        refused: list[dict] = []
        for action in wanted:
            threshold = self.INTERACT_THRESHOLDS.get(action)
            if threshold is None or float(score) < threshold:
                continue
            if await self._interact_once(host, action, aid, info, refused):
                acted.append(action)
        return {"status": "done" if acted else "nothing",
                "acted": acted, "refused": refused, "score": float(score),
                "suggested": suggested, "comment": commented}

    @staticmethod
    def _memory_entry(record: Any, *, up_name: str = "", tname: str = "") -> dict:
        """喂给外部记忆仓的那一份：她自己的评分与感想。

        **不带内容摘要**：摘要是「这个视频讲了什么」，那是 PC 记忆面那一轨的事；
        这一轨要的是「她当时怎么想」。两轨各有各的话，回忆时才是两种描述而不是同一段
        文字投两遍。字段名与 `mc_bridge.build_watch_memory_text` 对齐。
        """
        return {
            "bvid": str(getattr(record, "bvid", "") or ""),
            "title": str(getattr(record, "title", "") or ""),
            "up_name": up_name,
            "tname": tname,
            "duration": int(getattr(record, "duration_seconds", 0) or 0),
            "score": getattr(record, "score", None),
            "comment": str(getattr(record, "comment", "") or ""),
            "review": str(getattr(record, "review", "") or ""),
            "mood": str(getattr(record, "mood", "") or ""),
            "source": str(getattr(record, "source", "") or ""),
        }

    @staticmethod
    def _video_key(video: Any) -> str:
        """把 BV 号 / av 号 / 链接统一成台账里的键；认不出来就返回空串。"""
        text = str(video or "").strip()
        found = re.search(r"(BV[0-9A-Za-z]{10})", text)
        if found:
            return found.group(1)
        found = re.search(r"(av\d+)", text, re.IGNORECASE)
        return found.group(1).lower() if found else ""

    async def canonical_video_key(self, video: Any) -> str:
        """把任何视频标识换成台账统一使用的键。

        直接给 BV 就原样用；只给 aid / av / 带 aid 的链接时先问一次详情，换成它
        真正的 BV。少了这一步，「同一视频」在台账里会按写法裂成 av:42 与 BV… 两份，
        每视频只许说一次的额度就形同不存在。
        """
        text = str(video or "").strip()
        found = re.search(r"(BV[0-9A-Za-z]{10})", text)
        if found:
            return found.group(1)
        host = self.ensure_host()
        try:
            aid, _ = await host._resolve_video_aid(text)
        except Exception:  # noqa: BLE001 - 解析失败退回原始写法
            aid = None
        if aid:
            try:
                info = await host._get_video_info(aid)
            except Exception:  # noqa: BLE001 - 查不到就退回 aid 键
                info = None
            bvid = str((info or {}).get("bvid") or "").strip()
            if bvid:
                return bvid
            return f"aid:{aid}"
        return self._video_key(text)

    def note_comment(self, video: Any, text: str, rpid: Any = "") -> None:
        """把一次对外发言记进台账。手动调工具发的评论也走这里，
        否则自动那条不知道「已经说过了」，隔天还会再说一遍。"""
        key = self._video_key(video)
        if not key:
            return
        try:
            self.records().comment_posted(video_key=key, text=str(text or ""), rpid=rpid)
        except Exception:  # noqa: BLE001 - 台账写失败不该让发言看起来失败
            return

    def _comment_budget(self) -> tuple[float, int, int]:
        """(多少分才说, 每天最多几条, 同一条视频最多说几次)。

        三项都是配置项：配 0 一律表示「不」——用 ``or`` 顶默认值会把显式的 0 变成
        默认值，那正好把最需要它生效的那种配置反过来。
        """
        config = self.config or {}
        raw = config.get("auto_comment_min_score")
        try:
            minimum = float(7 if raw is None else raw)
        except (TypeError, ValueError):
            minimum = 7.0
        raw = config.get("auto_comment_daily_limit")
        try:
            limit = max(0, int(2 if raw is None else raw))
        except (TypeError, ValueError):
            limit = 2
        raw = config.get("auto_comment_per_video")
        try:
            per_video = max(0, int(1 if raw is None else raw))
        except (TypeError, ValueError):
            per_video = 1
        return minimum, limit, per_video

    async def _comment_after_watch(self, record: Any, info: dict, *, score: float,
                                    task_context: Any = None) -> dict:
        """看完一条之后，用她自己写的那句话去评论区说一句。

        用评价阶段已经写好的那句，不再单独调一次模型：那句话是她看完之后的真实
        反应，另起一次调用只会让「说的」和「想的」对不上。评论要过「允许写操作」
        与写闸门，且受每日条数限制、同一条视频只许一次。
        """
        from datetime import datetime, timezone

        if not bool((self.config or {}).get("auto_comment_enabled", False)):
            return {"status": "disabled"}
        text = str(getattr(record, "comment", "") or "").strip()
        if not text:
            return {"status": "no_comment"}
        minimum, limit, per_video = self._comment_budget()
        if float(score) < minimum:
            return {"status": "below_threshold", "min_score": minimum}
        if limit <= 0 or per_video <= 0:
            return {"status": "limit_zero"}
        bvid = str(getattr(record, "bvid", "") or "").strip()
        aid = int(info.get("oid") or 0)
        if not bvid or not aid:
            return {"status": "no_target"}
        day = datetime.now(timezone.utc).astimezone().date().isoformat()
        try:
            said = self.records().comments_on_video(bvid)
            if said >= per_video:
                return {"status": "already_commented", "said": said,
                        "per_video": per_video}
            if self.records().comments_on_day(day) >= limit:
                return {"status": "daily_limit", "limit": limit}
        except Exception:  # noqa: BLE001 - 台账读不到就按「没说过」处理
            pass
        host = self.ensure_host()
        try:
            sent = await host._send_comment(aid, text)
        except Exception:  # noqa: BLE001 - 一次发言失败不该让看视频失败
            sent = False
        if not sent:
            return {"status": "refused",
                    "reason": str(getattr(host, "last_write_refusal", ""))[:120]}
        rpid = sent if isinstance(sent, int) and not isinstance(sent, bool) else ""
        self.note_comment(bvid, text, rpid)
        # 对外发言也是她做过的事：落一条生活操作，回忆里才有「我昨天在哪条下面说过话」。
        # 没有上下文就不硬造——凭空造一个角色上下位比少记一条更糟。
        if task_context is not None:
            self.record_role_activity(
                task_context, activity_id=f"bili-comment:{day}:{bvid}",
                title=f"在 B 站评论了《{getattr(record, 'title', '') or ''}》",
                summary=text, watched_at=datetime.now(timezone.utc),
                request_id=f"comment:{bvid}")
        return {"status": "posted", "text": text, "rpid": rpid or None}

    def _recommend_daily_limit(self) -> int:
        raw = (self.config or {}).get("recommend_owner_daily_limit")
        try:
            return max(0, int(3 if raw is None else raw))
        except (TypeError, ValueError):
            return 3

    def _recommended_today(self) -> int:
        """今天已经推荐过几条。用回执前缀数——它们就是「发出去过的」那一批。"""
        application = self.application()
        if application is None:
            return 0
        store = getattr(getattr(application, "runtime", None), "configuration_store", None)
        if store is None:
            return 0
        from datetime import datetime, timezone

        day = datetime.now(timezone.utc).astimezone().date().isoformat()
        try:
            with store.transaction() as connection:
                rows = connection.execute(
                    "SELECT value FROM runtime_metadata WHERE key >= ? AND key < ?",
                    (RECOMMEND_PREFIX, RECOMMEND_PREFIX + chr(0xFFFF))).fetchall()
        except Exception:  # noqa: BLE001
            return 0
        import json

        count = 0
        for row in rows:
            try:
                payload = json.loads(row[0] if not isinstance(row, dict) else row["value"])
            except (TypeError, ValueError):
                continue
            if str(payload.get("day") or "") == day:
                count += 1
        return count

    async def _recommend_owner(self, *, record: Any, info: dict,
                               score: float) -> dict | None:
        """觉得好，就放进「值得跟主人提一句」的那条链。

        只写一条回执，由既有的接触链决定要不要说、怎么说——这里不自己发消息。
        像她看完随手说一句，而不是播报。
        """
        if score < self.RECOMMEND_MIN_SCORE:
            return None
        bvid = str(getattr(record, "bvid", "") or "").strip()
        if not bvid:
            return None
        limit = self._recommend_daily_limit()
        if limit and self._recommended_today() >= limit:
            return {"status": "daily_limit", "limit": limit}
        application = self.application()
        if application is None:
            return {"status": "no_application"}
        store = getattr(getattr(application, "runtime", None), "configuration_store", None)
        if store is None:
            return {"status": "no_store"}
        import json
        from datetime import datetime, timezone

        now = datetime.now(timezone.utc)
        payload = json.dumps({
            "bvid": bvid,
            "title": str(getattr(record, "title", "") or "")[:120],
            "reason": str(getattr(record, "review", "") or "")[:300],
            "score": score,
            "day": now.astimezone().date().isoformat(),
            "at": now.isoformat(timespec="seconds"),
        }, ensure_ascii=False, sort_keys=True)
        try:
            with store.transaction() as connection:
                connection.execute(
                    "INSERT INTO runtime_metadata(key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (RECOMMEND_PREFIX + bvid, payload))
        except Exception:  # noqa: BLE001 - 推荐失败不该让看视频失败
            return {"status": "failed"}
        return {"status": "queued", "bvid": bvid}

    async def _interact_once(self, host: Any, action: str, aid: int,
                             info: dict, refused: list) -> bool:
        """做一个动作。闸门的用法按方法自身的实现区分。

        ``_like_video`` **内部自带闸门**，再包一层会记两笔额度；``_coin_video``
        / ``_fav_video`` / ``_follow_user`` 内部没有，必须在这里包。
        """
        if action == "like":
            return bool(await host._like_video(aid))
        gate = "like"
        # 客户端会把 B 站返回码写进 error_sink；拿它记账，风控码（-352/-412/…）
        # 才不会在上层被折成 -1，熔断才拦得住后续动作。
        sink: dict = {}
        if action == "coin":
            caller = lambda: host._coin_video(aid, num=1, error_sink=sink)  # noqa: E731
        elif action == "favorite":
            caller = lambda: host._fav_video(aid, error_sink=sink)  # noqa: E731
        elif action == "follow":
            mid = str(info.get("owner_mid") or "").strip()
            if not mid:
                return False
            caller = lambda: host._follow_user(mid, error_sink=sink)  # noqa: E731
        else:
            return False
        if not host._screen_write(gate):
            refused.append({"action": action,
                            "reason": str(getattr(host, "last_write_refusal", ""))[:120]})
            return False
        try:
            ok = bool(await caller())
        except Exception:  # noqa: BLE001 - 一次互动失败不该让看视频失败
            ok = False
        code = 0 if ok else sink.get("code")
        host._note_write_result(gate, code if isinstance(code, int) else -1)
        if not ok:
            refused.append({"action": action,
                            "reason": str(sink.get("hint")
                                          or getattr(host, "last_write_refusal", ""))[:120]})
        return ok

    # ── 挑一条视频看 ──────────────────────────────────────────────────────

    SOURCE_ORDER = ("fav", "follow", "search", "pool")

    def _source_quotas(self, total: int) -> dict[str, int]:
        """四类来源的名额：均分，余数按 fav→follow→search→pool 补。"""
        total = max(0, int(total or 0))
        base, remainder = divmod(total, len(self.SOURCE_ORDER))
        return {name: base + (1 if remainder > index else 0)
                for index, name in enumerate(self.SOURCE_ORDER)}

    def _batch_quotas(self, count: int,
                      existing: dict[str, int] | None = None) -> dict[str, int]:
        """本次要补几个名额：每补一个，取「当前计数低于均分份额」的第一个来源。

        效果是让当天的来源分布尽量平均——不会连着几次都从收藏夹挑。
        """
        counts = {name: max(0, int((existing or {}).get(name, 0)))
                  for name in self.SOURCE_ORDER}
        batch = {name: 0 for name in self.SOURCE_ORDER}
        for _ in range(max(0, int(count or 0))):
            wanted = self._source_quotas(sum(counts.values()) + 1)
            for name in self.SOURCE_ORDER:
                if counts[name] < wanted[name]:
                    counts[name] += 1
                    batch[name] += 1
                    break
        return batch

    def _today_source_counts(self) -> dict[str, int]:
        """今天各来源已经看了几个。``source_detail`` 存的就是来源名。"""
        from datetime import datetime, timezone

        day = datetime.now(timezone.utc).astimezone().date().isoformat()
        counts = {name: 0 for name in self.SOURCE_ORDER}
        try:
            rows = self.records().watched_on(day)
        except Exception:  # noqa: BLE001 - 读不到就当没看过
            return counts
        for row in rows:
            name = str(getattr(row, "source_detail", "") or "")
            if name in counts:
                counts[name] += 1
        return counts

    def _taste_window(self) -> int:
        try:
            return max(1, int((self.config or {}).get("proactive_taste_window_days") or 7))
        except (TypeError, ValueError):
            return 7

    def _taste_profile(self) -> dict:
        """读兴趣画像。带 30 秒缓存——一次选片会调好几次，不必反复读盘。

        画像和观看记录是两件事：记录是「看过什么」，画像是「打算多看点 / 少看点」。
        两处都读，缺一个都不完整。读失败返回空画像，不阻断选片。
        """
        from companion_v2.bili import taste_profile
        # 关掉开关就返回空画像：调用方三处都不用各自判断，空画像天然是「不参与」。
        if not bool((self.config or {}).get("taste_profile_enable", True)):
            return taste_profile.empty_profile()
        now = time.monotonic()
        cached = getattr(self, "_profile_cache", None)
        if cached is not None and now - cached[0] < 30:
            return cached[1]
        try:
            profile = taste_profile.load_profile(self.data_dir)
        except Exception:  # noqa: BLE001 - 画像读不出来就当没填
            profile = taste_profile.empty_profile()
        self._profile_cache = (now, profile)
        return profile
    def _taste_index(self) -> dict:
        """最近记录收敛成的口味查表。读失败就退化成空表，不阻断选片。"""
        from companion_v2.bili import ranking, taste
        from .sources import tname_to_tid

        try:
            rows = self.records().recent(days=self._taste_window(), limit=200)
        except Exception:  # noqa: BLE001
            rows = ()
        # 按半衰期加权再分正负：两周前的一次「喜欢」不该和昨天的一样重。
        liked: list[str] = []
        disliked: list[str] = []
        for item in taste.weighted_signals(rows):
            if item["positive"] > item["negative"]:
                liked.append(item["value"])
            else:
                disliked.append(item["value"])
        # 手填的画像也并进来：记录是「已发生」，画像是「打算」，两个都是依据。
        # 手填的排前面——人明确写下的意向比统计推断更该被听。
        profile = self._taste_profile()
        for item in profile.get("interests") or []:
            topic = str((item or {}).get("topic") or "").strip()
            if topic and topic not in liked:
                liked.append(topic)
        for item in profile.get("dislikes") or []:
            topic = str((item or {}).get("topic") or "").strip()
            if topic and topic not in disliked:
                disliked.append(topic)
        return ranking.build_index(
            taste.recent(rows, days=self._taste_window()), tname_to_tid(),
            liked=liked, disliked=disliked)

    def _search_keywords(self) -> list[str]:
        """搜索方向：配置优先，否则从口味反推分区名 + 喜欢的作品名。"""
        from companion_v2.bili import taste
        from .sources import tname_to_tid, zone_names

        # `watch_keyword` 是单独的「刷视频方向」，优先于搜索词列表——
        # 不接的话那个键就只是个摆设，schema 里承诺的兜底也不存在。
        single = str((self.config or {}).get("watch_keyword", "") or "").strip()
        if single:
            return [single[:40]]
        raw = str((self.config or {}).get("proactive_search_keywords", "") or "")
        words = [item.strip() for item in raw.replace("，", ",").split(",") if item.strip()]
        if words:
            return words[:3]
        try:
            rows = self.records().recent(days=self._taste_window(), limit=100)
        except Exception:  # noqa: BLE001
            return []
        names = zone_names()
        picked: list[str] = []
        # 画像里「打算多看点」的排最前：那是用户手填的意向，比从记录反推的分区更准。
        profile = self._taste_profile()
        for item in profile.get("interests") or []:
            topic = str((item or {}).get("topic") or "").strip()
            if topic and topic not in picked:
                picked.append(topic[:40])
        for tid in taste.taste_tids(
                taste.recent(rows, days=self._taste_window()), tname_to_tid())[:2]:
            label = names.get(int(tid))
            if label and label != "全站" and label not in picked:
                picked.append(label)
        for row in rows:
            for signal in getattr(row, "preference_signals", ()) or ():
                if not isinstance(signal, dict):
                    continue
                if str(signal.get("polarity") or "") in ("like", "curious"):
                    value = str(signal.get("value") or "").strip()
                    if value and value not in picked:
                        picked.append(value)
        # 「少看或不看」只做排除、不做加分：画像说了不想看，就不该拿它当搜索方向。
        blocked = {str((item or {}).get("topic") or "").strip().casefold()
                   for item in (profile.get("dislikes") or [])}
        blocked.discard("")
        if blocked:
            picked = [word for word in picked if word.casefold() not in blocked]
        picked = picked[:3]
        return self._dedupe_search_keywords(picked)

    def _dedupe_search_keywords(self, words: list[str]) -> list[str]:
        """别反复搜同一个方向。

        ``video_discovery`` 里的逻辑是现成的：按「和最近看过的题材有多像」重排，
        给探索方向一次机会，仍然不足三个才用内置的探索词补。它要的 history 只是
        标题与来源，从自己的记录里拼得出来。
        """
        if not words:
            return words
        if not bool((self.config or {}).get("search_query_dedup_enabled", False)):
            return words
        try:
            from .source.core.video_discovery import prepare_discovery_queries
            rows = self.records().recent(days=self._taste_window(), limit=30)
        except Exception:  # noqa: BLE001 - 去重失败就按原样搜
            return words
        history = []
        for row in rows:
            history.append({"title": getattr(row, "title", ""),
                            "source": "search" if getattr(row, "source_detail", "") == "search"
                                      else "",
                            "source_detail": getattr(row, "source_detail", ""),
                            "discovery_mode": "explore"
                                              if getattr(row, "discovery_mode", "") == "explore"
                                              else "interest"})
        try:
            prepared = prepare_discovery_queries(list(words), history, [])
        except Exception:  # noqa: BLE001
            return words
        cleaned = [str(item).strip()[:40] for item in (prepared or ()) if str(item).strip()]
        return cleaned[:3] or words

    def _config_list(self, key: str, default: Any = None) -> Any:
        value = (self.config or {}).get(key)
        return default if value is None else value

    @staticmethod
    def _tag(items: Any, bucket: str, *, cap: int | None = None) -> list[dict]:
        """给候选打上来源标记，记录时用来算来源配额。"""
        pool = items or ()
        if cap:
            pool = pool[:cap]
        tagged = []
        for item in pool:
            if not isinstance(item, dict) or not item.get("bvid"):
                continue
            video = dict(item)
            video["_bucket"] = bucket
            tagged.append(video)
        return tagged

    async def collect_candidates(self, *, target: int = 1,
                                 keyword: str = "") -> list[dict]:
        """按配额从四类来源收集候选，按口味排序后返回（只收集，不消费）。"""
        if not self.enabled():
            raise LookupError("bili_disabled")
        from companion_v2.bili import ranking, taste
        from . import sources

        host = self.ensure_host()
        wanted = max(1, int(target or 1))
        # 至少凑 4 个名额——四类来源各占一个。只补 wanted+2 的话余数会被前三个
        # 吃掉，公开池永远是 0，等于只用搜索，那就退回「一个关键词打转」了。
        quotas = self._batch_quotas(max(4, wanted + 3), self._today_source_counts())
        seen = {str(getattr(row, "bvid", "")) for row in
                (self.records().recent(days=30, limit=300) or ())}
        collected: list[dict] = []
        if quotas["fav"]:
            found = await sources.fav(host, self._config_list("proactive_fav_folders"))
            collected.extend(self._tag(found, "fav", cap=quotas["fav"] * 4))
        if quotas["follow"]:
            found = await sources.follow(
                host, self._config_list("proactive_follow_uids"),
                target=quotas["follow"] * 2, seen=seen)
            collected.extend(self._tag(found, "follow"))
        if quotas["search"]:
            # 调用方给了方向就用它，否则从口味反推
            given = str(keyword or "").strip()
            keywords = [given[:40]] if given else self._search_keywords()
            if keywords:
                found = await sources.search(host, keywords,
                                             limit=quotas["search"] * 3 + 2, seen=seen)
                collected.extend(self._tag(found, "search"))
        if quotas["pool"]:
            found = await sources.pool(host, self._config_list("proactive_video_pools"))
            collected.extend(self._tag(found, "pool", cap=quotas["pool"] * 8))
        collected = sources.dedupe_by_bvid(collected)
        if bool((self.config or {}).get("proactive_taste_rank_enable", True)):
            collected = ranking.rank_candidates(
                collected, self._taste_index(), taste.exploration_ratio(self.config))
        return [item for item in collected
                if str(item.get("bvid") or "") and str(item.get("bvid")) not in seen]

    # ── 看之前问一句想不想看 ──────────────────────────────────────────────

    async def _wants_to_watch(self, video: dict) -> bool:
        """只凭标题、UP、分区、简介判断想不想看这条。

        默认放行：模型没配、调用失败、回答看不懂，都当「想」。宁可多看一个，
        也不该因为一次调用失败就把候选全丢掉。
        """
        host = self.ensure_host()
        caller = getattr(host, "_llm_call", None)
        if caller is None:
            return True
        taste_hint = ""
        try:
            # 注意别把模块名也叫 taste——那样 tastes 变量会被 import 覆盖成模块，
            # 没有信号时拿去 join 会 TypeError。
            from companion_v2.bili import taste as taste_mod
            recent = self.records().recent(days=self._taste_window(), limit=50)
            signals = taste_mod.weighted_signals(recent, half_life_days=7)[:6]
            if signals:
                liked = "、".join(
                    "{}（{}）".format(
                        item["value"],
                        "喜欢" if item["positive"] > item["negative"] else "不太喜欢")
                    for item in signals)
                taste_hint = "\n你最近的口味：" + liked + "\n"
        except Exception:  # noqa: BLE001 - 口味取不到就不当依据
            taste_hint = ""
        # 手填的画像也进 prompt：那是「打算多看点 / 少看点」，比统计出来的更明确。
        try:
            from companion_v2.bili import taste_profile as profile_mod
            block = profile_mod.profile_prompt_block(self._taste_profile())
            if block:
                taste_hint += "\n你自己写下的偏好：\n" + block + "\n"
        except Exception:  # noqa: BLE001 - 画像取不到就不当依据
            pass
        prompt = "".join((
            "你正在给自己挑一个 B 站视频看。只根据标题、UP 主、分区和简介，",
            "判断你此刻想不想看这条。\n",
            taste_hint,
            "\n标题：", str(video.get("title") or "")[:120],
            "\nUP主：", str(video.get("up_name") or "")[:60],
            "\n分区：", str(video.get("tname") or "")[:30],
            "\n简介：", str(video.get("desc") or "")[:180], "\n\n",
            "判断标准：\n",
            "- 标题有趣、信息量高、可能合口味，回答 yes；\n",
            "- 明显像标题党、广告、搬运、你大概率没兴趣，回答 no；\n",
            "- 不要太挑剔，不确定就 yes。\n",
            "只输出一行：yes 或 no，后面可以用不超过 12 字写理由。",
        ))
        try:
            raw = str(await caller(prompt, max_tokens=40) or "").strip().lower()
        except Exception:  # noqa: BLE001 - 筛选失败就放行
            return True
        if not raw:
            return True
        return not raw.startswith(("no", "不", "否"))

    def _prefilter_enabled(self) -> bool:
        return bool((self.config or {}).get("watch_prefilter_enabled", False))

    def _prefilter_max_rejects(self) -> int:
        raw = (self.config or {}).get("watch_prefilter_max_rejects")
        try:
            return max(0, min(10, int(3 if raw is None else raw)))
        except (TypeError, ValueError):
            return 3

    async def pick_next_video(self, *, keyword: str = "") -> dict:
        """挑一条没看过的。返回的字典带 ``_bucket``，记录时要用。"""
        picks = await self.pick_next_videos(count=1, keyword=keyword)
        return picks[0]

    async def pick_next_videos(self, *, count: int = 1, keyword: str = "",
                               pool_limit: int = 0) -> list[dict]:
        """挑若干条没看过的，按口味顺序。

        一次想刷好几条时用这个：候选一次收够，避免每条都重跑一遍四类来源。
        预筛只影响顺序——全被拒时仍按原顺序返回，不让「今天没视频看」成为结果。

        ``pool_limit`` 是候选池上限（工具参数 ``limit``）：只缩池子，不增加本次
        观看条数——看几条始终由 ``count`` 决定。
        """
        wanted = max(1, min(3, int(count or 1)))
        collected = await self.collect_candidates(target=wanted, keyword=keyword)
        if not collected:
            raise LookupError("bili_nothing_to_watch")
        if pool_limit:
            collected = collected[:max(wanted, int(pool_limit))]
        if not self._prefilter_enabled():
            return collected[:wanted]
        max_rejects = self._prefilter_max_rejects()
        accepted: list[dict] = []
        rejected = 0
        for video in collected:
            if len(accepted) >= wanted or rejected >= max_rejects:
                break
            if await self._wants_to_watch(video):
                accepted.append(video)
            else:
                rejected += 1
        # 挑不够就用原顺序补齐：预筛只是调顺序的偏好，不该让「今天没视频看」
        # 成为结果，也不该让「拒到上限」变成空手而归。
        for video in collected:
            if len(accepted) >= wanted:
                break
            if video not in accepted:
                accepted.append(video)
        return accepted[:wanted]

    # ── 番剧 ──────────────────────────────────────────────────────────────

    def _bangumi_limit(self) -> int:
        from companion_v2.bili import anime

        # 只有「没配」才用默认；配了 0 就按 0 算，再由下限抬到 1——不用 or 顶掉，
        # 那会让显式配的 0 静默变回 8。
        raw = (self.config or {}).get("bangumi_result_limit")
        try:
            return max(1, min(20, int(anime.MAX_TITLES if raw is None else raw)))
        except (TypeError, ValueError):
            return anime.MAX_TITLES

    async def search_bangumi(self, keyword: str, *, limit: int = 0) -> list[dict]:
        """按关键词搜番剧。只读。"""
        if not self.enabled():
            raise LookupError("bili_disabled")
        word = str(keyword or "").strip()[:80]
        if not word:
            raise ValueError("bili_bangumi_keyword_missing")
        from companion_v2.bili import anime

        host = self.ensure_host()
        found = await host.search_bilibili_bangumi(
            word, ps=max(1, min(20, int(limit or self._bangumi_limit()))))
        return anime.search_results(found, limit=limit or self._bangumi_limit())

    async def bangumi_detail(self, *, season_id: int = 0, ep_id: int = 0) -> dict:
        """番剧详情。给 ``season_id`` 或 ``ep_id`` 之一。只读。"""
        if not self.enabled():
            raise LookupError("bili_disabled")
        if not season_id and not ep_id:
            raise ValueError("bili_bangumi_target_missing")
        from companion_v2.bili import anime

        host = self.ensure_host()
        raw = await host.get_bangumi_detail(
            season_id=int(season_id) if season_id else None,
            ep_id=int(ep_id) if ep_id else None)
        detail = anime.detail(raw)
        if detail is None:
            raise LookupError("bili_bangumi_not_found")
        return detail

    async def bangumi_timeline(self, *, max_days: int = 0) -> list[dict]:
        """新番放送表。只读。"""
        if not self.enabled():
            raise LookupError("bili_disabled")
        from companion_v2.bili import anime

        host = self.ensure_host()
        raw = max_days if max_days else (self.config or {}).get("bangumi_timeline_days")
        try:
            days = max(1, min(7, int(anime.MAX_TIMELINE_DAYS if raw is None else raw)))
        except (TypeError, ValueError):
            days = anime.MAX_TIMELINE_DAYS
        # 上游是 before=0 / after=N，语义是 [今天, 今天+N]，共 N+1 天；
        # 而 anime.timeline 的 max_days 是「最多几个日期」。这里多要一天，
        # 免得最后一天被截掉。
        rows = await host.get_bangumi_timeline(day_before=0, day_after=days)
        return anime.timeline(rows, max_days=days)

    async def followed_bangumi(self, *, limit: int = 0) -> list[dict]:
        """在追的番。需要配 ``dede_user_id`` 与登录态。"""
        if not self.enabled():
            raise LookupError("bili_disabled")
        from companion_v2.bili import anime

        host = self.ensure_host()
        rows = await host._get_followed_bangumi(follow_status=2)
        return anime.followed(rows, limit=limit or self._bangumi_limit())

    # ── 看番（挑一部 → 找没看过的集 → 评价）──────────────────────────────

    def _bangumi_pools(self) -> list[str]:
        raw = (self.config or {}).get("bangumi_watch_pools")
        pools = [str(item).strip().lower() for item in (raw or []) if str(item).strip()]
        known = [name for name in pools if name in ("trending", "timeline")]
        return known or ["trending"]

    def _bangumi_batch(self) -> int:
        raw = (self.config or {}).get("bangumi_episode_count")
        try:
            return max(1, min(3, int(1 if raw is None else raw)))
        except (TypeError, ValueError):
            return 1

    def _bangumi_continue_score(self) -> float:
        raw = (self.config or {}).get("bangumi_continue_score")
        try:
            return float(7 if raw is None else raw)
        except (TypeError, ValueError):
            return 7.0

    async def bangumi_trending(self, *, limit: int = 0) -> list[dict]:
        """番剧排行榜。只读。"""
        if not self.enabled():
            raise LookupError("bili_disabled")
        from companion_v2.bili import anime

        host = self.ensure_host()
        rows: list[dict] = []
        for season_type in (1, 4):
            try:
                items = await host.get_bangumi_trending(season_type=season_type)
            except Exception:  # noqa: BLE001 - 一个榜拉不到不影响另一个
                continue
            rows.extend(anime.trending(items))
        if not rows:
            raise LookupError("bili_bangumi_trending_unavailable")
        return rows[:max(1, min(30, int(limit or self._bangumi_limit())))]

    async def pick_bangumi(self) -> int:
        """挑一部番看：追更中的优先，其次是没看完的热门。

        看完的番（记忆里 marked completed，或者剧集全部看过）不再挑——重复看同一部
        只会让她的话越来越像复读。返回 season_id，挑不到返回 0。
        """
        if not self.enabled():
            raise LookupError("bili_disabled")
        host = self.ensure_host()
        candidates = await self._bangumi_candidates(host)
        if not candidates:
            return 0
        import random

        # 追更中（有历史但还有没看的集）优先；没有就从头挑
        following = [item for item in candidates if item["watched"]]
        pool = following if (following and random.random() < 0.6) else candidates
        chosen = random.choice(pool)
        return int(chosen["season_id"])

    async def _bangumi_candidates(self, host: Any) -> list[dict]:
        """候选番：每个都带「看过几集」，已全部看完的剔除。"""
        from companion_v2.bili import anime

        seen: set[int] = set()
        candidates: list[dict] = []
        for pool in self._bangumi_pools():
            try:
                if pool == "trending":
                    rows: list[dict] = []
                    for season_type in (1, 4):
                        rows.extend(await host.get_bangumi_trending(season_type=season_type))
                    items = anime.trending(rows, limit=12)
                else:
                    items = anime.timeline(
                        await host.get_bangumi_timeline(day_before=2, day_after=0),
                        max_days=3)
            except Exception:  # noqa: BLE001 - 一个池坏了不该让选番失败
                continue
            for item in items:
                season_id = int(item.get("season_id") or 0)
                if not season_id or season_id in seen:
                    continue
                seen.add(season_id)
                candidates.append({
                    "season_id": season_id,
                    "title": item.get("title", ""),
                    "score": item.get("score") or 0,
                    "watched": len(host._get_watched_ep_ids(season_id)),
                })
        # 已全部看完的剔除：只有拿得到详情才判断得了，这里用「看过集数 > 0 且
        # 详情里的集数都看过」的轻量判据——详情太贵，先按记忆里的 completed 标记筛。
        memory = host._load_bangumi_memory()
        done = {int(sid) for sid, record in memory.items()
                if isinstance(record, dict) and record.get("completed")}
        return [item for item in candidates if item["season_id"] not in done]

    async def watch_bangumi(self, *, season_id: int = 0, ep_id: int = 0,
                            task_context: Any = None, count: int = 0) -> dict:
        """看番：挑一部（或指定一部）→ 逐集看 → 评价 → 落生活操作与记忆。

        看到一半评分太低、她也不想追，就停在那里——不为了「看完一部」硬撑。
        每集都单独评价、单独记账，和看视频同一条链路。
        """
        if not self.enabled():
            raise LookupError("bili_disabled")
        host = self.ensure_host()
        if not season_id:
            season_id = await self.pick_bangumi()
        if not season_id:
            raise LookupError("bili_bangumi_nothing_to_watch")
        detail = await host.get_bangumi_detail(season_id=season_id)
        if not detail or not detail.get("episodes"):
            raise LookupError("bili_bangumi_unavailable")
        episodes = [ep for ep in detail["episodes"] if ep.get("ep_id")]
        if not episodes:
            raise LookupError("bili_bangumi_unavailable")
        watched_ids = host._get_watched_ep_ids(season_id)
        queue = [ep for ep in episodes if ep["ep_id"] not in watched_ids]
        if ep_id:
            target = [ep for ep in episodes if ep["ep_id"] == ep_id]
            if not target:
                raise LookupError("bili_bangumi_episode_missing")
            rest = [ep for ep in episodes[episodes.index(target[0]) + 1:]
                    if ep["ep_id"] not in watched_ids]
            queue = target + rest
        if not queue:
            raise LookupError("bili_bangumi_all_watched")
        budget = max(1, min(3, int(count or self._bangumi_batch())))
        continue_score = self._bangumi_continue_score()
        seen: list[dict] = []
        for episode in queue[:budget]:
            watched = await self._watch_one_episode(
                host, detail, episode, season_id=season_id,
                task_context=task_context)
            seen.append(watched)
            score = watched.get("score")
            if (score is not None and float(score) < continue_score
                    and not watched.get("want_continue")):
                break
        return {"season_id": season_id, "title": str(detail.get("title") or ""),
                "count": len(seen), "episodes": seen,
                "finished": len(watched_ids) + len(seen) >= len(episodes)}

    async def _watch_one_episode(self, host: Any, detail: dict, episode: dict, *,
                                 season_id: int, task_context: Any) -> dict:
        """看一集：分析、评价、落记录。任何一步失败都不编造分数。"""
        from datetime import datetime, timezone

        ep_index = str(episode.get("ep_index") or "?")[:8]
        ep_title = str(episode.get("long_title") or episode.get("title") or "")[:120]
        season_title = str(detail.get("title") or "")[:120]
        context = ""
        try:
            context = await host._get_bangumi_context_with_summary(season_id, season_title) or ""
        except Exception:  # noqa: BLE001 - 前情提要不是看番的前提
            context = ""
        analysis = ""
        try:
            analysis = " ".join(str(
                await host._analyze_bangumi_episode(detail, episode) or "").split())[:1600]
        except Exception:  # noqa: BLE001 - 分析失败按「没拿到内容」处理
            analysis = ""
        if not analysis:
            return {"ep_id": episode.get("ep_id"), "ep_index": ep_index,
                    "title": ep_title, "status": "unreadable"}
        evaluation: dict = {}
        try:
            evaluation = await host._evaluate_bangumi_episode(
                detail, episode, analysis, context) or {}
        except Exception:  # noqa: BLE001 - 评价失败就不给分
            evaluation = {}
        score = evaluation.get("score")
        review = str(evaluation.get("review") or "")[:180]
        comment = str(evaluation.get("comment") or "")[:80]
        mood = str(evaluation.get("mood") or "")[:16]
        now = datetime.now(timezone.utc)
        try:
            host._save_bangumi_episode_memory(
                season_id=season_id, season_title=season_title, ep_info=episode,
                score=score, mood=mood, review=review, comment=comment,
                description=analysis[:300])
        except Exception:  # noqa: BLE001 - 记不进番剧记忆不影响这一集看完
            pass
        day = now.astimezone().date().isoformat()
        activity = self.record_role_activity(
            task_context, activity_id=f"bili-bangumi:{season_id}:{episode.get('ep_id')}:{day}",
            title=f"看了番剧《{season_title}》第{ep_index}话",
            summary=(review or analysis)[:16384], watched_at=now,
            request_id=f"bangumi:{episode.get('ep_id')}")
        remembered = await self.record_watch_memory({
            "bvid": f"season{season_id}-ep{episode.get('ep_id')}",
            "title": f"{season_title} 第{ep_index}话 {ep_title}".strip(),
            "up_name": "", "tname": "番剧",
            "score": score, "comment": comment, "review": review, "mood": mood,
            "source": "bangumi",
        })
        return {"ep_id": episode.get("ep_id"), "ep_index": ep_index, "title": ep_title,
                "aid": episode.get("aid") or 0, "score": score, "review": review,
                "mood": mood, "want_continue": bool(evaluation.get("want_continue")),
                "status": "watched",
                "role_activity": getattr(activity, "activity_id", None),
                "remembered": bool(remembered)}

    async def follow_bangumi(self, season_id: int) -> bool:
        """追一部番。写操作，闸门由 provider 统一过。"""
        if not self.enabled():
            raise LookupError("bili_disabled")
        if not season_id:
            raise ValueError("bili_bangumi_season_missing")
        host = self.ensure_host()
        return bool(await host._follow_bangumi(int(season_id)))

    # ── 关注动态（只看不发）──────────────────────────────────────────────

    def _dynamics_limit(self) -> int:
        from companion_v2.bili import anime

        raw = (self.config or {}).get("dynamics_max_items")
        try:
            return max(1, min(50, int(anime.MAX_DYNAMICS if raw is None else raw)))
        except (TypeError, ValueError):
            return anime.MAX_DYNAMICS

    async def following_dynamics(self, *, limit: int = 0) -> dict:
        """关注的人今天发了什么。只读——**不发**动态。"""
        if not self.enabled():
            raise LookupError("bili_disabled")
        from companion_v2.bili import anime

        host = self.ensure_host()
        cap = max(1, min(50, int(limit or self._dynamics_limit())))
        rows = await host.get_following_updates(limit=cap)
        items = anime.dynamics(rows, limit=cap)
        return {"items": items, "count": len(items),
                "summary": anime.describe(items)}

    # ── 私信 ──────────────────────────────────────────────────────────────

    async def private_unread(self) -> dict:
        """哪些会话有新消息。只读——不回。"""
        from .private_service import PrivateMessages

        return await PrivateMessages(self).unread()

    async def reply_to_private_messages(self) -> dict:
        """跑一轮私信：有人找她就看，值得回就回一句。

        编排在 ``private_service``；判定与解析在 ``companion_v2/bili/inbox``。
        """
        from .private_service import PrivateMessages

        return await PrivateMessages(self).run_once()

    async def reply_to_comments(self) -> dict:
        """别人回复她、或在评论里 @ 她时，回一轮。

        编排在 ``reply_service``——那边只管串流程，判定与解析在
        ``companion_v2/bili/replies``。这里留一层是为了让调用方只需要拿到 runtime。
        """
        from .reply_service import CommentReplies

        return await CommentReplies(self).run_once()

    async def pick_unseen(self, keyword: str, *, limit: int = 5) -> tuple[str, int]:
        """按关键词搜一圈，挑第一条最近 14 天没看过的。

        只做「看哪条」这一件事：真正的看视频链路在 ``watch_video``，两处入口共用。
        返回 ``(bvid, 候选数)``。
        """
        if not self.enabled():
            raise LookupError("bili_disabled")
        items = await self.ensure_host().search_bilibili_videos(keyword, ps=limit)
        if not items:
            raise LookupError("bili_nothing_to_watch")
        records = self.records()
        for item in items:
            bvid = str(item.get("bvid") or "").strip()
            if bvid and not records.seen_recently(bvid, within=14):
                return bvid, len(items)
        raise LookupError("bili_all_seen_recently")

    def build_native(self, version: str) -> Any:
        from companion_v2.bili.provider import NativeBiliProvider

        self._native_provider = NativeBiliProvider(self, version=version)
        return self._native_provider
