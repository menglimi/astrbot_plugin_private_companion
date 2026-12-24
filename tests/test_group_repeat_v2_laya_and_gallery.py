"""Comprehensive Wave 7 Group Repeat v2 tests:
- Idea A: Graphical interrupt image gallery upload/file/sticker-picker/delete APIs,
  magic-byte validation (PNG/JPG/WEBP/GIF), path-traversal guard, sticker unlink safety,
  legacy single-path compat, and 4-image non-repeating ring.
- Idea B: All 3 media strategies (image_only / mixed / text_then_image with 0.8-1.4s pause).
- Idea C: Zero-lexicon celebration_blessing hard veto (0 interruptions!) & serious_or_notice skip.
- Idea D: All 3 decision engines (probability / auto_jev w/ fallback / laya_only) + confidence threshold.
- GD2/Laya single-call semantic selection (group_repeat_best_line & group_repeat_best_image, call_count == 1!).
- Idea E: Per-group interrupt cooldown enforcement & recent_interrupt_minutes_ago in Laya state.
"""

from __future__ import annotations

import asyncio
import base64
from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from PIL import Image as PillowImage

from astrbot_host.configuration_api import ConfigurationWebAPI
from astrbot_host.group_repeat import (
    TEXT_THEN_IMAGE_PAUSE_MAX_SECONDS,
    TEXT_THEN_IMAGE_PAUSE_MIN_SECONDS,
    evaluate_group_repeat_worthiness,
    interrupt_image,
)
from astrbot_host.group_repeat_gallery import (
    MAX_UPLOAD_BYTES,
    delete_interrupt_image,
    list_sticker_candidates,
    read_interrupt_image_file,
    role_interrupt_images_dir,
    upload_interrupt_image,
)
from companion_v2.configuration.models import ConfigLayer, ConfigTarget, ConfigurationError
from companion_v2.conversation.participation import (
    CONFIG_DEFAULTS,
    CONFIG_GROUP,
    GroupParticipationConfigurationOwner,
    configuration_fields,
    parse_interrupt_images,
    resolve_interrupt_image_candidates,
    validate_interrupt_images,
    validate_interrupt_media_strategy,
    validate_laya_confidence_threshold,
    validate_repeat_decision_engine,
)
from companion_v2.conversation.repeat_actions import (
    GroupRepeatActions,
    MAX_RECENT_INTERRUPT_IMAGES,
    choose_non_repeating_image,
)
from companion_v2.execution.models import TaskError

from tests.test_smart_group_repeat_interrupt import SmartGroupRepeatRuntimeHostTests


def _make_image_bytes(fmt: str, *, color: str = "teal", size: tuple[int, int] = (12, 12)) -> bytes:
    buf = BytesIO()
    mode = "RGBA" if fmt in ("PNG", "WEBP") else "RGB"
    img = PillowImage.new(mode, size, color)
    img.save(buf, format=fmt)
    return buf.getvalue()


def _make_data_url(fmt: str, mime: str, *, color: str = "teal") -> str:
    raw = _make_image_bytes(fmt, color=color)
    return f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"


class _RecordingLayaService:
    """Stub Laya/GD2 service recording every classify_questions call and verifying call_count."""

    def __init__(
        self,
        answers_factory,
        *,
        supports_multimodal: bool = False,
        fail: bool = False,
    ):
        self.answers_factory = answers_factory
        self.supports_multimodal_images = supports_multimodal
        self.supports_multimodal = supports_multimodal
        self.fail = fail
        self.calls: list[dict] = []

    async def classify_questions(
        self,
        state: str,
        questions: dict,
        *,
        logical_source: str = "",
        timeout_seconds: float | None = None,
        allow_partial: bool = False,
        images=None,
        image_resolution: str | None = None,
    ) -> dict:
        self.calls.append({
            "state": state,
            "facts": json.loads(state).get("facts", {}),
            "questions": questions,
            "logical_source": logical_source,
            "allow_partial": allow_partial,
            "images": list(images or ()),
            "image_resolution": image_resolution,
        })
        if self.fail:
            raise RuntimeError("laya offline")
        ans = self.answers_factory(questions, json.loads(state)) if callable(self.answers_factory) else self.answers_factory
        return {"status": "ok", "answers": ans}


