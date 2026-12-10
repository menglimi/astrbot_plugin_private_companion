"""Embedding、视觉模型调用、图片识别。"""
import math
import base64
import aiohttp
from .network import plugin_http_session, openai_proxy_kwargs, redact_proxy_error
from .safe_logger import logger
from .video_diagnostics import set_call_diagnostic, exception_detail, safe_detail
from .usage import record as record_usage


# 服务端明确拒绝「这种 content 不吃」的信号。命中即视为模型能力问题，
# 不值得对同一段视频反复重试，直接跳过视频直读阶段。
_UNSUPPORTED_HINTS = (
    "does not support", "don't support", "not support", "unsupported",
    "unknown variant", "unrecognized content", "unknown content",
    "invalid content type", "list of dicts", "not a valid content",
)
# 只有「内容/消息结构被拒」才算能力问题，否则普通参数报错会把整个阶段误拉黑。
_CONTENT_WORDS = ("content", "message", "part", "modal", "video", "image")
_REJECT_WORDS = ("invalid", "unsupported", "not support", "unknown", "unexpected", "not a valid", "expected")
# 鉴权/模型不存在：连截帧也没戏，整段视觉分析都该停。
_UNAVAILABLE_HINTS = (
    "unauthorized", "invalid api key", "invalid_api_key", "authentication",
    "forbidden", "permission", "model not found", "does not exist",
    "no such model", "model_not_found", "insufficient", "quota", "余额",
)
_TOO_LARGE_HINTS = ("too large", "payload", "413", "exceeds", "limit exceeded", "过长", "过大")
# AstrBot 转 part 时被拒的形状（上游 #54）。命中说明「这种 content 这家网关不收」，
# 不是「报文太大」——必须排在 _TOO_LARGE_HINTS 之前判，因为拒收文本里常带 payload_len=。
_ASTRBOT_PART_REJECTIONS = ("invalid image file", "data uri mime=", "'audio_url'")


def classify_vision_rejection(exc):
    """把视觉调用的失败归成 unsupported / unavailable / too_large / other。

    只做字符串与状态码判断，不发探针请求；目的是让调用方决定「跳过阶段」还是「换个格式再试」。
    """
    status = getattr(exc, "status_code", None)
    text = str(exc or "").lower()
    if isinstance(status, int):
        if status in (401, 403, 404):
            return "unavailable"
        if status == 413:
            return "too_large"
        if status in (400, 415, 422):
            if any(hint in text for hint in _UNAVAILABLE_HINTS):
                return "unavailable"
            if any(hint in text for hint in _ASTRBOT_PART_REJECTIONS):
                return "unsupported"
            if any(hint in text for hint in _TOO_LARGE_HINTS):
                return "too_large"
            if any(hint in text for hint in _UNSUPPORTED_HINTS):
                return "unsupported"
            if any(word in text for word in _CONTENT_WORDS) and any(word in text for word in _REJECT_WORDS):
                return "unsupported"
            return "other"
    if any(hint in text for hint in _UNAVAILABLE_HINTS):
        return "unavailable"
    if any(hint in text for hint in _UNSUPPORTED_HINTS):
        return "unsupported"
    return "other"


