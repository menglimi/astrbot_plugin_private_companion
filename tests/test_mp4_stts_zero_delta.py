"""Regression tests for MP4 stts zero-delta entries and container error classification (#1590)."""

from __future__ import annotations

import struct
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from astrbot_host.video.cache import CompressCache
from astrbot_host.video.compressor import compress_video
from astrbot_host.video.container import inspect_container, probe_mp4_fast_path_info
from astrbot_host.video.core_understanding import summarize_original_video
from astrbot_host.video.fusion import (
    VideoAnalysisOutcome,
    VideoFusionService,
    _format_container_validation_error,
)
from companion_v2.execution.models import TaskError


def _box(kind: bytes, payload: bytes) -> bytes:
    return struct.pack(">I4s", 8 + len(payload), kind) + payload


def _build_mp4(
    *,
    width: int = 1280,
    height: int = 720,
    timescale: int = 90000,
    mdhd_duration: int | None = None,
    mdhd_version: int = 0,
    mvhd_timescale: int = 1000,
    mvhd_duration: int | None = 2467,
    stts_entries: list[tuple[int, int]] | None = None,
    codec: bytes = b"avc1",
    sample_size: int = 32,
    data_ref_index: int = 1,
    include_tkhd: bool = True,
    include_ctts: bool = False,
    include_audio_track: bool = False,
    corrupt_stsz_samples: int | None = None,
) -> bytes:
    """Build a minimal real binary ISO BMFF MP4 container for deterministic unit tests."""
    entries = stts_entries if stts_entries is not None else [(74, 3000), (1, 0)]
    total_samples = sum(n for n, _ in entries)
    total_ticks = sum(n * d for n, d in entries)
    declared_mdhd_dur = total_ticks if mdhd_duration is None else mdhd_duration

    ftyp = _box(b"ftyp", b"isom\x00\x00\x02\x00isomiso2avc1mp41")

    mvhd = b""
    if mvhd_duration is not None:
        mvhd_payload = (
            struct.pack(">B3sIIII", 0, b"\0\0\0", 0, 0, mvhd_timescale, mvhd_duration)
            + struct.pack(">IH10s", 0x00010000, 0x0100, b"\0" * 10)
            + struct.pack(">9I", 0x00010000, 0, 0, 0, 0x00010000, 0, 0, 0, 0x40000000)
            + b"\0" * 24
            + struct.pack(">I", 3 if include_audio_track else 2)
        )
        mvhd = _box(b"mvhd", mvhd_payload)

    tkhd = b""
    if include_tkhd:
        tkhd_dur = mvhd_duration if mvhd_duration is not None else 2467
        tkhd_payload = (
            struct.pack(">B3sIIIII8sHHHH", 0, b"\0\0\3", 0, 0, 1, 0, tkhd_dur, b"\0" * 8, 0, 0, 0, 0)
            + struct.pack(">9I", 0x00010000, 0, 0, 0, 0x00010000, 0, 0, 0, 0x40000000)
            + struct.pack(">II", width << 16, height << 16)
        )
        tkhd = _box(b"tkhd", tkhd_payload)

    if mdhd_version == 1:
        mdhd_payload = struct.pack(">B3sQQIQHH", 1, b"\0\0\0", 0, 0, timescale, declared_mdhd_dur, 0, 0)
    else:
        mdhd_payload = struct.pack(">B3sIIIIHH", 0, b"\0\0\0", 0, 0, timescale, declared_mdhd_dur, 0, 0)
    mdhd = _box(b"mdhd", mdhd_payload)

    hdlr = _box(b"hdlr", b"\0\0\0\0\0\0\0\0vide" + b"\0" * 12)
    url_box = _box(b"url ", b"\0\0\0\1")
    dref = _box(b"dref", b"\0\0\0\0" + struct.pack(">I", 1) + url_box)
    dinf = _box(b"dinf", dref)

    entry_payload = (
        b"\0" * 6
        + struct.pack(">H", data_ref_index)
        + b"\0" * 16
        + struct.pack(">HH", width, height)
        + b"\0" * 50
    )
    stsd = _box(b"stsd", b"\0\0\0\0" + struct.pack(">I", 1) + _box(codec, entry_payload))

    stts_rows = b"".join(struct.pack(">II", n, d) for n, d in entries)
    stts = _box(b"stts", b"\0\0\0\0" + struct.pack(">I", len(entries)) + stts_rows)

    ctts = b""
    if include_ctts and total_samples > 0:
        ctts = _box(b"ctts", b"\0\0\0\0" + struct.pack(">III", 1, total_samples, 0))

    stsz_count = total_samples if corrupt_stsz_samples is None else corrupt_stsz_samples
    stsz = _box(b"stsz", b"\0\0\0\0" + struct.pack(">II", sample_size, stsz_count))
    stsc = _box(b"stsc", b"\0\0\0\0" + struct.pack(">IIII", 1, 1, max(1, total_samples), 1))

    audio_trak = b""
    if include_audio_track:
        a_mdhd = _box(b"mdhd", struct.pack(">B3sIIIIHH", 0, b"\0\0\0", 0, 0, 48000, 120000, 0, 0))
        a_hdlr = _box(b"hdlr", b"\0\0\0\0\0\0\0\0soun" + b"\0" * 12)
        a_stbl = _box(
            b"stbl",
            _box(b"stsd", b"\0\0\0\0" + struct.pack(">I", 1) + _box(b"mp4a", b"\0" * 28)),
        )
        audio_trak = _box(b"trak", _box(b"mdia", a_mdhd + a_hdlr + _box(b"minf", dinf + a_stbl)))

    def _assemble_moov(mdat_offset: int) -> bytes:
        stco = _box(b"stco", b"\0\0\0\0" + struct.pack(">II", 1, mdat_offset))
        stbl = _box(b"stbl", stsd + stts + ctts + stsz + stco + stsc)
        vide_trak = _box(b"trak", tkhd + _box(b"mdia", mdhd + hdlr + _box(b"minf", dinf + stbl)))
        return _box(b"moov", mvhd + vide_trak + audio_trak)

    moov_tmp = _assemble_moov(0)
    mdat_data_offset = len(ftyp) + len(moov_tmp) + 8
    moov = _assemble_moov(mdat_data_offset)
    mdat = _box(b"mdat", b"\xaa" * max(sample_size, total_samples * sample_size))
    return ftyp + moov + mdat