class GroupRepeatV2SchemaAndGalleryUnitTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tmpdir.name)
        self.runtime = NS(installation_id="inst-test", data_root=self.root)

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_upload_accepts_png_jpg_webp_gif_and_rejects_bad_magic_svg_and_oversize(self):
        formats = (
            ("PNG", "image/png", "png"),
            ("JPEG", "image/jpeg", "jpg"),
            ("WEBP", "image/webp", "webp"),
            ("GIF", "image/gif", "gif"),
        )
        uploaded_files = []
        for fmt, mime, ext in formats:
            with self.subTest(fmt=fmt):
                res = upload_interrupt_image(
                    self.runtime,
                    "kazusa",
                    data_url=_make_data_url(fmt, mime),
                    label=f"梗图-{fmt}",
                )
                self.assertEqual(res["source"], "upload")
                self.assertTrue(res["filename"].endswith("." + ext))
                self.assertTrue(res["preview_url"].startswith("data:image/"))
                self.assertTrue(Path(res["path"]).is_file())
                self.assertEqual(res["label"], f"梗图-{fmt}")
                # Read back via file helper
                read_back = read_interrupt_image_file(self.runtime, "kazusa", res["filename"])
                self.assertEqual(read_back["mime_type"], mime)
                self.assertTrue(read_back["preview_url"].startswith("data:image/"))
                uploaded_files.append(res)

        # Mismatched MIME vs magic bytes (JPEG bytes declared as PNG) -> rejected
        fake_png = "data:image/png;base64," + base64.b64encode(_make_image_bytes("JPEG")).decode("ascii")
        with self.assertRaises(TaskError) as ctx_mismatch:
            upload_interrupt_image(self.runtime, "kazusa", data_url=fake_png)
        self.assertEqual(ctx_mismatch.exception.code, "group_repeat_image_type_invalid")

        # SVG payload disguised as image/png -> rejected
        svg_bytes = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
        fake_svg = "data:image/png;base64," + base64.b64encode(svg_bytes).decode("ascii")
        with self.assertRaises(TaskError) as ctx_svg:
            upload_interrupt_image(self.runtime, "kazusa", data_url=fake_svg)
        self.assertEqual(ctx_svg.exception.code, "group_repeat_image_type_invalid")

        # Declared image/svg+xml -> rejected
        svg_url = "data:image/svg+xml;base64," + base64.b64encode(svg_bytes).decode("ascii")
        with self.assertRaises(TaskError) as ctx_svg_mime:
            upload_interrupt_image(self.runtime, "kazusa", data_url=svg_url)
        self.assertEqual(ctx_svg_mime.exception.code, "group_repeat_image_type_invalid")

        # Oversize (> 12 MiB) -> rejected
        oversized = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * (MAX_UPLOAD_BYTES + 16)).decode("ascii")
        with self.assertRaises(TaskError) as ctx_size:
            upload_interrupt_image(self.runtime, "kazusa", data_url=oversized)
        self.assertEqual(ctx_size.exception.code, "group_repeat_image_too_large")

    def test_path_traversal_strictly_rejected_and_sticker_unlink_never_deletes_original(self):
        # Create an outside "original sticker" file
        sticker_dir = self.root / "media" / "reactions" / "ab"
        sticker_dir.mkdir(parents=True, exist_ok=True)
        sticker_file = sticker_dir / "original_sticker.png"
        sticker_file.write_bytes(_make_image_bytes("PNG", color="orange"))

        # Upload one real file inside role dir
        up = upload_interrupt_image(self.runtime, "kazusa", data_url=_make_data_url("PNG", "image/png"))
        up_path = Path(up["path"])
        self.assertTrue(up_path.is_file())

        # Path traversal attacks on read & delete MUST be rejected
        for evil in ("../secret.png", "..\\secret.png", "/etc/passwd", "C:\\Windows\\win.ini", "a/b.png", "bad\x00.png"):
            with self.subTest(evil=evil):
                with self.assertRaises(TaskError) as r_err:
                    read_interrupt_image_file(self.runtime, "kazusa", evil)
                self.assertEqual(r_err.exception.code, "group_repeat_image_path_invalid")
                with self.assertRaises(TaskError) as d_err:
                    delete_interrupt_image(self.runtime, "kazusa", evil, source="upload")
                self.assertEqual(d_err.exception.code, "group_repeat_image_path_invalid")

        # Unlinking a sticker MUST NOT delete the original sticker file!
        unlink_res = delete_interrupt_image(
            self.runtime,
            "kazusa",
            "sticker:abc123",
            source="sticker",
            path=str(sticker_file),
        )
        self.assertTrue(unlink_res["unlinked"])
        self.assertFalse(unlink_res["deleted_file"])
        self.assertTrue(sticker_file.is_file(), "Original sticker file MUST survive unlink!")

        # Deleting an upload whose path points outside upload_dir MUST be rejected!
        with self.assertRaises(TaskError) as outside_err:
            delete_interrupt_image(
                self.runtime,
                "kazusa",
                "custom-id",
                source="upload",
                path=str(sticker_file),
            )
        self.assertEqual(outside_err.exception.code, "group_repeat_image_path_invalid")
        self.assertTrue(sticker_file.is_file())

        # Deleting the real uploaded file deletes ONLY that file
        del_res = delete_interrupt_image(self.runtime, "kazusa", up["id"], source="upload")
        self.assertTrue(del_res["deleted_file"])
        self.assertFalse(up_path.exists())
        self.assertTrue(sticker_file.is_file())

    def test_schema_validators_legacy_compat_and_4_image_non_repeating_ring(self):
        # Validate gallery bounds (<= 10 items, label <= 60, no URLs)
        valid_ten = [
            {"id": f"u{i}", "path": f"C:/imgs/img_{i}.png", "source": "upload", "label": f"标签{i}"}
            for i in range(10)
        ]
        encoded = validate_interrupt_images(valid_ten)
        self.assertEqual(len(parse_interrupt_images(encoded)), 10)

        with self.assertRaises(ConfigurationError):
            validate_interrupt_images(valid_ten + [{"id": "u10", "path": "C:/imgs/x.png", "source": "upload", "label": ""}])
        with self.assertRaises(ConfigurationError):
            validate_interrupt_images([{"id": "u0", "path": "https://evil.test/x.png", "source": "upload", "label": ""}])
        with self.assertRaises(ConfigurationError):
            validate_interrupt_images([{"id": "u0", "path": "C:/a.png", "source": "upload", "label": "长" * 61}])

        # Validators for new enums & confidence threshold
        for strat in ("image_only", "mixed", "text_then_image"):
            self.assertEqual(validate_interrupt_media_strategy(strat), strat)
        with self.assertRaises(ConfigurationError):
            validate_interrupt_media_strategy("video_only")
        for eng in ("probability", "auto_jev", "laya_only"):
            self.assertEqual(validate_repeat_decision_engine(eng), eng)
        with self.assertRaises(ConfigurationError):
            validate_repeat_decision_engine("random_only")
        self.assertAlmostEqual(validate_laya_confidence_threshold(0.60), 0.60)
        with self.assertRaises(ConfigurationError):
            validate_laya_confidence_threshold(0.10)
        with self.assertRaises(ConfigurationError):
            validate_laya_confidence_threshold(0.99)

        # Legacy single path transparently merged into candidate list when not already present
        merged = resolve_interrupt_image_candidates({
            "group_repeat_interrupt_images": json.dumps([
                {"id": "g1", "path": "C:/imgs/one.png", "source": "upload", "label": "猫猫"},
            ]),
            "group_repeat_interrupt_image_path": "C:/imgs/legacy.png",
        })
        self.assertEqual([c["id"] for c in merged], ["g1", "legacy"])
        self.assertEqual(merged[1]["path"], "C:/imgs/legacy.png")

        # 4-image non-repeating ring never picks recent 4 or immediate back-to-back repeat
        pool = [{"id": f"img_{i}", "path": f"C:/p/{i}.png", "source": "upload", "label": ""} for i in range(6)]
        recent = ["img_0", "img_1", "img_2", "img_3"]
        for _ in range(25):
            picked = choose_non_repeating_image(pool, recent)
            self.assertIn(picked["id"], ("img_4", "img_5"))
        # When pool has 2 images and both were used, NEVER repeats recent[-1]!
        small_pool = pool[:2]
        for _ in range(20):
            picked = choose_non_repeating_image(small_pool, ["img_0", "img_1"])
            self.assertEqual(picked["id"], "img_0")


