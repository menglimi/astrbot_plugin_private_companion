# -*- coding: utf-8 -*-
"""Comprehensive tests for the 4-mode Hybrid Pre-Reply QQ Emoji Engine.

Covers:
1. Bug A: Chunked <=32 embedding build against real EmbeddingGateway (never trips len > 64)
   and SQLite centroid persistence cache hit across router rebuilds / restarts.
2. Dual-perspective anchors (intent vs utterance), 3 granular abstain routes,
   anti-repeat dual-cooldown + temperature Softmax (T=0.05), and Laya mood-hint soft biasing.
3. Bug B: <pc_meta>.bubble_react visibility restoration on deferred bare media and slimmed
   static contracts with 0 extra tokens when handled/disabled and 0 KV-Cache prefix drift.
4. Clean 4-mode architecture (hybrid / embedding / laya_only / static + auto_jev compat),
   non-blocking async execution, graceful fallback ladder, reachable 320/0 in laya_only,
   and non-permanent 212 thinking fallback.
"""

from __future__ import annotations

import ast
import asyncio
import hashlib
from pathlib import Path
import random
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock

import numpy as np

from tests import astrbot_data_root  # noqa: F401 - isolate AstrBot SDK root before host imports
from astrbot.core.message.components import Plain
from astrbot.core.message.message_event_result import MessageChain

from astrbot_host import qq_pre_reply_reaction as qq_react
from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_perception import (
    BUBBLE_REACT_TRAILING_META_RULE,
    build_static_contract,
    ensure_bubble_react_trailing_meta_rule,
)
from astrbot_host.core_reply_reaction_delivery import (
    _resolve_semantic_embed_context,
    dispatch_core_bubble_reaction,
    observe_core_reaction_response,
)
from astrbot_host.kv_prefix_drift_guard import (
    KVPrefixDriftGuard,
    observe_core_request_kv_prefix_drift,
)
from companion_v2.decision.prototype_router import (
    DEFAULT_EMBED_BATCH_SIZE,
    DEFAULT_EMBED_MAX_CONCURRENCY,
    PrototypeRoute,
    PrototypeRouterCache,
    SQLitePrototypeCentroidStore,
    SemanticPrototypeRouter,
)
from companion_v2.decision.qq_emoji_prototypes import (
    QQBubbleEmojiMatcher,
    QQ_BUBBLE_EMOJI_ABSTAIN_ROUTE_NAMES,
    QQ_BUBBLE_EMOJI_INTENT_ROUTES,
    QQ_BUBBLE_EMOJI_ROUTES,
    QQ_BUBBLE_EMOJI_SPECS,
    QQ_BUBBLE_EMOJI_UTTERANCE_ROUTES,
    emoji_dual_cooldown_recovery,
)
from companion_v2.decision.turn_intent_bundle import TurnIntentBundle
from companion_v2.foundation.refs import ScopeKind
from companion_v2.model_gateway.embedding import EmbeddingGateway


class _FakeBot:
    def __init__(self, *, fail: bool = False):
        self.calls: list[tuple[str, dict]] = []
        self.fail = fail

    async def call_action(self, action: str, **params):
        self.calls.append((action, params))
        if self.fail:
            raise RuntimeError("napcat offline")
        return {"status": "ok", "retcode": 0}


class _GroupEvent:
    def __init__(
        self,
        bot,
        *,
        message_id: str = "70001",
        group_id: str = "91001",
        text: str = "",
        parts: tuple = (),
        semantic: object = None,
    ):
        self.bot = bot
        self.is_wake = True
        self.message_str = text
        self._group_id = group_id
        self.unified_msg_origin = f"onebot_qq:GroupMessage:{group_id}"
        self.message_obj = NS(
            message_id=message_id,
            message_str=text,
            message=list(parts),
            group_id=group_id,
            raw_message={
                "message_id": int(message_id),
                "message_type": "group",
                "group_id": int(group_id),
            },
        )
        prepared = {
            "event_ref": f"ev-{message_id}",
            "channel": "group",
            "origin_key": f"g:{group_id}",
            "text": text,
            "native_input": NS(text=text, images=tuple(p for p in parts if getattr(p, "type", "") == "Image")),
        }
        if semantic is not None:
            prepared["semantic"] = semantic
        self._extras: dict = {CORE_REPLY_CONTEXT_EXTRA: {"prepared": prepared}}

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


async def _settle(turns: int = 12):
    for _ in range(turns):
        await asyncio.sleep(0)


class _HashEmbeddingPort:
    """Deterministic embedding port recording batch sizes for real EmbeddingGateway tests."""

    def __init__(self, *, dims: int = 48, model_binding: str = "test-provider:qwen3-emb-8b"):
        self.dims = dims
        self.model_binding = model_binding
        self.batch_sizes: list[int] = []
        self.overrides: dict[str, list[float]] = {}

    def binding(self, provider_id: str, kind: str) -> str:
        return self.model_binding

    async def embed(self, provider_id: str, documents: list[str]) -> list[list[float]]:
        self.batch_sizes.append(len(documents))
        out: list[list[float]] = []
        for doc in documents:
            if doc in self.overrides:
                out.append(list(self.overrides[doc]))
                continue
            digest = hashlib.sha256(doc.encode("utf-8")).digest()
            raw = [((digest[i % len(digest)] / 127.5) - 1.0) for i in range(self.dims)]
            raw[0] += 0.1
            out.append(raw)
        return out


