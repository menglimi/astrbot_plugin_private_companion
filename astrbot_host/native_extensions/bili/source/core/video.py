"""视频分析：内容概括、媒体处理、视频/动态上下文构建。"""
import os
import base64
import json
import re
import shutil
import time
from .video_diagnostics import media_failure, get_call_diagnostic, set_call_diagnostic, exception_detail, safe_detail
from datetime import datetime
from .safe_logger import logger
from .network import download_proxy_args, redact_proxy_error
from .video_inspection import VideoInspectionMixin
from .config import VIDEO_MEMORY_FILE, TEMP_VIDEO_DIR, EXTERNAL_MEMORY_FILE
from .analysis_depth import frame_scale as depth_frame_scale
from .analysis_depth import frames_per_segment as depth_frames_per_segment
from .video_prompt import build_segment_prompt, build_static_prefix, segment_span_text
from .video_timeline import fit_segment_text, is_filler_timeline, split_watch
from .analysis_depth import resolve as resolve_analysis_depth
from .analysis_depth import with_source as depth_with_source


# 视频直读的报文形状。auto 会按 _AUTO_PROBE_ORDER 逐个探测，首个成功即锁定。
_VIDEO_DIRECT_FORMATS = ("openai", "file", "qwen", "gemini")
_AUTO_PROBE_ORDER = ("openai", "file", "qwen", "gemini")


VIDEO_VISION_DEAD_TTL = 600
"""视觉模型被判定不可用后的冷却秒数。过了就重新尝试，避免一次失败耽误一整天。"""


TIMELINE_PROMPT = """下面是一条B站视频的字幕，每行开头是时间点（mm:ss）。请把它整理成时间线。

要求：
- 每行格式「mm:ss 一句具体内容」，按时间从早到晚；
- 只写字幕里真的出现过的事（发生了什么、说了什么关键句、出现了什么），不要写感想；
- 同一种话题连着讲的，合并成一行，不要逐句复述；
- 最多 {limit} 行；时间点用字幕里给出的那个，不要自己编；
- 只输出时间线正文，不要小标题、不要解释。

字幕：
{lines}"""


FRAME_PICK_PROMPT = """下面是一条视频某个片段的字幕，每行开头是时间点（mm:ss）。
请挑出其中 {count} 个「光看文字判断不了、必须看画面才能确认」的时刻，例如：
出现了具体物品或手部动作、演示步骤、画面切换、屏幕上的文字、人脸表情、结果对比。
只输出 JSON：{{"moments": [秒数整数, ...]}}
按时间从早到晚，最多 {count} 个，不要解释、不要重复。
如果这段字幕里没有任何值得看画面的时刻，输出 {{"moments": []}}。

字幕：
{lines}"""


def _loads_first_object(raw):
    """从模型回答里捞出第一个 JSON 对象；拿不到返回 None。"""
    text = str(raw or "")
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        return json.loads(text[start:end + 1])
    except (TypeError, ValueError):
        return None


