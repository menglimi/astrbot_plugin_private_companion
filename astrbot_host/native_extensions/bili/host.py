"""Adapter that lets the mirrored B站 mixins run under this plugin's host.

The mirrored ``core`` package was written for an AstrBot Star: a mutable
``config`` with ``save_config()``, a ``Context`` for providers and messaging,
and a data root. This adapter supplies the config view and reuses AstrBot's own
``Context`` for providers, so ``context.llm_generate`` keeps working unchanged.

The mixin stack is deliberately partial: memory, reply and personality are V2
territory now, so ``MemoryMixin`` and friends are not inherited. Watch analysis
(``_build_joint_context`` / ``_analyze_video_text``) only needs config, HTTP and
the model, and those come from the mixins below.
"""

from __future__ import annotations

from typing import Any

import os
import tempfile

from .source.core.bangumi import BangumiMixin
from .source.core.comment_context import CommentContextMixin
from .source.core.video_inspection import VideoInspectionMixin
from .source.core.bilibili import BilibiliAPIMixin
from .source.core.live_danmaku import LiveDanmakuMixin
from .source.core.llm import LLMMixin
from .source.core.utils import UtilsMixin
from .source.core.video import VideoMixin
from .source.core.vision import VisionMixin


class BiliSettings(dict):
    """Lower-case extension settings exposed as the mixins' upper-case config.

    B站 mixins read keys like ``SESSDATA``; ``ExtensionSettings`` stores the
    schema keys in lower case. Unknown keys fall back to the caller's default,
    which is what an absent AstrBot config entry also does.
    """

    def __init__(self, settings: Any):
        super().__init__()
        self._settings = settings

    def get(self, key: str, default: Any = None) -> Any:
        value = self._settings.get(str(key).lower())
        return default if value is None else value

    def __getitem__(self, key: str) -> Any:
        value = self.get(key)
        if value is None:
            raise KeyError(key)
        return value

    def __setitem__(self, key: str, value: Any) -> None:
        self._settings[str(key).lower()] = value

    def __contains__(self, key: object) -> bool:
        return self._settings.get(str(key).lower()) is not None

    def save_config(self) -> None:
        save = getattr(self._settings, "save_config", None)
        if callable(save):
            save()


