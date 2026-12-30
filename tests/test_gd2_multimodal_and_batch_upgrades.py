"""Comprehensive unit tests for Wave 7 GD2 multimodal and batch upgrades (pr/pc-22):
- ROI #1: 4-sticker 1-call batch review & TurnIntentBundle micro-gate piggybacking (0 extra RTT)
- ROI #2: Incoming user images in TurnIntentBundle, Screen low-res pre-gate, QZone low-res image gate
- ROI #3: Calibrated head_confidences on TurnIntentBundle & multi-head spread-aware persona_judge prescreen
- Graceful fallback on text-only jev-latest / unavailable decision backends.
"""

from __future__ import annotations

import asyncio
import base64
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock

from astrbot_host.group_repeat import evaluate_group_repeat_worthiness
from astrbot_host.harassment import classify_harassment_boundary
from astrbot_host.qq_pre_reply_reaction import MOOD_EMOJI_MAP, pick_pre_reply_emoji
from astrbot_host.turn_intent_router import prepare_turn_intent_bundle
from companion_v2.conversation.media.models import CapturedImage, ImageDescriptor
from companion_v2.conversation.multimodal_gate import evaluate_sticker_gate
from companion_v2.decision.client import LayaClientError
from companion_v2.decision.turn_intent_bundle import (
    TurnIntentBundle,
    coerce_turn_intent_bundle,
    compose_turn_intent_questions,
    parse_turn_intent_bundle,
)
from companion_v2.expression.reactions import ReactionLibrary
from companion_v2.proactive.persona_judge import prescreen_proactive_draft
from companion_v2.qzone.hybrid_gate import QzoneHybridGate
from companion_v2.screen.interpretation import pregate_screen_image_with_gd2

TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)
TINY_PNG_B64 = base64.b64encode(TINY_PNG).decode("ascii")
TINY_PNG_URI = f"data:image/png;base64,{TINY_PNG_B64}"


def _captured_image(position: int = 0) -> CapturedImage:
    desc = ImageDescriptor(
        position=position,
        mime_type="image/png",
        width=1,
        height=1,
        byte_count=len(TINY_PNG),
        content_hash=hashlib.sha256(TINY_PNG).hexdigest(),
    )
    return CapturedImage(descriptor=desc, content=TINY_PNG)


class _RecordingGD2Service:
    """Stub LayaDecisionService mimicking multimodal 128-head gemini-decision-2."""

    def __init__(self, *, mode: str = "gemini_decision", multimodal: bool = True, single_question: bool = False,
                 max_images: int = 4, max_questions: int = 128, answer_builder=None, fail_mm_once: bool = False):
        self.mode = mode
        self._multimodal = multimodal
        self._single_question = single_question
        self._max_images = max_images
        self.max_questions = max_questions
        self._answer_builder = answer_builder
        self._fail_mm_once = fail_mm_once
        self.calls: list[dict] = []
        self.qzone_text_calls: list[dict] = []
        self.store = NS(raw=lambda: {
            "enabled": True,
            "mode": self.mode,
            "endpoint": "https://gd2.example",
            "remote_model": "gemini-decision-2" if self.mode == "gemini_decision" else "jev-latest",
            "turn_intent_bundle_enabled": True,
            "multimodal_image_enabled": self._multimodal,
            "timeout_seconds": 15,
            "decision_fields": {},
        })
        self.multimodal_image_capabilities = {
            "supported": self._multimodal,
            "kind": self.mode if self._multimodal else "none",
            "max_images": self._max_images if self._multimodal else 0,
            "single_question": self._single_question,
            "is_small_jev": self.mode != "gemini_decision",
            "negative_cached": False,
        }

    def supports_multimodal_images(self) -> bool:
        return self._multimodal

    async def classify_questions(self, state, questions, *, timeout_seconds=None, images=None,
                                 image_resolution=None, logical_source=None, lane=None, **_kw):
        self.calls.append({
            "state": state,
            "questions": dict(questions),
            "images": images,
            "image_resolution": image_resolution,
            "logical_source": logical_source,
            "lane": lane,
            "timeout_seconds": timeout_seconds,
        })
        if self._fail_mm_once and images:
            self._fail_mm_once = False
            return {"status": "skipped", "reason": "laya_multimodal_unsupported"}
        answers = self._answer_builder(questions, images) if callable(self._answer_builder) else {}
        return {
            "status": "ok",
            "answers": answers,
            "mode": self.mode,
            "model": "gemini-decision-2" if self.mode == "gemini_decision" else "jev-latest",
            "elapsed_ms": 42,
        }

    async def classify_qzone_gate(self, kind, facts, *, timeout_seconds=None):
        self.qzone_text_calls.append({"kind": kind, "facts": facts, "timeout_seconds": timeout_seconds})
        return {"status": "ok", "kind": kind, "choice": "natural_moment" if kind == "draft_quality" else "reply"}


