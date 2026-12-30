"""MP4 trailing zero-padding contract, structured subcodes, and prompt/danmaku cleanup tests."""

from __future__ import annotations

import pathlib
from types import SimpleNamespace
import unittest

import tests.astrbot_data_root  # noqa: F401
from astrbot_host.core_reply_image_prompt import (
    _has_explicit_scene_override,
    detect_face_mismatch_feedback,
    face_mismatch_turn_hint,
)
from astrbot_host.video.container import (
    inspect_container,
    probe_mp4_fast_path_info,
)
from astrbot_host.video.fusion import (
    CONTAINER_VALIDATION_ERROR_CODES,
    _format_container_validation_error,
)
from companion_v2.conversation.voice_reply import VoiceReplyPolicy, eligible, requested_voice_language
from companion_v2.execution.models import TaskError
from tests.test_mp4_stts_zero_delta import _build_mp4


REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]


class Mp4ContractUnificationTests(unittest.TestCase):
    def test_trailing_zero_padding_accepted_by_both_fast_probe_and_inspect_container(self):
        valid_mp4 = _build_mp4(stts_entries=[(30, 3000)], timescale=90000)
        padded_mp4 = valid_mp4 + (b"\x00" * 64)
        short_padded_mp4 = valid_mp4 + (b"\x00" * 3)

        for payload in (padded_mp4, short_padded_mp4):
            probe = probe_mp4_fast_path_info(payload)
            self.assertTrue(probe.has_moov)
            self.assertTrue(probe.has_video_stts)
            self.assertIsNotNone(probe.duration_s)
            movie = inspect_container(payload, max_duration_ms=120_000, enforce_decode_budget=False)
            self.assertEqual(movie.frame_count, 30)
            self.assertGreater(movie.duration_ms, 0)

    def test_non_zero_trailing_garbage_rejected_consistently_by_both_fast_and_slow_paths(self):
        valid_mp4 = _build_mp4(stts_entries=[(30, 3000)], timescale=90000)
        corrupt_mp4 = valid_mp4 + b"\x00\x00\x01\x02garbage"
        probe = probe_mp4_fast_path_info(corrupt_mp4)
        self.assertFalse(probe.has_moov, "fast probe must reject non-zero trailing garbage consistently")
        with self.assertRaises(TaskError) as ctx:
            inspect_container(corrupt_mp4, max_duration_ms=120_000, enforce_decode_budget=False)
        self.assertEqual(ctx.exception.code, "host_video_invalid")

    def test_structured_subcodes_format_errors_without_english_substring_matching(self):
        for code in (
            "host_video_duration_limit",
            "host_video_resolution_limit",
            "host_video_budget_limit",
        ):
            self.assertIn(code, CONTAINER_VALIDATION_ERROR_CODES)

        # Even with an opaque non-English message, structured subcode routes accurately!
        dur_err = TaskError("host_video_limit", "opaque-msg")
        dur_err.subcode = "duration_limit"
        self.assertIn("时长", _format_container_validation_error(dur_err, max_duration_s=90.0))

        res_err = TaskError("host_video_limit", "opaque-msg")
        res_err.subcode = "resolution_limit"
        self.assertIn("分辨率", _format_container_validation_error(res_err, max_duration_s=90.0))

        bud_err = TaskError("host_video_limit", "opaque-msg")
        bud_err.subcode = "budget_limit"
        self.assertIn("帧数", _format_container_validation_error(bud_err, max_duration_s=90.0))

        # Dedicated code without subcode also formats accurately
        direct_dur = TaskError("host_video_duration_limit", "opaque")
        self.assertIn("90 秒", _format_container_validation_error(direct_dur, max_duration_s=90.0))


