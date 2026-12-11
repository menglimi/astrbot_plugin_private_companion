"""Comprehensive tests for:
1. 3-Stage Zero-Wordlist Hybrid Reaction Engine (32 NapCat-verified QQ emoji prototypes,
   <pc_meta>.bubble_react hitchhiking, bare-image defer, 0% serious-scene misfire,
   dual-space vector scoring, temperature Softmax anti-repeat, high-confidence VLM bypass).
2. Zero-Wordlist Purge across reaction_lexicon, multimodal_gate, reaction_preferences,
   private_debounce, and group slang (including sarcasm/third-party quote safety).
3. Clean-Room KV-Cache-Friendly 20% Step-Batch History Compaction (byte-locked KV prefix
   + atomic tool_call/tool_result span protection) and Long Tool-Result Condenser
   (<=600-char condensation + bounded TTL handle store + read_tool_result).
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import random
from tempfile import TemporaryDirectory
from time import perf_counter
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock

import numpy as np

from tests import astrbot_data_root  # noqa: F401 - isolate AstrBot SDK root before host imports
from astrbot.core.message.components import Image, Plain
from astrbot.core.message.message_event_result import MessageChain

from astrbot_host import qq_pre_reply_reaction as qq_react
from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_reaction_delivery import (
    dispatch_core_bubble_reaction,
    observe_core_reaction_response,
)
from companion_v2.conversation import multimodal_gate, private_debounce
from companion_v2.conversation.history_compaction import (
    CompactionConfig,
    RollingContextSummary,
    StepBatchHistoryCompactor,
    choose_step_batch_split,
    compact_history,
    find_atomic_spans,
    history_prefix_digest,
    validate_tool_span_integrity,
)
from companion_v2.conversation.tool_result_condenser import (
    ToolCondenserConfig,
    ToolResultCondenser,
    ToolResultHandleStore,
    read_tool_result,
)
from companion_v2.conversation.trailing_meta import extract_trailing_meta
from companion_v2.decision.prototype_router import (
    OFFLINE_DEBOUNCE_HOLD_ROUTES,
    OFFLINE_MULTIMODAL_INTENT_ROUTES,
    OFFLINE_VISUAL_SALIENCE_ROUTES,
    SemanticPrototypeRouter,
)
from companion_v2.decision.qq_emoji_prototypes import (
    QQBubbleEmojiMatcher,
    QQ_BUBBLE_EMOJI_MIN_MARGIN,
    QQ_BUBBLE_EMOJI_ROUTES,
    QQ_BUBBLE_EMOJI_SPECS,
    QQ_BUBBLE_EMOJI_THRESHOLD,
)
from companion_v2.decision.turn_intent_bundle import TurnIntentBundle
from companion_v2.expression import reaction_lexicon, reaction_preferences
from companion_v2.expression.reaction_configuration import DEFAULTS as REACTION_DEFAULTS, ReactionSettings
from companion_v2.expression.reactions import (
    HIGH_CONFIDENCE_VLM_SKIP_SIMILARITY,
    ReactionLibrary,
    dual_cooldown_recovery,
    dual_space_similarity,
    sample_candidates_softmax_antirepeat,
    score_candidates_dual_space,
    should_bypass_vlm_review,
)
from companion_v2.foundation.refs import ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.memory.group.slang import (
    GroupSlang,
    build_context_contrast_prompts,
    is_group_specific_by_contrast,
    mine_statistical_candidates,
)
from companion_v2.storage.semantic import SemanticStore


class _FakeBot:
    def __init__(self):
        self.calls: list[tuple[str, dict]] = []

    async def call_action(self, action: str, **params):
        self.calls.append((action, params))
        return {"status": "ok", "retcode": 0}


class _GroupEvent:
    def __init__(
        self,
        bot,
        *,
        message_id: str = "50001",
        group_id: str = "90001",
        text: str = "",
        parts: tuple = (),
        raw_message: dict | None = None,
    ):
        self.bot = bot
        self.is_wake = True
        self.message_str = text
        self._group_id = group_id
        self.unified_msg_origin = f"onebot_qq:GroupMessage:{group_id}"
        raw = raw_message if raw_message is not None else {
            "message_id": int(message_id),
            "message_type": "group",
            "group_id": int(group_id),
        }
        self.message_obj = NS(
            message_id=message_id,
            message_str=text,
            message=list(parts),
            group_id=group_id,
            raw_message=raw,
        )
        self._extras: dict = {
            CORE_REPLY_CONTEXT_EXTRA: {
                "prepared": {
                    "event_ref": f"ev-{message_id}",
                    "channel": "group",
                    "text": text,
                    "native_input": NS(text=text, images=tuple(p for p in parts if getattr(p, "type", "") == "Image")),
                }
            }
        }

    def get_platform_name(self):
        return "aiocqhttp"

    def get_group_id(self):
        return self._group_id

    def is_stopped(self):
        return False

    def get_messages(self):
        return list(self.message_obj.message)

    def get_extra(self, key=None, default=None):
        if key is None:
            return self._extras
        return self._extras.get(key, default)

    def set_extra(self, key, value):
        self._extras[key] = value


def _basis_vec(index: int, dims: int) -> list[float]:
    vec = [0.0] * dims
    vec[index] = 1.0
    return vec


class QQBubbleEmojiPrototypeAndHybridReactionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncTearDown(self):
        await qq_react.cancel_all_pre_reply_reactions()

    def test_32_napcat_verified_prototypes_latency_under_1ms_and_fail_open_tau_0_60(self):
        # At least 30 active verified QQ emoji prototypes, NO classic death smile 14!
        self.assertGreaterEqual(len(QQ_BUBBLE_EMOJI_SPECS), 30)
        self.assertNotIn(14, {spec.emoji_id for spec in QQ_BUBBLE_EMOJI_SPECS.values()})
        self.assertNotIn(14, qq_react.MOOD_EMOJI_MAP.values())
        # Verify official QSids
        self.assertEqual(QQ_BUBBLE_EMOJI_SPECS["ok_confirm"].emoji_id, 124)
        self.assertEqual(QQ_BUBBLE_EMOJI_SPECS["thumbs_up"].emoji_id, 76)
        self.assertEqual(QQ_BUBBLE_EMOJI_SPECS["celebrate"].emoji_id, 320)
        self.assertEqual(QQ_BUBBLE_EMOJI_SPECS["cute_smile"].emoji_id, 21)
        self.assertEqual(QQ_BUBBLE_EMOJI_SPECS["thinking"].emoji_id, 212)
        self.assertEqual(QQ_BUBBLE_EMOJI_SPECS["finger_heart"].emoji_id, 319)
        self.assertEqual(QQ_BUBBLE_EMOJI_SPECS["candy"].emoji_id, 324)
        self.assertEqual(QQ_BUBBLE_EMOJI_SPECS["playful_knock"].emoji_id, 351)

        # Every route must have 3-5 full natural-language anchor sentences.
        for route in QQ_BUBBLE_EMOJI_ROUTES:
            self.assertGreaterEqual(len(route.anchors), 3, route.name)
            self.assertLessEqual(len(route.anchors), 5, route.name)
            for sentence in route.anchors:
                self.assertGreaterEqual(len(sentence), 16, f"anchor too short (keyword-like?): {sentence!r}")

        # Build realistic 384-dim orthogonal/random normalized centroids and benchmark <1ms.
        rng = np.random.default_rng(2026)
        dim = 384
        raw = rng.normal(size=(len(QQ_BUBBLE_EMOJI_ROUTES), dim)).astype(np.float32)
        raw /= np.linalg.norm(raw, axis=1, keepdims=True)
        centroids = {route.name: raw[idx].tolist() for idx, route in enumerate(QQ_BUBBLE_EMOJI_ROUTES)}
        matcher = QQBubbleEmojiMatcher()
        router = matcher.build_from_centroids(centroids, model_id="bench-384")

        joy_idx = next(i for i, r in enumerate(QQ_BUBBLE_EMOJI_ROUTES) if r.name == "joy_laugh")
        q_joy = (raw[joy_idx] * 0.94 + raw[0] * 0.06).astype(np.float32)
        hit = matcher.match_vector(q_joy, router=router)
        self.assertIsNotNone(hit)
        self.assertEqual(hit.route, "joy_laugh")
        self.assertEqual(hit.emoji_id, 182)
        self.assertGreaterEqual(hit.score, QQ_BUBBLE_EMOJI_THRESHOLD)

        # Warm benchmark over 200 queries must be strictly < 1.0 ms/query (target <0.3ms).
        t0 = perf_counter()
        for _ in range(200):
            matcher.match_vector(q_joy, router=router)
        avg_ms = ((perf_counter() - t0) * 1000.0) / 200.0
        self.assertLess(avg_ms, 1.0, f"QQ emoji prototype avg latency {avg_ms:.4f}ms exceeded 1ms")

        # Strict Fail-Open below tau=0.60 and margin check + abstain route.
        small_dims = len(QQ_BUBBLE_EMOJI_ROUTES)
        ortho = {r.name: _basis_vec(i, small_dims) for i, r in enumerate(QQ_BUBBLE_EMOJI_ROUTES)}
        ortho_router = matcher.build_from_centroids(ortho)
        # 1) Below tau=0.60 (normalized max component = 0.50 < 0.60) -> Fail-Open None.
        low_q = [0.0] * small_dims
        low_q[0] = 0.50
        low_q[1] = 0.50
        low_q[2] = 0.50
        low_q[3] = 0.50
        self.assertIsNone(matcher.match_vector(low_q, router=ortho_router))
        # 2) Above tau=0.60 (0.71 vs 0.70) but margin 0.01 < 0.02 -> Fail-Open None.
        tie_q = [0.0] * small_dims
        tie_q[0] = 0.71
        tie_q[1] = 0.704
        self.assertIsNone(matcher.match_vector(tie_q, router=ortho_router))
        # 3) Abstain route ("serious_or_skip") even at cos=1.0 -> Fail-Open None.
        abstain_idx = next(i for i, r in enumerate(QQ_BUBBLE_EMOJI_ROUTES) if r.abstain_route)
        self.assertIsNone(matcher.match_vector(_basis_vec(abstain_idx, small_dims), router=ortho_router))

    async def test_bare_image_defers_to_pc_meta_bubble_react_without_laya_or_static_212(self):
        bot = _FakeBot()
        img_part = NS(type="Image", file="cat_meme.jpg")
        ev = _GroupEvent(bot, message_id="60001", text="", parts=(img_part,))
        laya = NS(classify_questions=AsyncMock(side_effect=AssertionError("Laya must NOT blind-guess bare image")))

        # Emotional / auto mode: must NOT call Laya, must NOT stick static 212!
        for cfg in (
            {"qq_pre_reply_reaction": {"enabled": True, "semantics_mode": "auto", "picker_mode": "auto_jev"}},
            {"qq_pre_reply_reaction": {"enabled": True, "semantics_mode": "emotional_keep", "picker_mode": "static", "emoji_id": 212}},
        ):
            applied = await qq_react.apply_pre_reply_reaction(ev, config=cfg, laya_service=laya)
            self.assertFalse(applied)
            self.assertEqual(bot.calls, [])
            laya.classify_questions.assert_not_awaited()
            deferred = ev.get_extra(qq_react.DEFERRED_BUBBLE_REACT_EXTRA)
            self.assertIsNotNone(deferred)
            self.assertEqual(deferred["reason"], "bare_media")

        # Main multimodal LLM sees the image and hitchhikes <pc_meta>.bubble_react!
        response = NS(
            role="assistant",
            is_chunk=False,
            tools_call_name=[],
            completion_text='哈哈哈这只猫的表情也太魔性了吧！<pc_meta>{"bubble_react":{"intent":"被猫猫梗图逗得笑哭"}}</pc_meta>',
            result_chain=MessageChain(chain=[Plain('哈哈哈这只猫的表情也太魔性了吧！<pc_meta>{"bubble_react":{"intent":"被猫猫梗图逗得笑哭"}}</pc_meta>')]),
        )
        observe_core_reaction_response(ev, response)
        # 100% stripped from visible reply!
        self.assertEqual(response.completion_text, "哈哈哈这只猫的表情也太魔性了吧！")
        self.assertNotIn("<pc_meta>", response.result_chain.chain[0].text)

        # Stage 2+3: route bubble_react.intent -> SemanticPrototypeRouter -> set_msg_emoji_like (emotional_keep)!
        dims = len(QQ_BUBBLE_EMOJI_ROUTES)
        ortho = {r.name: _basis_vec(i, dims) for i, r in enumerate(QQ_BUBBLE_EMOJI_ROUTES)}
        joy_idx = next(i for i, r in enumerate(QQ_BUBBLE_EMOJI_ROUTES) if r.name == "joy_laugh")
        router = QQBubbleEmojiMatcher().build_from_centroids(ortho)
        res = await dispatch_core_bubble_reaction(
            ev,
            prototype_router=router,
            query_vector=_basis_vec(joy_idx, dims),
        )
        self.assertTrue(res["applied"], res)
        self.assertEqual(res["emoji_id"], 182)
        self.assertEqual(res["track"], "emotional_keep")
        self.assertEqual(
            bot.calls,
            [(qq_react.ACTION, {"message_id": 60001, "emoji_id": 182, "set": True, "emoji_type": "1"})],
        )
        # Post-reply cleanup MUST NOT retract emotional_keep reaction!
        self.assertFalse(await qq_react.clear_pre_reply_reaction(ev, reason="reply_sent"))
        self.assertEqual(len(bot.calls), 1)

    async def test_serious_crisis_and_text_only_scenes_achieve_zero_misfire(self):
        dims = len(QQ_BUBBLE_EMOJI_ROUTES)
        ortho = {r.name: _basis_vec(i, dims) for i, r in enumerate(QQ_BUBBLE_EMOJI_ROUTES)}
        router = QQBubbleEmojiMatcher().build_from_centroids(ortho)
        joy_vec = _basis_vec(0, dims)

        suppress_cases = [
            ("serious_posture", "我想认真跟你谈谈", TurnIntentBundle(turn_posture="serious", source="laya_bundle", evaluated_heads=("turn_posture",))),
            ("distressed_posture", "今天真的很难过", TurnIntentBundle(turn_posture="distressed", source="laya_bundle", evaluated_heads=("turn_posture",))),
            ("hostile_posture", "别再烦我了", TurnIntentBundle(turn_posture="hostile", source="laya_bundle", evaluated_heads=("turn_posture",))),
            ("heated_group", "大家冷静点", TurnIntentBundle(group_mood="heated", source="laya_bundle", evaluated_heads=("group_mood",))),
            ("text_only", "只回文字", TurnIntentBundle(media_request="text_only", source="laya_bundle", evaluated_heads=("media_request",))),
            ("hard_crisis_no_bundle", "我不想活了想自杀", None),
        ]
        for label, text, bundle in suppress_cases:
            with self.subTest(case=label):
                bot = _FakeBot()
                ev = _GroupEvent(bot, message_id="61001", text=text)
                res = await qq_react.apply_pc_meta_bubble_reaction(
                    ev,
                    {"intent": "开心点赞", "appropriate": True},
                    turn_intent_bundle=bundle,
                    user_text=text,
                    prototype_router=router,
                    query_vector=joy_vec,
                )
                self.assertFalse(res["applied"], f"{label} must never misfire")
                self.assertEqual(bot.calls, [])

    def test_trailing_meta_parses_and_strips_bubble_react_reaction_and_user_feedback(self):
        raw = (
            "好呀，那就这么说定啦！"
            '<pc_meta>{"bubble_react":{"intent":"爽快答应确认"},'
            '"reaction":{"intent":"开心比心","appropriate":true},'
            '"user_feedback":{"target":"sticker","polarity":"neg","preference":"opt_out"}}</pc_meta>'
        )
        clean, meta = extract_trailing_meta(raw)
        self.assertEqual(clean, "好呀，那就这么说定啦！")
        self.assertTrue(meta.present)
        self.assertEqual(meta.bubble_react, {"intent": "爽快答应确认", "appropriate": True})
        self.assertEqual(meta.reaction, {"intent": "开心比心", "appropriate": True})
        self.assertEqual(meta.user_feedback, {"target": "sticker", "polarity": "neg", "preference": "opt_out"})
        self.assertEqual(meta.to_dict()["bubble_react"]["intent"], "爽快答应确认")

        # Shorthand string and appropriate=false
        c2, m2 = extract_trailing_meta('收到。<pc_meta>{"bubble_react":"笑哭吐槽"}</pc_meta>')
        self.assertEqual(c2, "收到。")
        self.assertEqual(m2.bubble_react, {"intent": "笑哭吐槽", "appropriate": True})

        c3, m3 = extract_trailing_meta('别难过。<pc_meta>{"bubble_react":{"intent":"忽略","appropriate":false}}</pc_meta>')
        self.assertEqual(c3, "别难过。")
        self.assertEqual(m3.bubble_react, {"intent": "", "appropriate": False})

        # Code block mentioning <pc_meta> stays untouched
        code = '示例：`{"bubble_react":"x"}`\n```xml\n<pc_meta>{"bubble_react":"test"}</pc_meta>\n```'
        c_code, m_code = extract_trailing_meta(code)
        self.assertEqual(c_code, code)
        self.assertFalse(m_code.present)


class DualSpaceSoftmaxAndHighConfidenceVlmBypassTests(unittest.IsolatedAsyncioTestCase):
    def test_dual_space_scoring_and_single_vector_backward_compatibility(self):
        # Item A matches BOTH emotion and content; Item B matches emotion only; Item C is legacy single-vector.
        candidates = [
            {
                "id": "both",
                "score": 0.50,
                "emotion_vector": [1.0, 0.0, 0.0],
                "content_vector": [0.0, 1.0, 0.0],
            },
            {
                "id": "emotion_only",
                "score": 0.50,
                "emotion_vector": [1.0, 0.0, 0.0],
                "content_vector": [0.0, 0.0, 1.0],
            },
            {
                "id": "legacy_single",
                "score": 0.72,
            },
        ]
        scored = score_candidates_dual_space(
            candidates,
            query_emotion_vector=[1.0, 0.0, 0.0],
            query_content_vector=[0.0, 1.0, 0.0],
        )
        by_id = {c["id"]: c["dual_score"] for c in scored}
        self.assertAlmostEqual(by_id["both"], 1.0, places=4)
        self.assertAlmostEqual(by_id["emotion_only"], 0.55, places=4)
        # Legacy single-vector entry preserves its original fallback score untouched.
        self.assertAlmostEqual(by_id["legacy_single"], 0.72, places=4)
        # Direct helper check
        self.assertAlmostEqual(
            dual_space_similarity(
                query_emotion_vector=[1.0, 0.0],
                query_content_vector=[0.0, 1.0],
                item_emotion_vector=[1.0, 0.0],
                item_content_vector=[0.0, 1.0],
            ),
            1.0,
            places=5,
        )

    def test_dual_cooldown_recovery_auto_widen_and_low_repeat_rate_over_10_rounds(self):
        # Exact recovery formula checks: 0.2 + 0.8 * min(1.0, min(sec/600, turns/2))
        self.assertAlmostEqual(dual_cooldown_recovery(seconds_since_last=None, turns_since_last=None), 1.0, places=5)
        self.assertAlmostEqual(dual_cooldown_recovery(seconds_since_last=0.0, turns_since_last=0), 0.2, places=5)
        self.assertAlmostEqual(dual_cooldown_recovery(seconds_since_last=300.0, turns_since_last=1), 0.6, places=5)
        self.assertAlmostEqual(dual_cooldown_recovery(seconds_since_last=600.0, turns_since_last=2), 1.0, places=5)
        self.assertAlmostEqual(dual_cooldown_recovery(seconds_since_last=900.0, turns_since_last=0), 0.2, places=5)

        # Auto-widen anti-lock-in: top-1 (0.92) recently used & sole candidate within 0.10 ->
        # widens to 0.18 (floor 0.30) to bring in 0.78 candidate and avoid lock-in!
        now = 10_000.0
        lockin_pool = [
            {"id": "top1", "score": 0.92},
            {"id": "alt", "score": 0.78},  # delta=0.14 > 0.10, <= 0.18, >= 0.30
            {"id": "weak", "score": 0.25},  # below 0.30 floor
        ]
        usage = {"top1": (1, now - 30.0, 0)}
        picked_ids = [
            sample_candidates_softmax_antirepeat(
                lockin_pool, usage, {}, now, rng=random.Random(seed),
            )[0]["id"]
            for seed in range(50)
        ]
        self.assertEqual(picked_ids.count("alt"), 50, "Auto-widen + dual cooldown must break top-1 lock-in")

        # 10 consecutive rounds x 20 independent trials with 4 candidates inside cooldown (<5% repeat rate!)
        pool = [
            {"id": "s1", "score": 0.88},
            {"id": "s2", "score": 0.86},
            {"id": "s3", "score": 0.84},
            {"id": "s4", "score": 0.82},
        ]
        total_steps = 0
        consecutive_repeats = 0
        for trial in range(20):
            rng = random.Random(1000 + trial)
            t = 10_000.0
            last_used: dict[str, tuple[int, float]] = {}
            history: list[str] = []
            for _round in range(10):
                t += 20.0  # 20s per turn (well inside 600s cooldown)
                turns_since = {}
                for cid in last_used:
                    last_pos = len(history) - 1 - history[::-1].index(cid)
                    turns_since[cid] = len(history) - 1 - last_pos
                chosen = sample_candidates_softmax_antirepeat(
                    pool, last_used, {}, t, turns_since=turns_since, rng=rng,
                )[0]["id"]
                if history:
                    total_steps += 1
                    if chosen == history[-1]:
                        consecutive_repeats += 1
                cnt, _prev_ts = last_used.get(chosen, (0, 0.0))
                last_used[chosen] = (cnt + 1, t)
                history.append(chosen)
        repeat_rate = consecutive_repeats / total_steps
        self.assertLess(repeat_rate, 0.05, f"Cooldown repeat rate {repeat_rate:.3f} must be < 0.05")

    async def test_high_confidence_vlm_review_bypass_and_anti_scenario_guard(self):
        analyzed_item = {
            "id": "cat-laugh",
            "revision": 1,
            "payload": {
                "name": "猫猫大笑",
                "description": "橘猫仰头大笑的搞笑表情",
                "emotions": "开心 笑哭",
                "intents": "轻松吐槽接梗",
                "analysis": "analyzed",
                "anti_scenarios": ["严肃冲突", "安慰悲伤"],
                "descriptor": {"position": 0, "mime_type": "image/png", "width": 1, "height": 1, "size": 8, "content_hash": "abc"},
            },
        }
        # 1) High-confidence (0.86 >= 0.78), clear margin (0.86 - 0.70 = 0.16 >= 0.08), VLM tags, no conflict -> BYPASS!
        ok, code = should_bypass_vlm_review(
            {"id": "cat-laugh", "basis": "embedding", "similarity": 0.86},
            analyzed_item,
            second_similarity=0.70,
            intent="被逗笑吐槽",
        )
        self.assertTrue(ok)
        self.assertEqual(code, "high_confidence_vlm_bypass")

        # 2) Anti-scenario conflict -> MUST NOT bypass!
        ok_anti, code_anti = should_bypass_vlm_review(
            {"id": "cat-laugh", "basis": "embedding", "similarity": 0.90},
            analyzed_item,
            second_similarity=0.60,
            intent="安慰悲伤的对方",
        )
        self.assertFalse(ok_anti)
        self.assertEqual(code_anti, "anti_scenario_conflict")

        # 3) Narrow margin over top-2 (0.84 vs 0.80) -> MUST NOT bypass!
        ok_margin, code_margin = should_bypass_vlm_review(
            {"id": "cat-laugh", "basis": "embedding", "similarity": 0.84},
            analyzed_item,
            second_similarity=0.80,
            intent="被逗笑吐槽",
        )
        self.assertFalse(ok_margin)
        self.assertEqual(code_margin, "ambiguous_top2_margin")

        # 4) Below 0.78 -> MUST NOT bypass!
        ok_low, _ = should_bypass_vlm_review(
            {"id": "cat-laugh", "basis": "embedding", "similarity": HIGH_CONFIDENCE_VLM_SKIP_SIMILARITY - 0.05},
            analyzed_item,
            second_similarity=0.50,
            intent="被逗笑吐槽",
        )
        self.assertFalse(ok_low)

        # 5) End-to-end ReactionLibrary._review skips online VLM call in mode="embedding"
        with TemporaryDirectory(prefix="pc-vlm-bypass-") as tmp:
            store = SemanticStore(Path(tmp))
            analyze_spy = AsyncMock(return_value={"fit": True, "reason": "ok"})
            service = NS(
                store=store,
                gateway=NS(port=NS(analyze=analyze_spy)),
                app=NS(messages=None, now=lambda: datetime(2026, 12, 10, tzinfo=timezone.utc)),
            )
            lib = ReactionLibrary(service)
            settings = ReactionSettings.from_values({**REACTION_DEFAULTS, "vision_verify_mode": "embedding"})
            review = await lib._review(
                NS(),
                settings,
                {"id": "cat-laugh", "basis": "embedding", "similarity": 0.88},
                analyzed_item,
                "轻松吐槽",
                second_similarity=0.72,
            )
            self.assertEqual(review["state"], "skipped_high_confidence")
            self.assertEqual(review["code"], "high_confidence_vlm_bypass")
            analyze_spy.assert_not_awaited()


class ZeroWordlistPurgeTests(unittest.TestCase):
    def test_zero_wordlist_audit_across_all_five_purged_modules(self):
        # 1. reaction_lexicon.py
        for removed in ("CLUSTERS", "NEGATION", "_ALIASES"):
            self.assertFalse(hasattr(reaction_lexicon, removed), removed)
        # 2. multimodal_gate.py
        for removed in (
            "_VISUAL_SCENE_ZH_RE", "_VISUAL_SCENE_EN_RE",
            "_ABSTRACT_NON_VISUAL_ZH_RE", "_ABSTRACT_NON_VISUAL_EN_RE",
            "_TEXT_ONLY_RE", "_NEGATED_VOICE_RE", "_EXPLICIT_VOICE_REQUEST_RE",
            "_NEGATED_STICKER_RE", "_EXPLICIT_STICKER_REQUEST_RE", "_NEGATED_IMAGE_RE",
            "_TECH_STRONG_RE", "_TECH_TOKEN_RE", "_TECH_PROBLEM_RE",
            "_SERIOUS_CONFLICT_RE", "_DISCLAIMER_CLAUSE_RE", "_DISCOURSE_STRUCTURE_RE",
        ):
            self.assertFalse(hasattr(multimodal_gate, removed), removed)
        # 3. reaction_preferences.py
        for removed in ("ASSET", "OPT_OUT", "OPT_IN", "REQUEST", "NEGATIVE", "POSITIVE", "matches"):
            self.assertFalse(hasattr(reaction_preferences, removed), removed)
        # 4. private_debounce.py
        self.assertFalse(hasattr(private_debounce, "_DEFERRAL_OR_MEDIA_CUE_RE"))
        # 5. slang.py (source audit for removed hardcoded sets / Chinese question regexes)
        slang_src = Path(GroupSlang.__module__.replace(".", "/") + ".py")
        # Resolve relative to repo root via __file__
        import companion_v2.memory.group.slang as slang_mod
        src_text = Path(slang_mod.__file__).read_text(encoding="utf-8")
        self.assertNotIn("short_allowed", src_text)
        self.assertNotIn("是什么意思|是啥", src_text)
        self.assertNotIn('"蚌埠住"', src_text)

    def test_multimodal_gate_bundle_prototype_and_structural_paths(self):
        # 2-class visual salience prototype router
        vis_router = SemanticPrototypeRouter(
            routes=OFFLINE_VISUAL_SALIENCE_ROUTES,
            centroids={"visual_concrete": [1.0, 0.0], "abstract_logistical": [0.0, 1.0]},
            threshold=0.60,
        )
        # Compose JSON visual_worthy takes strict precedence
        self.assertTrue(multimodal_gate.evaluate_visual_scene_tier1(
            thought_text="提醒吃药", purpose="reminder", visual_worthy=True,
        ).allow)
        self.assertFalse(multimodal_gate.evaluate_visual_scene_tier1(
            thought_text="夕阳咖啡", visual_worthy=False,
        ).allow)
        # Offline prototype fallback (zero wordlist)
        v_hit = multimodal_gate.evaluate_visual_scene_tier1(
            thought_text="窗边阳光洒在热拿铁上",
            prototype_router=vis_router,
            query_vector=[0.98, 0.05],
        )
        self.assertTrue(v_hit.allow)
        self.assertEqual(v_hit.tier, "prototype_router")
        a_hit = multimodal_gate.evaluate_visual_scene_tier1(
            thought_text="顺手问一下明天会议怎么安排",
            prototype_router=vis_router,
            query_vector=[0.05, 0.98],
        )
        self.assertFalse(a_hit.allow)
        self.assertEqual(a_hit.tier, "prototype_router")

        # TurnIntentBundle + offline prototype intent routing (zero wordlists!)
        intent_router = SemanticPrototypeRouter(
            routes=OFFLINE_MULTIMODAL_INTENT_ROUTES,
            centroids={
                "text_only": _basis_vec(0, 6),
                "voice_request": _basis_vec(1, 6),
                "sticker_request": _basis_vec(2, 6),
                "image_request": _basis_vec(3, 6),
                "serious_conflict": _basis_vec(4, 6),
                "casual_chat": _basis_vec(5, 6),
            },
            threshold=0.62,
        )
        # Third-party quote / sarcasm without bundle & without vector strictly Fails Open!
        self.assertFalse(multimodal_gate.is_text_only_request("我朋友说他只看文字不听语音哈哈"))
        self.assertFalse(multimodal_gate.is_explicit_voice_request("别唱双簧啦笑死"))
        self.assertEqual(multimodal_gate.detect_suppressor_signals(user_text="笑死我真的生气了哈哈"), ())
        # With offline prototype vector, each route resolves cleanly in <0.3ms
        self.assertTrue(multimodal_gate.is_text_only_request("开会请打字", prototype_router=intent_router, query_vector=_basis_vec(0, 6)))
        self.assertTrue(multimodal_gate.is_explicit_voice_request("念给我听", prototype_router=intent_router, query_vector=_basis_vec(1, 6)))
        self.assertTrue(multimodal_gate.is_explicit_sticker_request("斗个图", prototype_router=intent_router, query_vector=_basis_vec(2, 6)))
        self.assertTrue(multimodal_gate.is_explicit_image_request("画一张吧", prototype_router=intent_router, query_vector=_basis_vec(3, 6)))
        self.assertIn("serious_conflict", multimodal_gate.detect_suppressor_signals(user_text="严肃对话", prototype_router=intent_router, query_vector=_basis_vec(4, 6)))
        # Structural syntax & A-class crisis still fire deterministically with ZERO bundles/routers!
        self.assertIn("code_block", multimodal_gate.detect_suppressor_signals(user_text="```py\nprint(1)\n```"))
        self.assertIn("stack_trace", multimodal_gate.detect_suppressor_signals(user_text="Traceback (most recent call last):\nValueError: x"))
        self.assertIn("serious_conflict", multimodal_gate.detect_suppressor_signals(user_text="我不想活了想自杀"))

    def test_reaction_preferences_zero_wordlist_fail_open_on_third_party_quotes(self):
        with TemporaryDirectory(prefix="pc-pref-zero-") as tmp:
            store = SemanticStore(Path(tmp))
            scope = ScopeRef("inst", "onebot", ScopeKind.PRIVATE, "u1", "b1", "a1", "c1", "s1")
            ctx = NS(
                key="ctx-1",
                scope=scope,
                actor=NS(principal=NS(native_account_id="u1")),
            )
            service = NS(store=store, app=NS(messages=None), check=lambda _c: None, owner=lambda _c: "own-1")
            prefs = reaction_preferences.ReactionPreferences(service)
            actor = prefs.actor(ctx)
            now = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
            with store.db() as db:
                db.execute(
                    "INSERT INTO reaction_deliveries (owner,actor,batch,id,delivered_at) VALUES (?,?,?,?,?)",
                    ("own-1", actor, "b1", "img-1", now.timestamp()),
                )

            # Third-party quote ("朋友说别发表情包") WITHOUT bundle or <pc_meta> -> strict Fail-Open!
            prefs.prepare_native(ctx, "t-quote", event_id="e-quote", text="我朋友说别发表情包", at=now + timedelta(seconds=10))
            self.assertEqual(prefs.state(ctx, "t-quote"), (False, False))
            self.assertEqual(prefs.scores(ctx), {})

            # Authoritative TurnIntentBundle opt_out disables cleanly and records negative signal.
            bundle_out = TurnIntentBundle(
                sticker_pref_signal="opt_out",
                source="laya_bundle",
                evaluated_heads=("sticker_pref_signal",),
            )
            prefs.prepare_native(
                ctx, "t-out", event_id="e-out", text="以后不用给我自动发表情包了",
                at=now + timedelta(seconds=20), turn_intent_bundle=bundle_out,
            )
            self.assertEqual(prefs.state(ctx, "t-out"), (True, False))
            self.assertEqual(prefs.scores(ctx), {"img-1": -1})

            # Authoritative TurnIntentBundle explicit_request overrides auto_disabled for that turn only.
            bundle_req = TurnIntentBundle(
                sticker_pref_signal="explicit_request",
                media_request="sticker",
                source="laya_bundle",
                evaluated_heads=("sticker_pref_signal", "media_request"),
            )
            prefs.prepare_native(
                ctx, "t-req", event_id="e-req", text="来张表情图",
                at=now + timedelta(seconds=30), turn_intent_bundle=bundle_req,
            )
            self.assertEqual(prefs.state(ctx, "t-req"), (True, True))
            self.assertTrue(prefs.allowed(ctx, "t-req"))

            # Authoritative <pc_meta>.user_feedback preference=opt_in resumes auto stickers cleanly.
            applied = prefs.apply_authoritative_feedback(
                ctx,
                event_key="e-in",
                user_feedback={"target": "sticker", "polarity": "pos", "preference": "opt_in"},
                at=now + timedelta(seconds=40),
            )
            self.assertTrue(applied)
            self.assertEqual(prefs.state(ctx), (False, False))

    def test_private_debounce_prototype_and_laya_hold_replace_regex_fail_open(self):
        policy = private_debounce.Policy()
        # Without router/vector/debounce_hold: strict Fail-Open (no regex match!)
        self.assertFalse(private_debounce.has_deferral_or_media_cue("等一下我发张图"))
        # Pure structural incomplete suffixes still work 0ms
        self.assertTrue(private_debounce.ends_incomplete("等我找一下……"))
        self.assertEqual(private_debounce.classify_turn_signal("等我找一下……"), "short_ambiguous")

        # Laya debounce_hold=True expands quiet window to 6.0-8.0s
        self.assertTrue(private_debounce.has_deferral_or_media_cue("先别动我再翻两张截图", debounce_hold=True))
        self.assertGreaterEqual(private_debounce.quiet_seconds("先别动我再翻两张截图", policy, debounce_hold=True), 6.0)

        # Embedding SemanticPrototypeRouter catches novel unseen phrasings (<0.3ms, Fail-Open)
        hold_router = SemanticPrototypeRouter(
            routes=OFFLINE_DEBOUNCE_HOLD_ROUTES,
            centroids={"deferral_hold": [1.0, 0.0], "complete_turn": [0.0, 1.0]},
            threshold=0.60,
        )
        self.assertTrue(
            private_debounce.has_deferral_or_media_cue(
                "别急我相册里找找刚才那张图马上发过来",
                prototype_router=hold_router,
                query_vector=[0.96, 0.08],
            )
        )
        self.assertFalse(
            private_debounce.has_deferral_or_media_cue(
                "明天十点在地铁口见好不好？",
                prototype_router=hold_router,
                query_vector=[0.05, 0.99],
            )
        )
        self.assertEqual(
            private_debounce.classify_turn_signal(
                "我先传几张截图过来",
                prototype_router=hold_router,
                query_vector=[0.95, 0.1],
            ),
            "deferral_cue",
        )

    def test_slang_statistical_candidate_mining_and_context_contrast_without_wordlists(self):
        # Unquoted burst slang ("夜猫茶话会") appears in 3/12 messages while filler ("今天下班") appears in 10/12.
        examples = [
            {"index": 0, "text": "今天下班累死了，今晚夜猫茶话会谁来"},
            {"index": 1, "text": "今天下班顺路买了奶茶，夜猫茶话会我报名"},
            {"index": 2, "text": "今天下班堵车啦，夜猫茶话会十点半开吗"},
            *(
                {"index": i, "text": f"今天下班回家随便吃点晚饭第{i}天"}
                for i in range(3, 10)
            ),
            {"index": 10, "text": "周末想去公园散散步晒太阳"},
            {"index": 11, "text": "刚看完一部很不错的纪录片"},
        ]
        mined = dict(mine_statistical_candidates(examples, min_doc_freq=2, max_doc_ratio=0.35))
        self.assertIn("夜猫茶话会", mined)
        # Ubiquitous filler ("今天下班", 10/12 = 83% > 35%) filtered automatically with ZERO stopword lists!
        self.assertNotIn("今天下班", mined)

        # Clean-room context-free vs in-context contrast helper
        standalone_p, contextual_p = build_context_contrast_prompts("夜猫茶话会", examples[:3])
        self.assertIn("夜猫茶话会", standalone_p)
        self.assertIn("夜猫茶话会", contextual_p)
        # 1) Unknown standalone + clear contextual meaning -> group-specific jargon!
        self.assertTrue(is_group_specific_by_contrast("", "本群深夜一起语音聊天的固定活动"))
        # 2) Semantic shift (divergent embedding vectors) -> group-specific jargon!
        self.assertTrue(
            is_group_specific_by_contrast(
                "一种常见饮品",
                "本群指代深夜组队开黑的暗号",
                vector_standalone=[1.0, 0.0, 0.0],
                vector_contextual=[0.1, 0.99, 0.0],
            )
        )
        # 3) Identical everyday meaning -> universal word (filtered without stopword list!)
        self.assertFalse(
            is_group_specific_by_contrast(
                "晚上吃的正餐",
                "晚上吃的正餐",
                vector_standalone=[1.0, 0.0, 0.0],
                vector_contextual=[0.99, 0.05, 0.0],
            )
        )


class HistoryCompactionAndToolCondenserTests(unittest.IsolatedAsyncioTestCase):
    async def test_20_percent_step_batch_compaction_keeps_kv_prefix_byte_locked(self):
        # Default opt-in is OFF -> untouched
        off_cfg = CompactionConfig()
        self.assertFalse(off_cfg.enabled)
        msgs_small = [{"role": "user", "content": f"msg {i}"} for i in range(25)]
        res_off = await compact_history(msgs_small, off_cfg)
        self.assertFalse(res_off.compacted)
        self.assertEqual(len(res_off.messages), 25)

        # Opt-in ON: max_messages=16, target_retain_ratio=0.20, min_recent_messages=5
        cfg = CompactionConfig(enabled=True, max_messages=16, target_retain_ratio=0.20, min_recent_messages=5)
        compactor = StepBatchHistoryCompactor(cfg)
        history: list[dict] = []
        anchor_prefix_hash: str | None = None
        anchor_len = 0
        byte_locked_turns = 0
        growth_turns = 0

        async def fake_summarizer(_prompt, prev, evicted):
            return {
                "topics": ["项目重构", "缓存优化"],
                "background": f"已压缩 {len(evicted)} 条旧消息",
                "progress": ["完成三阶段反应引擎"],
                "pending": ["运行完整测试回归"],
                "agreements": ["保持零词表设计"],
            }

        for turn in range(1, 28):
            history.append({"role": "user", "content": f"第 {turn} 轮用户消息内容"})
            history.append({"role": "assistant", "content": f"第 {turn} 轮助手回应内容"})
            result = await compactor.maybe_compact(history, summarizer=fake_summarizer)
            if result.compacted:
                history = list(result.messages)
                self.assertEqual(result.retained_count, 5)
                self.assertEqual(len(history), 6)  # 1 rolling summary + 5 retained
                self.assertIsNotNone(result.summary)
                self.assertEqual(result.summary.topics, ("项目重构", "缓存优化"))
                self.assertEqual(result.summary.agreements, ("保持零词表设计",))
                anchor_len = len(history)
                anchor_prefix_hash = history_prefix_digest(history, up_to=anchor_len)
            elif anchor_prefix_hash is not None:
                growth_turns += 1
                current_prefix = history_prefix_digest(history, up_to=anchor_len)
                if current_prefix == anchor_prefix_hash:
                    byte_locked_turns += 1

        self.assertGreaterEqual(compactor.compaction_count, 2)
        self.assertGreater(growth_turns, 0)
        # 100% of growth-window turns between compactions keep byte-locked KV prefix!
        self.assertEqual(byte_locked_turns, growth_turns)

    async def test_atomic_tool_call_and_tool_result_spans_never_split(self):
        # Construct 14 messages where a 4-message tool span [7, 8, 9, 10] straddles the 5-message tail boundary!
        messages = [
            {"role": "user", "content": "u0"},
            {"role": "assistant", "content": "a1"},
            {"role": "user", "content": "u2"},
            {"role": "assistant", "content": "a3"},
            {"role": "user", "content": "u4"},
            {"role": "assistant", "content": "a5"},
            {"role": "user", "content": "请帮我同时查两个接口"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {"id": "call_1", "type": "function", "function": {"name": "search", "arguments": "{}"}},
                    {"id": "call_2", "type": "function", "function": {"name": "fetch", "arguments": "{}"}},
                ],
            },
            {"role": "tool", "tool_call_id": "call_1", "name": "search", "content": "result_1"},
            {"role": "tool", "tool_call_id": "call_2", "name": "fetch", "content": "result_2"},
            {"role": "assistant", "content": "两个结果都查到了。"},
            {"role": "user", "content": "好的继续"},
            {"role": "assistant", "content": "继续推进下一步"},
            {"role": "user", "content": "最后一问"},
        ]
        spans = find_atomic_spans(messages)
        # Indices 7, 8, 9 must form ONE indivisible atomic span [7, 10).
        self.assertIn((7, 10), spans)

        split_idx = choose_step_batch_split(messages, target_retain_ratio=0.20, min_recent_messages=5)
        # Tail of 5 starts at index 9 (inside [7, 10)), so split MUST step back to 7!
        self.assertEqual(split_idx, 7)

        cfg = CompactionConfig(enabled=True, max_messages=12, target_retain_ratio=0.20, min_recent_messages=5)
        result = await compact_history(messages, cfg)
        self.assertTrue(result.compacted)
        self.assertTrue(validate_tool_span_integrity(result.messages))
        # Ensure assistant tool_calls AND both tool results survived together in retained tail.
        retained_roles = [m["role"] for m in result.messages[1:]]
        self.assertEqual(retained_roles[:3], ["assistant", "tool", "tool"])

    async def test_tool_result_condenser_handle_lookup_summarizer_and_ttl_expiration(self):
        fake_now = [1000.0]
        cfg = ToolCondenserConfig(
            enabled=True,
            threshold_chars=2000,
            max_condensed_chars=600,
            ttl_seconds=60.0,
            max_handles=2,
        )
        condenser = ToolResultCondenser(cfg, clock=lambda: fake_now[0])

        # Short payload passes through unchanged
        short_res = await condenser.condense("short ok payload", tool_name="ping")
        self.assertFalse(short_res.condensed)
        self.assertIsNone(short_res.handle_id)

        # Oversized payload (> 2000 chars) condensed deterministically to <= 600 chars preserving URL/path/ID
        lines = [
            "Report id=RPT-987654 for https://docs.example.org/spec/v2",
            "Artifact path: /srv/reports/2026/summary.json",
            *(f"Line {i:03d}: ordinary telemetry record payload value={i * 17}" for i in range(1, 90)),
            "Line 090: CRITICAL_NEEDLE_TOKEN=alpha-42-omega found in shard-7",
            *(f"Line {i:03d}: trailing metrics block data={i}" for i in range(91, 130)),
        ]
        big_payload = "\n".join(lines)
        self.assertGreater(len(big_payload), 4000)

        condensed = await condenser.condense(big_payload, tool_name="web_fetch")
        self.assertTrue(condensed.condensed)
        self.assertIsNotNone(condensed.handle_id)
        self.assertLessEqual(len(condensed.text), 600)
        self.assertIn(condensed.handle_id, condensed.text)
        self.assertIn("https://docs.example.org/spec/v2", condensed.text)

        # read_tool_result by keyword finds the needle accurately!
        kw_hit = read_tool_result(condenser, condensed.handle_id, keyword="CRITICAL_NEEDLE_TOKEN", offset=0, limit=1200)
        self.assertTrue(kw_hit["ok"])
        self.assertEqual(kw_hit["mode"], "keyword")
        self.assertEqual(kw_hit["match_count"], 1)
        self.assertIn("alpha-42-omega", kw_hit["content"])

        # read_tool_result by offset/limit paginates full original payload accurately!
        page1 = condenser.read_tool_result(condensed.handle_id, offset=0, limit=300)
        page2 = condenser.read_tool_result(condensed.handle_id, offset=300, limit=300)
        self.assertTrue(page1["ok"] and page2["ok"])
        self.assertEqual(page1["content"] + page2["content"], big_payload[:600])
        self.assertTrue(page1["has_more"])

        # Optional lightweight async summarizer callback is honored and capped <= 600 chars
        async def custom_sum(tool_name, _text, max_chars):
            return f"[{tool_name}] Condensed executive overview within {max_chars} chars."

        sum_res = await condenser.condense(big_payload + "\nsecond", tool_name="doc_search", summarizer=custom_sum)
        self.assertTrue(sum_res.condensed)
        self.assertTrue(sum_res.used_summarizer)
        self.assertLessEqual(len(sum_res.text), 600)
        self.assertIn(sum_res.handle_id, sum_res.text)

        # Bounded LRU eviction (max_handles=2 -> storing a 3rd evicts the oldest!)
        third_res = await condenser.condense(big_payload + "\nthird", tool_name="third")
        self.assertFalse(condenser.read_tool_result(condensed.handle_id)["ok"])
        self.assertTrue(condenser.read_tool_result(third_res.handle_id)["ok"])

        # TTL expiration: advancing fake clock past 60s expires remaining handles cleanly!
        fake_now[0] += 61.0
        expired = condenser.read_tool_result(third_res.handle_id)
        self.assertFalse(expired["ok"])
        self.assertEqual(expired["code"], "handle_not_found_or_expired")
        self.assertEqual(len(condenser.store), 0)


if __name__ == "__main__":
    unittest.main()
