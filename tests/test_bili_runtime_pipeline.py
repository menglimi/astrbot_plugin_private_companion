"""看视频主链路的回归：互动拿得到 aid、依据不虚标、复看不再重跑模型。

这三条都只在**真实的 watch_video 入口**上才会暴露——单测直接调互动方法、
手工往详情里塞 oid，都会把缺陷遮住。
"""

from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import asyncio
import unittest
from unittest.mock import AsyncMock

from astrbot_host.native_extensions.bili.runtime import BiliRuntime
from companion_v2.bili.repository import BiliRecordRepository


BVID = "BV1xx411c7mD"


class WatchPipelineTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory(prefix="bili-pipeline-")
        self.addCleanup(self.temporary.cleanup)
        self.calls = {"joint": 0, "analyze": 0}
        self.runtime = BiliRuntime(
            None, {"enabled": True, "enable_visual": False}, self.temporary.name, None)
        self.runtime.records = lambda: BiliRecordRepository(Path(self.temporary.name))
        self.runtime.ensure_host = self._host
        self.runtime.record_role_activity = lambda *a, **k: None
        self.runtime.record_watch_memory = AsyncMock(return_value=False)
        self.runtime.publish_watch_receipt = lambda **k: True
        self.runtime.evaluate_video = AsyncMock(
            return_value={"score": None, "review": "", "mood": "",
                          "preference_signals": [], "search_keywords": []})
        self.interactions: list[dict] = []

        async def capture(**kwargs):
            self.interactions.append(kwargs)
            return {"status": "disabled"}

        self.runtime.interact_after_watch = capture

    def _host(self, *, subtitle: str = ""):
        async def resolve(_raw):
            return 42, ""

        async def info(_aid):
            return {"bvid": BVID, "title": "标题", "desc": "简介", "owner_name": "UP",
                    "owner_mid": 7, "tname": "科技", "duration": 60, "cid": 9, "pic": ""}

        async def joint(_analysis):
            self.calls["joint"] += 1
            return {"subtitle": subtitle, "extra": "", "free_signal": "",
                    "has_signal": bool(subtitle), "joint_hint": ""}

        async def analyze_text(_info, joint=None):
            self.calls["analyze"] += 1
            return "摘要"

        async def scratch(*_a, **_k):
            return ""

        return NS(_resolve_video_aid=resolve, _get_video_info=info,
                  _build_joint_context=joint, _analyze_video_text=analyze_text,
                  _analyze_video_with_vision=scratch, _get_system_prompt=scratch,
                  _analysis_has_subtitle_mismatch=lambda _note: False,
                  close_plugin_clients=None)

    async def watch(self, **host_kwargs):
        self.runtime.ensure_host = lambda: self._host(**host_kwargs)
        return await self.runtime.watch_video(BVID, source="proactive")

    async def test_interaction_receives_the_resolved_aid(self):
        await self.watch(subtitle="有字幕")
        self.assertEqual(len(self.interactions), 1)
        self.assertEqual(self.interactions[0]["info"]["oid"], 42)

    async def test_no_subtitle_is_not_reported_as_subtitle_evidence(self):
        result = await self.watch(subtitle="")
        self.assertEqual(result["basis"], "metadata")
        self.assertEqual(self.runtime.evaluate_video.await_args.kwargs["basis"], "metadata")

    async def test_subtitle_evidence_is_kept_when_it_exists(self):
        result = await self.watch(subtitle="这一段是真实字幕")
        self.assertEqual(result["basis"], "subtitles")

    async def test_rewatch_reuses_the_summary_instead_of_reanalysing(self):
        self.runtime.records().record(
            bvid=BVID, title="标题", author="UP", duration_seconds=60,
            local_day="2026-12-08", source="proactive", note="旧摘要",
            watched_at=datetime(2026, 12, 8, tzinfo=timezone.utc),
            evaluation={"score": 7.0}, analysis_basis="subtitles")
        self.calls = {"joint": 0, "analyze": 0}
        result = await self.watch(subtitle="有字幕")
        self.assertEqual(result["analysis"], "旧摘要")
        self.assertEqual(self.calls["analyze"], 0, "复看不该再跑一次总结模型")
        self.assertEqual(self.calls["joint"], 0, "复看不该再去抓字幕与热评")

    async def test_canonical_key_resolves_a_bare_aid_to_bvid(self):
        key = await self.runtime.canonical_video_key("42")
        self.assertEqual(key, BVID)
        self.runtime.note_comment(key, "说一句", 1)
        self.assertEqual(self.runtime.records().comments_on_video(BVID), 1)

    async def test_dynamic_text_keeps_master_text_but_folds_her_own(self):
        sent: list[str] = []

        async def post_text(text):
            sent.append(text)
            return True

        host = NS(_screen_write=lambda kind: True, last_write_refusal="",
                  _upload_dynamic_image=AsyncMock(return_value=None),
                  _post_dynamic_text=post_text,
                  _post_dynamic_with_image=AsyncMock(return_value=True),
                  _note_write_result=lambda *a, **k: None)
        self.runtime.ensure_host = lambda: host
        self.runtime.config.update({"enabled_write_actions": True,
                                    "auto_dynamic_daily_limit": 5})
        ok = await self.runtime.post_dynamic_text("第一行\n  第二行", human=True,
                                                  fingerprint="f")
        self.assertEqual(ok["status"], "posted")
        self.assertEqual(sent, ["第一行\n  第二行"])
        await self.runtime.post_dynamic_text("她 自己 写的", human=False, fingerprint="g")
        self.assertEqual(sent[-1], "她 自己 写的")

    async def test_image_fallback_is_not_recorded_as_a_picture_post(self):
        async def post_with_image(text, info, image_state=None):
            if isinstance(image_state, dict):
                image_state["sent"] = False
            return await post_text(text)

        async def post_text(text):
            return True

        host = NS(_screen_write=lambda kind: True, last_write_refusal="",
                  _upload_dynamic_image=AsyncMock(return_value={"img_src": "x"}),
                  _post_dynamic_text=post_text,
                  _post_dynamic_with_image=post_with_image,
                  _note_write_result=lambda *a, **k: None)
        self.runtime.ensure_host = lambda: host
        self.runtime.config["enabled_write_actions"] = True
        image = NS(content=b"png", mime_type="image/png")
        result = await self.runtime.post_dynamic_text("正文", human=True,
                                                      fingerprint="f", image=image)
        self.assertEqual(result["status"], "posted")
        self.assertFalse(result["with_image"])
        last = self.runtime.records().last_dynamic()
        self.assertEqual(last["image_count"], 0)

    async def test_write_master_switch_blocks_dynamic_even_when_automation_is_on(self):
        async def post_text(_text):
            return True

        host = NS(_screen_write=lambda kind: True, last_write_refusal="",
                  _upload_dynamic_image=AsyncMock(return_value=None),
                  _post_dynamic_text=post_text,
                  _post_dynamic_with_image=AsyncMock(return_value=True),
                  _note_write_result=lambda *a, **k: None)
        self.runtime.ensure_host = lambda: host
        self.runtime.config.update({"enabled_write_actions": False,
                                    "auto_dynamic_enabled": True})
        result = await self.runtime.post_dynamic_text("正文", fingerprint="f")
        self.assertEqual(result["status"], "write_disabled")
        self.assertIsNone(self.runtime.records().last_dynamic())


