"""B 站的拓展页后端：陪伴小屋「B站」页面读记录用。

形状照 ``native_extension_api.py``：一个 ``routes()`` 返回路由表，由
``astrbot_host/web_api.py`` 的注册总闸统一挂上去。鉴权直接继承
``PerceptionWebAPI``——必须登录 Dashboard、需要 ``page.management`` 权限。

**不照 live/page_api.py**：那个文件的 ``register_routes`` 全树没有调用点，
是死代码；真正的注册入口在 ``web_api.py`` 的 ``all_routes`` 累加链里。

记录里有她发出去的评论原文、私信对象、看过的视频标题。这些都是个人数据，
所以每条路由都逐请求鉴权，不做匿名可读。
"""

from __future__ import annotations

import asyncio
import base64
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from astrbot.api.web import request

from companion_v2.execution.models import TaskError

from astrbot_host.perception_api import PerceptionWebAPI

PREFIX = "/astrbot_plugin_private_companion/bili"
EXTENSION = "bili"


MAX_IMAGE_BYTES = 4 * 1024 * 1024
IMAGE_MIMES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
               ".webp": "image/webp", ".gif": "image/gif"}


def _image_data_url(path: Any) -> str:
    """把动态配图内联成 data URL；读不到就返回空串。

    页面拿不到磁盘路径，只能把字节带过去。只认图片扩展名、限 4 MiB——
    这是「看一眼她配了什么图」的展示需求，不承担大文件分发。
    """
    text = str(path or "").strip()
    if not text:
        return ""
    file = Path(text)
    try:
        if not file.is_file():
            return ""
        mime = IMAGE_MIMES.get(file.suffix.lower())
        if mime is None:
            return ""
        data = file.read_bytes()
    except OSError:
        return ""
    if not data or len(data) > MAX_IMAGE_BYTES:
        return ""
    return "data:" + mime + ";base64," + base64.b64encode(data).decode("ascii")

def _bounded_limit(raw: Any, default: int, maximum: int) -> int:
    """``limit`` 只许正整数；坏值按默认算，不把它当错误抛给前端。"""
    try:
        value = int(str(raw or "").strip())
    except (TypeError, ValueError):
        return default
    return max(1, min(value, maximum))