class ReactionFourStickerBatchingTests(unittest.IsolatedAsyncioTestCase):
    async def test_four_stickers_evaluated_in_single_gd2_call_with_low_res_and_best_sticker_priority(self) -> None:
        items = {
            f"stk-{i}": {
                "id": f"stk-{i}",
                "revision": 1,
                "payload": {"name": f"表情{i}", "description": f"可爱反应图#{i}", "emotions": "开心"},
            }
            for i in range(4)
        }
        batch = [
            ({"id": f"stk-{i}", "revision": 1, "basis": "embedding", "similarity": 0.62}, items[f"stk-{i}"], 0.60)
            for i in range(4)
        ]

        def _builder(questions, images):
            self.assertEqual(len(images), 4)
            self.assertTrue(all(img["resolution"] == "low" for img in images))
            self.assertIn("s0_fit", questions)
            self.assertIn("s3_fit", questions)
            self.assertIn("best_sticker", questions)
            return {
                "s0_fit": {"type": "noul", "probability": 0.65, "value": True, "answer_confidence": 0.65},
                "s1_fit": {"type": "noul", "probability": 0.20, "value": False, "answer_confidence": 0.80},
                "s2_fit": {"type": "noul", "probability": 0.94, "value": True, "answer_confidence": 0.94},
                "s3_fit": {"type": "noul", "probability": 0.70, "value": True, "answer_confidence": 0.70},
                "best_sticker": {"type": "choice", "choice": "s2", "answer_confidence": 0.91},
            }

        gd2_svc = _RecordingGD2Service(answer_builder=_builder)
        lib = object.__new__(ReactionLibrary)
        lib.store = NS(settings=lambda: {"vision_review": True, "vision_review_engine": "auto", "timeout_seconds": 8})
        lib.captured = lambda _item: NS()
        lib._visual_urls = lambda _cap: [TINY_PNG_URI]

        settings = NS(vision_verify_mode="always")
        ordered = await lib._review_batch_via_gd2_multimodal(
            context=NS(),
            settings=settings,
            batch=batch,
            intent="开心地夸赞对方",
            laya_service=gd2_svc,
        )
        self.assertIsNotNone(ordered)
        # Exactly 1 single HTTP/classify call for all 4 stickers!
        self.assertEqual(len(gd2_svc.calls), 1)
        self.assertEqual(gd2_svc.calls[0]["image_resolution"], "low")
        # Winning best_sticker ("s2" -> stk-2) is prioritized first!
        self.assertEqual(ordered[0][0][0]["id"], "stk-2")
        self.assertEqual(ordered[0][1]["state"], "passed")
        self.assertEqual(ordered[0][1]["engine"], "decision_multimodal_batch")
        self.assertEqual(ordered[0][1]["batch_size"], 4)
        # Rejected s1 is marked rejected cleanly.
        by_id = {cand["id"]: rev for (cand, _it, _s), rev in ordered}
        self.assertEqual(by_id["stk-1"]["state"], "rejected")

    async def test_batch_returns_none_gracefully_for_vlm_only_or_text_fallback(self) -> None:
        batch = [
            ({"id": f"stk-{i}", "revision": 1, "basis": "embedding"}, {"id": f"stk-{i}", "revision": 1}, 0.5)
            for i in range(2)
        ]
        # Text-only jev-latest returning skipped -> _review_batch_via_gd2_multimodal returns None cleanly!
        failing_svc = _RecordingGD2Service(mode="remote", multimodal=False, single_question=True)
        failing_svc.classify_questions = AsyncMock(return_value={"status": "skipped", "reason": "laya_multimodal_unsupported"})
        lib = object.__new__(ReactionLibrary)
        lib.store = NS(settings=lambda: {"vision_review": True, "vision_review_engine": "auto", "timeout_seconds": 8})
        lib.captured = lambda _item: NS()
        lib._visual_urls = lambda _cap: [TINY_PNG_URI]
        res = await lib._review_batch_via_gd2_multimodal(
            context=NS(), settings=NS(vision_verify_mode="always"), batch=batch, intent="hi", laya_service=failing_svc,
        )
        self.assertIsNone(res)