class WordlistAndLongRegexCleanupTests(unittest.TestCase):
    def test_image_prompt_removed_giant_regexes_and_uses_structured_intent_and_explicit_override(self):
        src = (REPO_ROOT / "astrbot_host" / "core_reply_image_prompt.py").read_text(encoding="utf-8")
        self.assertNotIn("_FACE_MISMATCH_RE", src)
        self.assertNotIn("_EXPLICIT_TIME_CUE_RE", src)
        self.assertNotIn("_EXPLICIT_LIGHTING_OR_BACKDROP_RE", src)
        self.assertNotIn("_EXPLICIT_WEATHER_CUE_RE", src)
        self.assertNotIn("_EXPLICIT_SCENE_SETTING_RE", src)

        self.assertTrue(_has_explicit_scene_override({"explicit_scene_override": True, "prompt": "书桌前的自拍"}))
        self.assertFalse(_has_explicit_scene_override({"explicit_scene_override": False, "prompt": "sunny outdoor night"}))
        self.assertFalse(_has_explicit_scene_override({"prompt": "书桌前的自拍"}))
        self.assertTrue(_has_explicit_scene_override({"prompt": "白天海滩自拍"}))

        # Structured turn_semantics / TurnIntentBundle takes priority; offline fallback still catches real mismatch!
        self.assertIsNotNone(detect_face_mismatch_feedback("这张脸不像你"))
        self.assertIsNone(
            detect_face_mismatch_feedback(
                "这张脸不像你",
                turn_semantics={"image_feedback": "none"},
            )
        )
        sig = detect_face_mismatch_feedback(
            "这张不太像",
            turn_semantics={"image_feedback": "face_mismatch"},
        )
        self.assertIsNotNone(sig)
        self.assertEqual(sig["reason"], "face_mismatch")
        self.assertIn("base_identity", face_mismatch_turn_hint("", turn_semantics={"image_feedback": "face_mismatch"}))

    def test_live_danmaku_removed_magic_wordlists_and_accepts_structured_json(self):
        act_src = (
            REPO_ROOT / "astrbot_host" / "native_extensions" / "live" / "activity_methods.py"
        ).read_text(encoding="utf-8")
        model_src = (
            REPO_ROOT / "astrbot_host" / "native_extensions" / "live" / "model_methods.py"
        ).read_text(encoding="utf-8")
        self.assertNotIn("_bili_live_air_guard_simple_greeting", act_src)
        self.assertNotIn("绷不住|难受|开心|破防", act_src)
        self.assertNotIn("这条弹幕我没太看懂", model_src)

        from astrbot_host.native_extensions.live.activity_methods import LiveActivityMethods
        from astrbot_host.native_extensions.live.model_methods import LiveModelMethods

        class _Harness(LiveActivityMethods, LiveModelMethods):
            def __init__(self):
                self.config = {"bili_live_auto_reply_air_guard_threshold": 2.5}
                self._bili_last_auto_reply_at = 1e12

            def _get_v2_live_state_owner(self):
                return None

            def _is_bili_auto_reply_rate_exempt(self, events):
                return any(getattr(e, "event_type", "") == "super_chat" for e in events)

            @staticmethod
            def _safe_parse_float(value, default):
                try:
                    return float(value)
                except Exception:
                    return default

        h = _Harness()
        # Structured JSON intent decision honored directly
        ev_reply = SimpleNamespace(
            event_type="danmaku",
            content="嗨",
            username="u1",
            structured_decision={"reply": True},
        )
        self.assertTrue(h._bili_live_air_guard_local_decision([ev_reply])["reply"])
        # Structural JSON skip meta line filtered cleanly
        self.assertTrue(h._is_bili_meta_reply_line('{"skip": true}'))
        self.assertTrue(h._is_bili_meta_reply_line("[skip]"))
        self.assertFalse(h._is_bili_meta_reply_line("欢迎来到直播间呀"))

    def test_voice_reply_removed_giant_singing_regex_and_routes_via_intent_or_prototype_router(self):
        voice_src = (REPO_ROOT / "companion_v2" / "conversation" / "voice_reply.py").read_text(encoding="utf-8")
        self.assertNotIn("_SINGING_REQUEST", voice_src)
        self.assertNotIn("_NEGATED_SINGING", voice_src)

        # Prototype router offline fallback works for both voice_sing and voice_lang
        class _FakeProtoRouter:
            def __init__(self, route):
                self._route = route

            def route_vector(self, _vec):
                return SimpleNamespace(matched=True, route=self._route)

        policy = VoiceReplyPolicy(trigger_mode="request")
        self.assertTrue(
            eligible(
                policy,
                input_text="哼段小曲吧",
                kind="private",
                batch_id="b-1",
                allow_singing=True,
                prototype_router=_FakeProtoRouter("voice_sing"),
                query_vector=[0.1, 0.2],
            )
        )
        self.assertEqual(
            requested_voice_language(
                "用大阪腔念一句",
                prototype_router=_FakeProtoRouter("voice_lang_ja"),
                query_vector=[0.1, 0.2],
            ),
            "ja",
        )


if __name__ == "__main__":
    unittest.main()
