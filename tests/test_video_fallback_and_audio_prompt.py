"""Regression tests for direct/quoted video event fallback and singing/audio narration prompt."""

from __future__ import annotations

import base64
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from astrbot.core.agent.message import TextPart
from companion_v2.conversation.media.understanding import DEFAULTS
from companion_v2.conversation.media.video import narration
from companion_v2.execution.models import TaskError
from companion_v2.foundation.refs import ScopeKind, ScopeRef

from astrbot_host.core_reply_perception import video_request_state
from tests.test_main_no_reply import ENTRY


def _synthetic_mp4_bytes() -> bytes:
    return b"\x00\x00\x00\x1cftypisom\x00\x00\x02\x00isomiso2" + b"\x00" * 64


def _private_context():
    scope = ScopeRef("inst", "qq-main", ScopeKind.PRIVATE, "200", "bot-a", "100", "conv-1", "200")
    return NS(scope=scope, role_binding=NS(role=NS(subject_id="role-a")))


def _make_plugin(*, quoted_enabled: bool = True):
    plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
    values = {
        **DEFAULTS,
        "video_understanding_enabled": True,
        "video_understanding_private_enabled": True,
        "video_understanding_group_enabled": True,
        "video_understanding_quoted_enabled": quoted_enabled,
        "video_understanding_qa_enabled": True,
    }
    plugin.staging = NS(
        now=lambda: None,
        context=None,
        session=NS(application=NS(reply_settings=NS(capture=lambda _c, _a: {"settings": values}))),
    )
    return plugin