class TurnIntentPiggybackImagesAndConfidencesTests(unittest.IsolatedAsyncioTestCase):
    async def test_piggybacked_gates_incoming_images_and_head_confidences_in_1_call(self) -> None:
        def _builder(questions, _images):
            answers = {
                "turn_posture": {"type": "choice", "choice": "playful", "answer_confidence": 0.93},
                "media_request": {"type": "choice", "choice": "none", "answer_confidence": 0.98},
                "turn_tone": {"type": "choice", "choice": "warm", "answer_confidence": 0.87},
                "memory_recall_need": {"type": "choice", "choice": "none", "answer_confidence": 0.95},
            }
            if "harassment_triage" in questions:
                answers["harassment_triage"] = {"type": "choice", "choice": "playful", "answer_confidence": 0.91}
            if "qq_reaction_emoji" in questions:
                answers["qq_reaction_emoji"] = {"type": "choice", "choice": "celebrate", "answer_confidence": 0.89}
            if "sticker_appropriate" in questions:
                answers["sticker_appropriate"] = {"type": "choice", "choice": "appropriate", "answer_confidence": 0.92}
            return answers

        # 1) Single incoming image -> resolution="medium" + all piggybacked gates in 1 call!
        gd2_svc = _RecordingGD2Service(answer_builder=_builder)
        captured_1 = NS(event_id="ev-1", text="你看我抽卡出金啦！", images=(_captured_image(0),), audios=(), videos=())
        prepared: dict = {}
        bundle = await prepare_turn_intent_bundle(
            captured=captured_1,
            prepared=prepared,
            scope_kind="private",
            user_text="你看我抽卡出金啦！",
            active_capabilities=("reactions", "qq_reaction"),
            include_harassment_triage=True,
            include_qq_reaction_emoji=True,
            include_sticker_appropriate=True,
            service=gd2_svc,
            at=datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc),
        )
        self.assertIsNotNone(bundle)
        self.assertEqual(len(gd2_svc.calls), 1)
        self.assertEqual(len(gd2_svc.calls[0]["images"]), 1)
        self.assertEqual(gd2_svc.calls[0]["images"][0]["resolution"], "medium")
        self.assertEqual(gd2_svc.calls[0]["image_resolution"], "medium")

        # Calibrated head_confidences preserved across ALL heads + survive to_dict/coerce round-trip!
        self.assertAlmostEqual(bundle.confidence_for("memory_recall_need"), 0.95, places=4)
        self.assertAlmostEqual(bundle.confidence_for("harassment_triage"), 0.91, places=4)
        self.assertAlmostEqual(bundle.confidence_for("qq_reaction_emoji"), 0.89, places=4)
        self.assertAlmostEqual(bundle.confidence_for("sticker_appropriate"), 0.92, places=4)
        rehydrated = coerce_turn_intent_bundle(bundle.to_dict())
        self.assertIsNotNone(rehydrated)
        self.assertEqual(rehydrated.head_confidences, bundle.head_confidences)
        self.assertEqual(rehydrated.qq_reaction_emoji, "celebrate")
        self.assertEqual(rehydrated.harassment_triage, "playful")
        self.assertEqual(rehydrated.sticker_appropriate, "appropriate")

        # Downstream consumers reuse piggybacked heads with 0 EXTRA HTTP CALLS!
        never_call_svc = NS(
            classify_questions=AsyncMock(side_effect=AssertionError("must not fire extra Laya call")),
            classify_multimodal_gate=AsyncMock(side_effect=AssertionError("must not fire extra Laya call")),
        )
        h_res = await classify_harassment_boundary(
            "你看我抽卡出金啦！", laya_service=never_call_svc, turn_intent_bundle=bundle,
        )
        self.assertEqual(h_res["status"], "ok")
        self.assertEqual(h_res["category"], "playful")
        self.assertEqual(h_res["engine"], "laya_bundle")
        self.assertAlmostEqual(h_res["confidence"], 0.91, places=4)

        fake_ev = NS(get_extra=lambda k, d=None: bundle if k == "_companion_v2_laya_turn_bundle" else d)
        emoji_id, emoji_src = await pick_pre_reply_emoji(
            fake_ev,
            {"emoji_id": 212, "picker_mode": "auto_jev", "semantics_mode": "auto", "scope": "all"},
            laya_service=never_call_svc,
        )
        self.assertEqual(emoji_id, MOOD_EMOJI_MAP["celebrate"])
        self.assertEqual(emoji_src, "bundle:celebrate")

        stk_decision = await evaluate_sticker_gate(
            user_text="你看我抽卡出金啦！",
            turn_intent_bundle=bundle,
            engine="auto_jev",
            laya_service=never_call_svc,
        )
        self.assertTrue(stk_decision.allow)
        self.assertEqual(stk_decision.tier, "laya_bundle")

        # 2) Two incoming images -> resolution="low" (256 tok/img), capped at 2 even if 3 attached!
        gd2_svc2 = _RecordingGD2Service(answer_builder=_builder)
        captured_3 = NS(
            event_id="ev-2",
            text="对比这两张图",
            images=(_captured_image(0), _captured_image(1), _captured_image(2)),
            audios=(),
            videos=(),
        )
        bundle2 = await prepare_turn_intent_bundle(
            captured=captured_3,
            scope_kind="private",
            user_text="对比这两张图",
            service=gd2_svc2,
            at=datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc),
        )
        self.assertIsNotNone(bundle2)
        self.assertEqual(len(gd2_svc2.calls), 1)
        self.assertEqual(len(gd2_svc2.calls[0]["images"]), 2)
        self.assertTrue(all(img["resolution"] == "low" for img in gd2_svc2.calls[0]["images"]))

        # 3) Group repeat piggyback consumed with 0 extra RTT!
        group_bundle = parse_turn_intent_bundle(
            {
                "answers": {
                    "turn_posture": {"type": "choice", "choice": "serious", "answer_confidence": 0.92},
                    "media_request": {"type": "choice", "choice": "none", "answer_confidence": 0.99},
                    "turn_tone": {"type": "choice", "choice": "upset", "answer_confidence": 0.88},
                    "memory_recall_need": {"type": "choice", "choice": "none", "answer_confidence": 0.94},
                    "group_repeat_worthy": {"type": "choice", "choice": "skip_serious", "answer_confidence": 0.95},
                }
            },
            scope_kind="group",
        )
        rep = await evaluate_group_repeat_worthiness(
            "服务器又挂了", laya_service=never_call_svc, turn_intent_bundle=group_bundle,
        )
        self.assertEqual(rep["status"], "ok")
        self.assertFalse(rep["allow"])
        self.assertEqual(rep["source"], "laya_bundle")

    async def test_text_only_jev_skips_images_and_mm_unsupported_retries_text_only(self) -> None:
        def _builder(_questions, _images):
            return {
                "turn_posture": {"type": "choice", "choice": "casual", "answer_confidence": 0.9},
                "media_request": {"type": "choice", "choice": "none", "answer_confidence": 0.95},
                "turn_tone": {"type": "choice", "choice": "neutral", "answer_confidence": 0.9},
                "memory_recall_need": {"type": "choice", "choice": "light", "answer_confidence": 0.85},
            }

        # Text-only jev-latest does NOT attach images to TurnIntentBundle!
        jev_svc = _RecordingGD2Service(mode="remote", multimodal=False, single_question=True, max_questions=16, answer_builder=_builder)
        captured = NS(event_id="ev-jev", text="看图", images=(_captured_image(0),), audios=(), videos=())
        bundle = await prepare_turn_intent_bundle(
            captured=captured, scope_kind="private", user_text="看图", service=jev_svc,
        )
        self.assertIsNotNone(bundle)
        self.assertEqual(len(jev_svc.calls), 1)
        self.assertIsNone(jev_svc.calls[0]["images"])

        # Multimodal backend returning laya_multimodal_unsupported cleanly retries once text-only!
        flaky_mm = _RecordingGD2Service(answer_builder=_builder, fail_mm_once=True)
        bundle_retry = await prepare_turn_intent_bundle(
            captured=captured, scope_kind="private", user_text="看图", service=flaky_mm,
        )
        self.assertIsNotNone(bundle_retry)
        self.assertEqual(len(flaky_mm.calls), 2)
        self.assertIsNotNone(flaky_mm.calls[0]["images"])
        self.assertIsNone(flaky_mm.calls[1]["images"])