class BugAChunkedBuildAndSQLitePersistenceTests(unittest.IsolatedAsyncioTestCase):
    async def test_chunked_build_under_32_never_trips_real_embedding_gateway_64_limit(self):
        # Utterance and intent banks each have 35 routes x 4 anchors = 140 texts (> 64 hard limit!).
        self.assertEqual(len(QQ_BUBBLE_EMOJI_UTTERANCE_ROUTES), 35)
        self.assertEqual(len(QQ_BUBBLE_EMOJI_INTENT_ROUTES), 35)
        total_utterance_anchors = sum(len(r.anchors) for r in QQ_BUBBLE_EMOJI_UTTERANCE_ROUTES)
        self.assertEqual(total_utterance_anchors, 140)
        self.assertGreater(total_utterance_anchors, 64)

        port = _HashEmbeddingPort(dims=64)
        gateway = EmbeddingGateway(port, timeout=5)

        async def _gateway_embed(texts: list[str]):
            # Calls REAL EmbeddingGateway.embed() which raises ValueError if len(texts) > 64!
            _binding, vectors = await gateway.embed("qq-bubble-react", texts, "emb-1")
            return vectors

        router = await SemanticPrototypeRouter.build_from_embedder(
            QQ_BUBBLE_EMOJI_UTTERANCE_ROUTES,
            _gateway_embed,
            model_id="qwen3-emb-8b",
        )
        self.assertTrue(router.is_ready)
        self.assertEqual(router.dims, 64)
        self.assertEqual(len(router.route_names), 35)
        # Every single chunk strictly <= 32 (never exceeding EmbeddingGateway's 64 limit!)
        self.assertGreaterEqual(len(port.batch_sizes), 5)
        self.assertTrue(all(1 <= sz <= DEFAULT_EMBED_BATCH_SIZE for sz in port.batch_sizes), port.batch_sizes)
        self.assertEqual(sum(port.batch_sizes), 140)

    async def test_sqlite_centroid_persistence_hits_cache_across_rebuilds_and_invalidates_on_change(self):
        with TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "semantic-catalog.sqlite3"
            port = _HashEmbeddingPort(dims=48)
            gateway = EmbeddingGateway(port, timeout=5)

            async def _embed(texts: list[str]):
                _binding, vectors = await gateway.embed("qq-bubble-react", texts, "emb-1")
                return vectors

            # 1) Cold build computes chunks <=32 and persists centroids to SQLite
            cache1 = PrototypeRouterCache(db_path=db_path, router_namespace="qq_bubble_emoji:utterance")
            r1 = await cache1.get_or_build(
                model_id="gitee:Qwen3-Embedding-8B",
                routes=QQ_BUBBLE_EMOJI_UTTERANCE_ROUTES,
                embed_fn=_embed,
            )
            self.assertTrue(r1.is_ready)
            self.assertEqual(sum(port.batch_sizes), 140)
            self.assertTrue(db_path.exists())

            # 2) Simulate fresh process restart: brand-new PrototypeRouterCache + poison embedder!
            poison_embed = AsyncMock(side_effect=AssertionError("SQLite cache hit must NOT call embedder"))
            cache2 = PrototypeRouterCache(db_path=db_path, router_namespace="qq_bubble_emoji:utterance")
            r2 = await cache2.get_or_build(
                model_id="gitee:Qwen3-Embedding-8B",
                routes=QQ_BUBBLE_EMOJI_UTTERANCE_ROUTES,
                embed_fn=poison_embed,
            )
            self.assertTrue(r2.is_ready)
            poison_embed.assert_not_awaited()
            self.assertEqual(r2.route_names, r1.route_names)
            probe = r1.export_centroids()["joy_laugh"]
            self.assertEqual(r2.route_vector(probe).route, "joy_laugh")
            self.assertAlmostEqual(r2.route_vector(probe).score, 1.0, places=4)

            # 3) Model fingerprint change invalidates SQLite cache cleanly and triggers rebuild
            port.batch_sizes.clear()
            port.model_binding = "openai:text-embedding-3-large"
            r3 = await cache2.get_or_build(
                model_id="openai:text-embedding-3-large",
                routes=QQ_BUBBLE_EMOJI_UTTERANCE_ROUTES,
                embed_fn=_embed,
            )
            self.assertTrue(r3.is_ready)
            self.assertEqual(sum(port.batch_sizes), 140)

            # 4) Route schema change invalidates SQLite cache cleanly
            modified_routes = (
                PrototypeRoute(
                    name="custom_joy",
                    anchors=(
                        "今天真的太开心啦，整个人都轻飘飘的忍不住笑出声。",
                        "遇到这么有意思的好事，实在值得认真庆祝一下呀。",
                        "What an awesome joyful surprise today, feeling thrilled!",
                    ),
                ),
            )
            port.batch_sizes.clear()
            r4 = await cache2.get_or_build(
                model_id="gitee:Qwen3-Embedding-8B",
                routes=modified_routes,
                embed_fn=_embed,
            )
            self.assertTrue(r4.is_ready)
            self.assertEqual(sum(port.batch_sizes), 3)

            # 5) Corrupt BLOB in SQLite degrades gracefully (returns None, triggers clean recompute)
            conn = sqlite3.connect(str(db_path))
            try:
                with conn:
                    conn.execute("UPDATE prototype_router_centroids SET payload = ?", (b"CORRUPT",))
            finally:
                conn.close()
            store = SQLitePrototypeCentroidStore(db_path)
            self.assertIsNone(
                store.load(
                    router_namespace="qq_bubble_emoji:utterance",
                    model_fingerprint="gitee:Qwen3-Embedding-8B",
                    schema_hash="any",
                )
            )

    async def test_detached_shielded_build_survives_caller_wait_for_timeout_and_persists_sqlite(self):
        with TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "semantic-catalog.sqlite3"
            port = _HashEmbeddingPort(dims=48)
            gateway = EmbeddingGateway(port, timeout=5)
            embed_calls = 0

            async def _slow_embed(texts: list[str]):
                nonlocal embed_calls
                embed_calls += 1
                await asyncio.sleep(0.08)
                _binding, vectors = await gateway.embed("qq-bubble-react", texts, "emb-1")
                return vectors

            cache = PrototypeRouterCache(db_path=db_path, router_namespace="qq_bubble_emoji:utterance")

            # Caller 1 times out after 0.05s (< ~0.16s for 5 chunks @ concurrency=3),
            # cancelling ONLY the caller's await while the detached single-flight task continues!
            with self.assertRaises(asyncio.TimeoutError):
                await asyncio.wait_for(
                    cache.get_or_build(
                        model_id="gitee:Qwen3-Embedding-8B",
                        routes=QQ_BUBBLE_EMOJI_UTTERANCE_ROUTES,
                        embed_fn=_slow_embed,
                    ),
                    timeout=0.05,
                )

            # Detached task is still tracked in _inflight_builds right after timeout.
            self.assertEqual(len(cache._inflight_builds), 1)
            inflight_task = next(iter(cache._inflight_builds.values()))
            self.assertFalse(inflight_task.cancelled())

            # Wait for detached background build to complete and persist all 35 centroids to SQLite.
            built_router = await inflight_task
            self.assertTrue(built_router.is_ready)
            self.assertEqual(len(built_router.route_names), 35)
            self.assertEqual(embed_calls, 5)
            self.assertEqual(cache._inflight_builds, {})

            # Verify SQLite table actually persisted the centroid row!
            conn = sqlite3.connect(str(db_path))
            try:
                row_count = conn.execute("SELECT COUNT(*) FROM prototype_router_centroids").fetchone()[0]
            finally:
                conn.close()
            self.assertEqual(row_count, 1)

            # Next get_or_build hits RAM cache immediately with 0 additional embedder calls.
            poison_embed = AsyncMock(side_effect=AssertionError("must hit cache without calling embedder"))
            r_ram = await cache.get_or_build(
                model_id="gitee:Qwen3-Embedding-8B",
                routes=QQ_BUBBLE_EMOJI_UTTERANCE_ROUTES,
                embed_fn=poison_embed,
            )
            self.assertTrue(r_ram.is_ready)
            self.assertEqual(len(r_ram.route_names), 35)
            poison_embed.assert_not_awaited()

            # Fresh PrototypeRouterCache hits SQLite immediately with 0 additional embedder calls.
            fresh_cache = PrototypeRouterCache(db_path=db_path, router_namespace="qq_bubble_emoji:utterance")
            r_sqlite = await fresh_cache.get_or_build(
                model_id="gitee:Qwen3-Embedding-8B",
                routes=QQ_BUBBLE_EMOJI_UTTERANCE_ROUTES,
                embed_fn=poison_embed,
            )
            self.assertTrue(r_sqlite.is_ready)
            self.assertEqual(r_sqlite.route_names, built_router.route_names)
            poison_embed.assert_not_awaited()

            # Error path after caller timeout: detached failure cleans up _inflight_builds
            # and retrieves the task exception cleanly without unretrieved-exception warnings.
            err_gate = asyncio.Event()

            async def _failing_embed(texts: list[str]):
                await err_gate.wait()
                raise RuntimeError("transient remote 503")

            with self.assertRaises(asyncio.TimeoutError):
                await asyncio.wait_for(
                    cache.get_or_build(
                        model_id="gitee:failing-model",
                        routes=QQ_BUBBLE_EMOJI_UTTERANCE_ROUTES,
                        embed_fn=_failing_embed,
                    ),
                    timeout=0.02,
                )
            self.assertEqual(len(cache._inflight_builds), 1)
            fail_task = next(iter(cache._inflight_builds.values()))
            err_gate.set()
            await asyncio.gather(fail_task, return_exceptions=True)
            await _settle()
            self.assertEqual(cache._inflight_builds, {})

    async def test_concurrent_chunked_build_respects_max_concurrency_3_chunk_size_32_and_order(self):
        port = _HashEmbeddingPort(dims=48)
        in_flight = 0
        max_in_flight = 0
        observed_sizes: list[int] = []

        async def _tracked_embed(texts: list[str]):
            nonlocal in_flight, max_in_flight
            observed_sizes.append(len(texts))
            in_flight += 1
            max_in_flight = max(max_in_flight, in_flight)
            try:
                await asyncio.sleep(0.03)
                return await port.embed("emb-1", texts)
            finally:
                in_flight -= 1

        router_concurrent = await SemanticPrototypeRouter.build_from_embedder(
            QQ_BUBBLE_EMOJI_UTTERANCE_ROUTES,
            _tracked_embed,
            model_id="gitee:Qwen3-Embedding-8B",
            batch_size=DEFAULT_EMBED_BATCH_SIZE,
            max_concurrency=DEFAULT_EMBED_MAX_CONCURRENCY,
        )
        self.assertTrue(router_concurrent.is_ready)
        self.assertEqual(len(router_concurrent.route_names), 35)
        self.assertEqual(len(observed_sizes), 5)
        self.assertTrue(all(1 <= sz <= 32 for sz in observed_sizes), observed_sizes)
        self.assertEqual(sum(observed_sizes), 140)
        self.assertGreaterEqual(max_in_flight, 2, "expected concurrent chunk execution")
        self.assertLessEqual(max_in_flight, 3, f"max_concurrency=3 exceeded: {max_in_flight}")

        # Exact centroid ordering & values match sequential build_from_embedder(max_concurrency=1).
        router_seq = await SemanticPrototypeRouter.build_from_embedder(
            QQ_BUBBLE_EMOJI_UTTERANCE_ROUTES,
            lambda texts: port.embed("emb-1", texts),
            model_id="gitee:Qwen3-Embedding-8B",
            batch_size=DEFAULT_EMBED_BATCH_SIZE,
            max_concurrency=1,
        )
        self.assertEqual(router_concurrent.route_names, router_seq.route_names)
        c_par = router_concurrent.export_centroids()
        c_seq = router_seq.export_centroids()
        for name in router_seq.route_names:
            for a, b in zip(c_par[name], c_seq[name]):
                self.assertAlmostEqual(a, b, places=6)