class BiliHost(UtilsMixin, LLMMixin, VisionMixin, VideoMixin, BilibiliAPIMixin,
               LiveDanmakuMixin, BangumiMixin, VideoInspectionMixin,
               CommentContextMixin):
    def __init__(self, runtime: Any):
        self.runtime = runtime
        self.config = BiliSettings(runtime.config)
        self.context = getattr(runtime, "context", None)
        # The circuit breaker and call diagnostics read these through getattr,
        # but seeding them keeps the first failure path identical to upstream.
        self._last_llm_error = ""
        self._consecutive_llm_failures = 0
        self._llm_circuit_open_until = 0.0
        self._llm_circuit_half_open = False
        self._llm_circuit_last_skip_log = 0.0
        # 视觉客户端由镜像的 ``_get_video_vision_client`` 惰性创建；把这些槽位
        # 先置空，缺配置时它返回 None 而不是 AttributeError。
        self._video_vision_client = None
        self._image_vision_client = None
        self._embed_client = None
        # 镜像里的写操作都会先问 ``_screen_write``、成功后调 ``_note_write_result``。
        # 上游默认是「没有闸门就放行」，内置后必须真的接上一个：否则点赞评论会
        # 无限制地打到 B 站，撞上风控也没人停。
        from .source.core.cookie_keeper import WriteGuard

        self.write_guard = WriteGuard(limits=self._write_limits(),
                                      cooldown_seconds=self._write_cooldown())
        self.last_write_refusal = ""
        # 弹幕发送要用的队列与退避状态；漏调这一句 `_send_live_danmaku_text`
        # 会在第一次发送时 AttributeError。
        self._init_live_danmaku_state()
        # 评论回复的「先查资料再回」用的状态。这三个不初始化的话，
        # 工具循环一进去就 AttributeError。
        self._comment_inspection_jobs = {}
        self._comment_inspection_worker = None
        self._comment_context_test_lock = None

    def _vision_provider_id(self) -> str:
        """自动挑一个能看图的宿主模型。

        以前要在 bili 配置里单独填 provider id 或独立端点（api base + key + model），
        等于让用户为同一件事配两遍。现在直接扫 AstrBot 里已配好的模型挑能看图的：
        挑到就用，挑不到就退回字幕模式。

        判定和核心的 `_provider_supports_image` 一致——AstrBot 里 modalities 为空
        表示「所有模态都支持」，不能当成不支持。
        """
        # 配了就用它：模型页那个「刷 B站」下拉写的就是这个键。
        configured = str(self.config.get("video_vision_provider_id", "") or "").strip()
        if configured:
            return configured
        getter = getattr(self.context, "get_all_providers", None)
        if not callable(getter):
            return ""
        try:
            providers = list(getter() or ())
        except Exception:  # noqa: BLE001 - 读不到就退回字幕，不影响看视频
            return ""
        for provider in providers:
            if provider is None:
                continue
            caps = getattr(provider, "capabilities", None)
            config = getattr(provider, "provider_config", None)
            supported = False
            if isinstance(caps, (set, frozenset, list, tuple)):
                supported = "image" in caps
            elif isinstance(config, dict):
                modalities = config.get("modalities")
                supported = modalities is None or (
                    isinstance(modalities, (list, tuple, set, frozenset))
                    and (not modalities or "image" in modalities))
            else:
                supported = callable(getattr(provider, "text_chat", None))
            if not supported:
                continue
            identifier = ""
            if isinstance(config, dict):
                identifier = str(config.get("id") or "").strip()
            if not identifier:
                identifier = str(getattr(provider, "provider_id", "") or "").strip()
            if identifier:
                return identifier
        return ""

    async def _block_user(self, mid: str, error_sink: Any = None) -> bool:
        """拉黑一个 B 站用户。

        镜像里没有这个方法——它只在被排除的 `tools.py` 里出现过。关系接口
        与 `_follow_user` 同一条，`act=5` 是拉黑。闸门由 provider 的
        `_guarded_write` 统一过，这里不加，免得多记一笔额度。返回码写进
        ``error_sink``，风控码才不会在上层被折成普通失败。
        """
        try:
            data, _ = await self._http_post(
                "https://api.bilibili.com/x/relation/modify",
                data={"fid": mid, "act": 5, "re_src": 11,
                      "csrf": self.config.get("BILI_JCT", "")},
                retries=0)
        except Exception as exc:  # noqa: BLE001 - 网络异常按失败处理
            if isinstance(error_sink, dict):
                error_sink.update({"code": None, "message": str(exc),
                                   "hint": f"请求异常：{exc}"})
            return False
        code = data.get("code")
        if isinstance(error_sink, dict) and code != 0:
            error_sink.update({"code": code, "message": str(data.get("message") or ""),
                               "hint": str(data.get("message") or f"B站返回 code={code}")})
        return code == 0

    async def _upload_dynamic_image(self, content: bytes, mime_type: str = "image/png"):
        """把一张图传到 B 站的动态图床，返回 ``img_info`` 或 None。

        镜像里的 ``_upload_image_to_bilibili`` 收的是**磁盘路径**（上传那一侧只认
        文件），而调用方手里通常是一段 bytes。所以在这里落一个临时文件再走原路，
        用完即删——镜像一个字节都不动。
        """
        if not content:
            return None
        suffix = {"image/png": ".png", "image/jpeg": ".jpg",
                  "image/webp": ".webp", "image/gif": ".gif"}.get(
                      str(mime_type or "").lower(), ".png")
        handle = tempfile.NamedTemporaryFile(suffix=suffix, delete=False)
        path = handle.name
        try:
            handle.write(content)
            handle.close()
            return await self._upload_image_to_bilibili(path)
        except Exception:  # noqa: BLE001 - 上传失败按「没有图」处理
            return None
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass

    def _write_limits(self) -> dict:
        """每日写额度。没配的项留空，让 `WriteGuard` 用它自己的默认值。"""
        limits = {}
        for key, name in (("write_limit_like", "like"), ("write_limit_comment", "comment")):
            raw = self.config.get(key)
            try:
                if raw is not None and str(raw).strip() != "":
                    limits[name] = max(0, int(raw))
            except (TypeError, ValueError):
                continue
        return limits

    def _write_cooldown(self) -> int:
        """撞风控后的冷却秒数；未配置时用 `WriteGuard` 的默认（1 小时）。"""
        from .source.core.cookie_keeper import DEFAULT_COOLDOWN_SECONDS

        try:
            minutes = int(self.config.get("write_risk_cooldown_minutes") or 0)
        except (TypeError, ValueError):
            minutes = 0
        return minutes * 60 if minutes > 0 else DEFAULT_COOLDOWN_SECONDS

    def _screen_write(self, kind: str, error_sink: Any = None) -> bool:
        if not self.runtime.write_actions_enabled():
            self.last_write_refusal = "B站写操作总开关已关闭"
            if isinstance(error_sink, dict):
                error_sink.update({"code": None, "message": self.last_write_refusal,
                                   "hint": self.last_write_refusal})
            return False
        # 配 0 是「这一类动作完全禁止」，不是「不限」。`WriteGuard.allowed` 写的是
        # ``if limit and used >= limit``——0 是假值会被直接跳过，等于放行，正好把
        # 最需要它生效的那种配置反过来了。所以在进闸门前先挡这一档。
        from .source.core.cookie_keeper import _KIND_NAMES

        if self.write_guard.limits.get(str(kind or ""), None) == 0:
            name = _KIND_NAMES.get(str(kind or ""), str(kind or ""))
            self.last_write_refusal = f"{name}已被配置成 0 次，禁止发送"
            return False
        allowed, reason = self.write_guard.allowed(kind)
        self.last_write_refusal = "" if allowed else reason
        return allowed

    def _note_write_result(self, kind: str, code: int, error_sink: Any = None) -> None:
        if code == 0:
            self.write_guard.record(kind)
        elif code in (-352, -412, -403, -509):
            self.write_guard.trip()

    def _llm_circuit_lock_obj(self):
        lock = getattr(self, "_llm_circuit_lock", None)
        if lock is None:
            import asyncio

            lock = self._llm_circuit_lock = asyncio.Lock()
        return lock