class ScreenAndQzoneVisualGatesTests(unittest.IsolatedAsyncioTestCase):
    async def test_screen_gd2_pregate_skips_idle_and_fails_open_when_unavailable_or_active(self) -> None:
        # 1) High-confidence idle_unchanged -> skip_vlm=True at resolution="low"
        svc_idle = _RecordingGD2Service(
            answer_builder=lambda _q, _imgs: {
                "screen_activity_worthy": {"type": "choice", "choice": "idle_unchanged", "answer_confidence": 0.94}
            }
        )
        res_idle = await pregate_screen_image_with_gd2(TINY_PNG, "image/png", laya_service=svc_idle, purpose="glance")
        self.assertTrue(res_idle["skip_vlm"])
        self.assertEqual(res_idle["verdict"], "idle_unchanged")
        self.assertEqual(len(svc_idle.calls), 1)
        self.assertEqual(svc_idle.calls[0]["image_resolution"], "low")
        self.assertEqual(svc_idle.calls[0]["images"][0]["resolution"], "low")

        # 2) Meaningful activity -> allow VLM
        svc_active = _RecordingGD2Service(
            answer_builder=lambda _q, _imgs: {
                "screen_activity_worthy": {"type": "choice", "choice": "meaningful_activity", "answer_confidence": 0.91}
            }
        )
        res_active = await pregate_screen_image_with_gd2(TINY_PNG, "image/png", laya_service=svc_active)
        self.assertFalse(res_active["skip_vlm"])

        # 3) Low confidence idle -> fail open to VLM!
        svc_low = _RecordingGD2Service(
            answer_builder=lambda _q, _imgs: {
                "screen_activity_worthy": {"type": "choice", "choice": "idle_unchanged", "answer_confidence": 0.62}
            }
        )
        res_low = await pregate_screen_image_with_gd2(TINY_PNG, "image/png", laya_service=svc_low)
        self.assertFalse(res_low["skip_vlm"])

        # 4) Text-only jev-latest OR unavailable OR exception -> fail open to VLM!
        svc_jev = _RecordingGD2Service(mode="remote", multimodal=False)
        self.assertFalse((await pregate_screen_image_with_gd2(TINY_PNG, "image/png", laya_service=svc_jev))["skip_vlm"])
        self.assertFalse((await pregate_screen_image_with_gd2(TINY_PNG, "image/png", laya_service=None))["skip_vlm"])

        svc_err = _RecordingGD2Service()
        svc_err.classify_questions = AsyncMock(side_effect=RuntimeError("boom"))
        self.assertFalse((await pregate_screen_image_with_gd2(TINY_PNG, "image/png", laya_service=svc_err))["skip_vlm"])

    async def test_qzone_hybrid_gate_attaches_low_res_image_on_gd2_and_falls_back_on_jev(self) -> None:
        # 1) GD2 multimodal active -> attaches post image at resolution="low"
        gd2_svc = _RecordingGD2Service(
            answer_builder=lambda _q, _imgs: {
                "draft_quality": {"type": "choice", "choice": "natural_moment", "answer_confidence": 0.92}
            }
        )
        gate = QzoneHybridGate(laya_resolver=lambda _ctx: gd2_svc)
        res = await gate.screen_draft(
            NS(),
            {"qzone_gate_engine": "auto_jev"},
            text="傍晚的风好舒服",
            images=[TINY_PNG],
        )
        self.assertEqual(res.choice, "natural_moment")
        self.assertEqual(res.tier, "jev")
        self.assertEqual(len(gd2_svc.calls), 1)
        self.assertEqual(gd2_svc.calls[0]["image_resolution"], "low")
        self.assertEqual(gd2_svc.calls[0]["images"][0]["resolution"], "low")
        self.assertEqual(len(gd2_svc.qzone_text_calls), 0)

        # 2) Text-only jev-latest -> skips image upload and uses classify_qzone_gate cleanly!
        jev_svc = _RecordingGD2Service(mode="remote", multimodal=False)
        gate_jev = QzoneHybridGate(laya_resolver=lambda _ctx: jev_svc)
        res_jev = await gate_jev.triage_comment(
            NS(),
            {"qzone_gate_engine": "auto_jev"},
            post_text="拍到了晚霞",
            comment_text="好好看！",
            post_images=[TINY_PNG_URI],
        )
        self.assertEqual(res_jev.choice, "reply")
        self.assertEqual(len(jev_svc.calls), 0)
        self.assertEqual(len(jev_svc.qzone_text_calls), 1)