class BiliPageWebAPI(PerceptionWebAPI):
    """B站 记录读取。继承 PerceptionWebAPI 拿到 _authorize / _ok / _error。"""

    def routes(self):
        return [
            (PREFIX + "/overview", self.overview, ["GET"], "Bili page overview"),
            (PREFIX + "/history", self.history, ["GET"], "Bili watch records"),
            (PREFIX + "/comments", self.comments, ["GET"], "Bili sent comments"),
            (PREFIX + "/replies", self.replies, ["GET"], "Bili handled replies"),
            (PREFIX + "/dynamics", self.dynamics, ["GET"], "Bili sent dynamics"),
            (PREFIX + "/taste", self.taste, ["GET"], "Bili taste profile"),
            (PREFIX + "/taste/profile", self.taste_profile, ["GET"], "Bili editable taste profile"),
            (PREFIX + "/taste/profile", self.save_taste_profile, ["POST"], "Save Bili editable taste profile"),
            (PREFIX + "/taste/summarize", self.summarize_taste, ["POST"], "Suggest a taste profile from persona"),
            (PREFIX + "/tools", self.tools, ["GET"], "Probe external tool readiness"),
        ]

    # ── 取服务 ────────────────────────────────────────────────────────────

    def _service(self, *, running: bool = True):
        """拿 BiliRuntime。

        ``running=True`` 要求总开关已打开、能力真的在跑——记录、统计、动态这些
        都依赖运行中的服务。``running=False`` 只要求这个能力装过：兴趣画像是
        一个 json 文件的读写，总开关关着也该能查看和整理，否则用户想先把喜好
        填好、再开总开关就没法操作了。
        """
        registry = getattr(self.controller, "native_extensions", None)
        if registry is None:
            raise TaskError("bili_service_not_running",
                            "B站 能力没有在运行，先在能力设置里打开总开关")
        service = (registry.active_service(EXTENSION) if running
                   else registry.service(EXTENSION))
        if service is None:
            raise TaskError("bili_service_not_running",
                            "B站 能力没有在运行，先在能力设置里打开总开关")
        return service

    def _records(self, service):
        records = getattr(service, "records", None)
        getter = records() if callable(records) else None
        if getter is None:
            raise TaskError("bili_records_unavailable", "B站 记录库尚未初始化")
        return getter

    # ── 六个端点 ──────────────────────────────────────────────────────────

    @staticmethod
    def _error(error):
        """bili 自己的错误出口。

        父类 ``PerceptionWebAPI._error`` 只认 ``TaskError``，其余异常一律变成
        ``perception_request_invalid``——画像文件写失败、模型没返回 JSON 这些
        全都看不出原因来。这里把 ``ValueError`` 的原文透出去（我们的校验错误
        都是 ValueError 系），其他异常带类型名。
        """
        # 延迟导入：astrbot_host/web_api.py 会反过来 import 本模块，
        # 在顶层写 from astrbot_host.web_api import ... 会循环。
        from astrbot_host.web_api import outcome_response
        from companion_v2.execution.models import Outcome

        if isinstance(error, TaskError):
            code, message = error.code, str(error)
        elif isinstance(error, ValueError):
            code, message = "bili_request_invalid", str(error)
        else:
            code, message = "bili_request_failed", f"{type(error).__name__}: {error}"
        return outcome_response(Outcome.failed(code, message))
    async def tools(self):
        """现场探测外部命令，随时可重查。

        和 ``overview`` 里的 ``missing_tools`` 不同：那份是**启动那一刻**的快照，
        用户装完 ffmpeg 得重启才更新。这里每次都真去查一遍，装完点「重新检测」
        就能看到结果。也不要求能力在运行——装工具不需要网络也不碰 B 站。
        """
        try:
            async with self.controller._control_lock:
                self._authorize()
                service = self._service(running=False)
            host = service.ensure_host()
            status = await asyncio.to_thread(host._get_environment_status)
            commands = dict(status.get("external_commands") or {})
            return self._ok({
                "commands": commands,
                "missing": [name for name, ready in commands.items() if not ready],
                "ready": all(commands.values()) if commands else False,
                "features": dict(status.get("features") or {}),
            })
        except (TaskError, ValueError, TypeError) as error:
            return self._error(error)
        except Exception as error:  # noqa: BLE001
            return self._error(TaskError(
                "bili_tools_probe_failed",
                f"{type(error).__name__}: {error}"))
    async def overview(self):
        try:
            async with self.controller._control_lock:
                self._authorize()
                service = self._service()
                environment = {key: value for key, value in service.environment().items()
                               if key != "sessdata"}
                from .management import snapshot as management_snapshot
                management = management_snapshot(service)
                records = self._records(service)
                today = datetime.now(timezone.utc).astimezone().date().isoformat()
                today_rows = records.watched_on(today)
                recent = records.recent(days=365, limit=1)
                return self._ok({
                    "environment": environment,
                    "management": management,
                    "today": {
                        "day": today,
                        "watched": len(today_rows),
                        "rated": sum(1 for row in today_rows
                                     if str(row.score_reason or row.review or "").strip()),
                        "last_at": recent[0].watched_at.isoformat(timespec="seconds")
                        if recent else "",
                    },
                })
        except (TaskError, ValueError) as error:
            return self._error(error)

    async def history(self):
        try:
            async with self.controller._control_lock:
                self._authorize()
                service = self._service()
                limit = _bounded_limit(request.query.get("limit"), 100, 200)
                days = _bounded_limit(request.query.get("days"), 365, 365)
                records = self._records(service).recent(days=days, limit=limit)
                return self._ok({"count": len(records),
                                 "items": [record.document() for record in records]})
        except (TaskError, ValueError) as error:
            return self._error(error)

    async def comments(self):
        try:
            async with self.controller._control_lock:
                self._authorize()
                service = self._service()
                limit = _bounded_limit(request.query.get("limit"), 50, 200)
                rows = self._records(service).comments_recent(limit=limit)
                return self._ok({"count": len(rows), "items": list(rows)})
        except (TaskError, ValueError) as error:
            return self._error(error)

    async def replies(self):
        try:
            async with self.controller._control_lock:
                self._authorize()
                service = self._service()
                limit = _bounded_limit(request.query.get("limit"), 50, 200)
                rows = self._records(service).replies_recent(limit=limit)
                return self._ok({"count": len(rows), "items": list(rows)})
        except (TaskError, ValueError) as error:
            return self._error(error)

    async def dynamics(self):
        try:
            async with self.controller._control_lock:
                self._authorize()
                service = self._service()
                limit = _bounded_limit(request.query.get("limit"), 50, 200)
                rows = [dict(row) for row in
                        self._records(service).dynamics_recent(limit=limit)]
                # 配图是本地文件路径，页面碰不到磁盘，所以把能读到的转成
                # data URL 一起返回；读不到的标出来，免得前端以为没配过图。
                for row in rows:
                    row["image_data"] = _image_data_url(row.get("image_path"))
                    if not row["image_data"] and row.get("image_count"):
                        row["image_missing"] = True
                return self._ok({"count": len(rows), "items": rows})
        except (TaskError, ValueError) as error:
            return self._error(error)

    # ── 兴趣画像（可编辑的那份） ─────────────────────────────────────────
    # 与上面的 taste() 不是一回事：taste() 从观看记录实时算分区/信号，
    # 只读；这里读写「打算多看点 / 少看点」，是给人改的意向清单。

    async def taste_profile(self):
        try:
            async with self.controller._control_lock:
                self._authorize()
                service = self._service(running=False)
                from companion_v2.bili import taste_profile as profile_module
                profile = profile_module.load_profile(service.data_dir)
                return self._ok({
                    "profile": profile,
                    "prompt_block": profile_module.profile_prompt_block(profile),
                })
        except (TaskError, ValueError) as error:
            return self._error(error)

    async def save_taste_profile(self):
        try:
            raw = await request.body()
            if request.query or len(raw) > 64 * 1024:
                raise ValueError("bounded JSON body required")
            payload = json.loads(raw)
            if type(payload) is not dict:
                raise ValueError("profile object required")
            # 前置校验放在锁外：结构不对就没必要等控制锁。
            body = payload.get("profile") if isinstance(payload.get("profile"), dict) else payload
            async with self.controller._control_lock:
                self._authorize()
                service = self._service(running=False)
                from companion_v2.bili import taste_profile as profile_module
                profile = profile_module.save_profile(service.data_dir, body, source="manual")
                return self._ok({
                    "profile": profile,
                    "prompt_block": profile_module.profile_prompt_block(profile),
                })
        except (TaskError, ValueError, TypeError) as error:
            return self._error(error)
        except Exception as error:  # noqa: BLE001
            # 落盘路径上出问题（权限、磁盘、Path 用法）以前会变成一句
            # plugin_web_internal_error，看不出是哪一步。这里把类型与原文带上，
            # 保证前端能看到可行动的信息。
            return self._error(TaskError(
                "bili_taste_profile_save_failed",
                f"{type(error).__name__}: {error}"))
    async def summarize_taste(self):
        """从人设让模型总结一版候选画像。**不落盘**，由前端决定要不要用。"""
        try:
            raw = await request.body()
            if request.query or len(raw) > 4096:
                raise ValueError("bounded JSON body required")
            async with self.controller._control_lock:
                self._authorize()
                service = self._service(running=False)
            host = service.ensure_host()
            from companion_v2.bili import taste_profile as profile_module
            # 模型调用不占控制锁：它可能跑十几秒，锁住会让整个实例卡住。
            profile = await profile_module.summarize_from_host(host)
            return self._ok({
                "profile": profile,
                "prompt_block": profile_module.profile_prompt_block(profile),
            })
        except (TaskError, ValueError, TypeError) as error:
            return self._error(error)
        except Exception as error:  # noqa: BLE001
            return self._error(TaskError(
                "bili_taste_summarize_failed",
                f"{type(error).__name__}: {error}"))
    async def taste(self):
        try:
            async with self.controller._control_lock:
                self._authorize()
                service = self._service()
                from companion_v2.bili import taste as taste_module
                config = getattr(service, "config", {}) or {}
                window = _bounded_limit(
                    config.get("proactive_taste_window_days"), 7, 90)
                records = self._records(service).recent(days=window, limit=200)
                return self._ok({
                    "window_days": window,
                    "partitions": taste_module.partition_stats(records),
                    "signals": taste_module.weighted_signals(records),
                    "exploration_ratio": taste_module.exploration_ratio(config),
                    "sample": len(records),
                })
        except (TaskError, ValueError) as error:
            return self._error(error)