class VideoMixin(VideoInspectionMixin):
    """视频分析、下载、截帧、上下文。"""

    def _depth_config(self, video_info=None):
        """按这条视频的来源取生效档位（T194）。

        来源写在 ``video_info["_depth_source"]``：``proactive`` / ``share`` /
        ``local``。没写或该来源选了「跟随全局」时原样返回 self.config。
        """
        source = str((video_info or {}).get("_depth_source") or "")
        if not source:
            return self.config
        return depth_with_source(self.config, source)

    def _cached_video_memory(self, bvid):
        """Read the same content record for QQ, private messages and comments."""
        cache = self._load_json(VIDEO_MEMORY_FILE, {})
        if not isinstance(cache, dict):
            cache = {}
        item = cache.get(bvid, {})
        if not isinstance(item, dict):
            item = {}
        # Old QQ link previews were inferred from metadata, not watched content.
        preview_only = item.get("content_analyzed") is False or (item.get("source") == "group_share" and not item.get("content_analyzed"))
        if preview_only:
            item = {}
        text = item.get("analysis") or item.get("summary", "")
        if self._analysis_has_subtitle_mismatch(text):
            item = {}
        if not item:
            external = self._load_json(EXTERNAL_MEMORY_FILE, {})
            old = external.get(bvid, {}) if isinstance(external, dict) else {}
            if isinstance(old, dict) and old.get("content_analyzed") is not False and (old.get("description") or old.get("analysis")):
                item = {**old, "bvid": bvid, "summary": old.get("description") or old.get("analysis"),
                        "time": old.get("watched_at") or old.get("time", ""),
                        "owner_name": old.get("up_name", ""), "owner_mid": old.get("up_mid", ""),
                        "source": "external_memory"}
            else:
                for old in reversed(getattr(self, "_memory", [])):
                    if isinstance(old, dict) and old.get("bvid") == bvid and old.get("memory_type") == "video" and old.get("content_analyzed") is not False:
                        item = {**old, "summary": old.get("video_summary") or old.get("text", ""),
                                "title": old.get("video_title", ""), "source": "semantic_memory"}
                        break
        if not item:
            return None
        compact = {bvid: dict(item)}
        self._compact_video_cache(compact)
        item = compact.get(bvid, {})
        if self._analysis_has_subtitle_mismatch(item.get("analysis") or item.get("summary")):
            return None
        if item.get("analysis") or item.get("summary"):
            cache[bvid] = item
            self._save_json(VIDEO_MEMORY_FILE, cache)
            return item
        return None

    def _video_analysis_lock(self, bvid):
        import asyncio
        import weakref
        locks = getattr(self, "_video_analysis_locks", None)
        if locks is None:
            locks = self._video_analysis_locks = weakref.WeakValueDictionary()
        lock = locks.get(bvid)
        if lock is None:
            lock = asyncio.Lock()
            locks[bvid] = lock
        return lock

    @staticmethod
    def _clip_media_text(value, limit):
        """限制媒体派生文本长度；原始图片、帧和 base64 从不进入长期对话历史。"""
        text = str(value or "").strip()
        try:
            max_chars = max(1, int(limit))
        except (TypeError, ValueError):
            max_chars = 1
        return text if len(text) <= max_chars else text[:max_chars].rstrip() + "…"

    @staticmethod
    def _analysis_has_subtitle_mismatch(analysis):
        """识别旧缓存中已经暴露字幕错配的分析，命中后应重新分析。"""
        text = str(analysis or "")[:240]
        markers = (
            "字幕与本视频内容不符",
            "字幕与本视频不符",
            "字幕内容与本视频不符",
            "字幕内容不符，需要先说明",
            "字幕似乎与视频内容无关",
            "字幕抓取时串了视频源",
        )
        return any(marker in text for marker in markers)

    async def _watch_video_and_save_memory(
        self, video_id, memory_source="tool_watch", *, force_rewatch=False
    ):
        """完整分析一个 BV/av 视频并写入统一视频记忆，供工具和私信共用。"""
        raw_id = str(video_id or "").strip()
        if not raw_id:
            return {"ok": False, "message": "没有找到要观看的视频编号"}
        try:
            if raw_id.lower().startswith("av") and raw_id[2:].isdigit():
                oid = int(raw_id[2:])
            elif raw_id.isdigit():
                oid = int(raw_id)
            else:
                oid = await self._get_video_oid(raw_id)
            if not oid:
                return {"ok": False, "message": f"找不到视频 {raw_id}"}

            vi = await self._get_video_info(oid)
            if not vi:
                return {"ok": False, "message": f"获取视频信息失败 {raw_id}"}
            actual_bvid = str(vi.get("bvid", "") or raw_id).strip()
            analysis_info = {
                "bvid": actual_bvid,
                "title": vi.get("title", ""),
                "desc": vi.get("desc", ""),
                "up_name": vi.get("owner_name", ""),
                "up_mid": vi.get("owner_mid", ""),
                "tname": vi.get("tname", ""),
                "duration": vi.get("duration", 0),
                "pic": vi.get("pic", ""),
                "cid": vi.get("cid", 0),
                "oid": oid,
                # 分享看视频走「分享」那一档详细程度（T194）。
                "_depth_source": "share",
            }

            if not force_rewatch:
                self._cached_video_memory(actual_bvid)
            video_cache = self._load_json(VIDEO_MEMORY_FILE, {})
            cached = video_cache.get(actual_bvid, {})
            cached_text = str(cached.get("analysis") or cached.get("summary") or "").strip()
            removed_bad_cache = False
            if self._analysis_has_subtitle_mismatch(cached_text):
                logger.warning(
                    f"[BiliBot] 丢弃疑似字幕错配的旧视频缓存，重新分析: {actual_bvid}"
                )
                video_cache.pop(actual_bvid, None)
                cached = {}
                removed_bad_cache = True
            if self._compact_video_cache(video_cache) or removed_bad_cache:
                self._save_json(VIDEO_MEMORY_FILE, video_cache)
            cached = video_cache.get(actual_bvid, {})
            cached_analysis = str(cached.get("analysis", "") or "").strip()
            cached_summary = str(cached.get("summary", "") or "").strip()
            preview_only = cached.get("content_analyzed") is False or (cached.get("source") == "group_share" and not cached.get("content_analyzed"))
            if (cached_analysis or cached_summary) and not force_rewatch and not preview_only:
                video_description = self._clip_media_text(cached_analysis or cached_summary, 1600)
                score = cached.get("score")
                score_reason = str(cached.get("score_reason", "") or "")
                mood = cached.get("mood", "平静")
                review = self._clip_media_text(cached.get("review", "") or "完整分析已清理，仅保留简短摘要", 320)
                from_cache = True
                await self._mark_video_seen(
                    actual_bvid, analysis_info, source=memory_source, increment=False
                )
                logger.info(f"[BiliBot] 📹 私信看视频命中视频短期缓存/摘要索引：《{vi.get('title', '')}》")
            else:
                seen_trace = await self._seen_video_record(actual_bvid)
                if seen_trace and not force_rewatch and not preview_only:
                    link = f"https://www.bilibili.com/video/{actual_bvid}"
                    title = vi.get("title", "") or seen_trace.get("title", "")
                    owner_name = vi.get("owner_name", "") or seen_trace.get("owner_name", "")
                    message = (
                        "[曾经看过这个视频]\n"
                        f"标题：{title}\nUP主：{owner_name}\n链接：{link}\n"
                        "详细内容已经淡忘了。为了避免把旧视频重新当成新视频分析，"
                        "只有主人明确要求“重新看一次”时才会重看。"
                    )
                    share_info = dict(vi)
                    share_info.update({"bvid": actual_bvid, "aid": oid, "oid": oid})
                    return {
                        "ok": True,
                        "message": message,
                        "video_info": share_info,
                        "bvid": actual_bvid,
                        "from_cache": True,
                        "seen_only": True,
                    }
                logger.info(f"[BiliBot] 🎬 开始观看私信分享视频：《{vi.get('title', '')}》")
                analysis_info["_force_rewatch"] = force_rewatch or removed_bad_cache
                video_description = self._clip_media_text(
                    await self._analyze_video_with_vision(analysis_info), 1600
                )
                if analysis_info.get("_analysis_from_cache"):
                    return await self._watch_video_and_save_memory(actual_bvid, memory_source=memory_source)
                evaluation = await self._evaluate_video(
                    analysis_info, video_description
                )
                score = (evaluation or {}).get("score")
                score_reason = str((evaluation or {}).get("score_reason", ""))
                mood = (evaluation or {}).get("mood", "平静")
                review = self._clip_media_text((evaluation or {}).get("review", ""), 320)
                preference_signals = list((evaluation or {}).get("preference_signals", []) or [])
                search_keywords = list((evaluation or {}).get("search_keywords", []) or [])
                from_cache = False

                now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
                video_cache = self._load_json(VIDEO_MEMORY_FILE, {})
                video_cache[actual_bvid] = {
                    "bvid": actual_bvid,
                    "title": vi.get("title", ""),
                    "desc": str(vi.get("desc", "") or "")[:200],
                    "owner_name": vi.get("owner_name", ""),
                    "owner_mid": str(vi.get("owner_mid", "")),
                    "tname": vi.get("tname", ""),
                    "analysis": video_description,
                    "summary": self._clip_media_text(video_description, 220),
                    "score": score,
                    "score_reason": score_reason,
                    "mood": mood,
                    "review": review,
                    "preference_signals": preference_signals,
                    "search_keywords": search_keywords,
                    "time": now_str,
                    "source": memory_source,
                    "analysis_basis": analysis_info.get("analysis_basis", "legacy"),
                    "content_analyzed": analysis_info.get("analysis_basis") != "metadata",
                }
                self._save_json(VIDEO_MEMORY_FILE, video_cache)
                if analysis_info.get("analysis_basis") != "metadata":
                    await self._mark_video_seen(
                        actual_bvid, analysis_info, source=memory_source
                    )

                if self.config.get("ENABLE_VIDEO_LONG_TERM_MEMORY", True):
                    memory_text = (
                        f"[{now_str}] 视频摘要《{vi.get('title', '')}》"
                        f"(UP主:{vi.get('owner_name', '')}) 评分:{score}/10 "
                        f"理由:{score_reason[:80]} 感想:{review[:80]} 内容:{video_description[:220]}"
                    )
                    if preference_signals:
                        memory_text += " 兴趣信号:" + "、".join(
                            f"{item.get('polarity')}:{item.get('value')}"
                            for item in preference_signals[:5]
                        )
                    await self._save_self_memory_record(
                        f"{memory_source}:{actual_bvid}", self._clip_media_text(memory_text, 520), memory_type="video",
                        extra={"bvid": actual_bvid, "owner_mid": str(vi.get("owner_mid", "")), "owner_name": vi.get("owner_name", ""), "video_title": vi.get("title", ""), "tname": (evaluation or {}).get("partition") or vi.get("tname", ""), "score": score, "score_reason": score_reason, "mood": mood, "review": review, "preference_signals": preference_signals, "search_keywords": search_keywords, "analysis_basis": analysis_info.get("analysis_basis", "legacy"), "content_analyzed": analysis_info.get("analysis_basis") != "metadata"},
                    )
                logger.info(f"[BiliBot] ✅ 私信分享视频已看完并写入短期缓存：{actual_bvid}")

            link = f"https://www.bilibili.com/video/{actual_bvid}"
            memory_note = "记忆已老化，仅保留摘要与当时感受，未重新观看。\n" if from_cache and cached.get("memory_stage") == "faded" else ""
            message = (
                f"[{'已从记忆读取视频' if from_cache else '已完成视频分析'}]\n"
                f"标题：{vi.get('title', '')}\n"
                f"{memory_note}"
                f"UP主：{vi.get('owner_name', '')}(UID:{vi.get('owner_mid', '')}) | 分区：{vi.get('tname', '')}\n"
                f"链接：{link}\n"
                f"视频简介：{str(vi.get('desc', '') or '')[:150]}\n"
                f"内容详情：{video_description[:800]}\n"
                f"我的感受：{review[:200]}\n"
                f"个人评分：{str(score) + '/10' if score is not None else '未取得可靠评分，未评分'} | 心情：{mood}\n"
                f"评分理由：{score_reason}\n"
                f"oid={oid}"
            )
            share_info = dict(vi)
            share_info.update({"bvid": actual_bvid, "aid": oid, "oid": oid})
            return {
                "ok": True,
                "message": message,
                "video_info": share_info,
                "bvid": actual_bvid,
                "from_cache": from_cache,
            }
        except Exception as exc:
            logger.error(f"[BiliBot] 看视频异常: {exc}")
            return {"ok": False, "message": f"看视频时出错了: {exc}"}

    # ── 补充上下文（标签+热评+联网搜索） ──
    async def _enrich_video_context(self, video_info):
        bvid = video_info.get("bvid", "")
        oid = video_info.get("oid") or (await self._get_video_oid(bvid) if bvid else None)
        tags = await self._get_video_tags(bvid) if bvid else []
        comments = await self._get_hot_comments(oid) if oid else []
        extra = ""
        if tags:
            extra += f"\n标签：{'、'.join(tags[:10])}"
        if comments:
            extra += "\n热门评论：\n" + "\n".join([f"- {c}" for c in comments[:5]])
        if self.config.get("ENABLE_WEB_SEARCH", False):
            search_query = await self._should_search_for_video(video_info, extra)
            if search_query:
                search_result = await self._web_search(search_query)
                if search_result:
                    extra += f"\n\n【联网搜索补充】\n{search_result[:800]}"
                    logger.info(f"[BiliBot] 🔍 视频搜索补充完成: {search_query[:40]} -> {len(search_result)}字")
        return extra

    # ── 联合上下文（字幕+热评统一构建，所有分析路径共用） ──
    async def _validate_video_subtitle(self, video_info, subtitle_text, extra=""):
        """只在字幕明显属于别的视频时拒绝；不确定时保留，避免误伤正常字幕。"""
        if not subtitle_text:
            return ""
        prompt = f"""你是视频字幕归属校验器。判断下面的候选字幕是否明显不属于这个视频。

判断原则：
- 只有主题、人物或事件明显完全冲突时判 false。
- 音乐、混剪、玩梗、反差内容或信息不足时判 true，宁可保留。
- 不要概括视频，只输出 JSON：{{"relevant": true或false, "reason": "15字以内原因"}}

视频标题：{video_info.get('title', '')}
视频简介：{str(video_info.get('desc', '') or '')[:350]}
视频分区：{video_info.get('tname', '')}
补充信息：{str(extra or '')[:500]}
候选字幕：{subtitle_text[:1000]}"""
        try:
            result = await getattr(self, "_summary_llm_call", self._llm_call)(prompt, max_tokens=100)
            if not result:
                return subtitle_text
            cleaned = self._repair_llm_json(result)
            match = re.search(r"\{.*\}", cleaned, re.DOTALL)
            decision = json.loads(match.group() if match else cleaned)
            if decision.get("relevant") is False:
                logger.warning(
                    f"[BiliBot] 已忽略疑似错配字幕: bvid={video_info.get('bvid', '')} "
                    f"reason={str(decision.get('reason', '主题明显不符'))[:40]}"
                )
                return ""
        except Exception as exc:
            logger.debug(f"[BiliBot] 字幕归属校验失败，交由最终分析兜底: {exc}")
        return subtitle_text

    async def _build_joint_context(self, video_info):
        """构建字幕+热评联合上下文。

        返回 dict：
          extra      - 标签/热评/联网搜索补充（_enrich_video_context 的结果）
          subtitle   - 格式化后的字幕段（含前缀，可直接拼入 prompt）
          has_signal - 是否拿到了字幕或热评（决定是否值得做联合整合）
          joint_hint - 联合分析指令（指导 LLM 把内容与观众反响结合）
        """
        # 本地视频没有 bvid/cid：标签、热评、字幕、章节、弹幕全都取不到，
        # 一个 B站 请求都不该发。
        if str(video_info.get("_media_path") or "").strip():
            return {
                "extra": "",
                "subtitle": "",
                "free_signal": "",
                "has_signal": False,
                "joint_hint": "",
            }
        extra = await self._enrich_video_context(video_info)
        # 取一次带时间轴的字幕：纯文本给联合分析和评分用，时间轴留给分段分析对齐。
        subtitle_segments = await self._get_video_subtitles_timed(
            video_info.get("bvid", ""), video_info.get("cid", 0),
            duration=video_info.get("duration", 0.0),
        )
        subtitle_text = " ".join(s["text"] for s in subtitle_segments)
        subtitle_text = await self._validate_video_subtitle(
            video_info, subtitle_text, extra
        )
        if subtitle_text and subtitle_segments:
            video_info["_subtitle_segments"] = subtitle_segments
        else:
            # 归属校验不通过就不该留时间轴，否则会把错配字幕配给某一段。
            video_info.pop("_subtitle_segments", None)
        subtitle_section = ""
        if subtitle_text:
            subtitle_limit = resolve_analysis_depth(self._depth_config(video_info))["subtitle_chars"]
            subtitle_section = f"\n候选字幕内容：{subtitle_text[:subtitle_limit]}"
        # 免费信号：官方分段提纲 / 章节 / 弹幕聚合，全部 0 token，失败即少一块。
        free_signal = await self._build_free_signal(video_info)
        has_comments = "热门评论" in extra
        joint_hint = ""
        if subtitle_text or has_comments:
            hint_parts = []
            if subtitle_text:
                hint_parts.append(
                    "候选字幕可能由B站自动生成；仅在它与标题、简介、画面和标签一致时采用，明显冲突时静默忽略"
                )
            if has_comments:
                hint_parts.append("热门评论反映观众的真实反应，结尾用1-2句描述评论区的氛围、观众在玩什么梗或在讨论什么")
            joint_hint = "\n联合分析要求：" + "；".join(hint_parts) + "。"
        return {
            "extra": extra,
            "subtitle": subtitle_section,
            "free_signal": free_signal,
            "has_signal": bool(subtitle_text or has_comments or free_signal),
            "joint_hint": joint_hint,
        }

    async def _build_free_signal(self, video_info, limit=1500):
        """官方 AI 总结 + 章节 + 弹幕聚合：都是 0 token 拿到的结构信息。

        拼成一段最多 1500 字的附件；任何一项取不到就少写一块，不影响字幕/画面主路径。
        """
        bvid = video_info.get("bvid", "")
        cid = video_info.get("cid", 0)
        up_mid = video_info.get("owner_mid") or video_info.get("up_mid") or 0
        parts = []
        try:
            official = await self._get_official_ai_summary(bvid, cid, up_mid)
        except Exception:
            official = {}
        if official:
            lines = ["【官方分段提纲】（B站官方 AI 总结，仅作骨架，画面与字幕为准）"]
            summary = str(official.get("summary") or "").strip()
            if summary:
                lines.append("概括：" + summary[:400])
            for item in (official.get("outline") or [])[:8]:
                try:
                    at = int(item.get("t") or 0)
                except (TypeError, ValueError):
                    at = 0
                title = str(item.get("title") or "")[:60]
                points = "；".join(item.get("points") or [])[:120]
                lines.append(
                    "[%d分%02d秒] %s%s" % (at // 60, at % 60, title, ("：" + points) if points else "")
                )
            parts.append("\n".join(lines))
        try:
            chapters = await self._get_video_chapters(bvid, cid)
        except Exception:
            chapters = []
        if chapters:
            lines = ["【章节】"]
            for item in chapters[:20]:
                try:
                    at = int(item.get("from") or 0)
                except (TypeError, ValueError):
                    at = 0
                lines.append("[%d分%02d秒] %s" % (at // 60, at % 60, str(item.get("content") or "")[:60]))
            parts.append("\n".join(lines))
        try:
            danmaku = self._digest_danmaku(await self._get_video_danmaku(cid))
        except Exception:
            danmaku = ""
        if danmaku:
            parts.append("【观众反应】弹幕按 30 秒聚合，格式为「时间 高频弹幕」\n" + danmaku)
        if not parts:
            return ""
        return "\n\n".join(parts)[:max(0, int(limit))]


    async def _merge_visual_and_joint(self, video_info, visual_summary, joint):
        """视觉分析结果与字幕/热评做最终联合整合。"""
        visual_summary = self._clip_media_text(visual_summary, 1200)
        subtitle = self._clip_media_text(joint.get("subtitle", ""), 1800)
        extra = self._clip_media_text(joint.get("extra", ""), 1200)
        prompt = f"""以下是关于B站视频《{video_info.get('title', '未知')}》（UP主：{video_info.get('owner_name', video_info.get('up_name', '未知'))}）的多维信息，请整合为一段完整的内容概括（500字以内）：

【画面分析】（来自视觉模型，描述视频画面内容）
{visual_summary}
{subtitle}
【补充信息】{extra or '无'}
{joint.get('free_signal', '')}
{joint.get('joint_hint', '')}
整合要点：按内容顺序保留2～4个具体观点、事件或操作，再保留一个最值得记住的细节；不要用“生动有趣”“适合某类人”代替内容。有片段缺失或只采样了画面时，必须保留这个限制。画面分析与可靠字幕互相印证；信息冲突时优先相信实际画面、标题、简介和标签，忽略明显错配的候选字幕。不要在结果中说明字幕抓取、数据冲突或内部判断过程。直接输出概括内容，不要加前缀。"""
        result = await getattr(self, "_summary_llm_call", self._llm_call)(prompt, max_tokens=900)
        if result:
            logger.info("[BiliBot] 🔗 视觉+字幕+热评联合整合完成")
        return self._clip_media_text(result, 1600) if result else None

    def _video_memory_windows_seconds(self):
        try:
            detail_days = max(
                1,
                min(60, int(self.config.get("VIDEO_MEMORY_DETAIL_DAYS", 15) or 15)),
            )
        except (TypeError, ValueError):
            detail_days = 15
        try:
            fade_days = max(
                30,
                min(730, int(self.config.get("VIDEO_MEMORY_FADE_DAYS", 90) or 90)),
            )
        except (TypeError, ValueError):
            fade_days = 90
        fade_days = max(detail_days, fade_days)
        return detail_days * 86400, fade_days * 86400

    def _video_cache_ttl_seconds(self):
        """Backward-compatible name for the detailed-memory window."""
        return self._video_memory_windows_seconds()[0]

    def _compact_video_cache(self, cache):
        """Apply detail → long-term → faded lifecycle to the no-rewatch index."""
        now = datetime.now()
        detail_seconds, fade_seconds = self._video_memory_windows_seconds()
        changed = False
        for bvid, item in list(cache.items()):
            if not isinstance(item, dict):
                cache.pop(bvid, None); changed = True; continue
            try:
                created = datetime.strptime(str(item.get("time", "")), "%Y-%m-%d %H:%M")
                age_seconds = max(0.0, (now - created).total_seconds())
            except (TypeError, ValueError):
                age_seconds = fade_seconds + 1

            if age_seconds >= fade_seconds:
                trace = (
                    item.get("summary")
                    or item.get("analysis")
                    or item.get("desc")
                    or "曾经看过，具体内容已经淡忘。"
                )
                faded_summary = self._clip_media_text(trace, 120)
                keep = {
                    "bvid": str(item.get("bvid") or bvid),
                    "title": str(item.get("title") or ""),
                    "owner_name": str(item.get("owner_name") or ""),
                    "owner_mid": str(item.get("owner_mid") or ""),
                    "tname": str(item.get("tname") or ""),
                    "summary": faded_summary,
                    "time": str(item.get("time") or ""),
                    "source": str(item.get("source") or ""),
                    "score": item.get("score"),
                    "mood": item.get("mood", "平静"),
                    "score_reason": self._clip_media_text(item.get("score_reason", ""), 120),
                    "review": self._clip_media_text(item.get("review", ""), 160),
                    "analysis_basis": item.get("analysis_basis", "legacy"),
                    "content_analyzed": item.get("content_analyzed", True),
                    "memory_stage": "faded",
                    "faded_at": str(
                        item.get("faded_at") or now.strftime("%Y-%m-%d %H:%M")
                    ),
                }
                if item != keep:
                    cache[bvid] = keep
                    changed = True
                continue

            if age_seconds >= detail_seconds:
                trace = item.get("analysis") or item.get("summary") or item.get("desc") or ""
                summary = self._clip_media_text(trace, 220)
                if item.get("summary") != summary:
                    item["summary"] = summary
                    changed = True
                for key in ("analysis",):
                    if key in item:
                        item.pop(key, None)
                        changed = True
                if item.get("memory_stage") != "long_term":
                    item["memory_stage"] = "long_term"
                    changed = True
                if "detail_expired_at" not in item:
                    item["detail_expired_at"] = now.strftime("%Y-%m-%d %H:%M")
                    changed = True
            elif item.get("memory_stage") != "detail":
                item["memory_stage"] = "detail"
                changed = True
        return changed

    def _should_use_visual_video_analysis(self, joint, video_info=None):
        # 档位决定看多细；never 是「只看字幕」档用的策略 —— 连没有字幕也不看画面
        policy = resolve_analysis_depth(self._depth_config(video_info))["visual_policy"]
        if policy == "never":
            return False
        return policy == "always" or not joint.get("subtitle")

    def _segment_limits(self, video_info=None):
        """切片长度只认配置，段数上限跟着档位走。

        段数原先直接读 ``VIDEO_SEGMENT_MAX_COUNT``，deep 档设的 20 段、
        无限制档设的 360 段都落不了地；这里统一由档位决定，只有 custom 档
        才回到配置单项值（_read_custom 已把该键读进 segment_max_count）。
        """
        segment_min = self.config.get("VIDEO_SEGMENT_MINUTES", 0)
        if segment_min:
            segment_sec = max(60, int(segment_min) * 60)
        else:
            # 兼容旧配置键（秒）
            segment_sec = int(self.config.get("VIDEO_SEGMENT_SEC", 300))
        max_segments = max(1, int(resolve_analysis_depth(self._depth_config(video_info))["segment_max_count"] or 1))
        return segment_sec, max_segments

    # ── 视频分析 ──
    async def _analyze_video_with_vision(self, video_info):
        try:
            return await VideoMixin._analyze_video_with_vision_impl(self, video_info)
        except Exception as exc:
            # Keep the per-video failure visible in the caller's persisted log.
            # CancelledError is deliberately not caught.
            reason = exception_detail(exc, self.config)
            media_failure(video_info, "analysis", reason, self.config)
            video_info["analysis_basis"] = "metadata"
            logger.warning(f"[BiliBot] 视频分析未完成: {reason}")
            return "视频内容分析失败，未取得可靠内容。"

    async def _analyze_video_with_vision_impl(self, video_info):
        """Serialize by BV and persist content before another entry can re-analyze."""
        bvid = str(video_info.get("bvid", "") or "")
        async with self._video_analysis_lock(bvid):
            if bvid and not video_info.get("_force_rewatch"):
                cached = self._cached_video_memory(bvid)
                if cached:
                    video_info["analysis_basis"] = cached.get("analysis_basis", "legacy")
                    video_info["_analysis_from_cache"] = True
                    return cached.get("analysis") or cached.get("summary")
                seen = await self._seen_video_record(bvid)
                if seen:
                    video_info["analysis_basis"] = "seen_only"
                    return "曾经看过该视频，细节已经淡忘；本次仅读取观看痕迹，没有重新分析。"
            result = await self._analyze_video_with_vision_inner(video_info)
            # 只有真的看过画面或字幕才写缓存：metadata / seen_only 这类「仅凭标题」
            # 的产出如果进缓存，会随着分层压缩一路留下来，等于把编造的东西永久化
            # （2026-12-08 复核，替代「措辞黑名单」那种猜法）。
            basis = str(video_info.get("analysis_basis") or "")
            if result and bvid and basis in {"video_media", "subtitles"}:
                cache = self._load_json(VIDEO_MEMORY_FILE, {})
                cache[bvid] = {
                    "bvid": bvid, "title": video_info.get("title", ""),
                    "owner_name": video_info.get("owner_name") or video_info.get("up_name", ""),
                    "owner_mid": str(video_info.get("owner_mid") or video_info.get("up_mid", "")),
                    "tname": video_info.get("tname", ""), "desc": video_info.get("desc", "")[:200],
                    "analysis": result, "summary": self._clip_media_text(result, 360),
                    # 2026-12-08 修：这条路径原先不写 timeline，主动刷视频的缓存里
                    # 时间线字段永远是空的（另一条 cache_entry 在 T172 已补，漏了这条）。
                    "timeline": str(video_info.get("_timeline") or ""),
                    "timeline_source": str(video_info.get("_timeline_source") or ""),
                    "subtitle_chars": int(video_info.get("_subtitle_chars") or 0),
                    "time": datetime.now().strftime("%Y-%m-%d %H:%M"),
                    "analysis_basis": video_info.get("analysis_basis", "legacy"),
                    "content_analyzed": video_info.get("analysis_basis") != "metadata",
                    "source": "video_analysis",
                }
                self._save_json(VIDEO_MEMORY_FILE, cache)
            return result

    async def _analyze_video_with_vision_inner(self, video_info):
        video_info.pop("_media_diagnostics", None)
        joint = await self._build_joint_context(video_info)
        if not joint.get("subtitle"):
            media_failure(video_info, "subtitles", "没有取得可用字幕（无字幕、获取失败或归属校验不通过）", self.config)
        media_result = await self._analyze_video_media(video_info) if self._should_use_visual_video_analysis(joint, video_info) else None
        if media_result:
            video_info["analysis_basis"] = "video_media"
            # 时间线单独问一次：段分析里的两段式要求实测两次都没产出（T177）。
            if not video_info.get("_timeline"):
                segment_count = len(video_info.get("_subtitle_segments") or [])
                video_info["_subtitle_chars"] = segment_count
                if segment_count:
                    try:
                        timeline = await self._build_video_timeline(video_info)
                    except Exception as exc:
                        logger.debug(f"[BiliBot] 整条视频时间线失败（不影响分析）: {exc}")
                        timeline = ""
                    if timeline:
                        video_info["_timeline"] = timeline
                        video_info["_timeline_source"] = "subtitles_call"
                    else:
                        video_info["_timeline_source"] = "call_returned_empty"
                else:
                    # 没有带时间轴的字幕就没有时间线的原料；这一档不该算失败。
                    video_info["_timeline_source"] = "no_subtitle"
            merged = await self._merge_visual_and_joint(video_info, media_result, joint)
            content = self._clip_media_text(
                merged or media_result,
                resolve_analysis_depth(self._depth_config(video_info))["result_chars"],
            )
            if media_result.startswith("【仅分析部分") and not content.startswith("【仅分析部分"):
                content = "【仅分析部分视频片段，不能确认全部内容】" + content
            return content
        video_info["analysis_basis"] = "subtitles" if joint.get("subtitle") else "metadata"
        return await self._analyze_video_text(video_info, joint=joint)

    async def _analyze_video_text(self, video_info, joint=None):
        joint = joint or await self._build_joint_context(video_info)
        prompt = f"""根据提供的材料写可供之后回忆的视频内容摘要（350～500字以内）。先说具体讲了什么，再按内容顺序提炼2～4个具体观点、事件或操作，最后保留最值得记住的细节。不要套用“视频生动有趣、适合某某人群”等空话。只使用材料支持的信息；字幕和热评分开，热评不能证明画面发生过什么。没有视频画面或可靠字幕时，开头说明“仅依据标题/简介/观众评论，尚未确认完整内容”，不得声称看完、听到金句或看到剧情。

视频标题：{video_info.get('title', '未知')}
UP主：{video_info.get('up_name') or video_info.get('owner_name', '未知')}
分区：{video_info.get('tname', '未知')}
简介：{video_info.get('desc', '无')[:500]}{joint['extra']}{joint['subtitle']}{joint.get('free_signal', '')}
{joint['joint_hint']}
直接输出概括内容，不要加前缀。"""
        result = await getattr(self, "_summary_llm_call", self._llm_call)(prompt, max_tokens=900)
        fallback = f"视频《{video_info.get('title', '未知')}》，UP主：{video_info.get('up_name') or video_info.get('owner_name', '未知')}"
        if not result:
            media_failure(video_info, "summary", get_call_diagnostic().get("reason") or "总结模型返回空内容，使用标题兜底", self.config)
        return self._clip_media_text(result or fallback, 1600)

    async def _caption_persona_hint(self) -> str:
        """画面转述时用的语气参考：当前人设，截断到 800 字。

        转述不要求扮演角色，但称呼、用词和关注点跟她一致，后面的评价
        才不会和「她」的说话方式打架。截断是为了控制每段的 token 开销。
        """
        try:
            prompt = await self._get_system_prompt()
        except Exception as exc:
            logger.debug(f"[BiliBot] 读取人设失败，转述不带人设：{exc}")
            return ""
        return str(prompt or "").strip()[:800]

    async def _analyze_video_media(self, video_info):
        set_call_diagnostic()
        # 自动挑 AstrBot 里能看图的模型；配置里的值只作兜底，正常情况下是空的。
        provider_id = ""
        picker = getattr(self, "_vision_provider_id", None)
        if callable(picker):
            provider_id = picker() or ""
        if not provider_id:
            provider_id = self.config.get("VIDEO_VISION_PROVIDER_ID", "")
        client = self._get_video_vision_client()
        model = self.config.get("VIDEO_VISION_MODEL", "")
        if not provider_id and (not client or not model):
            media_failure(video_info, "vision_config", "未配置可用的视频视觉提供商或独立 API 模型", self.config)
            return None
        bvid = video_info.get("bvid", "")
        # 本地视频（用户直接上传的文件）没有 bvid：媒体文件已经落好，
        # 不该也不需再去 B站 取。
        local_media = str(video_info.get("_media_path") or "").strip()
        if not bvid and not local_media:
            media_failure(video_info, "video_id", "视频 BV 号为空", self.config)
            return None
        fmt = self._detect_video_format(model)
        # 测试桩/精简实例可能没有这个方法，缺了就不带人设
        persona_hint = (
            await self._caption_persona_hint()
            if hasattr(self, "_caption_persona_hint")
            else ""
        )
        vision_key = self._video_direct_key(provider_id, model, fmt)
        dead_reason = self._video_vision_dead_reason(vision_key)
        if dead_reason:
            media_failure(video_info, "vision_config", f"视觉模型此前已判定不可用，跳过整段分析: {dead_reason}", self.config)
            return None
        if local_media:
            video_path = local_media
        else:
            video_path = await self._download_video(bvid, duration=video_info.get("duration"))
        if not video_path:
            media_failure(video_info, "download", get_call_diagnostic().get("reason") or "未取得视频文件", self.config)
            return None

        segments = []
        try:
            # 切片（短视频返回单段，长视频返回多段）
            segment_sec, max_segments = self._segment_limits(video_info)
            segments = await self._slice_video_segments(video_path, segment_sec=segment_sec, max_segments=max_segments)
            if not segments:
                media_failure(video_info, "slice", "切片未返回可用文件", self.config)
                return None

            segment_analyses = []
            timelines = []
            frame_stats = {"planned": 0, "actual": 0}
            for idx, seg_path in enumerate(segments):
                if self._video_vision_dead_reason(vision_key):
                    logger.warning(f"[BiliBot] 📹 视觉模型不可用，跳过剩余 {len(segments) - idx} 段")
                    break
                label = f"第{idx+1}/{len(segments)}段" if len(segments) > 1 else ""
                # 把这一段的字幕配给它：画面给「看到什么」，字幕给「在说什么」，
                # 两条证据对齐之后描述才不用靠猜（原先把整份字幕截成开头一段全局给）。
                seg_start = idx * segment_sec if len(segments) > 1 else 0
                try:
                    total_duration = float(video_info.get("duration", 0) or 0)
                except (TypeError, ValueError):
                    total_duration = 0.0
                seg_end = seg_start + segment_sec
                if total_duration > 0:
                    seg_end = min(seg_end, total_duration)
                seg_seconds = max(1.0, float(seg_end - seg_start))
                subtitle_slice = self._subtitle_slice_timed(
                    video_info.get("_subtitle_segments"), seg_start, seg_start + seg_seconds
                )
                result = await self._analyze_single_segment(
                    seg_path, video_info, fmt, provider_id, client, model, label,
                    persona_hint=persona_hint,
                    subtitle_slice=subtitle_slice,
                    span=segment_span_text(seg_start, seg_end),
                    segment_seconds=seg_seconds,
                )
                if result:
                    impression, timeline = split_watch(result)
                    segment_analyses.append(impression or result)
                    if timeline and timeline != "（本段无明确时间点）":
                        timelines.append(f"{label or '整段'}：" + timeline.replace("\n", " / "))
                    # 每段抽帧的实际/计划数累加：缺帧的时段不该在评价里被当成看过（P5）。
                    sample = getattr(self, "_last_frame_sample", None) or {}
                    frame_stats["planned"] += int(sample.get("planned") or 0)
                    frame_stats["actual"] += int(sample.get("actual") or 0)

            if not segment_analyses:
                media_failure(video_info, "vision", "全部片段分析失败，未取得画面内容", self.config)
                return None

            # 时间线单独留在 video_info 上，不参与后续摘要压缩（印象才走合并）。
            if timelines:
                video_info["_timeline"] = "\n".join(timelines)[:4000]
                video_info["_timeline_source"] = "segments"
            # 计划 vs 实际采样：评价与日记要能看出「这条视频只取到几帧」（P5）。
            if frame_stats["planned"]:
                video_info["_frame_stats"] = frame_stats
            # 单段直接返回
            if len(segment_analyses) == 1:
                partial = len(segment_analyses) < len(segments) or float(video_info.get("duration", 0) or 0) > segment_sec * max_segments
                return ("【仅分析部分视频片段，不能确认全部内容】" if partial else "") + segment_analyses[0]

            # 段数少时直接拼接：每多一次 LLM 抽象重写就多丢一层细节，
            # 2~3 段没必要让模型再概括一遍（还省一次调用）。段多到拼接会超长才合并。
            if not self._should_consolidate(len(segment_analyses)):
                joined = "\n".join(
                    f"【第{i+1}段】{text}" for i, text in enumerate(segment_analyses)
                )
                partial = len(segment_analyses) < len(segments) or float(video_info.get("duration", 0) or 0) > segment_sec * max_segments
                return ("【仅分析部分视频片段，不能确认全部内容】" if partial else "") + self._clip_media_text(joined, 6000)

            # 多段：LLM 整合
            consolidated = await self._consolidate_segment_analyses(video_info, segment_analyses)
            partial = len(segment_analyses) < len(segments) or float(video_info.get("duration", 0) or 0) > segment_sec * max_segments
            return ("【仅分析部分视频片段，不能确认全部内容】" if partial else "") + consolidated

        except Exception as e:
            media_failure(video_info, "media", exception_detail(e, self.config), self.config)
            logger.warning(f"[BiliBot] 视频媒体分析失败({bvid})：{exception_detail(e, self.config)}")
            return None
        finally:
            # 清理所有切片和帧
            for seg in segments:
                self._cleanup_video_artifacts(seg)

    async def _try_video_direct(self, seg_path, text_prompt, fmt, provider_id, client, model, video_info, label="", *, persona_hint="", static_prefix=""):
        """尝试视频直读，返回文本；不可用时返回 None 交由调用方回退截帧。

        auto 模式按 openai → file → qwen → gemini 逐个探测，首个成功即锁定，后续片段直接复用，
        不会每段都从零试错。服务端明确拒绝报文形状时停止重试该阶段；仅网络抖动不拉黑。
        """
        key = self._video_direct_key(provider_id, model, fmt)
        cache = self._video_format_probe_cache()
        skip = self._video_direct_skip_set()
        if key in skip:
            logger.info(f"[BiliBot] 📹 视频直读此前已判定不可用，直接跳过{label}")
            return None
        if key in cache:
            candidates = [cache[key]]
        elif fmt == "auto":
            candidates = list(_AUTO_PROBE_ORDER)
        else:
            candidates = [fmt]
        try:
            with open(seg_path, "rb") as f:
                video_b64 = base64.b64encode(f.read()).decode()
        except OSError as e:
            media_failure(video_info, "video_model", f"片段读取失败: {e}", self.config)
            return None

        saw_unsupported = False
        last_reason = ""
        for candidate in candidates:
            content = self._build_video_content(video_b64, text_prompt, candidate)
            result = await self._astrbot_multimodal_generate(
                provider_id, content, max_tokens=2500,
                system_prompt=static_prefix or persona_hint,
            )
            if not result and client and model:
                result = await self._vision_call(
                    client, model, content, max_tokens=2500,
                    system_prompt=static_prefix or persona_hint,
                )
            if result:
                if cache.get(key) != candidate:
                    cache[key] = candidate
                    logger.info(f"[BiliBot] 📹 视频直读报文锁定为 {candidate}")
                return fit_segment_text(result)
            detail = get_call_diagnostic()
            rejection = detail.get("rejection") or "other"
            last_reason = detail.get("reason") or "视频直读返回空内容"
            if rejection == "unavailable":
                # 鉴权失败 / 模型不存在：连截帧也过不去，整段视觉分析都没有意义。
                skip.add(key)
                self._mark_video_vision_dead(key, last_reason)
                media_failure(video_info, "vision_config", last_reason, self.config)
                return None
            if rejection == "too_large":
                # 已经切片后还是超限，换报文形状救不回来，保留截帧即可。
                skip.add(key)
                media_failure(video_info, "video_model", f"视频片段超出接口体积上限: {last_reason}", self.config)
                logger.warning(f"[BiliBot] 📹 视频片段体积超限，跳过直读改用截帧{label}")
                return None
            if rejection == "unsupported":
                saw_unsupported = True
                logger.info(f"[BiliBot] 📹 模型不接受 {candidate} 报文，换下一种")
            if candidate != candidates[-1]:
                media_failure(video_info, "video_model", last_reason, self.config)

        if saw_unsupported:
            # 报文形状全被拒 = 这个模型看不了视频，后续片段不必再撞。
            skip.add(key)
            logger.warning(f"[BiliBot] 📹 模型不支持视频直读（{fmt}），跳过该阶段，改用截帧{label}")
        else:
            logger.warning(f"[BiliBot] 📹 视频直读本段失败，回退截帧{label}")
        media_failure(video_info, "video_model", last_reason or "视频直读返回空内容", self.config)
        return None

    async def _analyze_single_segment(self, seg_path, video_info, fmt, provider_id, client, model, label="", *, persona_hint="", subtitle_slice="", span="", segment_seconds=None):
        """分析单个视频片段，返回文本结果。"""
        frames = []
        try:
            # 静态规程走 system 位并逐字固定，图片与变量留在 user 位：
            # 这样每段重复的那 1000 多个 token 才可能命中提示词缓存（原先它们落在图片之后）。
            static_prefix = build_static_prefix(persona_hint)
            text_prompt = build_segment_prompt(
                video_info,
                label=label,
                subtitle_slice=subtitle_slice,
                segment_minutes=self.config.get("VIDEO_SEGMENT_MINUTES", 5),
                span=span,
            )
            # 尝试视频直读；不支持或报文报错会在这里被判掉，直接落到截帧
            if fmt != "none":
                direct = await self._try_video_direct(
                    seg_path, text_prompt, fmt, provider_id, client, model, video_info, label,
                    persona_hint=persona_hint,
                    static_prefix=static_prefix,
                )
                if direct:
                    return direct
            # 回退：截帧分析
            if not os.path.exists(seg_path):
                media_failure(video_info, "frames", "片段文件不存在，无法截帧", self.config)
                logger.warning(f"[BiliBot] 片段文件不存在，无法截帧{label}: {seg_path}")
                return None
            frames_per_seg = depth_frames_per_segment(self._depth_config(video_info))
            if frames_per_seg <= 0:
                media_failure(video_info, "frames", "当前档位每段帧数为 0，跳过截帧", self.config)
                logger.info(f"[BiliBot] 当前档位帧数为 0，跳过截帧{label}")
                return None
            # 有字幕先让模型挑「必须看画面」的时刻，挑不出来再均匀抽（P4）。
            moments = []
            if self.config.get("FRAME_PICK_BY_SUBTITLE", True):
                moments = await self._pick_frame_moments(subtitle_slice, frames_per_seg)
            frames = await self._extract_video_frames(
                seg_path, count=frames_per_seg, scale_px=depth_frame_scale(self._depth_config(video_info)),
                time_offset=self._segment_start_seconds(span), moments=moments,
            )
            if not frames:
                media_failure(video_info, "frames", "没有提取到视频画面", self.config)
                return None
            # 每帧落在整条视频的哪个秒数：抽帧本身就是按 duration*(i+1)/(count+1) 取点，
            # 把同一套算法算出的时间点写进提示词，模型才能说「第 3 分 40 秒出现了…」。
            frame_times = []
            if segment_seconds:
                try:
                    total_seconds = float(segment_seconds)
                except (TypeError, ValueError):
                    total_seconds = 0.0
                if total_seconds > 0:
                    frame_times = [
                        int(total_seconds * (i + 1) / (len(frames) + 1))
                        for i in range(len(frames))
                    ]
            sample = getattr(self, "_last_frame_sample", None) or {}
            frame_note = ""
            if sample.get("actual"):
                frame_note = (
                    f"本段计划取 {sample.get('planned')} 帧、实际取得 {sample.get('actual')} 帧；"
                    "每帧左上角烧着它在整条视频中的时间码，直接读那个数字，不要自己推算。"
                    "没有给到画面的时段不要臆测内容。"
                )
            if frame_times:
                text_prompt = build_segment_prompt(
                    video_info,
                    label=label,
                    subtitle_slice=subtitle_slice,
                    segment_minutes=self.config.get("VIDEO_SEGMENT_MINUTES", 5),
                    span=span,
                    frame_note=frame_note,
                    frame_times=frame_times,
                )
            frame_content = []
            for frame_path in frames:
                with open(frame_path, "rb") as f:
                    img_b64 = base64.b64encode(f.read()).decode()
                frame_content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{img_b64}"}})
            frame_content.append({"type": "text", "text": text_prompt})
            result = await self._astrbot_multimodal_generate(
                provider_id, frame_content, max_tokens=2500, system_prompt=static_prefix
            )
            if not result and client and model:
                result = await self._vision_call(
                    client, model, frame_content, max_tokens=2500, system_prompt=static_prefix
                )
            if not result:
                detail = get_call_diagnostic()
                if (detail.get("rejection") or "") == "unavailable":
                    # 连图都不让看，剩下的片段也没必要逐段重试。
                    self._mark_video_vision_dead(
                        self._video_direct_key(provider_id, model, fmt),
                        detail.get("reason") or "视觉模型不可用",
                    )
                media_failure(video_info, "frame_model", detail.get("reason") or "截帧模型返回空内容", self.config)
            return fit_segment_text(result) if result else None
        except Exception as e:
            media_failure(video_info, "segment", exception_detail(e, self.config), self.config)
            logger.warning(f"[BiliBot] 片段分析失败{label}: {exception_detail(e, self.config)}")
            return None
        finally:
            self._cleanup_video_artifacts(None, frames)

    def _should_consolidate(self, count):
        """段数达到阈值才做 LLM 整合（默认 4 段）。"""
        try:
            threshold = int(self.config.get("VIDEO_SEGMENT_MERGE_MIN", 4) or 4)
        except (TypeError, ValueError):
            threshold = 4
        return int(count) >= max(2, threshold)

    async def _consolidate_segment_analyses(self, video_info, segment_analyses):
        """多段分析结果整合为一段完整概括。"""
        parts = "\n".join(
            f"【第{i+1}段】{self._clip_media_text(text, 900)}"
            for i, text in enumerate(segment_analyses)
        )
        prompt = f"""以下是B站视频《{video_info.get('title', '未知')}》（UP主：{video_info.get('owner_name', '未知')}）分段分析的结果，请整合为一段完整的内容概括（300字以内）。

整合要求：
- 按视频推进顺序串起来，覆盖开头、中段、结尾的主要内容。
- 合并重复信息，保留具体画面、观点、梗、金句或关键字幕。
- 如果某些分段信息不足，就明确只依据已看到的分段，不要脑补。
- 最后用一句话概括视频整体风格或看点。

{parts}

直接输出整合后的概括，不要加前缀。"""
        result = await getattr(self, "_summary_llm_call", self._llm_call)(prompt, max_tokens=900)
        if result:
            logger.info(f"[BiliBot] 📹 长视频{len(segment_analyses)}段整合完成")
            return self._clip_media_text(result, 1600)
        # 整合失败就拼接返回，同时限制注入后续上下文的总体长度。
        return self._clip_media_text(" | ".join(segment_analyses), 1600)

    def _detect_video_format(self, model: str) -> str:
        """读取用户配置的视频直读格式；auto 交给逐段探测。"""
        raw = self.config.get("VIDEO_VISION_FORMAT", "none")
        fmt = str(raw or "none").lower().strip()
        if fmt == "auto":
            return "auto"
        if fmt in _VIDEO_DIRECT_FORMATS:
            return fmt
        return "none"

    def _video_fps(self):
        try:
            return max(1, int(self.config.get("VIDEO_VISION_FPS", 2)))
        except (ValueError, TypeError):
            return 2

    def _build_video_content(self, video_b64: str, text_prompt: str, fmt: str) -> list:
        """根据格式构造视频直读的 content 列表。

        不同网关对「视频 part」的写法并不统一，这里覆盖四种常见形状：
        openai = 纯 video_url；file = 官方 file part；qwen = video_url + fps；gemini = 塞进 image_url。
        """
        if fmt == "gemini":
            # Gemini 兼容层把 mp4 当 image_url 收。
            parts = [{"type": "image_url", "image_url": {"url": f"data:video/mp4;base64,{video_b64}"}}]
        elif fmt == "file":
            # OpenAI 官方 / 多数新版网关：file_data 直接吃 data URI。
            parts = [{"type": "file", "file": {"filename": "segment.mp4", "file_data": f"data:video/mp4;base64,{video_b64}"}}]
        elif fmt == "qwen":
            # 通义千问 / 硅基流动 / vLLM：video_url 加 fps 扩展字段。
            parts = [{"type": "video_url", "video_url": {"url": f"data:video/mp4;base64,{video_b64}"}, "fps": self._video_fps()}]
        else:
            # openai：最朴素的 video_url，不带任何厂商扩展字段。
            parts = [{"type": "video_url", "video_url": {"url": f"data:video/mp4;base64,{video_b64}"}}]
        parts.append({"type": "text", "text": text_prompt})
        return parts

    def _video_direct_key(self, provider_id, model, fmt):
        """能力探测缓存键：配置一变就自然失效。"""
        return (
            str(provider_id or ""),
            str(model or ""),
            str(self.config.get("VIDEO_VISION_API_BASE", "") or ""),
            str(fmt or ""),
        )

    def _video_format_probe_cache(self):
        cache = getattr(self, "_video_format_probe", None)
        if cache is None:
            cache = self._video_format_probe = {}
        return cache

    def _video_direct_skip_set(self):
        skip = getattr(self, "_video_direct_skip", None)
        if skip is None:
            skip = self._video_direct_skip = set()
        return skip

    def _video_vision_dead_map(self):
        dead = getattr(self, "_video_vision_dead", None)
        if dead is None:
            dead = self._video_vision_dead = {}
        return dead

    def _video_vision_dead_reason(self, key):
        """返回不可用原因；超过冷却期就自动失效。

        原先一旦标记就整段进程都不再尝试——模型额度恢复后照样跳过，白白丢掉画面。
        """
        item = self._video_vision_dead_map().get(key)
        if not item:
            return None
        if isinstance(item, tuple):
            reason, marked_at = item
        else:  # 兼容旧格式（只有原因字符串）
            reason, marked_at = str(item), 0.0
        if marked_at and (time.time() - marked_at) >= VIDEO_VISION_DEAD_TTL:
            self._video_vision_dead_map().pop(key, None)
            logger.info("[BiliBot] 📹 视觉模型冷却到期，恢复尝试")
            return None
        return reason

    def _mark_video_vision_dead(self, key, reason):
        dead = self._video_vision_dead_map()
        dead[key] = (reason, time.time())
        logger.warning(
            f"[BiliBot] 📹 视觉模型判定不可用，{VIDEO_VISION_DEAD_TTL} 秒内不再尝试：{reason}"
        )

    # ── 视频下载 / 压缩 / 截帧 ──

    # 分辨率回退链：先走音视频合并档（B 站 DASH 只下发分离流），再退到单文件档
    # 兜底（少数老稿件/PGC 仍有自带音轨的 mp4）。
    def _format_fallbacks(self, max_height=480):
        try:
            cap = max(144, int(max_height or 480))
        except Exception:
            cap = 480
        heights = [h for h in (360, 480, 720) if h <= cap]
        if not heights:
            heights = [cap]
        elif heights[-1] != cap and cap not in (360, 480, 720):
            heights.append(cap)

        # B 站已全面 DASH 化：视频流与音频流分开下发，`best[ext=mp4]` 这类
        # 「单文件同时含音视频」的偏好基本一个都命中不了（实测普通稿件 -F 输出
        # 12 个格式，全部 video only）。所以合并档必须排在单文件档前面：否则
        # 每轮下载先白跑 3 次注定失败的格式，才轮到能成功的合并档。
        merged_formats = []
        single_file_formats = []
        for h in heights:
            merged_formats.append(
                f"bestvideo[ext=mp4][height<={h}]+bestaudio[ext=m4a]/"
                f"bestvideo[ext=mp4][width<={h}]+bestaudio[ext=m4a]/"
                f"bestvideo[height<={h}]+bestaudio/"
                f"bestvideo[width<={h}]+bestaudio/"
                f"best[height<={h}]/best[width<={h}]",
            )
            # 横屏视频的短边通常是 height，竖屏视频的短边则是 width。
            # 两种方向都纳入同一档回退，避免 360x640 这类竖屏视频
            # 因 height>360 被误判为“没有 360p 格式”。
            single_file_formats.append(
                f"best[ext=mp4][vcodec!=none][acodec!=none][height<={h}]/"
                f"best[ext=mp4][vcodec!=none][acodec!=none][width<={h}]/"
                f"best[height<={h}][vcodec!=none][acodec!=none]/"
                f"best[width<={h}][vcodec!=none][acodec!=none]",
            )
        formats = merged_formats + single_file_formats
        formats.extend([
            "bestvideo+bestaudio/best",
            "worst[ext=mp4][vcodec!=none]/worst[vcodec!=none]",
        ])
        return formats
    _VIDEO_FILE_EXTS = {".mp4", ".mkv", ".webm", ".mov"}
    _AUDIO_FILE_EXTS = {".m4a", ".mp3", ".aac", ".opus", ".flac", ".wav"}
    _VIDEO_DOWNLOAD_FORMAT_TIMEOUT = 120
    _VIDEO_DOWNLOAD_MAX_TIMEOUT = 3600

    def _video_download_timeout(self, duration):
        """单个格式的下载等待秒数：至少 120 秒，长视频按时长的一半放宽。

        固定 120 秒只够下几分钟的视频：40 分钟的视频在 480p + 2M 限速下要下十几
        分钟，到点必然被杀，然后换格式从头再下一遍。上限 1 小时避免异常时长把任务
        挂死在后台。
        """
        try:
            seconds = float(duration or 0)
        except (TypeError, ValueError):
            seconds = 0
        return int(min(
            self._VIDEO_DOWNLOAD_MAX_TIMEOUT,
            max(self._VIDEO_DOWNLOAD_FORMAT_TIMEOUT, seconds / 2),
        ))

    # 下载失败按「信息量」保留：能指出病因的错误优先于泛化的「格式不存在」。
    # 循环里原先 last_err 每轮覆盖，而排在最后的单文件兜底档必然报
    # Requested format is not available，于是真正的失败原因——例如 ffmpeg 无法
    # 写入下载目录——被盖掉，日志和用户侧都只剩一句「没有匹配格式」。
    _DOWNLOAD_ERROR_RULES = (
        ("error opening output files", 30, "ffmpeg 无法写入下载目录"),
        ("error opening output file", 30, "ffmpeg 无法写入下载目录"),
        ("permission denied", 30, "ffmpeg 无法写入下载目录"),
        ("no space left", 25, "下载目录磁盘已满"),
        ("disk full", 25, "下载目录磁盘已满"),
        ("requested format is not available", 0, "没有匹配的清晰度格式"),
    )

    def _download_error_rank(self, err):
        """返回 (rank, hint)：rank 越大越能说明病因。"""
        text = str(err or "").lower()
        for pattern, rank, hint in self._DOWNLOAD_ERROR_RULES:
            if pattern in text:
                return rank, hint
        return 1, ""

    # SSL/连接层硬失败：B 站 DASH 的音视频来自同一组 CDN 节点，换清晰度换的是同一条
    # 流，重试必然复现。实测一条视频 8 种格式全断在音频流，白等 7 分半。
    _FATAL_NETWORK_HINTS = (
        "unexpected_eof",
        "ssl",
        "connection reset",
        "connection aborted",
        "remote end closed connection",
        "eof occurred in violation of protocol",
    )

    def _is_fatal_network_error(self, err):
        """连接层/证书层中断 → 换格式无用，直接判死。"""
        text = str(err or "").lower()
        return any(hint in text for hint in self._FATAL_NETWORK_HINTS)

    def _pick_downloaded_video_file(self, bvid, output_dir=None):
        output_dir = output_dir or TEMP_VIDEO_DIR
        if not os.path.isdir(output_dir):
            return None
        candidates = []
        for name in os.listdir(output_dir):
            if not name.startswith(bvid) or name.endswith("_cookies.txt"):
                continue
            fp = os.path.join(output_dir, name)
            if not os.path.isfile(fp) or name.endswith((".part", ".ytdl")):
                continue
            ext = os.path.splitext(name)[1].lower()
            if ext in self._AUDIO_FILE_EXTS:
                continue
            if ext not in self._VIDEO_FILE_EXTS:
                continue
            size = os.path.getsize(fp)
            if size > 0:
                candidates.append((ext == ".mp4", size, fp))
        if not candidates:
            return None
        candidates.sort(reverse=True)
        return candidates[0][2]

    async def _download_video(self, bvid, max_height=480, *, output_dir=None, duration=None):
        set_call_diagnostic()
        timeout = self._video_download_timeout(duration)
        download_dir = output_dir or TEMP_VIDEO_DIR
        proxy_args = download_proxy_args(self.config)
        output_template = os.path.join(download_dir, f"{bvid}.%(ext)s")
        # 生成 Netscape 格式 cookie 文件，兼容新版 yt-dlp
        cookie_file = os.path.join(download_dir, f"{bvid}_cookies.txt")
        sessdata = self.config.get('SESSDATA', '')
        bili_jct = self.config.get('BILI_JCT', '')
        dede_uid = self.config.get('DEDE_USER_ID', '')
        buvid3 = self.config.get('BUVID3', '')
        cookie_content = (
            "# Netscape HTTP Cookie File\n"
            f".bilibili.com\tTRUE\t/\tFALSE\t0\tSESSDATA\t{sessdata}\n"
            f".bilibili.com\tTRUE\t/\tFALSE\t0\tbili_jct\t{bili_jct}\n"
            f".bilibili.com\tTRUE\t/\tFALSE\t0\tDedeUserID\t{dede_uid}\n"
        )
        if buvid3:
            cookie_content += f".bilibili.com\tTRUE\t/\tFALSE\t0\tbuvid3\t{buvid3}\n"
        try:
            fd = os.open(cookie_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(cookie_content)
        except Exception as e:
            set_call_diagnostic(reason=exception_detail(e, self.config))
            logger.warning(f"[BiliBot] Cookie文件写入失败: {exception_detail(e, self.config)}")
            return None

        last_err = ""
        best_rank, best_err, best_hint = -1, "", ""
        # 8 档格式串行跑完只留一条「最佳原因」，看不出真正的分布：实测失败耗 7 分半，
        # 日志却只写「等了 120 秒」。按病因分类计数，最后一次性写清。
        error_counts = {}
        try:
            formats = self._format_fallbacks(max_height)
            total_formats = len(formats)
            for format_index, fmt in enumerate(formats, start=1):
                # 清理上一轮可能残留的部分文件
                self._cleanup_partial_downloads(bvid, output_dir=output_dir) if output_dir else self._cleanup_partial_downloads(bvid)
                logger.info(
                    f"[BiliBot] 开始下载({bvid})，格式 {format_index}/{total_formats}，"
                    f"单次最多等待 {timeout} 秒"
                )
                code, _, stderr = await self._run_process(
                    "yt-dlp", "-o", output_template,
                    "--format", fmt,
                    # yt-dlp 默认对 SSL/EOF 类错误自己重试 10 次（实测单次 56 秒才放弃），
                    # 叠加本插件的 8 档格式回退，一次失败能拖到 7 分半。压到 2 次。
                    "--retries", "2", "--fragment-retries", "2",
                    "--no-playlist", "--merge-output-format", "mp4",
                    "--recode-video", "mp4",
                    "--cookies", cookie_file,
                    "--add-header", "Referer: https://www.bilibili.com",
                    "--limit-rate", "2M",
                    *proxy_args,
                    f"https://www.bilibili.com/video/{bvid}",
                    timeout=timeout,
                )
                if code == 0:
                    fp = self._pick_downloaded_video_file(bvid, output_dir=output_dir) if output_dir else self._pick_downloaded_video_file(bvid)
                    if fp:
                        logger.info(f"[BiliBot] 视频下载成功({bvid})，格式: {fmt}，文件: {os.path.basename(fp)}")
                        return fp
                    last_err = "yt-dlp 成功退出，但没有产出可发送的视频文件（可能只下载到音频）"
                    error_counts["只拿到音频"] = error_counts.get("只拿到音频", 0) + 1
                    if 10 > best_rank:
                        best_rank, best_err, best_hint = 10, last_err, "只拿到音频、没有可发送的视频流"
                    next_step = "尝试下一个格式" if format_index < total_formats else "已无后续格式"
                    logger.info(f"[BiliBot] {last_err}({bvid})，{next_step}")
                    continue
                if code == 124:
                    last_err = f"下载超时（等了 {timeout} 秒）"
                    error_counts["下载超时"] = error_counts.get("下载超时", 0) + 1
                    if 5 > best_rank:
                        best_rank, best_err, best_hint = 5, last_err, "下载超时"
                    if timeout > self._VIDEO_DOWNLOAD_FORMAT_TIMEOUT:
                        # 长视频已经等够久了，换格式只会从头再下一遍
                        logger.info(f"[BiliBot] {last_err}({bvid})，不再尝试其他格式")
                        break
                    continue
                last_err = redact_proxy_error(stderr, self.config)[:200] if stderr else "unknown error"
                rank, hint = self._download_error_rank(last_err)
                fatal_network = self._is_fatal_network_error(last_err)
                reason_key = hint or ("网络中断" if fatal_network else "其他错误")
                error_counts[reason_key] = error_counts.get(reason_key, 0) + 1
                if rank > best_rank:
                    best_rank, best_err, best_hint = rank, last_err, hint
                next_step = "尝试下一个格式" if format_index < total_formats else "已无后续格式"
                logger.info(
                    f"[BiliBot] 格式 {format_index}/{total_formats} 下载失败({bvid})，"
                    f"{next_step}: {last_err[:80]}"
                )
                if fatal_network:
                    # 换清晰度换的是同一条 CDN 流，SSL 中断必然复现，继续试只是白等
                    logger.info(f"[BiliBot] 遇到网络层硬失败({bvid})，不再尝试其他格式")
                    break
        finally:
            try:
                os.remove(cookie_file)
            except OSError:
                pass

        if not best_err:
            best_err = last_err or "未知原因"
        detail = safe_detail(best_err, self.config)
        if error_counts:
            spread = "、".join(
                f"{name}×{count}"
                for name, count in sorted(
                    error_counts.items(), key=lambda kv: (-kv[1], kv[0])
                )
            )
            logger.warning(f"[BiliBot] 视频下载失败分布({bvid})：{spread}")
            detail = f"{detail}（{spread}）"
        if best_hint == "ffmpeg 无法写入下载目录":
            detail = (
                f"{detail}；下载目录 {download_dir}。"
                "ffmpeg 若被降成低完整性级别运行，就写不了普通目录"
            )
        elif best_hint:
            detail = f"{best_hint}：{detail}"
        set_call_diagnostic(reason=detail, hint=best_hint)
        logger.warning(f"[BiliBot] 视频下载全部失败({bvid}): {safe_detail(detail, self.config)}")
        return None

    def _cleanup_partial_downloads(self, bvid, output_dir=None):
        """清理某个 bvid 的残留下载文件（不删 cookie）"""
        output_dir = output_dir or TEMP_VIDEO_DIR
        if not os.path.isdir(output_dir):
            return
        for name in os.listdir(output_dir):
            if name.startswith(bvid) and not name.endswith("_cookies.txt"):
                try:
                    fp = os.path.join(output_dir, name)
                    if os.path.isfile(fp):
                        os.remove(fp)
                except OSError:
                    pass

    async def _get_video_duration(self, video_path):
        """获取视频实际时长（秒）"""
        code, stdout, _ = await self._run_process(
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            video_path, timeout=60,
        )
        try:
            return float(stdout.strip()) if code == 0 and stdout.strip() else 0.0
        except ValueError:
            return 0.0

    async def _compress_video(self, input_path, timeout=300):
        """压缩单段视频，AI分析用，极速编码优先。"""
        output_path = input_path.rsplit(".", 1)[0] + "_compressed.mp4"
        code, _, stderr = await self._run_process(
            "ffmpeg", "-y", "-i", input_path,
            "-vf", "scale=360:-2", "-an",
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "35",
            output_path, timeout=timeout,
        )
        if code != 0 or not os.path.exists(output_path) or os.path.getsize(output_path) == 0:
            logger.warning(f"[BiliBot] 视频压缩失败或输出为空，回退原视频: {stderr[:160] if stderr else ''}")
            return input_path
        try:
            os.remove(input_path)
        except OSError:
            pass
        return output_path

    async def _slice_video_segments(self, video_path, segment_sec=300, max_segments=10):
        """将长视频切成多个片段，每段 segment_sec 秒，最多 max_segments 段，返回片段路径列表。
        短视频（<=segment_sec）直接压缩返回单段。"""
        duration = await self._get_video_duration(video_path)
        if duration <= 0:
            duration = segment_sec  # 拿不到时长就当一段处理

        if duration <= segment_sec:
            # 短视频：直接压缩整段；压缩时限跟着时长放宽，否则长单段会被 300 秒砍掉
            compressed = await self._compress_video(video_path, timeout=max(300, int(duration)))
            return [compressed]

        # 长视频：切片
        segments = []
        num_segments = min(int(duration // segment_sec) + (1 if duration % segment_sec > 10 else 0), max_segments)
        base = video_path.rsplit(".", 1)[0]
        for i in range(num_segments):
            start = i * segment_sec
            seg_path = f"{base}_seg{i}.mp4"
            code, _, stderr = await self._run_process(
                "ffmpeg", "-y", "-ss", str(start), "-i", video_path,
                "-t", str(segment_sec),
                "-vf", "scale=360:-2", "-an",
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "35",
                seg_path, timeout=max(300, int(segment_sec)),
            )
            if code == 0 and os.path.exists(seg_path):
                segments.append(seg_path)
            else:
                logger.warning(f"[BiliBot] 切片{i}失败: {stderr[:100] if stderr else 'unknown'}")
        # 清理原始文件
        try:
            os.remove(video_path)
        except OSError:
            pass
        if not segments:
            logger.warning("[BiliBot] 所有切片均失败")
        return segments

    @staticmethod
    def _segment_start_seconds(span):
        """从「m:ss-m:ss」里取段起点秒数；解析不出来就当 0。"""
        head = str(span or "").split("-")[0].strip()
        if ":" not in head:
            return 0.0
        try:
            minutes, seconds = head.split(":")[:2]
            return float(int(minutes) * 60 + int(seconds))
        except (TypeError, ValueError):
            return 0.0

    @staticmethod
    def _stamp_frame_times(frames, seconds):
        """把绝对时间码烧在每帧左上角：秒数让模型「读」，不是让它「写」。

        依据 cateye 的做法（`sampling.py` 里 draw.text 时间码）。这比在提示词里
        声明时间点更硬——模型即使不写时间线，画面上的数字也骗不了它自己。
        PIL 不可用时静默跳过，不影响抽帧主流程。
        """
        try:
            from PIL import Image, ImageDraw, ImageFont
        except Exception:
            return 0
        font = None
        for candidate in ("consola.ttf", "arial.ttf", "msyh.ttc"):
            try:
                font = ImageFont.truetype(candidate, 16)
                break
            except Exception:
                continue
        if font is None:
            try:
                font = ImageFont.load_default()
            except Exception:
                return 0
        stamped = 0
        for path, sec in zip(frames, seconds):
            try:
                img = Image.open(path).convert("RGB")
                draw = ImageDraw.Draw(img)
                total = max(0.0, float(sec))
                label = "%02d:%02d.%02d" % (
                    int(total // 60), int(total % 60), int(round((total % 1) * 100)) % 100,
                )
                pad = 3
                box = draw.textbbox((0, 0), label, font=font)
                width, height = box[2] - box[0], box[3] - box[1]
                draw.rectangle([0, 0, width + pad * 2, height + pad * 2], fill=(0, 0, 0))
                draw.text((pad, pad), label, fill=(255, 255, 255), font=font)
                img.save(path, quality=92)
                stamped += 1
            except Exception:
                continue
        return stamped


    async def _build_video_timeline(self, video_info, limit=18):
        """用整条视频字幕单独要一次时间线（T177）。

        段分析里带格式要求两次都没产出（system 位一次、user 末尾一次），说明模型在
        一次长输出里只顾着写散文。改成分开问：只给字幕，只要时间线。
        """
        rows = video_info.get("_subtitle_segments") or []
        if not rows:
            return ""
        lines = []
        try:
            for row in rows:
                if not isinstance(row, dict):
                    continue
                text = str(row.get("text") or "").strip()
                if not text:
                    continue
                start = float(row.get("from") or 0)
                lines.append(f"{int(start // 60):02d}:{int(start % 60):02d} {text[:60]}")
        except (TypeError, ValueError):
            return ""
        body = "\n".join(lines).strip()
        if not body:
            return ""
        try:
            raw = await getattr(self, "_generation_llm_call", self._llm_call)(
                TIMELINE_PROMPT.format(limit=int(limit), lines=body[:6000]), max_tokens=600
            )
        except Exception as exc:
            logger.debug(f"[BiliBot] 整条视频时间线生成失败: {exc}")
            return ""
        text = str(raw or "").strip()
        if not text:
            return ""
        # 只保留「mm:ss 内容」形状的行，并丢掉「画面切换」「BGM 响起」这类空话。
        # 提示词只是请求，这里才是保证（2026-12-08）。
        kept = []
        for line in text.splitlines():
            line = line.strip().lstrip("-*· ")
            head = line.split(" ", 1)[0]
            if ":" in head and head.replace(":", "").isdigit() and len(line) > len(head) + 1:
                if is_filler_timeline(line):
                    continue
                kept.append(line)
        return "\n".join(kept[: int(limit)])

    async def _pick_frame_moments(self, subtitle_slice, count):
        """让模型读字幕挑「必须看画面」的时刻（P4）。

        均匀抽帧在截帧路径下是纯浪费：一段 5 分钟里真正需要看的可能是「他拿起那个
        东西的瞬间」和「最后成品的对比」，其余都是过场。失败就返回空，调用方回退均匀抽。
        """
        text = str(subtitle_slice or "").strip()
        if not text or int(count) <= 0:
            return []
        try:
            raw = await getattr(self, "_generation_llm_call", self._llm_call)(
                FRAME_PICK_PROMPT.format(count=int(count), lines=text[:3000]), max_tokens=200
            )
        except Exception as exc:
            logger.debug(f"[BiliBot] 按字幕挑帧失败，回退均匀抽: {exc}")
            return []
        data = _loads_first_object(raw)
        if not isinstance(data, dict):
            return []
        moments = []
        for item in data.get("moments") or []:
            try:
                value = float(item)
            except (TypeError, ValueError):
                continue
            if value >= 0:
                moments.append(value)
        return moments[:int(count)]

    @classmethod
    def _frame_acceptable(cls, path, accepted, *, stddev_floor=7.0, mad_floor=5.5, size=32):
        """黑帧 / 纯色帧 / 近重复帧剔除，返回 ``(是否可用, 原因, 指纹)``。

        黑场、转场白闪、同一机位的静帧对理解毫无信息，却会占掉 4~6 帧的预算。
        PIL 不可用时一律放行，绝不让去噪本身把抽帧搞挂。
        """
        try:
            from PIL import Image, ImageStat
        except Exception:
            return True, "no_pil", None
        # Pillow 9.0 用 Image.BILINEAR，10+ 用 Image.Resampling.BILINEAR。
        resample = getattr(getattr(Image, "Resampling", Image), "BILINEAR", 1)
        try:
            gray = Image.open(path).convert("L").resize((size, size), resample)
            stat = ImageStat.Stat(gray)
            pixels = list(gray.getdata())
        except Exception:
            return True, "unreadable", None
        stddev = stat.stddev[0] if stat.stddev else 0.0
        if stddev < stddev_floor:
            return False, "flat_frame", pixels
        total = max(1, len(pixels))
        for previous in accepted:
            mad = sum(abs(a - b) for a, b in zip(pixels, previous)) / total
            if mad <= mad_floor:
                return False, "near_duplicate", pixels
        return True, "ok", pixels

    async def _extract_video_frames(self, video_path, count=5, *, scale_px=360, time_offset=0.0, stamp=True, moments=None):
        """抽帧并（默认）把整条视频时间码烧在帧上。

        ``time_offset`` 是本段在整条视频里的起始秒数：帧上写的是**绝对时间**，
        与提示词里的「第 N 秒」对齐，避免模型把段内时间当成整条视频时间。
        """
        frame_dir = video_path.rsplit(".", 1)[0] + "_frames"
        os.makedirs(frame_dir, exist_ok=True)
        code, stdout, _ = await self._run_process(
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            video_path, timeout=60,
        )
        try:
            duration = float(stdout.strip()) if code == 0 and stdout.strip() else 30.0
        except ValueError:
            duration = 30.0
        # 有挑出来的时刻就按它取，否则回退均匀抽（P4）。
        want = max(1, int(count))
        points = []
        for value in (moments or []):
            try:
                moment = float(value)
            except (TypeError, ValueError):
                continue
            points.append(max(0.0, min(max(0.0, duration - 0.1), moment)))
        if not points:
            points = [duration * (i + 1) / (want + 1) for i in range(want)]
        # 候补池：挑出来的点可能正好落在黑场或与已有帧几乎相同，被判掉后
        # 用均匀点顶上，避免帧预算凭空少一半（P7）。
        if self.config.get("FRAME_DENOISE", True) and len(points) < want * 2:
            filler_slots = max(2, want * 2)
            for i in range(filler_slots):
                spot = duration * (i + 1) / (filler_slots + 1)
                if all(abs(spot - existing) > 1.0 for existing in points):
                    points.append(spot)
        points = sorted(max(0.0, min(max(0.0, duration - 0.1), p)) for p in points)
        denoise = bool(self.config.get("FRAME_DENOISE", True))
        frames = []
        abs_times = []
        accepted = []
        dropped = []
        for ts in points:
            if len(frames) >= want:
                break
            frame_path = os.path.join(frame_dir, f"frame_{len(frames)}.jpg")
            code, _, _ = await self._run_process(
                "ffmpeg", "-y", "-ss", f"{ts:.2f}", "-i", video_path,
                "-vframes", "1", "-vf", f"scale={max(144, int(scale_px))}:-2",
                # q:v 3（旧 8）是为了读清画面上的字：分辨率提上去了，压缩率还停在
                # 8 等于白提。代价是单帧 base64 变大，但帧数已同步减半。
                "-q:v", "3",
                frame_path, timeout=120,
            )
            if code != 0 or not os.path.exists(frame_path):
                continue
            if denoise:
                usable, reason, fingerprint = self._frame_acceptable(frame_path, accepted)
                if not usable:
                    dropped.append(reason)
                    try:
                        os.remove(frame_path)
                    except OSError:
                        pass
                    continue
                if fingerprint is not None:
                    accepted.append(fingerprint)
            frames.append(frame_path)
            abs_times.append(float(time_offset or 0.0) + ts)
        if stamp and frames and abs_times:
            self._stamp_frame_times(frames, abs_times)
        # 计划 vs 实际：缺帧的时段不许在时间线里被写出内容。
        self._last_frame_sample = {
            "planned": want,
            "actual": len(frames),
            "dropped": len(dropped),
        }
        if dropped:
            logger.debug(
                f"[BiliBot] 抽帧去噪丢弃 {len(dropped)} 帧（{'/'.join(sorted(set(dropped)))}）"
            )
        return frames

    def _cleanup_video_artifacts(self, video_path, frames=None):
        paths = list(frames or [])
        if video_path:
            paths.append(video_path)
            frame_dir = video_path.rsplit(".", 1)[0] + "_frames"
        else:
            frame_dir = ""
        for path in paths:
            try:
                if path and os.path.isfile(path):
                    os.remove(path)
            except OSError:
                pass
        if frame_dir and os.path.isdir(frame_dir):
            try:
                shutil.rmtree(frame_dir)
            except OSError:
                pass

    # ── 视频上下文（评论区用） ──
    async def _get_video_context(self, oid, comment_type):
        if comment_type != 1:
            return "", None
        bvid = await self._oid_to_bvid(oid)
        if bvid:
            self._cached_video_memory(bvid)
        vc = self._load_json(VIDEO_MEMORY_FILE, {})
        if self._compact_video_cache(vc):
            self._save_json(VIDEO_MEMORY_FILE, vc)
        if not bvid:
            return "", None
        if bvid in vc and vc[bvid].get("content_analyzed") is not False and not (vc[bvid].get("source") == "group_share" and not vc[bvid].get("content_analyzed")):
            c = vc[bvid]
            if self._analysis_has_subtitle_mismatch(c.get("analysis") or c.get("summary", "")):
                logger.warning(f"[BiliBot] 评论上下文丢弃字幕错配缓存: {bvid}")
                vc.pop(bvid, None)
                self._save_json(VIDEO_MEMORY_FILE, vc)
            else:
                await self._mark_video_seen(
                    bvid, c, source="comment_video_context", increment=False
                )
                has_mem = any(m.get("bvid") == bvid or m.get("thread_id") == f"video:{bvid}" for m in self._memory)
                cached_summary = c.get("analysis") or c.get("summary") or "已看过该视频；完整分析缓存已清理。"
                if (
                    not has_mem
                    and self.config.get("ENABLE_VIDEO_LONG_TERM_MEMORY", True)
                    and c.get("memory_stage") != "faded"
                ):
                    mem_time = c.get("time", datetime.now().strftime("%Y-%m-%d %H:%M"))
                    memory_text = (
                        f"[{mem_time}] 视频摘要：标题《{c.get('title', '')}》 "
                        f"UP主:{c.get('owner_name', '')} 内容:{self._clip_media_text(cached_summary, 180)}"
                    )
                    await self._save_self_memory_record(
                        f"video:{bvid}", memory_text, memory_type="video",
                        extra={"bvid": bvid, "owner_mid": str(c.get("owner_mid", "")), "owner_name": c.get("owner_name", ""), "video_title": c.get("title", ""), "time": mem_time},
                    )
                ctx = f"【当前视频·从观看记忆读取】\n标题：{c.get('title', '')}\nUP主：{c.get('owner_name', '')}（UID:{c.get('owner_mid', '')}）\n分区：{c.get('tname', '')}\n简介：{c.get('desc', '')[:150]}\n内容概括：{self._clip_media_text(cached_summary, 240)}"
                if c.get("score") is not None:
                    ctx += f"\n当时评分：{c.get('score')}/10；理由：{c.get('score_reason', '')}；感想：{c.get('review', '')}"
                tags = await self._get_video_tags(bvid)
                comments = await self._get_hot_comments(oid)
                if tags:
                    ctx += f"\n标签：{'、'.join(tags[:10])}"
                if comments:
                    ctx += "\n热门评论：" + " / ".join(comments[:3])
                return ctx, c
        vi = await self._get_video_info(oid)
        if not vi:
            return "", None
        seen_trace = await self._seen_video_record(bvid)
        if seen_trace:
            ctx = (
                f"【当前视频·曾经看过】\n标题：{vi['title']}\n"
                f"UP主：{vi['owner_name']}（UID:{vi['owner_mid']}）\n"
                f"分区：{vi['tname']}\n简介：{vi.get('desc', '')[:150]}\n"
                "观看细节已经淡忘；本次不会自动重新下载分析。"
            )
            return ctx, seen_trace
        logger.info(f"[BiliBot] 📹 新视频，分析中：《{vi['title']}》by {vi['owner_name']}")
        analysis = self._clip_media_text(await self._analyze_video_with_vision(vi), 1600)
        logger.info(f"[BiliBot] 📹 分析结果：{analysis[:60]}...")
        analyzed_at = datetime.now().strftime("%Y-%m-%d %H:%M")
        cache_entry = {"bvid": bvid, "title": vi["title"], "desc": vi.get("desc", "")[:200], "owner_name": vi["owner_name"], "owner_mid": str(vi["owner_mid"]), "tname": vi["tname"], "analysis": analysis, "summary": self._clip_media_text(analysis, 360), "timeline": str(vi.get("_timeline") or ""), "time": analyzed_at, "analysis_basis": vi.get("analysis_basis", "legacy"), "content_analyzed": vi.get("analysis_basis") != "metadata"}
        vc = self._load_json(VIDEO_MEMORY_FILE, {})
        previous = vc.get(bvid, {})
        if vi.get("_analysis_from_cache") and isinstance(previous, dict):
            cache_entry = previous
        vc[bvid] = cache_entry
        self._save_json(VIDEO_MEMORY_FILE, vc)
        if vi.get("analysis_basis") != "metadata":
            await self._mark_video_seen(
                bvid, cache_entry, source="comment_video_context", increment=not vi.get("_analysis_from_cache", False)
            )
        memory_text = (
            f"[{analyzed_at}] 视频分析记忆：标题《{vi['title']}》 "
            f"UP主:{vi['owner_name']} 分区:{vi['tname']} "
            f"简介:{vi.get('desc', '')[:120]} 内容概括:{analysis[:200]}"
        )
        if self.config.get("ENABLE_VIDEO_LONG_TERM_MEMORY", True) and vi.get("analysis_basis") != "metadata":
            await self._save_self_memory_record(
                f"video:{bvid}", memory_text, memory_type="video",
                extra={"bvid": bvid, "owner_mid": str(vi["owner_mid"]), "owner_name": vi.get("owner_name", ""), "video_title": vi["title"], "analysis_basis": vi.get("analysis_basis", "legacy"), "content_analyzed": vi.get("analysis_basis") != "metadata"},
            )
        ctx = f"【当前视频】\n标题：{vi['title']}\nUP主：{vi['owner_name']}（UID:{vi['owner_mid']}）\n分区：{vi['tname']}\n简介：{vi.get('desc', '')[:150]}\n内容概括：{analysis}"
        tags = await self._get_video_tags(bvid)
        comments = await self._get_hot_comments(oid)
        if tags:
            ctx += f"\n标签：{'、'.join(tags[:10])}"
        if comments:
            ctx += "\n热门评论：" + " / ".join(comments[:3])
        return ctx, cache_entry

    # ── 动态上下文 ──
    async def _get_dynamic_context(self, oid, comment_type=17):
        # comment_type=11: 图文动态，oid是doc_id（相簿ID），用相簿API
        # comment_type=17: 纯文字动态，oid是dynamic_id，用动态详情API
        try:
            if comment_type == 11:
                # 图文动态：用相簿API获取内容（内部已含空间列表fallback）
                ctx = await self._get_draw_context(oid)
                if ctx:
                    return ctx
                # _get_draw_context 所有方案都失败了，直接走记忆兜底
                # 注意：oid 是 doc_id，不能当 dynamic_id 用，所以不走下面的详情API
            else:
                # 纯文字动态：oid 就是 dynamic_id，直接查详情API
                d, _ = await self._http_get("https://api.bilibili.com/x/polymer/web-dynamic/v1/detail", params={
                    "id": oid, "timezone_offset": -480,
                    "features": "itemOpusStyle,listOnlyfans,opusBigCover,onlyfansVote",
                })
                if not isinstance(d, dict):
                    logger.debug(f"[BiliBot] 动态详情API返回非dict: {type(d)}")
                elif d.get("code") == 0:
                    item = (d.get("data") or {}).get("item") or {}
                    modules = item.get("modules") or {}
                    desc = (modules.get("module_dynamic") or {}).get("desc") or {}
                    text = desc.get("text", "")
                    author = modules.get("module_author") or {}
                    author_name = author.get("name", "")
                    author_mid = str(author.get("mid", ""))
                    pub_time = author.get("pub_time", "")
                    bot_mid = self.config.get("DEDE_USER_ID", "")
                    is_self = author_mid == bot_mid

                    # 提取图片（兼容opus和draw两种格式）
                    major = (modules.get("module_dynamic") or {}).get("major") or {}
                    major_type = major.get("type", "")
                    if major_type == "MAJOR_TYPE_OPUS" or "opus" in major:
                        opus = major.get("opus") or {}
                        opus_text = (opus.get("summary") or {}).get("text", "") or opus.get("title", "")
                        if opus_text and not text:
                            text = opus_text
                        image_urls = [p.get("url", "") for p in (opus.get("pics") or []) if p.get("url")]
                    elif "draw" in major:
                        draw = major.get("draw") or {}
                        image_urls = [img.get("src", "") for img in (draw.get("items") or []) if img.get("src")]
                    else:
                        image_urls = []

                    if not text and not image_urls:
                        pass
                    else:
                        label = "Bot自己发的" if is_self else f"{author_name}发的"
                        ctx = f"【当前动态（{label}）】\n内容：{self._clip_media_text(text, 1200) or '（无文字）'}"
                        if pub_time:
                            ctx += f"\n发布时间：{pub_time}"

                        if image_urls:
                            logger.info(f"[BiliBot] 🖼️ 动态含 {len(image_urls)} 张图片，识别中...")
                            image_desc = await self._recognize_images(image_urls[:4])
                            if image_desc:
                                ctx += f"\n图片内容：{self._clip_media_text(image_desc, 500)}"
                            else:
                                ctx += f"\n（动态含{len(image_urls)}张图片，识别失败）"

                        return ctx
                else:
                    logger.debug(f"[BiliBot] 动态详情API返回非0: code={d.get('code')} msg={d.get('message', '')}")
        except Exception as e:
            logger.debug(f"[BiliBot] 动态API获取失败: {e}")
        dynamic_mems = [m for m in self._memory if m.get("memory_type") == "dynamic"]
        if dynamic_mems:
            latest = dynamic_mems[-1]
            return f"【最近发布的动态】\n{self._clip_media_text(latest.get('text', ''), 1200)}"
        return ""

    async def _get_draw_context(self, doc_id):
        """通过相簿API获取图文动态内容（comment_type=11时oid是doc_id）"""
        # 方案1: 相簿详情API
        for api_url in [
            f"https://api.bilibili.com/x/dynamic/feed/draw/doc_detail?doc_id={doc_id}",
            f"https://api.vc.bilibili.com/link_draw/v1/doc/detail?doc_id={doc_id}",
        ]:
            try:
                d, _ = await self._http_get(api_url)
                if isinstance(d, dict) and d.get("code") == 0:
                    item = d.get("data", {}).get("item", {})
                    description = item.get("description", "")
                    pictures = item.get("pictures", [])
                    image_urls = [p.get("img_src", "") for p in pictures if p.get("img_src")]

                    user = d.get("data", {}).get("user", {})
                    author_name = user.get("name", user.get("head_url", ""))
                    author_mid = str(user.get("uid", user.get("mid", "")))
                    bot_mid = self.config.get("DEDE_USER_ID", "")
                    is_self = author_mid == bot_mid

                    label = "Bot自己发的" if is_self else f"{author_name}发的"
                    ctx = f"【当前动态（{label}）】\n内容：{self._clip_media_text(description, 1200) or '（无文字）'}"

                    if image_urls:
                        logger.info(f"[BiliBot] 🖼️ 图文动态含 {len(image_urls)} 张图片，识别中...")
                        image_desc = await self._recognize_images(image_urls[:4])
                        if image_desc:
                            ctx += f"\n图片内容：{self._clip_media_text(image_desc, 500)}"
                            mem_key = f"dynamic_img:{doc_id}"
                            has_mem = any(m.get("thread_id") == mem_key for m in self._memory)
                            if not has_mem:
                                now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
                                mem_text = f"[{now_str}] 动态图片记忆：{author_name}的动态「{description[:60]}」图片内容：{image_desc[:200]}"
                                await self._save_self_memory_record(
                                    mem_key, mem_text, memory_type="dynamic",
                                    extra={"dynamic_id": str(doc_id), "author_mid": author_mid},
                                )
                                logger.info(f"[BiliBot] 📸 存入动态图片记忆")
                        else:
                            ctx += f"\n（动态含{len(image_urls)}张图片，识别失败）"

                    logger.info(f"[BiliBot] ✅ 相簿API成功获取动态内容: doc_id={doc_id}")
                    return ctx
            except Exception as e:
                logger.debug(f"[BiliBot] 相簿API({api_url})获取失败: {e}")

        # 方案2: 从Bot自己的动态列表中查找匹配的dynamic_id
        try:
            bot_mid = self.config.get("DEDE_USER_ID", "")
            if bot_mid:
                d, _ = await self._http_get(
                    "https://api.bilibili.com/x/polymer/web-dynamic/v1/feed/space",
                    params={
                        "host_mid": bot_mid, "offset": "",
                        "timezone_offset": -480,
                        "features": "itemOpusStyle,listOnlyfans,opusBigCover,onlyfansVote",
                    },
                )
                if d.get("code") == 0:
                    for item in d.get("data", {}).get("items", []):
                        basic = item.get("basic", {})
                        # rid_str 对应 doc_id
                        if basic.get("rid_str") == str(doc_id) or basic.get("comment_id_str") == str(doc_id):
                            dynamic_id = item.get("id_str", "")
                            if dynamic_id:
                                logger.info(f"[BiliBot] 🔄 通过空间动态列表找到 dynamic_id={dynamic_id} (doc_id={doc_id})")
                                # 用 dynamic_id 调详情API
                                return await self._get_dynamic_context_by_id(dynamic_id)
        except Exception as e:
            logger.debug(f"[BiliBot] 空间动态列表查找失败: {e}")

        return ""

    async def _get_dynamic_context_by_id(self, dynamic_id):
        """用 dynamic_id 调动态详情API"""
        try:
            d, _ = await self._http_get("https://api.bilibili.com/x/polymer/web-dynamic/v1/detail", params={
                "id": dynamic_id, "timezone_offset": -480,
                "features": "itemOpusStyle,listOnlyfans,opusBigCover,onlyfansVote",
            })
            if not isinstance(d, dict):
                logger.debug(f"[BiliBot] 动态详情API返回非dict: {type(d)} (id={dynamic_id})")
                return ""
            if d.get("code") == 0:
                item = (d.get("data") or {}).get("item") or {}
                if not item:
                    logger.debug(f"[BiliBot] 动态详情API返回code=0但item为空 (id={dynamic_id})")
                    return ""
                modules = item.get("modules") or {}
                desc = (modules.get("module_dynamic") or {}).get("desc") or {}
                text = desc.get("text", "")
                author = modules.get("module_author") or {}
                author_name = author.get("name", "")
                pub_time = author.get("pub_time", "")
                bot_mid = self.config.get("DEDE_USER_ID", "")
                is_self = str(author.get("mid", "")) == bot_mid

                major = (modules.get("module_dynamic") or {}).get("major") or {}
                major_type = major.get("type", "")

                # opus格式（features=itemOpusStyle时）
                if major_type == "MAJOR_TYPE_OPUS" or "opus" in major:
                    opus = major.get("opus") or {}
                    # opus格式的文字在 summary.text 或 title
                    opus_summary = (opus.get("summary") or {}).get("text", "")
                    opus_title = opus.get("title", "")
                    if opus_summary:
                        text = opus_summary
                    elif opus_title:
                        text = opus_title
                    image_urls = [p.get("url", "") for p in (opus.get("pics") or []) if p.get("url")]
                # 传统draw格式
                elif "draw" in major:
                    draw = major.get("draw") or {}
                    image_urls = [img.get("src", "") for img in (draw.get("items") or []) if img.get("src")]
                else:
                    image_urls = []
                    if major:
                        logger.debug(f"[BiliBot] 未知major类型 (id={dynamic_id}): type={major_type} keys={list(major.keys())}")

                label = "Bot自己发的" if is_self else f"{author_name}发的"
                ctx = f"【当前动态（{label}）】\n内容：{self._clip_media_text(text, 1200) or '（无文字）'}"
                if pub_time:
                    ctx += f"\n发布时间：{pub_time}"

                if image_urls:
                    logger.info(f"[BiliBot] 🖼️ 动态含 {len(image_urls)} 张图片，识别中...")
                    image_desc = await self._recognize_images(image_urls[:4])
                    if image_desc:
                        ctx += f"\n图片内容：{self._clip_media_text(image_desc, 500)}"
                    else:
                        ctx += f"\n（动态含{len(image_urls)}张图片，识别失败）"

                logger.info(f"[BiliBot] ✅ 动态详情获取成功 (id={dynamic_id}): {text[:50] if text else '无文字'}")
                return ctx
            else:
                logger.debug(f"[BiliBot] 动态详情API返回非0 (id={dynamic_id}): code={d.get('code')} msg={d.get('message', '')} data_keys={list((d.get('data') or {}).keys())}")
        except Exception as e:
            logger.debug(f"[BiliBot] 动态详情API获取失败(id={dynamic_id}): {e}")
        return ""