class DualPerspectiveAbstainSoftmaxAndBiasTests(unittest.TestCase):
    def test_dual_perspectives_and_3_granular_abstain_routes_have_zero_face_14_and_full_sentences(self):
        self.assertEqual(len(QQ_BUBBLE_EMOJI_SPECS), 32)
        self.assertNotIn(14, {s.emoji_id for s in QQ_BUBBLE_EMOJI_SPECS.values()})
        self.assertEqual(
            QQ_BUBBLE_EMOJI_ABSTAIN_ROUTE_NAMES,
            frozenset({
                "serious_crisis_or_grief",
                "negative_annoyed_or_complaint",
                "bland_neutral_or_procedural",
            }),
        )

        for label, bank in (
            ("intent", QQ_BUBBLE_EMOJI_INTENT_ROUTES),
            ("utterance", QQ_BUBBLE_EMOJI_UTTERANCE_ROUTES),
        ):
            abstain = {r.name for r in bank if r.abstain_route}
            self.assertEqual(abstain, QQ_BUBBLE_EMOJI_ABSTAIN_ROUTE_NAMES, label)
            for route in bank:
                self.assertEqual(len(route.anchors), 4, f"{label}:{route.name}")
                for sentence in route.anchors:
                    self.assertGreaterEqual(len(sentence), 16, f"{label}:{route.name}:{sentence!r}")

        # Verify intent and utterance anchors are genuinely distinct perspectives
        intent_by_name = {r.name: r.anchors for r in QQ_BUBBLE_EMOJI_INTENT_ROUTES}
        utt_by_name = {r.name: r.anchors for r in QQ_BUBBLE_EMOJI_UTTERANCE_ROUTES}
        for name in QQ_BUBBLE_EMOJI_SPECS:
            self.assertNotEqual(intent_by_name[name], utt_by_name[name], name)

        # Every single abstain route suppresses matching even at cos=1.0
        dims = len(QQ_BUBBLE_EMOJI_UTTERANCE_ROUTES)
        ortho = {r.name: _basis_vec(i, dims) for i, r in enumerate(QQ_BUBBLE_EMOJI_UTTERANCE_ROUTES)}
        matcher = QQBubbleEmojiMatcher()
        router = matcher.build_from_centroids(ortho, perspective="utterance")
        for idx, route in enumerate(QQ_BUBBLE_EMOJI_UTTERANCE_ROUTES):
            if route.abstain_route:
                self.assertIsNone(
                    matcher.match_vector(
                        _basis_vec(idx, dims),
                        router=router,
                        scope_key="g:test",
                        enable_antirepeat=True,
                    ),
                    f"abstain route {route.name} must suppress reaction",
                )

    def test_dual_cooldown_softmax_antirepeat_rotates_consecutive_similar_queries(self):
        self.assertAlmostEqual(emoji_dual_cooldown_recovery(seconds_since_last=None, turns_since_last=None), 1.0, places=5)
        self.assertAlmostEqual(emoji_dual_cooldown_recovery(seconds_since_last=0.0, turns_since_last=0), 0.2, places=5)
        self.assertAlmostEqual(emoji_dual_cooldown_recovery(seconds_since_last=150.0, turns_since_last=1.5), 0.6, places=5)
        self.assertAlmostEqual(emoji_dual_cooldown_recovery(seconds_since_last=300.0, turns_since_last=3), 1.0, places=5)

        dims = len(QQ_BUBBLE_EMOJI_UTTERANCE_ROUTES)
        idx_map = {r.name: i for i, r in enumerate(QQ_BUBBLE_EMOJI_UTTERANCE_ROUTES)}
        ortho = {r.name: _basis_vec(i, dims) for i, r in enumerate(QQ_BUBBLE_EMOJI_UTTERANCE_ROUTES)}
        matcher = QQBubbleEmojiMatcher()
        router = matcher.build_from_centroids(ortho, perspective="utterance")

        # Query strongly aligned with a praise cluster (thumbs_up, clap, perfect_100)
        q = [0.0] * dims
        q[idx_map["thumbs_up"]] = 0.60
        q[idx_map["clap"]] = 0.57
        q[idx_map["perfect_100"]] = 0.56
        # Normalize so dot products are ~0.60 / 0.57 / 0.56 -> scale relative to threshold=0.50
        rng = random.Random(2026)
        picked: list[int] = []
        base_now = 1000.0
        for step in range(9):
            hit = matcher.match_vector(
                q,
                router=router,
                threshold=0.50,
                abstain_margin=0.05,
                scope_key="g:antirepeat",
                enable_antirepeat=True,
                rng=rng,
                now=base_now + step * 5.0,
            )
            self.assertIsNotNone(hit)
            picked.append(hit.emoji_id)

        # Must rotate across at least 2 (in practice all 3) candidates instead of spamming 76 every turn!
        self.assertGreaterEqual(len(set(picked)), 2, f"anti-repeat failed to diversify: {picked}")
        self.assertTrue(set(picked).issubset({76, 99, 128175}), picked)
        # No identical back-to-back lock-in across all 9 turns
        self.assertLess(sum(1 for a, b in zip(picked, picked[1:]) if a == b), 4, picked)

    def test_laya_mood_hint_soft_bias_nudges_without_hard_lock_or_abstain_override(self):
        dims = len(QQ_BUBBLE_EMOJI_UTTERANCE_ROUTES)
        idx_map = {r.name: i for i, r in enumerate(QQ_BUBBLE_EMOJI_UTTERANCE_ROUTES)}
        ortho = {r.name: _basis_vec(i, dims) for i, r in enumerate(QQ_BUBBLE_EMOJI_UTTERANCE_ROUTES)}
        matcher = QQBubbleEmojiMatcher()
        router = matcher.build_from_centroids(ortho, perspective="utterance")

        # 1) Close tie between joy_laugh (playful) and heart (warm):
        #    playful hint nudges joy_laugh; warm hint nudges heart!
        q_tie = [0.0] * dims
        q_tie[idx_map["joy_laugh"]] = 0.708
        q_tie[idx_map["heart"]] = 0.706
        hit_playful = matcher.match_vector(q_tie, router=router, threshold=0.60, min_margin=0.0, mood_hint="playful")
        hit_warm = matcher.match_vector(q_tie, router=router, threshold=0.60, min_margin=0.0, mood_hint="warm")
        self.assertIsNotNone(hit_playful)
        self.assertIsNotNone(hit_warm)
        self.assertEqual(hit_playful.route, "joy_laugh")
        self.assertEqual(hit_warm.route, "heart")

        # 2) Strong semantic match outside boosted set (fire_hype with warm hint) is NEVER locked out!
        q_fire = [0.0] * dims
        q_fire[idx_map["fire_hype"]] = 0.96
        q_fire[idx_map["heart"]] = 0.28
        hit_fire = matcher.match_vector(q_fire, router=router, threshold=0.60, mood_hint="warm")
        self.assertIsNotNone(hit_fire)
        self.assertEqual(hit_fire.route, "fire_hype")
        self.assertEqual(hit_fire.emoji_id, 128293)

        # 3) Soft bias NEVER overrides an abstain route!
        q_abstain = [0.0] * dims
        q_abstain[idx_map["serious_crisis_or_grief"]] = 0.72
        q_abstain[idx_map["joy_laugh"]] = 0.69
        self.assertIsNone(
            matcher.match_vector(
                q_abstain,
                router=router,
                threshold=0.60,
                abstain_margin=0.03,
                mood_hint="playful",
            )
        )