class PersonaJudgeMultiHeadPrescreenTests(unittest.IsolatedAsyncioTestCase):
    async def test_multihead_prescreen_short_circuits_and_respects_spread_aware_confidence(self) -> None:
        entry = {"purpose": "check_in", "body": "刚路过楼下看到晚霞挺好看的，你忙完没呀？", "local": {"part_of_day": "evening"}}

        # 1) Clean multi-head pass: 1 call with 4 heads (triage + 5-level score + duplicate/timing noul)
        svc_pass = _RecordingGD2Service(
            answer_builder=lambda q, _i: {
                "proactive_judge_triage": {"type": "choice", "choice": "send", "answer_confidence": 0.92},
                "proactive_draft_quality": {"type": "score", "score": 4.4, "answer_confidence": 0.88},
                "proactive_is_duplicate": {"type": "noul", "probability": 0.04, "value": False},
                "proactive_timing_ok": {"type": "noul", "probability": 0.95, "value": True},
            }
        )
        v_pass = await prescreen_proactive_draft(entry, laya_service=svc_pass, threshold=70)
        self.assertEqual(len(svc_pass.calls), 1)
        self.assertEqual(
            set(svc_pass.calls[0]["questions"].keys()),
            {"proactive_judge_triage", "proactive_draft_quality", "proactive_is_duplicate", "proactive_timing_ok"},
        )
        self.assertEqual(len(svc_pass.calls[0]["questions"]["proactive_draft_quality"]["criteria"]), 5)
        self.assertTrue(v_pass.resolved)
        self.assertEqual(v_pass.triage, "send")
        self.assertAlmostEqual(v_pass.quality_score, 4.4, places=2)
        self.assertAlmostEqual(v_pass.quality_confidence, 0.88, places=2)

        # 2) Bimodal spread-aware low confidence (0.35) escalates to full LLM even if triage="send"!
        svc_bimodal = _RecordingGD2Service(
            answer_builder=lambda q, _i: {
                "proactive_judge_triage": {"type": "choice", "choice": "send", "answer_confidence": 0.86},
                "proactive_draft_quality": {"type": "score", "score": 3.8, "answer_confidence": 0.35},
                "proactive_is_duplicate": {"type": "noul", "probability": 0.08, "value": False},
                "proactive_timing_ok": {"type": "noul", "probability": 0.90, "value": True},
            }
        )
        v_bimodal = await prescreen_proactive_draft(entry, laya_service=svc_bimodal, threshold=70)
        self.assertFalse(v_bimodal.resolved)

        # 3) High-probability duplicate noul escalates as soft signal (never unilateral hard drop)!
        svc_dup = _RecordingGD2Service(
            answer_builder=lambda q, _i: {
                "proactive_judge_triage": {"type": "choice", "choice": "send", "answer_confidence": 0.80},
                "proactive_draft_quality": {"type": "score", "score": 3.6, "answer_confidence": 0.70},
                "proactive_is_duplicate": {"type": "noul", "probability": 0.94, "value": True},
                "proactive_timing_ok": {"type": "noul", "probability": 0.85, "value": True},
            }
        )
        v_dup = await prescreen_proactive_draft(entry, laya_service=svc_dup, threshold=70)
        self.assertFalse(v_dup.resolved)
        self.assertEqual(v_dup.triage, "drop")
        self.assertAlmostEqual(v_dup.is_duplicate_prob, 0.94, places=2)

        # 4) Bad timing noul (0.05) escalates as soft signal (never unilateral hard drop)!
        svc_timing = _RecordingGD2Service(
            answer_builder=lambda q, _i: {
                "proactive_judge_triage": {"type": "choice", "choice": "needs_rewrite", "answer_confidence": 0.70},
                "proactive_timing_ok": {"type": "noul", "probability": 0.05, "value": False},
            }
        )
        v_timing = await prescreen_proactive_draft(entry, laya_service=svc_timing, threshold=70)
        self.assertFalse(v_timing.resolved)
        self.assertEqual(v_timing.triage, "drop")
        self.assertAlmostEqual(v_timing.timing_ok_prob, 0.05, places=2)

        # 5) Legacy text-only jev-latest returning only proactive_judge_triage still works cleanly!
        svc_legacy = _RecordingGD2Service(
            mode="remote",
            multimodal=False,
            answer_builder=lambda q, _i: {
                "proactive_judge_triage": {"type": "choice", "choice": "send", "answer_confidence": 0.91},
            },
        )
        v_legacy = await prescreen_proactive_draft(entry, laya_service=svc_legacy, threshold=70)
        self.assertTrue(v_legacy.resolved)
        self.assertEqual(v_legacy.triage, "send")
        self.assertIsNone(v_legacy.quality_score)


if __name__ == "__main__":
    unittest.main()