class VisionMixin:
    """Embedding 和多模态视觉模型。"""

    # ── Embedding ──
    def _get_embed_client(self):
        if self._embed_client is None:
            api_key = self.config.get("EMBED_API_KEY", "")
            if not api_key:
                return None
            from openai import AsyncOpenAI
            base_url = self._normalize_openai_base_url(self.config.get("EMBED_API_BASE", "https://api.siliconflow.cn/v1"))
            try:
                timeout = max(
                    3,
                    min(60, int(self.config.get("EMBED_TIMEOUT_SECONDS", 10) or 10)),
                )
            except (TypeError, ValueError):
                timeout = 10
            self._embed_client = AsyncOpenAI(
                api_key=api_key,
                base_url=base_url,
                timeout=timeout,
                max_retries=0,
                **openai_proxy_kwargs(self.config),
            )
        return self._embed_client

    def _embed_provider(self):
        """按 ``EMBED_PROVIDER_ID`` 取 AstrBot 已配置的向量模型。

        取不到就返回 None，由调用方回退到插件自建的 Embedding 接口 —— 两套
        配置各管一条路，避免选了宿主模型却因为没填 Key 而整体不可用。
        """
        provider_id = str(self.config.get("EMBED_PROVIDER_ID", "") or "").strip()
        if not provider_id:
            return None
        getter = getattr(self.context, "get_provider_by_id", None)
        if not callable(getter):
            logger.debug("[BiliBot] 当前 Context 不支持按 id 取模型，使用独立 Embedding 接口")
            return None
        try:
            provider = getter(provider_id)
        except Exception as exc:
            logger.debug(f"[BiliBot] 读取向量模型 {provider_id} 失败：{exc}")
            return None
        if provider is None:
            logger.warning(
                f"[BiliBot] EMBED_PROVIDER_ID={provider_id} 在 AstrBot 里找不到，回退独立 Embedding 接口"
            )
            return None
        if not callable(getattr(provider, "get_embedding", None)):
            logger.warning(
                f"[BiliBot] EMBED_PROVIDER_ID={provider_id} 不是向量模型，回退独立 Embedding 接口"
            )
            return None
        return provider

    async def _get_embedding(self, text):
        provider = self._embed_provider()
        if provider is not None:
            try:
                vector = await provider.get_embedding(text)
                if vector:
                    return list(vector)
            except Exception as e:
                logger.warning(
                    f"[BiliBot] 宿主向量模型调用失败，本次回退独立接口: {redact_proxy_error(e, self.config)}"
                )
        client = self._get_embed_client()
        if not client:
            return None
        try:
            embed_model = self.config.get("EMBED_MODEL", "BAAI/bge-m3")
            resp = await client.embeddings.create(model=embed_model, input=text)
            return resp.data[0].embedding
        except Exception as e:
            logger.warning(f"[BiliBot] Embedding 暂不可用，本次跳过向量检索: {redact_proxy_error(e, self.config)}")
            return None

    @staticmethod
    def _cosine_similarity(a, b):
        if len(a) != len(b):
            # 维度不同说明来自不同 embedding 模型，相似度无意义
            return 0
        dot = sum(x * y for x, y in zip(a, b))
        na = math.sqrt(sum(x * x for x in a))
        nb = math.sqrt(sum(x * x for x in b))
        return dot / (na * nb) if na and nb else 0

    # ── 视觉模型客户端 ──
    def _get_video_vision_client(self):
        if self._video_vision_client is None:
            api_key = self.config.get("VIDEO_VISION_API_KEY", "")
            if not api_key:
                return None
            from openai import AsyncOpenAI
            base_url = self._normalize_openai_base_url(self.config.get("VIDEO_VISION_API_BASE", "https://api.siliconflow.cn/v1"))
            self._video_vision_client = AsyncOpenAI(api_key=api_key, base_url=base_url, **openai_proxy_kwargs(self.config))
        return self._video_vision_client

    def _get_image_vision_client(self):
        if self._image_vision_client is None:
            api_key = self.config.get("IMAGE_VISION_API_KEY", "")
            if not api_key:
                return None
            from openai import AsyncOpenAI
            base_url = self._normalize_openai_base_url(self.config.get("IMAGE_VISION_API_BASE", "https://api.siliconflow.cn/v1"))
            self._image_vision_client = AsyncOpenAI(api_key=api_key, base_url=base_url, **openai_proxy_kwargs(self.config))
        return self._image_vision_client

    async def _vision_call(self, client, model, content_parts, max_tokens=250, *, system_prompt=None):
        """通用视觉模型调用。``system_prompt`` 放在 messages 的 system 位。"""
        set_call_diagnostic(reason="视觉模型返回空内容", model=safe_detail(model, self.config, 100))
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": content_parts})
        try:
            resp = await client.chat.completions.create(
                model=model,
                messages=messages,
                max_tokens=max_tokens,
            )
            _u = getattr(resp, "usage", None)
            if _u is not None:
                _details = getattr(_u, "prompt_tokens_details", None)
                _cached = int(getattr(_details, "cached_tokens", 0) or 0) if _details else 0
                record_usage(
                    self,
                    purpose="VISION",
                    model=str(model or ""),
                    input_other=int(getattr(_u, "prompt_tokens", 0) or 0),
                    input_cached=_cached,
                    output=int(getattr(_u, "completion_tokens", 0) or 0),
                    media_cached=bool(_cached),
                )
            return resp.choices[0].message.content.strip() if resp.choices else None
        except Exception as e:
            reject = classify_vision_rejection(e)
            reason = exception_detail(e, self.config)
            set_call_diagnostic(reason=reason, model=safe_detail(model, self.config, 100), rejection=reject)
            logger.error(f"[BiliBot] 视觉模型调用失败: {reason}")
            return None

    async def _fetch_image_base64(self, url):
        """下载图片并转 base64"""
        try:
            if not url.startswith("http"):
                url = "https:" + url
            async with plugin_http_session(self.config) as s:
                async with s.get(
                    url,
                    headers={"Referer": "https://www.bilibili.com"},
                    timeout=aiohttp.ClientTimeout(total=10),
                ) as r:
                    if r.status == 200:
                        data = await r.read()
                        return base64.b64encode(data).decode()
        except Exception as e:
            logger.error(f"[BiliBot] 图片下载失败: {e}")
        return None

    async def _get_comment_images(self, oid, rpid, comment_type):
        """获取评论中的图片 URL 列表"""
        try:
            d, _ = await self._http_get(
                "https://api.bilibili.com/x/v2/reply/detail",
                params={"oid": oid, "type": comment_type, "root": rpid},
            )
            if d["code"] != 0:
                return []
            content = d.get("data", {}).get("root", {}).get("content", {})
            pictures = content.get("pictures", [])
            return [p["img_src"] for p in pictures if "img_src" in p]
        except Exception:
            return []

    async def _recognize_images(self, image_urls):
        """用视觉模型识别评论中的图片"""
        if not image_urls:
            return ""
        client = self._get_image_vision_client()
        provider_id = self.config.get("IMAGE_VISION_PROVIDER_ID", "")
        model = self.config.get("IMAGE_VISION_MODEL", "")
        if not provider_id and (not client or not model):
            return ""
        try:
            content = []
            for url in image_urls[:3]:
                b64 = await self._fetch_image_base64(url)
                if b64:
                    content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}})
            if not content:
                return ""
            content.append({"type": "text", "text": "请用50字以内描述这些图片的内容。"})
            result = await self._astrbot_multimodal_generate(provider_id, content, max_tokens=100)
            if not result and client and model:
                result = await self._vision_call(client, model, content, max_tokens=100)
            # 视觉模型偶尔会忽略“50字以内”的提示；只保留当前图片的短摘要，
            # 避免图像描述在后续回复上下文中无限放大 token 占用。
            result = str(result or "").strip()
            return result if len(result) <= 500 else result[:500].rstrip() + "…"
        except Exception as e:
            logger.error(f"[BiliBot] 图片识别失败: {e}")
            return ""

    async def _astrbot_multimodal_generate(
        self, provider_id, content_parts, max_tokens=250, *, system_prompt=None
    ):
        """通过 AstrBot provider 进行多模态调用。

        ``system_prompt`` 用于把「她是谁」和「这一次要看什么」分开：
        人设走 system 位，画面与要求走 user 位，避免人设把观察任务挤掉。
        """
        set_call_diagnostic(reason="视觉提供商未配置" if not provider_id else "视觉模型返回空内容", provider=safe_detail(provider_id, self.config, 100))
        if not provider_id:
            return None
        extra = {"system_prompt": system_prompt} if system_prompt else {}
        try:
            resp = await self.context.llm_generate(
                chat_provider_id=provider_id,
                prompt=content_parts,
                max_tokens=max_tokens,
                **extra,
            )
            if resp and resp.completion_text:
                _u = getattr(resp, "usage", None)
                if _u is not None:
                    record_usage(
                        self,
                        purpose="VISION",
                        model=str(provider_id or ""),
                        input_other=int(getattr(_u, "input_other", 0) or 0),
                        input_cached=int(getattr(_u, "input_cached", 0) or 0),
                        output=int(getattr(_u, "output", 0) or 0),
                    )
                return resp.completion_text.strip()
        except Exception as e:
            reject = classify_vision_rejection(e)
            reason = exception_detail(e, self.config)
            set_call_diagnostic(reason=reason, provider=safe_detail(provider_id, self.config, 100), rejection=reject)
            logger.warning(f"[BiliBot] AstrBot 多模态 provider 调用失败：{reason}")
        return None