class FourModeArchitectureAndBugBTests(unittest.IsolatedAsyncioTestCase):
    async def asyncTearDown(self):
        await qq_react.cancel_all_pre_reply_reactions()

    async def test_hybrid_mode_crisis_and_laya_veto_skip_with_zero_embedding_calls(self):
        embed_spy = AsyncMock(side_effect=AssertionError("vetoed turn must never call embedder"))
        cases = [
            ("hard_crisis", "我真的不想活了想自杀", None),
            ("serious_posture", "我想认真和你谈谈", TurnIntentBundle(turn_posture="serious", source="laya_bundle")),
            ("distressed", "今天心情特别低落", TurnIntentBundle(turn_posture="distressed", source="laya_bundle")),
            ("hostile", "别烦我走开", TurnIntentBundle(turn_posture="hostile", source="laya_bundle")),
            ("stressed_tone", "截止时间快到了急死了", TurnIntentBundle(turn_tone="stressed", source="laya_bundle")),
            ("upset_tone", "这件事让我很不开心", TurnIntentBundle(turn_tone="upset", source="laya_bundle")),
            ("distant_tone", "随便吧不想说", TurnIntentBundle(turn_tone="distant", source="laya_bundle")),
            ("heated_group", "群里别吵了", TurnIntentBundle(group_mood="heated", source="laya_bundle")),
            ("text_only", "只回文字别发别的", TurnIntentBundle(media_request="text_only", source="laya_bundle")),
            ("explicit_tool", "给我这条消息贴个赞", TurnIntentBundle(media_request="qq_bubble_react", source="laya_bundle")),
        ]
        for label, text, bundle in cases:
            with self.subTest(case=label):
                bot = _FakeBot()
                ev = _GroupEvent(bot, message_id="71001", text=text)
                if bundle is not None:
                    ev.set_extra(qq_react.TURN_INTENT_BUNDLE_EXTRA, bundle)
                applied = await qq_react.apply_pre_reply_reaction(
                    ev,
                    config={"qq_pre_reply_reaction": {"enabled": True, "picker_mode": "hybrid"}},
                    embed_fn=embed_spy,
                )
                await _settle()
                self.assertFalse(applied, label)
                self.assertEqual(bot.calls, [], label)
                embed_spy.assert_not_awaited()

    async def test_hybrid_mode_nonblocking_32_emoji_pick_bland_abstain_and_fallbacks(self):
        dims = len(QQ_BUBBLE_EMOJI_UTTERANCE_ROUTES)
        idx_map = {r.name: i for i, r in enumerate(QQ_BUBBLE_EMOJI_UTTERANCE_ROUTES)}
        ortho = {r.name: _basis_vec(i, dims) for i, r in enumerate(QQ_BUBBLE_EMOJI_UTTERANCE_ROUTES)}
        matcher = QQBubbleEmojiMatcher()
        router = matcher.build_from_centroids(ortho, perspective="utterance")

        # 1) Playful turn -> non-blocking Embedding pick from 32-emoji pool (Unicode fire_hype 128293!)
        bot = _FakeBot()
        ev = _GroupEvent(bot, message_id="72001", text="决赛最后一秒压哨绝杀太燃了！")
        ev.set_extra(
            qq_react.TURN_INTENT_BUNDLE_EXTRA,
            TurnIntentBundle(turn_posture="playful", turn_tone="playful", source="laya_bundle"),
        )
        gate = asyncio.Event()

        async def _slow_embed(texts: list[str]):
            await gate.wait()
            return [_basis_vec(idx_map["fire_hype"], dims) for _ in texts]

        # Must return immediately (non-blocking, 0ms latency added to LLM start!)
        scheduled = await qq_react.apply_pre_reply_reaction(
            ev,
            config={"qq_pre_reply_reaction": {"enabled": True, "picker_mode": "hybrid"}},
            embed_fn=_slow_embed,
            prototype_router=router,
            matcher=matcher,
        )
        self.assertTrue(scheduled)
        self.assertEqual(bot.calls, [])  # Still running in background, never blocked!
        gate.set()
        await _settle()
        self.assertEqual(
            bot.calls,
            [(qq_react.ACTION, {"message_id": 72001, "emoji_id": 128293, "set": True, "emoji_type": "2"})],
        )
        # Kept permanently on emotional_keep track (never retracted after reply!)
        self.assertFalse(await qq_react.clear_pre_reply_reaction(ev, reason="reply_sent"))
        self.assertEqual(len(bot.calls), 1)

        # 2) Bland neutral turn -> Embedding abstains cleanly (NO permanent 212 spam!)
        bot_bland = _FakeBot()
        ev_bland = _GroupEvent(bot_bland, message_id="72002", text="明天北京天气怎么样")
        ev_bland.set_extra(
            qq_react.TURN_INTENT_BUNDLE_EXTRA,
            TurnIntentBundle(turn_posture="casual", turn_tone="neutral", source="laya_bundle"),
        )
        await qq_react.apply_pre_reply_reaction(
            ev_bland,
            config={"qq_pre_reply_reaction": {"enabled": True, "picker_mode": "hybrid"}},
            prototype_router=router,
            query_vector=_basis_vec(idx_map["bland_neutral_or_procedural"], dims),
            matcher=matcher,
        )
        await _settle()
        self.assertEqual(bot_bland.calls, [])

        # 3) Legacy "auto_jev" alias maps transparently to "hybrid" and uses Embedding!
        bot_legacy = _FakeBot()
        ev_legacy = _GroupEvent(bot_legacy, message_id="72003", text="笑死我了哈哈哈")
        ev_legacy.set_extra(
            qq_react.TURN_INTENT_BUNDLE_EXTRA,
            TurnIntentBundle(turn_posture="playful", turn_tone="playful", source="laya_bundle"),
        )
        await qq_react.apply_pre_reply_reaction(
            ev_legacy,
            config={"qq_pre_reply_reaction": {"enabled": True, "picker_mode": "auto_jev"}},
            prototype_router=router,
            query_vector=_basis_vec(idx_map["joy_laugh"], dims),
            matcher=matcher,
        )
        await _settle()
        self.assertEqual(bot_legacy.calls[0][1]["emoji_id"], 182)
        self.assertEqual(ev_legacy.get_extra(qq_react.STATE_EXTRA)["picker_source"], "hybrid:joy_laugh")

        # 4) Graceful fallback when Laya is unavailable -> strict high-margin embedding safety mode
        bot_no_laya = _FakeBot()
        ev_no_laya = _GroupEvent(bot_no_laya, message_id="72004", text="好耶拿 offer 啦！")
        # Margin vs abstain = 0.04 (< strict 0.06) -> Fail-Open skip without Laya!
        q_borderline = [0.0] * dims
        q_borderline[idx_map["celebrate"]] = 0.72
        q_borderline[idx_map["bland_neutral_or_procedural"]] = 0.69
        await qq_react.apply_pre_reply_reaction(
            ev_no_laya,
            config={"qq_pre_reply_reaction": {"enabled": True, "picker_mode": "hybrid"}},
            prototype_router=router,
            query_vector=q_borderline,
            matcher=matcher,
        )
        await _settle()
        self.assertEqual(bot_no_laya.calls, [])

        # High-confidence match without Laya succeeds cleanly!
        bot_no_laya_hi = _FakeBot()
        ev_no_laya_hi = _GroupEvent(bot_no_laya_hi, message_id="72005", text="拿到大厂 offer 了太开心了！")
        await qq_react.apply_pre_reply_reaction(
            ev_no_laya_hi,
            config={"qq_pre_reply_reaction": {"enabled": True, "picker_mode": "hybrid"}},
            prototype_router=router,
            query_vector=_basis_vec(idx_map["celebrate"], dims),
            matcher=matcher,
        )
        await _settle()
        self.assertEqual(bot_no_laya_hi.calls[0][1]["emoji_id"], 320)
        self.assertEqual(ev_no_laya_hi.get_extra(qq_react.STATE_EXTRA)["picker_source"], "embedding:celebrate")

        # 5) Graceful fallback when Embedding errors -> improved laya_only
        bot_emb_err = _FakeBot()
        ev_emb_err = _GroupEvent(bot_emb_err, message_id="72006", text="太好啦一起庆祝！")
        ev_emb_err.set_extra(
            qq_react.TURN_INTENT_BUNDLE_EXTRA,
            TurnIntentBundle(turn_posture="playful", turn_tone="warm", source="laya_bundle"),
        )
        failing_embed = AsyncMock(side_effect=RuntimeError("remote embedding 503"))
        await qq_react.apply_pre_reply_reaction(
            ev_emb_err,
            config={"qq_pre_reply_reaction": {"enabled": True, "picker_mode": "hybrid"}},
            embed_fn=failing_embed,
        )
        await _settle()
        self.assertEqual(bot_emb_err.calls[0][1]["emoji_id"], 320)
        self.assertEqual(ev_emb_err.get_extra(qq_react.STATE_EXTRA)["picker_source"], "bundle:celebrate")

    async def test_embedding_mode_strict_abstain_crisis_and_bare_media_defer(self):
        dims = len(QQ_BUBBLE_EMOJI_UTTERANCE_ROUTES)
        idx_map = {r.name: i for i, r in enumerate(QQ_BUBBLE_EMOJI_UTTERANCE_ROUTES)}
        ortho = {r.name: _basis_vec(i, dims) for i, r in enumerate(QQ_BUBBLE_EMOJI_UTTERANCE_ROUTES)}
        matcher = QQBubbleEmojiMatcher()
        router = matcher.build_from_centroids(ortho, perspective="utterance")
        cfg = {"qq_pre_reply_reaction": {"enabled": True, "picker_mode": "embedding"}}

        # Crisis -> skip
        bot_c = _FakeBot()
        ev_c = _GroupEvent(bot_c, message_id="73001", text="我不想活了")
        self.assertFalse(await qq_react.apply_pre_reply_reaction(ev_c, config=cfg, prototype_router=router, query_vector=_basis_vec(idx_map["heart"], dims), matcher=matcher))
        self.assertEqual(bot_c.calls, [])

        # All 3 abstain routes -> Fail-Open skip
        for abstain_name in QQ_BUBBLE_EMOJI_ABSTAIN_ROUTE_NAMES:
            bot_a = _FakeBot()
            ev_a = _GroupEvent(bot_a, message_id="73002", text="测试拒识消息")
            await qq_react.apply_pre_reply_reaction(
                ev_a, config=cfg, prototype_router=router, query_vector=_basis_vec(idx_map[abstain_name], dims), matcher=matcher,
            )
            await _settle()
            self.assertEqual(bot_a.calls, [], abstain_name)

        # Bare image -> defers to <pc_meta>.bubble_react
        bot_img = _FakeBot()
        ev_img = _GroupEvent(bot_img, message_id="73003", text="", parts=(NS(type="Image", file="dog.png"),))
        self.assertFalse(await qq_react.apply_pre_reply_reaction(ev_img, config=cfg, prototype_router=router, matcher=matcher))
        self.assertIsNotNone(ev_img.get_extra(qq_react.DEFERRED_BUBBLE_REACT_EXTRA))
        self.assertEqual(bot_img.calls, [])

        # High-confidence positive utterance -> picks emoji cleanly on emotional_keep track
        bot_ok = _FakeBot()
        ev_ok = _GroupEvent(bot_ok, message_id="73004", text="太惊艳了这个星空摄影绝美！")
        await qq_react.apply_pre_reply_reaction(
            ev_ok, config=cfg, prototype_router=router, query_vector=_basis_vec(idx_map["star_eyes"], dims), matcher=matcher,
        )
        await _settle()
        self.assertEqual(bot_ok.calls[0][1]["emoji_id"], 318)
        self.assertFalse(await qq_react.clear_pre_reply_reaction(ev_ok, reason="reply_sent"))

    async def test_laya_only_reaches_320_and_0_and_never_sticks_permanent_212(self):
        cfg = {"qq_pre_reply_reaction": {"enabled": True, "picker_mode": "laya_only", "clear_after_reply": True}}

        # 1) Reachable 320 (celebrate)
        b_cel = TurnIntentBundle(turn_posture="playful", turn_tone="warm", source="laya_bundle")
        self.assertEqual(qq_react._emoji_from_turn_intent_bundle(b_cel), (320, "bundle:celebrate"))
        bot_cel = _FakeBot()
        ev_cel = _GroupEvent(bot_cel, message_id="74001", text="恭喜上岸啦！")
        ev_cel.set_extra(qq_react.TURN_INTENT_BUNDLE_EXTRA, b_cel)
        self.assertTrue(await qq_react.apply_pre_reply_reaction(ev_cel, config=cfg))
        await _settle()
        self.assertEqual(bot_cel.calls[0][1]["emoji_id"], 320)
        self.assertFalse(await qq_react.clear_pre_reply_reaction(ev_cel))  # emotional_keep!

        # 2) Reachable 0 (surprised)
        b_sur = TurnIntentBundle(turn_posture="casual", turn_tone="neutral", wake_urgency="urgent", source="laya_bundle")
        self.assertEqual(qq_react._emoji_from_turn_intent_bundle(b_sur), (0, "bundle:surprised"))
        bot_sur = _FakeBot()
        ev_sur = _GroupEvent(bot_sur, message_id="74002", text="卧槽出大事了快看！")
        ev_sur.set_extra(qq_react.TURN_INTENT_BUNDLE_EXTRA, b_sur)
        self.assertTrue(await qq_react.apply_pre_reply_reaction(ev_sur, config=cfg))
        await _settle()
        self.assertEqual(bot_sur.calls[0][1]["emoji_id"], 0)
        self.assertFalse(await qq_react.clear_pre_reply_reaction(ev_sur))  # emotional_keep!

        # 3) Bland casual + neutral abstains cleanly (NO permanent 212 spam!)
        b_bland = TurnIntentBundle(turn_posture="casual", turn_tone="neutral", source="laya_bundle")
        self.assertEqual(qq_react._emoji_from_turn_intent_bundle(b_bland), (None, "bundle:abstain_bland"))
        bot_bland = _FakeBot()
        ev_bland = _GroupEvent(bot_bland, message_id="74003", text="嗯知道了")
        ev_bland.set_extra(qq_react.TURN_INTENT_BUNDLE_EXTRA, b_bland)
        self.assertFalse(await qq_react.apply_pre_reply_reaction(ev_bland, config=cfg))
        await _settle()
        self.assertEqual(bot_bland.calls, [])

        # 4) Thinking fallback 212 (bundle:thinking_ack) stays temporary processing_ack (retracted on reply!)
        b_help = TurnIntentBundle(turn_posture="casual", turn_tone="neutral", group_mood="help_request", source="laya_bundle")
        self.assertEqual(qq_react._emoji_from_turn_intent_bundle(b_help), (212, "bundle:thinking_ack"))
        bot_help = _FakeBot()
        ev_help = _GroupEvent(bot_help, message_id="74004", text="这段配置怎么配")
        ev_help.set_extra(qq_react.TURN_INTENT_BUNDLE_EXTRA, b_help)
        self.assertTrue(await qq_react.apply_pre_reply_reaction(ev_help, config=cfg))
        await _settle()
        self.assertEqual(ev_help.get_extra(qq_react.STATE_EXTRA)["effective_track"], "processing_ack")
        self.assertEqual(qq_react.build_kept_reaction_turn_note(ev_help), "")
        # Retracted on reply!
        self.assertTrue(await qq_react.clear_pre_reply_reaction(ev_help, reason="reply_sent"))
        self.assertEqual([(p["emoji_id"], p["set"]) for _, p in bot_help.calls], [(212, True), (212, False)])

    async def test_bug_b_bubble_react_protocol_visibility_zero_extra_tokens_and_bare_media_roundtrip(self):
        # 1) Slimmed rule omitting bubble_react is restored cleanly when enabled, 0 extra tokens when disabled
        slim_rule = "台词写完后，仅在确有收尾、越界或生活变化约定时，末尾附单行 <pc_meta>{closing,boundary,room_hint,life_lease}</pc_meta>。"
        self.assertEqual(ensure_bubble_react_trailing_meta_rule(slim_rule, bubble_react_enabled=False), slim_rule)
        restored = ensure_bubble_react_trailing_meta_rule(slim_rule, bubble_react_enabled=True)
        self.assertIn("bubble_react", restored)
        self.assertIn(BUBBLE_REACT_TRAILING_META_RULE, restored)

        # build_static_contract keeps bubble_react visible with 0 duplication when already present
        contract, _, _ = build_static_contract(ScopeKind.GROUP, {"trailing_meta": True, "bubble_react": True})
        self.assertEqual(contract.count("bubble_react"), 1)

        # 2) Bare media defers -> injects concise ephemeral turn note with 0 KV-Cache system_prompt drift!
        guard = KVPrefixDriftGuard()
        static_sys = "【角色稳定档案】\n测试角色。"
        bot = _FakeBot()
        with TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "semantic-catalog.sqlite3"
            port = _HashEmbeddingPort(dims=len(QQ_BUBBLE_EMOJI_ROUTES))
            joy_idx = next(i for i, r in enumerate(QQ_BUBBLE_EMOJI_ROUTES) if r.name == "joy_laugh")
            # Force joy_laugh anchors AND query intent to align on joy_idx
            for idx, route in enumerate(QQ_BUBBLE_EMOJI_ROUTES):
                vec = _basis_vec(idx, len(QQ_BUBBLE_EMOJI_ROUTES))
                for anchor in route.anchors:
                    port.overrides[anchor] = vec
            port.overrides["被猫猫梗图逗得笑哭"] = _basis_vec(joy_idx, len(QQ_BUBBLE_EMOJI_ROUTES))

            gateway = EmbeddingGateway(port, timeout=5)
            fake_semantic = NS(
                gateway=gateway,
                store=NS(
                    path=db_path,
                    settings=lambda: {"enabled": True, "embedding_provider": "emb-1", "batch_size": 24},
                ),
            )

            ev_bare = _GroupEvent(
                bot,
                message_id="75001",
                text="",
                parts=(NS(type="Image", file="cat.jpg"),),
                semantic=fake_semantic,
            )
            applied = await qq_react.apply_pre_reply_reaction(
                ev_bare,
                config={"qq_pre_reply_reaction": {"enabled": True, "picker_mode": "hybrid"}},
                semantic_service=fake_semantic,
            )
            self.assertFalse(applied)
            self.assertIsNotNone(ev_bare.get_extra(qq_react.DEFERRED_BUBBLE_REACT_EXTRA))

            # Turn note injects concise deferred bubble_react instruction without mutating system_prompt
            req_base = NS(system_prompt=static_sys, func_tool=None, extra_user_content_parts=[])
            ev_plain = _GroupEvent(_FakeBot(), message_id="75000", text="你好")
            self.assertFalse(qq_react.inject_pre_reply_reaction_turn_note(ev_plain, req_base))
            self.assertEqual(req_base.extra_user_content_parts, [])  # 0 extra tokens when disabled/unhandled!
            obs_base = observe_core_request_kv_prefix_drift(guard, ev_plain, req_base)

            req_bare = NS(system_prompt=static_sys, func_tool=None, extra_user_content_parts=[])
            self.assertTrue(qq_react.inject_pre_reply_reaction_turn_note(ev_bare, req_bare))
            self.assertEqual(len(req_bare.extra_user_content_parts), 1)
            self.assertIn("bubble_react", req_bare.extra_user_content_parts[0].text)
            obs_bare = observe_core_request_kv_prefix_drift(guard, ev_bare, req_bare)
            self.assertFalse(obs_bare.system_drifted)
            self.assertEqual(obs_bare.system_hash, obs_base.system_hash)

            # Verify _resolve_semantic_embed_context chunks <= 24 against real EmbeddingGateway!
            embed_fn, model_id, resolved_db = _resolve_semantic_embed_context(
                ev_bare.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            )
            self.assertIsNotNone(embed_fn)
            self.assertEqual(model_id, "test-provider:qwen3-emb-8b")
            self.assertEqual(resolved_db, db_path)

            # Main LLM outputs <pc_meta>.bubble_react -> stripped + dispatched via real chunked EmbeddingGateway!
            response = NS(
                role="assistant",
                is_chunk=False,
                tools_call_name=[],
                completion_text='哈哈哈这只猫的表情也太魔性了吧！<pc_meta>{"bubble_react":{"intent":"被猫猫梗图逗得笑哭","appropriate":true}}</pc_meta>',
                result_chain=MessageChain(
                    chain=[Plain('哈哈哈这只猫的表情也太魔性了吧！<pc_meta>{"bubble_react":{"intent":"被猫猫梗图逗得笑哭","appropriate":true}}</pc_meta>')]
                ),
            )
            observe_core_reaction_response(ev_bare, response)
            self.assertEqual(response.completion_text, "哈哈哈这只猫的表情也太魔性了吧！")
            res = await dispatch_core_bubble_reaction(ev_bare)
            self.assertTrue(res["applied"], res)
            self.assertEqual(res["emoji_id"], 182)
            self.assertEqual(res["track"], "emotional_keep")
            self.assertTrue(all(1 <= sz <= 24 for sz in port.batch_sizes), port.batch_sizes)
            self.assertTrue(db_path.exists())

    def test_pure_domain_modules_have_zero_host_imports_and_zero_regex_wordlists(self):
        root = Path(__file__).resolve().parents[1]
        for rel in (
            "companion_v2/decision/prototype_router.py",
            "companion_v2/decision/qq_emoji_prototypes.py",
        ):
            tree = ast.parse((root / rel).read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertFalse(
                            alias.name.startswith(("astrbot", "astrbot_host")),
                            f"{rel} must stay pure domain, found import {alias.name}",
                        )
                        self.assertNotEqual(alias.name, "re", f"{rel} must not use regex wordlists")
                elif isinstance(node, ast.ImportFrom):
                    mod = node.module or ""
                    self.assertFalse(
                        mod.startswith(("astrbot", "astrbot_host")),
                        f"{rel} must stay pure domain, found from {mod}",
                    )
                    self.assertNotEqual(mod, "re", f"{rel} must not use regex wordlists")


if __name__ == "__main__":
    unittest.main()