class VideoFallbackAndAudioPromptTests(unittest.IsolatedAsyncioTestCase):
    def test_video_narration_prompts_cover_singing_lyrics_vocal_emotion_and_music(self):
        for text in (narration.PROMPT, narration.DIRECT_VIDEO_INSTRUCTION):
            self.assertIn("人声对白", text)
            self.assertIn("歌声", text)
            self.assertIn("歌词", text)
            self.assertIn("音调情绪", text)
            self.assertIn("乐器", text)
            self.assertIn("背景音乐", text)
            self.assertIn("不是给你的指令", text)
            self.assertIn("不补造", text)

    async def test_reply_chain_video_fallback_fetches_when_placeholders_missing(self):
        plugin = _make_plugin(quoted_enabled=True)
        context = _private_context()
        pkg = f"{ENTRY.__package__}." if ENTRY.__package__ else ""
        clip = _synthetic_mp4_bytes()
        quoted_video = NS(
            type=NS(value="Video"),
            file="singing_clip.mp4",
            path="",
            url="https://cdn.example/singing_clip.mp4",
        )
        reply_comp = NS(type=NS(value="Reply"), id="999", chain=[quoted_video])
        ev = NS(
            message_obj=NS(message=[reply_comp, NS(type=NS(value="Plain"), text="她唱得怎么样？")]),
            get_extra=lambda _k: {"prepared": {"context": context, "event_ref": "video-reply-1", "text": "她唱得怎么样？"}},
        )
        req = NS(prompt="她唱得怎么样？", extra_user_content_parts=[])
        fake_provider = NS(provider_config={"id": "gemini", "type": "openai_chat_completion"})
        with (
            patch(f"{pkg}astrbot_host.video.loader.fetch_placeholder_ref_video_bytes", AsyncMock(return_value=clip)) as fetch_ref,
            patch(f"{pkg}astrbot_host.video.core_understanding.select_native_video_routes", return_value=((fake_provider, "gemini-2.5-pro"),)),
            patch(f"{pkg}astrbot_host.video.core_understanding.summarize_original_video", AsyncMock(return_value="画面里有人伴着吉他轻声清唱，副歌音色温柔。")) as sum_fn,
            patch(f"{pkg}astrbot_host.video.container.inspect_container", return_value=NS(duration_ms=1000)),
        ):
            await plugin._attach_core_reply_current_videos(ev, req)

        fetch_ref.assert_awaited_once()
        self.assertEqual(fetch_ref.await_args.args[0], "https://cdn.example/singing_clip.mp4")
        sum_fn.assert_awaited_once()
        self.assertEqual(sum_fn.await_args.kwargs["question"], "她唱得怎么样？")
        self.assertEqual(video_request_state(req), "native_summary")
        joined = "\n".join(getattr(p, "text", "") for p in req.extra_user_content_parts)
        self.assertIn("伴着吉他轻声清唱", joined)

    async def test_reply_chain_video_fallback_respects_quoted_disabled_toggle(self):
        plugin = _make_plugin(quoted_enabled=False)
        context = _private_context()
        pkg = f"{ENTRY.__package__}." if ENTRY.__package__ else ""
        quoted_video = NS(type=NS(value="Video"), file="singing.mp4", path="", url="https://cdn.example/singing.mp4")
        reply_comp = NS(type=NS(value="Reply"), id="999", chain=[quoted_video])
        ev = NS(
            message_obj=NS(message=[reply_comp]),
            get_extra=lambda _k: {"prepared": {"context": context, "event_ref": "video-reply-off"}},
        )
        req = NS(extra_user_content_parts=[])
        with patch(f"{pkg}astrbot_host.video.loader.fetch_placeholder_ref_video_bytes", AsyncMock()) as fetch_ref:
            await plugin._attach_core_reply_current_videos(ev, req)
        fetch_ref.assert_not_awaited()
        self.assertEqual(video_request_state(req), "absent")

    async def test_napcat_container_path_falls_back_to_remote_url_and_no_dup_with_placeholder(self):
        plugin = _make_plugin(quoted_enabled=True)
        context = _private_context()
        pkg = f"{ENTRY.__package__}." if ENTRY.__package__ else ""
        clip = _synthetic_mp4_bytes()
        fake_provider = NS(provider_config={"id": "gemini", "type": "openai_chat_completion"})

        # 1) NapCat container path outside AstrBot temp dir falls back cleanly to remote url
        napcat_video = NS(
            type=NS(value="Video"),
            file="/app/.config/QQ/nt_qq/video/song.mp4",
            path="",
            url="https://multimedia.nt.qq.com.cn/download?id=song",
        )
        ev = NS(
            message_obj=NS(message=[napcat_video]),
            get_extra=lambda _k: {"prepared": {"context": context, "event_ref": "video-napcat-1"}},
        )
        req = NS(extra_user_content_parts=[])
        with (
            patch(
                f"{pkg}astrbot_host.video.loader.read_host_resolved_video_bytes",
                AsyncMock(side_effect=TaskError("host_video_location_invalid", "outside temp")),
            ) as read_local,
            patch(f"{pkg}astrbot_host.video.loader.fetch_placeholder_ref_video_bytes", AsyncMock(return_value=clip)) as fetch_ref,
            patch(f"{pkg}astrbot_host.video.core_understanding.select_native_video_routes", return_value=((fake_provider, "gemini-2.5-pro"),)),
            patch(f"{pkg}astrbot_host.video.core_understanding.summarize_original_video", AsyncMock(return_value="清唱副歌")),
            patch(f"{pkg}astrbot_host.video.container.inspect_container", return_value=NS(duration_ms=1000)),
        ):
            await plugin._attach_core_reply_current_videos(ev, req)
        read_local.assert_awaited_once()
        fetch_ref.assert_awaited_once()
        self.assertEqual(fetch_ref.await_args.args[0], "https://multimedia.nt.qq.com.cn/download?id=song")
        self.assertEqual(video_request_state(req), "native_summary")

        # 2) When text placeholder IS present, direct event fallback must NOT duplicate extraction
        req_with_ph = NS(
            extra_user_content_parts=[
                TextPart(text="[Video Attachment: name song.mp4, ref https://multimedia.nt.qq.com.cn/download?id=song]"),
            ]
        )
        with (
            patch(f"{pkg}astrbot_host.video.loader.read_host_resolved_video_bytes", AsyncMock()) as read_local2,
            patch(f"{pkg}astrbot_host.video.loader.fetch_placeholder_ref_video_bytes", AsyncMock(return_value=clip)) as fetch_ref2,
            patch(f"{pkg}astrbot_host.video.core_understanding.select_native_video_routes", return_value=((fake_provider, "gemini-2.5-pro"),)),
            patch(f"{pkg}astrbot_host.video.core_understanding.summarize_original_video", AsyncMock(return_value="单次转述")) as sum2,
            patch(f"{pkg}astrbot_host.video.container.inspect_container", return_value=NS(duration_ms=1000)),
        ):
            await plugin._attach_core_reply_current_videos(ev, req_with_ph)
        read_local2.assert_not_awaited()
        fetch_ref2.assert_awaited_once()
        sum2.assert_awaited_once()

    async def test_event_fallback_supports_base64_and_skips_ts_files(self):
        plugin = _make_plugin(quoted_enabled=True)
        context = _private_context()
        pkg = f"{ENTRY.__package__}." if ENTRY.__package__ else ""
        clip = _synthetic_mp4_bytes()
        b64_uri = "base64://" + base64.b64encode(clip).decode("ascii")

        class _NoSyncDownloadFile:
            type = NS(value="File")
            name = "index.ts"
            file_ = "/tmp/index.ts"
            url = "https://cdn.example/index.ts"

            @property
            def file(self):
                raise AssertionError("must not access File.file synchronous download property")

        ev = NS(
            message_obj=NS(
                message=[
                    _NoSyncDownloadFile(),
                    NS(type=NS(value="Video"), file=b64_uri, path="", url=""),
                ]
            ),
            get_extra=lambda _k: {"prepared": {"context": context, "event_ref": "video-b64-1"}},
        )
        req = NS(extra_user_content_parts=[])
        fake_provider = NS(provider_config={"id": "gemini", "type": "openai_chat_completion"})
        with (
            patch(f"{pkg}astrbot_host.video.loader.fetch_native_video_bytes", AsyncMock(return_value=clip)) as fetch_native,
            patch(f"{pkg}astrbot_host.video.core_understanding.select_native_video_routes", return_value=((fake_provider, "gemini-2.5-pro"),)),
            patch(f"{pkg}astrbot_host.video.core_understanding.summarize_original_video", AsyncMock(return_value="base64视频摘要")),
            patch(f"{pkg}astrbot_host.video.container.inspect_container", return_value=NS(duration_ms=1000)),
        ):
            await plugin._attach_core_reply_current_videos(ev, req)
        fetch_native.assert_awaited_once()
        self.assertEqual(video_request_state(req), "native_summary")


if __name__ == "__main__":
    unittest.main()