class Mp4SttsZeroDeltaTests(unittest.IsolatedAsyncioTestCase):
    async def test_issue_1590_verbatim_trailing_zero_delta_mp4_passes_container_and_fusion(self):
        # Exact box layout from issue #1590:
        # mvhd: v0, 1000/2467; tkhd: 1280x720; mdhd: v0, 90000/222000;
        # stsd: avc1; stts: [(74, 3000), (1, 0)]; AAC audio track.
        mp4 = _build_mp4(
            width=1280,
            height=720,
            timescale=90000,
            mdhd_duration=222000,
            mvhd_timescale=1000,
            mvhd_duration=2467,
            stts_entries=[(74, 3000), (1, 0)],
            codec=b"avc1",
            include_audio_track=True,
        )

        # Both local decode budget and native/remote container validation must accept it.
        movie_local = inspect_container(mp4)
        self.assertEqual(movie_local.width, 1280)
        self.assertEqual(movie_local.height, 720)
        self.assertEqual(movie_local.frame_count, 75)
        self.assertEqual(movie_local.duration_ms, 2467)
        self.assertEqual(movie_local.audio_tracks, 1)

        movie_native = inspect_container(mp4, max_duration_ms=120_000, enforce_decode_budget=False)
        self.assertEqual(movie_native, movie_local)

        probe = probe_mp4_fast_path_info(mp4)
        self.assertTrue(probe.has_moov)
        self.assertTrue(probe.has_video_stts)
        self.assertFalse(probe.fragmented)
        self.assertEqual(probe.video_fourcc, b"avc1")
        self.assertAlmostEqual(probe.duration_s, 222000 / 90000, places=5)

        # Compressor takes zero-subprocess fast-path.
        with patch(
            "astrbot_host.video.compressor._run_subprocess",
            side_effect=AssertionError("fast-path must not spawn subprocess"),
        ):
            prepared = compress_video(mp4, suffix=".mp4", target_bytes=10 * 1024 * 1024, max_duration_s=120.0)
        self.assertFalse(prepared.compressed)
        self.assertEqual(prepared.content, mp4)

        # Full VideoFusionService + summarize_original_video enters route instead of rejecting.
        route_calls = []

        async def fake_relay(_provider, model, content, **_kwargs):
            route_calls.append((model, len(content)))
            return "画面中有人起跳完成了一记空中接力扣篮。"

        provider = NS(
            provider_config={"id": "qwen-omni", "type": "openai_chat_completion", "modalities": ["text", "image"]},
            get_model=lambda: "qwen/qwen3.8-omni-flash",
        )
        with TemporaryDirectory(prefix="v2-1590-") as tmp:
            fusion = VideoFusionService(compress_cache=CompressCache(tmp, max_bytes=4 * 1024 * 1024))
            self.addCleanup(fusion.close)
            with (
                patch("astrbot_host.video.compressor._run_subprocess", side_effect=AssertionError("no subprocess")),
                patch("astrbot_host.video.core_understanding.relay_video_with_openai_compat", side_effect=fake_relay),
            ):
                outcome = await fusion.analyze_video(
                    mp4,
                    suffix=".mp4",
                    routes=((provider, "qwen/qwen3.8-omni-flash"),),
                    settings={"video_understanding_max_duration_seconds": 120, "video_understanding_target_mb": 10},
                    question="这个空接怎么样",
                    summarize_fn=summarize_original_video,
                )
        self.assertEqual(outcome.status, "summary")
        self.assertIn("空中接力", outcome.text)
        self.assertEqual(len(route_calls), 1)

    def test_interior_leading_multiple_zero_deltas_and_mdhd_v1_ctts_are_accepted(self):
        cases = (
            ("interior", [(30, 3000), (1, 0), (44, 3000)], 75, 2467, 0, False),
            ("leading", [(1, 0), (74, 3000)], 75, 2467, 0, False),
            ("multiple", [(30, 3000), (1, 0), (42, 3000), (2, 0)], 75, 2400, 0, False),
            ("mdhd_v1_with_ctts", [(74, 3000), (1, 0)], 75, 2467, 1, True),
        )
        for label, entries, exp_frames, exp_ms, mdhd_ver, with_ctts in cases:
            with self.subTest(case=label):
                mp4 = _build_mp4(
                    timescale=90000,
                    stts_entries=entries,
                    mdhd_version=mdhd_ver,
                    include_ctts=with_ctts,
                )
                movie = inspect_container(mp4)
                self.assertEqual(movie.frame_count, exp_frames)
                self.assertEqual(movie.duration_ms, exp_ms)
                probe = probe_mp4_fast_path_info(mp4)
                self.assertTrue(probe.has_video_stts)
                self.assertIsNotNone(probe.duration_s)

    def test_all_zero_stts_and_zero_sample_count_rejected_as_invalid_not_too_long(self):
        for label, entries in (
            ("all_zero_single", [(10, 0)]),
            ("all_zero_multi", [(5, 0), (5, 0)]),
            ("zero_count_entry", [(74, 3000), (0, 0)]),
        ):
            with self.subTest(case=label):
                mp4 = _build_mp4(timescale=90000, stts_entries=entries)
                with self.assertRaises(TaskError) as caught:
                    inspect_container(mp4, max_duration_ms=120_000, enforce_decode_budget=False)
                self.assertEqual(caught.exception.code, "host_video_invalid")
                formatted = _format_container_validation_error(caught.exception, max_duration_s=120.0)
                self.assertIn("容器结构异常", formatted)
                self.assertNotIn("时长", formatted)
                self.assertNotIn("太长", formatted)
                self.assertNotIn("超过上限", formatted)

                probe = probe_mp4_fast_path_info(mp4)
                self.assertFalse(probe.has_video_stts)
                self.assertIsNone(probe.duration_s)

    async def test_truly_over_duration_mp4_still_rejected_as_too_long(self):
        for label, entries in (
            ("plain_150s", [(4500, 3000)]),
            ("trailing_zero_150s", [(4500, 3000), (1, 0)]),
        ):
            with self.subTest(case=label):
                mp4 = _build_mp4(
                    width=640,
                    height=360,
                    timescale=90000,
                    mvhd_duration=150000,
                    stts_entries=entries,
                    sample_size=16,
                )
                with self.assertRaises(TaskError) as caught:
                    inspect_container(mp4, max_duration_ms=120_000, enforce_decode_budget=False)
                self.assertEqual(caught.exception.code, "host_video_limit")
                formatted = _format_container_validation_error(caught.exception, max_duration_s=120.0)
                self.assertIn("视频时长超过上限（120 秒）", formatted)

        provider = NS(
            provider_config={"id": "qwen-omni", "type": "openai_chat_completion", "modalities": ["text", "image"]},
            get_model=lambda: "qwen/qwen3.8-omni-flash",
        )
        mp4_150s = _build_mp4(
            width=640,
            height=360,
            timescale=90000,
            mvhd_duration=150000,
            stts_entries=[(4500, 3000), (1, 0)],
            sample_size=16,
        )
        with TemporaryDirectory(prefix="v2-1590-long-") as tmp:
            fusion = VideoFusionService(compress_cache=CompressCache(tmp, max_bytes=4 * 1024 * 1024))
            self.addCleanup(fusion.close)
            outcome = await fusion.analyze_video(
                mp4_150s,
                suffix=".mp4",
                routes=((provider, "qwen/qwen3.8-omni-flash"),),
                settings={"video_understanding_max_duration_seconds": 120, "video_understanding_target_mb": 10},
                summarize_fn=summarize_original_video,
            )
        self.assertEqual(outcome.status, "rejected")
        self.assertEqual(outcome.error_code, "host_video_limit")
        self.assertIn("超过上限", outcome.error_reason)

    async def test_corrupt_and_non_duration_limit_errors_never_report_as_too_long(self):
        # 1) Invalid stsd data_reference_index -> host_video_invalid (not host_video_limit)
        bad_ref = _build_mp4(data_ref_index=0)
        with self.assertRaises(TaskError) as ref_err:
            inspect_container(bad_ref)
        self.assertEqual(ref_err.exception.code, "host_video_invalid")
        self.assertNotIn("时长", _format_container_validation_error(ref_err.exception, max_duration_s=120.0))

        # 2) Zero dimensions -> host_video_invalid (not host_video_limit)
        zero_dim = _build_mp4(width=0, height=720)
        with self.assertRaises(TaskError) as dim_err:
            inspect_container(zero_dim)
        self.assertEqual(dim_err.exception.code, "host_video_invalid")
        self.assertNotIn("时长", _format_container_validation_error(dim_err.exception, max_duration_s=120.0))

        # 3) Over-4096 resolution -> host_video_limit with resolution wording (never duration)
        huge_dim = _build_mp4(width=5120, height=2880)
        with self.assertRaises(TaskError) as res_err:
            inspect_container(huge_dim, max_duration_ms=120_000, enforce_decode_budget=False)
        self.assertEqual(res_err.exception.code, "host_video_limit")
        res_msg = _format_container_validation_error(res_err.exception, max_duration_s=120.0)
        self.assertIn("分辨率", res_msg)
        self.assertNotIn("时长", res_msg)

        # 4) Frame count cap exceeded (65s @ 60fps = 3900 > 3600) -> frame budget wording (never duration)
        many_frames = _build_mp4(width=640, height=360, timescale=60000, stts_entries=[(3900, 1000)], sample_size=16)
        with self.assertRaises(TaskError) as frame_err:
            inspect_container(many_frames)
        self.assertEqual(frame_err.exception.code, "host_video_limit")
        frame_msg = _format_container_validation_error(frame_err.exception, max_duration_s=120.0)
        self.assertIn("帧数", frame_msg)
        self.assertNotIn("时长", frame_msg)

        # 5) Corrupt stsz sample mismatch through VideoFusionService -> rejected as host_video_invalid, never too long
        corrupt_stsz = _build_mp4(stts_entries=[(74, 3000), (1, 0)], corrupt_stsz_samples=74)
        provider = NS(
            provider_config={"id": "qwen-omni", "type": "openai_chat_completion", "modalities": ["text", "image"]},
            get_model=lambda: "qwen/qwen3.8-omni-flash",
        )
        with TemporaryDirectory(prefix="v2-1590-corrupt-") as tmp:
            fusion = VideoFusionService(compress_cache=CompressCache(tmp, max_bytes=4 * 1024 * 1024))
            self.addCleanup(fusion.close)
            with patch(
                "astrbot_host.video.core_understanding.relay_video_with_openai_compat",
                side_effect=AssertionError("corrupt mp4 must not reach relay"),
            ):
                outcome = await fusion.analyze_video(
                    corrupt_stsz,
                    suffix=".mp4",
                    routes=((provider, "qwen/qwen3.8-omni-flash"),),
                    settings={"video_understanding_max_duration_seconds": 120, "video_understanding_target_mb": 10},
                    summarize_fn=summarize_original_video,
                )
        self.assertEqual(outcome.status, "rejected")
        self.assertEqual(outcome.error_code, "host_video_invalid")
        self.assertIn("容器结构异常", outcome.error_reason)
        self.assertNotIn("时长", outcome.error_reason)
        self.assertNotIn("超过上限", outcome.error_reason)

    async def test_main_placeholder_distinguishes_corrupt_container_from_config_limit(self):
        try:
            from astrbot.core.agent.message import TextPart
            from companion_v2.conversation.media.understanding import DEFAULTS
            from companion_v2.foundation.refs import ScopeKind, ScopeRef
            from tests.test_main_no_reply import ENTRY
        except ImportError:
            self.skipTest("astrbot host runtime not importable in standalone mode")

        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        scope = ScopeRef("inst", "qq-main", ScopeKind.GROUP, "300", "bot-a", "100", "conv-g", "300")
        context = NS(scope=scope, role_binding=NS(role=NS(subject_id="role-a")))
        values = {
            **DEFAULTS,
            "video_understanding_enabled": True,
            "video_understanding_group_enabled": True,
        }
        plugin.staging = NS(
            now=lambda: None,
            context=None,
            session=NS(application=NS(reply_settings=NS(capture=lambda _c, _a: {"settings": values}))),
        )
        pkg = f"{ENTRY.__package__}." if ENTRY.__package__ else ""

        # Corrupt container rejected with host_video_invalid -> placeholder must NOT say 超出配置限制 / 时长
        corrupt_part = TextPart(text="[Video Attachment: name broken.mp4, path C:\\host\\temp\\broken.mp4]")
        req_corrupt = NS(extra_user_content_parts=[corrupt_part])
        corrupt_ph = NS(part=corrupt_part, name="broken.mp4")
        fake_fusion_corrupt = NS(
            analyze_video=lambda *_a, **_kw: _async_return(
                VideoAnalysisOutcome(
                    status="rejected",
                    error_reason="视频容器结构异常或损坏，无法完成校验。",
                    error_code="host_video_invalid",
                )
            )
        )
        with (
            patch.object(plugin, "_video_fusion", return_value=fake_fusion_corrupt),
            patch(f"{pkg}astrbot_host.video.core_understanding.select_native_video_routes", return_value=()),
        ):
            await plugin._attach_core_reply_video_material(
                None,
                {"event_ref": "ev-corrupt"},
                req_corrupt,
                [(0, b"bad", ".mp4", corrupt_ph)],
                None,
                context,
                values,
            )
        self.assertIn("容器校验未通过", corrupt_part.text)
        self.assertNotIn("超出配置限制", corrupt_part.text)
        self.assertNotIn("时长", corrupt_part.text)

        # Over-duration video rejected with host_video_limit -> placeholder still says 超出配置限制
        long_part = TextPart(text="[Video Attachment: name long.mp4, path C:\\host\\temp\\long.mp4]")
        req_long = NS(extra_user_content_parts=[long_part])
        long_ph = NS(part=long_part, name="long.mp4")
        fake_fusion_long = NS(
            analyze_video=lambda *_a, **_kw: _async_return(
                VideoAnalysisOutcome(
                    status="rejected",
                    error_reason="视频时长超过上限（120 秒）。",
                    error_code="host_video_limit",
                )
            )
        )
        with (
            patch.object(plugin, "_video_fusion", return_value=fake_fusion_long),
            patch(f"{pkg}astrbot_host.video.core_understanding.select_native_video_routes", return_value=()),
        ):
            await plugin._attach_core_reply_video_material(
                None,
                {"event_ref": "ev-long"},
                req_long,
                [(0, b"long", ".mp4", long_ph)],
                None,
                context,
                values,
            )
        self.assertIn("超出配置限制", long_part.text)
        self.assertIn("视频时长超过上限", long_part.text)


async def _async_return(value):
    return value


if __name__ == "__main__":
    unittest.main()