class VideoRefAndRiskCodeTests(unittest.IsolatedAsyncioTestCase):
    async def test_short_link_is_expanded_before_resolving(self):
        from unittest.mock import patch

        runtime = BiliRuntime(None, {"enabled": True}, "unused", None)
        seen: list[str] = []

        async def resolve(raw):
            seen.append(raw)
            return 42, ""

        runtime.ensure_host = lambda: NS(_resolve_video_aid=resolve)
        with patch("companion_v2.bili.shortlink.expand_short_link",
                   new=AsyncMock(return_value=BVID)):
            aid, _ = await runtime.resolve_video_ref("https://b23.tv/abcd")
        self.assertEqual(aid, 42)
        self.assertEqual(seen, [BVID], "短链要先展开成视频号再解析")

    async def test_risk_code_from_the_client_trips_the_write_guard(self):
        from astrbot_host.native_extensions.bili.source.core.cookie_keeper import WriteGuard

        runtime = BiliRuntime(None, {"enabled": True, "enabled_write_actions": True},
                              "unused", None)
        guard = WriteGuard()

        async def coin(_aid, num=1, error_sink=None):
            error_sink.update({"code": -412, "message": "被风控", "hint": "被风控"})
            return False

        host = NS(_screen_write=lambda kind: True, last_write_refusal="",
                  write_guard=guard,
                  _note_write_result=lambda kind, code, sink=None: (
                      guard.trip() if code in (-352, -412, -403, -509)
                      else guard.record(kind) if code == 0 else None),
                  _coin_video=coin)
        refused: list[dict] = []
        ok = await runtime._interact_once(host, "coin", 42, {"owner_mid": 7}, refused)
        self.assertFalse(ok)
        self.assertGreater(guard.cooling_remaining(), 0,
                           "-412 必须让写闸门进入冷却，而不是被折成普通失败")
        self.assertEqual(refused[0]["action"], "coin")


class PrivateBackoffTests(unittest.IsolatedAsyncioTestCase):
    def test_backoff_survives_a_new_message_service_instance(self):
        from astrbot_host.native_extensions.bili.private_service import PrivateMessages

        runtime = NS(enabled=lambda: True,
                     config={"enabled": True, "enabled_write_actions": True,
                             "private_messages_enabled": True,
                             "private_messages_backoff_minutes": 30},
                     _private_cooldown_until=0.0)
        first = PrivateMessages(runtime)
        first._enter_backoff("bili_error_n509")
        self.assertGreater(runtime._private_cooldown_until, 0)
        second = PrivateMessages(runtime)
        self.assertTrue(second.cooling_down(), "下一轮必须仍然处于退避期")


class PrivateWriteDisabledTests(unittest.IsolatedAsyncioTestCase):
    async def test_run_once_refuses_to_send_when_the_master_switch_is_off(self):
        from astrbot_host.native_extensions.bili.private_service import PrivateMessages

        called: list[int] = []

        async def send(talker, text):
            called.append(talker)
            return True

        runtime = NS(enabled=lambda: True,
                     config={"enabled": True, "enabled_write_actions": False,
                             "private_messages_enabled": True},
                     _private_cooldown_until=0.0)
        service = PrivateMessages(runtime)
        service.send = send
        result = await service.run_once()
        self.assertEqual(result["status"], "write_disabled")
        self.assertEqual(called, [])