class GroupRepeatV2EndToEndRuntimeTests(SmartGroupRepeatRuntimeHostTests):
    """Full host runtime tests for all 5 ideas + GD2 single-call semantic selection."""

    def _save_png(self, name: str, color: str = "blue") -> Path:
        path = self.root / name
        path.write_bytes(_make_image_bytes("PNG", color=color))
        return path

    async def _trigger_burst(self, text: str, *, roll: float = 0.05):
        await self.feed(text, sender="201")
        await self.feed(text, sender="202")
        self.clock.advance(timedelta(seconds=1))
        ev = self.event(text, sender="203")
        admission = (await self.controller.group_reply_candidate(ev)).unwrap()
        self.assertEqual(admission["reason"], "repeat")
        with patch("companion_v2.conversation.repeat_actions.random.random", return_value=roll):
            outcome = (await self.controller.receive_group_repeat(ev, admission)).unwrap()
        return ev, outcome

    async def test_idea_b_all_three_media_strategies_and_4_image_non_repeating_ring(self):
        img1 = self._save_png("cat1.png", "red")
        img2 = self._save_png("cat2.png", "green")
        gallery = json.dumps([
            {"id": "upload:cat1.png", "path": str(img1), "source": "upload", "label": "猫猫无语"},
            {"id": "upload:cat2.png", "path": str(img2), "source": "upload", "label": "叉腰叹气"},
        ], ensure_ascii=False)

        # 1. image_only (legacy default): sends ONLY 1 image message, never repeats back-to-back!
        await self.configure(
            group_repeat_interrupt_images=gallery,
            group_repeat_interrupt_media_strategy="image_only",
            group_repeat_interrupt_text="别复读啦",
            group_repeat_interrupt_cooldown_minutes=0,
        )
        ev1, out1 = await self._trigger_burst("梗A")
        self.assertEqual(out1["media"], "image")
        self.assertEqual(len(ev1.sent), 1)
        self.assertEqual(ev1.sent[0].chain[0].type.value, "Image")
        first_img_id = out1["image_id"]

        ev2, out2 = await self._trigger_burst("梗B")
        self.assertEqual(out2["media"], "image")
        self.assertNotEqual(out2["image_id"], first_img_id, "4-image ring MUST prevent immediate back-to-back repeat!")
        actions = GroupRepeatActions(self.app.runtime)
        ring = actions.recent_interrupt_images(self.context)
        self.assertEqual(ring, (first_img_id, out2["image_id"]))

        # 2. mixed: when Laya chooses 'text' vs 'image', sends text or image cleanly!
        stub_text_mixed = _RecordingLayaService(
            {
                "group_repeat_worthy": {"choice": "interrupt_playful", "answer_confidence": 0.85},
                "group_repeat_burst_kind": {"choice": "playful_meme", "answer_confidence": 0.90},
                "group_repeat_media_choice": {"choice": "text", "answer_confidence": 0.80},
            }
        )
        self.app.laya_decision_resolver = lambda _ctx: stub_text_mixed
        await self.configure(
            group_repeat_interrupt_images=gallery,
            group_repeat_interrupt_media_strategy="mixed",
            group_repeat_interrupt_text="先用文字打断一下",
            group_repeat_interrupt_cooldown_minutes=0,
        )
        ev_mix_text, out_mix_text = await self._trigger_burst("梗C")
        self.assertEqual(out_mix_text["media"], "text")
        self.assertEqual(self.sent_plain(ev_mix_text), "先用文字打断一下")
        self.assertEqual(len(stub_text_mixed.calls), 1)

        # 3. text_then_image: sends text FIRST, pauses naturally in [0.8, 1.4]s, then sends image SECOND!
        self.app.laya_decision_resolver = None
        await self.configure(
            group_repeat_interrupt_images=gallery,
            group_repeat_interrupt_media_strategy="text_then_image",
            group_repeat_interrupt_text="行了行了停一下",
            group_repeat_interrupt_cooldown_minutes=0,
        )
        recorded_pauses: list[float] = []
        from astrbot_host import group_repeat as _gr_mod
        orig_pause_fn = _gr_mod._text_then_image_pause_seconds

        def _capture_pause() -> float:
            val = orig_pause_fn()
            recorded_pauses.append(val)
            return 0.0

        with patch("astrbot_host.group_repeat._text_then_image_pause_seconds", side_effect=_capture_pause):
            ev_combo, out_combo = await self._trigger_burst("梗D")
        self.assertEqual(out_combo["media"], "text_then_image")
        self.assertTrue(out_combo.get("followup_image_sent"))
        self.assertEqual(len(ev_combo.sent), 2)
        self.assertEqual(ev_combo.sent[0].chain[0].type.value, "Plain")
        self.assertEqual(ev_combo.sent[0].chain[0].text, "行了行了停一下")
        self.assertEqual(ev_combo.sent[1].chain[0].type.value, "Image")
        self.assertEqual(len(recorded_pauses), 1)
        self.assertGreaterEqual(recorded_pauses[0], TEXT_THEN_IMAGE_PAUSE_MIN_SECONDS)
        self.assertLessEqual(recorded_pauses[0], TEXT_THEN_IMAGE_PAUSE_MAX_SECONDS)

    async def test_idea_c_celebration_blessing_never_interrupts_and_serious_strictly_skips(self):
        # Birthday chain where probability would have rolled INTERRUPT, and Laya returns celebration_blessing!
        # Case 1: celebration_blessing + interrupt_playful -> 0 interruptions (silent skip!)
        stub_bday_no_int = _RecordingLayaService(
            {
                "group_repeat_worthy": {"choice": "interrupt_playful", "answer_confidence": 0.92},
                "group_repeat_burst_kind": {"choice": "celebration_blessing", "answer_confidence": 0.95},
            }
        )
        self.app.laya_decision_resolver = lambda _ctx: stub_bday_no_int
        await self.configure(
            group_repeat_decision_engine="probability",
            group_repeat_follow_probability=0.0,
            group_repeat_interrupt_probability=0.95,
            group_repeat_interrupt_text="禁止复读",
            group_repeat_interrupt_cooldown_minutes=0,
        )
        ev_bday1, out_bday1 = await self._trigger_burst("生日快乐")
        self.assertEqual(out_bday1["state"], "skipped")
        self.assertEqual(out_bday1["reason"], "laya_repeat_celebration_no_interrupt")
        self.assertEqual(ev_bday1.sent, [], "MUST NEVER interrupt a celebration_blessing burst!")
        self.assertEqual(len(stub_bday_no_int.calls), 1)

        # Case 2: celebration_blessing + join_meme -> warm FOLLOW (still 0 interruptions!)
        stub_bday_follow = _RecordingLayaService(
            {
                "group_repeat_worthy": {"choice": "join_meme", "answer_confidence": 0.88},
                "group_repeat_burst_kind": {"choice": "celebration_blessing", "answer_confidence": 0.96},
            }
        )
        self.app.laya_decision_resolver = lambda _ctx: stub_bday_follow
        ev_bday2, out_bday2 = await self._trigger_burst("新年快乐")
        self.assertEqual(out_bday2["state"], "returned")
        self.assertEqual(out_bday2["action"], "follow")
        self.assertEqual(out_bday2["reason"], "repeat_follow_celebration")
        self.assertEqual(self.sent_plain(ev_bday2), "新年快乐")
        self.assertEqual(len(stub_bday_follow.calls), 1)

        # Case 3: serious_or_notice -> strictly silent skip!
        stub_serious = _RecordingLayaService(
            {
                "group_repeat_worthy": {"choice": "join_meme", "answer_confidence": 0.80},
                "group_repeat_burst_kind": {"choice": "serious_or_notice", "answer_confidence": 0.92},
            }
        )
        self.app.laya_decision_resolver = lambda _ctx: stub_serious
        ev_ser, out_ser = await self._trigger_burst("请各位尽快提交报销材料")
        self.assertEqual(out_ser["state"], "skipped")
        self.assertEqual(out_ser["reason"], "laya_repeat_skip_serious")
        self.assertEqual(ev_ser.sent, [])

    async def test_idea_d_all_three_decision_engines_and_confidence_threshold(self):
        # 1. laya_only with Laya UNAVAILABLE -> strictly skips (NEVER falls back to probability!)
        self.app.laya_decision_resolver = None
        await self.configure(
            group_repeat_decision_engine="laya_only",
            group_repeat_follow_probability=0.9,
            group_repeat_interrupt_probability=0.9,
            group_repeat_interrupt_cooldown_minutes=0,
        )
        ev_no_laya, out_no_laya = await self._trigger_burst("纯Laya无服务")
        self.assertEqual(out_no_laya["state"], "skipped")
        self.assertEqual(out_no_laya["reason"], "repeat_laya_unavailable")
        self.assertEqual(ev_no_laya.sent, [])

        # 2. laya_only with low confidence (< threshold 0.70) -> restrained silent skip!
        stub_low_conf = _RecordingLayaService(
            {
                "group_repeat_worthy": {"choice": "interrupt_playful", "answer_confidence": 0.48},
                "group_repeat_burst_kind": {"choice": "playful_meme", "answer_confidence": 0.80},
            }
        )
        self.app.laya_decision_resolver = lambda _ctx: stub_low_conf
        await self.configure(
            group_repeat_decision_engine="laya_only",
            group_repeat_laya_confidence_threshold=0.70,
            group_repeat_interrupt_cooldown_minutes=0,
        )
        ev_low, out_low = await self._trigger_burst("低置信测试")
        self.assertEqual(out_low["state"], "skipped")
        self.assertEqual(out_low["reason"], "laya_repeat_low_confidence")
        self.assertEqual(ev_low.sent, [])

        # 3. laya_only with high confidence (>= 0.70) -> fires cleanly even when probabilities are 0!
        stub_high_conf = _RecordingLayaService(
            {
                "group_repeat_worthy": {"choice": "interrupt_playful", "answer_confidence": 0.86},
                "group_repeat_burst_kind": {"choice": "playful_meme", "answer_confidence": 0.90},
            }
        )
        self.app.laya_decision_resolver = lambda _ctx: stub_high_conf
        await self.configure(
            group_repeat_decision_engine="laya_only",
            group_repeat_laya_confidence_threshold=0.70,
            group_repeat_follow_probability=0.0,
            group_repeat_interrupt_probability=0.0,
            group_repeat_interrupt_text="Laya 精准出手",
            group_repeat_interrupt_cooldown_minutes=0,
        )
        ev_hi, out_hi = await self._trigger_burst("高置信测试")
        self.assertEqual(out_hi["state"], "returned")
        self.assertEqual(out_hi["action"], "interrupt")
        self.assertEqual(out_hi["reason"], "repeat_interrupt_laya")
        self.assertEqual(self.sent_plain(ev_hi), "Laya 精准出手")

        # 4. auto_jev when Laya fails/offline -> graceful fallback to probability roll!
        stub_failing = _RecordingLayaService({}, fail=True)
        self.app.laya_decision_resolver = lambda _ctx: stub_failing
        await self.configure(
            group_repeat_decision_engine="auto_jev",
            group_repeat_follow_probability=0.0,
            group_repeat_interrupt_probability=0.9,
            group_repeat_interrupt_text="离线兜底打断",
            group_repeat_interrupt_cooldown_minutes=0,
        )
        ev_fb, out_fb = await self._trigger_burst("离线兜底测试", roll=0.05)
        self.assertEqual(out_fb["state"], "returned")
        self.assertEqual(out_fb["action"], "interrupt")
        self.assertEqual(self.sent_plain(ev_fb), "离线兜底打断")

    async def test_single_call_piggybacked_best_line_and_best_image_with_call_count_1(self):
        img_a = self._save_png("meme_a.png", "purple")
        img_b = self._save_png("meme_b.png", "yellow")
        gallery_labeled = json.dumps([
            {"id": "upload:meme_a.png", "path": str(img_a), "source": "upload", "label": "震惊猫猫"},
            {"id": "upload:meme_b.png", "path": str(img_b), "source": "upload", "label": "禁止套娃"},
        ], ensure_ascii=False)

        # Single-call text+labeled-image semantic pick (call_count MUST BE 1!)
        stub_pick = _RecordingLayaService(
            {
                "group_repeat_worthy": {"choice": "interrupt_playful", "answer_confidence": 0.91},
                "group_repeat_burst_kind": {"choice": "playful_meme", "answer_confidence": 0.93},
                "group_repeat_best_line": {"choice": "line_1", "answer_confidence": 0.88},
                "group_repeat_best_image": {"choice": "img_1", "answer_confidence": 0.89},
            }
        )
        self.app.laya_decision_resolver = lambda _ctx: stub_pick
        await self.configure(
            group_repeat_decision_engine="auto_jev",
            group_repeat_interrupt_mode="pool",
            group_repeat_interrupt_text="第一句\n专治套娃复读\n第三句",
            group_repeat_interrupt_images=gallery_labeled,
            group_repeat_interrupt_media_strategy="text_then_image",
            group_repeat_interrupt_cooldown_minutes=0,
        )
        with patch("astrbot_host.group_repeat.asyncio.sleep", return_value=None):
            ev, out = await self._trigger_burst("套娃开始")
        self.assertEqual(len(stub_pick.calls), 1, "MUST execute strictly 1 single piggybacked Laya call!")
        asked_q = stub_pick.calls[0]["questions"]
        self.assertIn("group_repeat_worthy", asked_q)
        self.assertIn("group_repeat_burst_kind", asked_q)
        self.assertIn("group_repeat_best_line", asked_q)
        self.assertIn("group_repeat_best_image", asked_q)
        self.assertEqual(out["text"], "专治套娃复读")
        self.assertEqual(out["image_id"], "upload:meme_b.png")
        self.assertEqual(len(ev.sent), 2)

        # Unlabeled images + multimodal GD2 backend -> attaches low-res image blocks in THE SAME 1 call!
        gallery_unlabeled = [
            {"id": "upload:meme_a.png", "path": str(img_a), "source": "upload", "label": ""},
            {"id": "upload:meme_b.png", "path": str(img_b), "source": "upload", "label": ""},
        ]
        stub_gd2 = _RecordingLayaService(
            {
                "group_repeat_worthy": {"choice": "interrupt_playful", "answer_confidence": 0.90},
                "group_repeat_burst_kind": {"choice": "playful_meme", "answer_confidence": 0.92},
                "group_repeat_best_image": {"choice": "img_0", "answer_confidence": 0.85},
            },
            supports_multimodal=True,
        )
        eval_res = await evaluate_group_repeat_worthiness(
            "刷屏梗",
            planned_action="pending_laya",
            laya_service=stub_gd2,
            candidate_images=gallery_unlabeled,
            recent_interrupt_minutes_ago=12.5,
            interrupt_cooldown_minutes=5,
        )
        self.assertEqual(len(stub_gd2.calls), 1)
        self.assertEqual(stub_gd2.calls[0]["image_resolution"], "low")
        self.assertEqual(len(stub_gd2.calls[0]["images"]), 2)
        self.assertEqual(eval_res["selected_image"]["id"], "upload:meme_a.png")
        self.assertEqual(stub_gd2.calls[0]["facts"]["recent_interrupt_minutes_ago"], 12.5)

    async def test_idea_e_interrupt_cooldown_enforcement_and_recent_minutes_ago_in_laya_state(self):
        stub = _RecordingLayaService(
            {
                "group_repeat_worthy": {"choice": "interrupt_playful", "answer_confidence": 0.90},
                "group_repeat_burst_kind": {"choice": "playful_meme", "answer_confidence": 0.92},
            }
        )
        self.app.laya_decision_resolver = lambda _ctx: stub
        await self.configure(
            group_repeat_decision_engine="auto_jev",
            group_repeat_interrupt_cooldown_minutes=5,
            group_repeat_interrupt_text="第一次打断",
        )
        # First interrupt succeeds and records last_interrupt_at
        ev1, out1 = await self._trigger_burst("冷却测试一")
        self.assertEqual(out1["state"], "returned")
        self.assertEqual(out1["action"], "interrupt")
        self.assertNotIn("recent_interrupt_minutes_ago", stub.calls[0]["facts"])

        # Second interrupt 2 minutes later -> BLOCKED by 5-minute cooldown AND passes recent_interrupt_minutes_ago!
        self.clock.advance(timedelta(minutes=2))
        ev2, out2 = await self._trigger_burst("冷却测试二")
        self.assertEqual(out2["state"], "skipped")
        self.assertEqual(out2["reason"], "repeat_interrupt_cooldown")
        self.assertEqual(ev2.sent, [])
        age_sent = stub.calls[1]["facts"].get("recent_interrupt_minutes_ago")
        self.assertIsNotNone(age_sent)
        self.assertGreaterEqual(age_sent, 1.9)
        self.assertLessEqual(age_sent, 2.5)

        # Third interrupt 4 more minutes later (total 6 min >= 5 min cooldown) -> ALLOWED!
        self.clock.advance(timedelta(minutes=4))
        ev3, out3 = await self._trigger_burst("冷却测试三")
        self.assertEqual(out3["state"], "returned")
        self.assertEqual(out3["action"], "interrupt")
        self.assertGreaterEqual(stub.calls[2]["facts"]["recent_interrupt_minutes_ago"], 5.9)

    async def test_configuration_api_gallery_http_routes_auth_upload_file_sticker_delete(self):
        class _Query(dict):
            def getlist(self, key):
                return [self[key]] if key in self else []

        async def _call(handler, *, body=None, query=None, username="admin", **kwargs):
            payload = b"" if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")

            async def _read():
                return payload

            req = NS(username=username, query=_Query(query or {}), body=_read)
            with patch("astrbot_host.configuration_api.request", req), patch("astrbot.api.web.request", req):
                return await handler(**kwargs)

        from astrbot_host.multi_api import TargetControllerView

        role_id = self.context.role_binding.role.subject_id
        targets = self.controller.settings.targets
        private_target = next(iter(targets.values() if isinstance(targets, dict) else targets))
        scoped_view = TargetControllerView(self.controller, private_target.target_id, role_id)
        api = ConfigurationWebAPI(scoped_view)
        route_paths = {path for path, _, _, _ in api.routes()}
        self.assertIn("/astrbot_plugin_private_companion/config/group-repeat/interrupt-images/upload", route_paths)
        self.assertIn("/astrbot_plugin_private_companion/config/group-repeat/interrupt-images/file/<filename>", route_paths)
        self.assertIn("/astrbot_plugin_private_companion/config/group-repeat/sticker-candidates", route_paths)
        self.assertIn("/astrbot_plugin_private_companion/config/group-repeat/interrupt-images/<image_id>", route_paths)

        # Reject api_key service identity via authorize_dashboard_request!
        unauth = await _call(
            api.upload_group_repeat_interrupt_image,
            body={"data_url": _make_data_url("PNG", "image/png")},
            username="api_key:bad",
        )
        self.assertEqual(unauth["status"], "error")
        self.assertEqual(unauth["message"], "dashboard_identity_required")

        # Reject cross-role spoofing on scoped role route
        cross_role = await _call(
            api.upload_group_repeat_interrupt_image,
            body={"data_url": _make_data_url("PNG", "image/png"), "role_id": "foreign-role-999"},
        )
        self.assertEqual(cross_role["status"], "error")
        self.assertIn(cross_role["message"], {"configuration_target_changed", "group_repeat_role_mismatch"})

        # Upload PNG via Dashboard admin
        up = await _call(
            api.upload_group_repeat_interrupt_image,
            body={"data_url": _make_data_url("PNG", "image/png"), "label": "打断猫猫"},
        )
        self.assertEqual(up["status"], "ok", up)
        uploaded_data = up["data"]
        self.assertEqual(uploaded_data["source"], "upload")
        self.assertEqual(uploaded_data["label"], "打断猫猫")
        self.assertTrue(uploaded_data["preview_url"].startswith("data:image/"))
        self.assertTrue(Path(uploaded_data["path"]).is_file())

        # Read back via GET .../file/<filename>
        fetched = await _call(
            api.get_group_repeat_interrupt_image_file,
            filename=uploaded_data["filename"],
        )
        self.assertEqual(fetched["status"], "ok", fetched)
        self.assertEqual(fetched["data"]["mime_type"], "image/png")
        self.assertTrue(fetched["data"]["preview_url"].startswith("data:image/"))

        # Path traversal on GET .../file/<filename> rejected
        evil = await _call(api.get_group_repeat_interrupt_image_file, filename="../escape.png")
        self.assertEqual(evil["status"], "error")
        self.assertEqual(evil["message"], "group_repeat_image_path_invalid")

        # List sticker candidates returns valid envelope
        stickers = await _call(api.list_group_repeat_sticker_candidates)
        self.assertEqual(stickers["status"], "ok", stickers)
        self.assertIsInstance(stickers["data"]["items"], list)

        # Unlink sticker via DELETE route does NOT delete files; deleting uploaded file removes it cleanly
        unlink_resp = await _call(
            api.delete_group_repeat_interrupt_image,
            image_id="sticker:demo1",
            query={"source": "sticker"},
        )
        self.assertEqual(unlink_resp["status"], "ok", unlink_resp)
        self.assertFalse(unlink_resp["data"]["deleted_file"])

        del_resp = await _call(
            api.delete_group_repeat_interrupt_image,
            image_id=uploaded_data["id"],
        )
        self.assertEqual(del_resp["status"], "ok", del_resp)
        self.assertTrue(del_resp["data"]["deleted_file"])
        self.assertFalse(Path(uploaded_data["path"]).exists())


if __name__ == "__main__":
    unittest.main()
