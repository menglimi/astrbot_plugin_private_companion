"""Unit & adversarial tests for the unified turn semantics bus and prototype router:
1. Neutral CEP v1 Unified Turn Semantic Bus (`turn.semantics_resolved`, standalone + CEP bridge).
2. Three new conditional heads (`memory_query_focus`, `affect_interaction_cue`, `active_extension_control`)
   strictly <= 48 tokens/option and non-colliding with `temporal_recall_scope`.
3. Dismantled `affect_dynamics.py` 210-branch regex (0 false positives on polite/negated/casual text).
4. Zero-LLM <0.3ms Embedding Semantic Prototype Router (`tau=0.62` Fail-Open) replacing offline
   `rest_gate`, `private_closing`, and `reaction_lexicon` lexicons while preserving Class-A hard safety.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from time import perf_counter
from types import SimpleNamespace
import unittest

import numpy as np

from astrbot_host.turn_intent_router import prepare_turn_intent_bundle
from astrbot_host.turn_semantics_bus import (
    CEP_EXTENSION_BUS_ATTRIBUTE,
    TURN_SEMANTICS_SCHEMA,
    TURN_SEMANTICS_TOPIC,
    TurnSemanticsBus,
    get_turn_semantics,
    publish_turn_semantics,
)
from companion_v2.conversation import private_closing
from companion_v2.decision.prototype_router import (
    DEFAULT_PROTOTYPE_THRESHOLD,
    OFFLINE_AFFECT_CUE_ROUTES,
    OFFLINE_PRIVATE_CLOSING_ROUTES,
    OFFLINE_WAKE_URGENCY_ROUTES,
    PrototypeRoute,
    PrototypeRouterCache,
    REACTION_EMOTION_ROUTES,
    SemanticPrototypeRouter,
)
from companion_v2.decision.schemas import (
    ACTIVE_EXTENSION_CONTROL_CHOICES,
    ACTIVE_EXTENSION_DSH_CHOICES,
    ACTIVE_EXTENSION_GAME_CHOICES,
    AFFECT_INTERACTION_CUE_CHOICES,
    HEAD_SPECS,
    MEMORY_QUERY_FOCUS_CHOICES,
)
from companion_v2.decision.turn_intent_bundle import (
    ALL_BUNDLE_HEADS,
    CORE_HEADS,
    TurnIntentBundle,
    compose_turn_intent_questions,
    has_hard_crisis_signal,
    parse_turn_intent_bundle,
)
from companion_v2.expression import reaction_lexicon
from companion_v2.relationships import affect_dynamics
from companion_v2.role_work.life import rest_gate


class NewConditionalHeadsTests(unittest.TestCase):
    def test_three_new_heads_registered_and_strictly_conditional(self):
        for head in ("memory_query_focus", "affect_interaction_cue", "active_extension_control"):
            self.assertIn(head, HEAD_SPECS)
            self.assertIn(head, ALL_BUNDLE_HEADS)
        # Strictly non-colliding with `temporal_recall_scope`.
        self.assertNotIn("temporal_recall_scope", ALL_BUNDLE_HEADS)

        # Default minimal private turn mounts ONLY the 4 core heads.
        base = compose_turn_intent_questions(scope_kind="private")
        self.assertEqual(set(base), set(CORE_HEADS))

        # Conditional toggles activate each head cleanly.
        full_game = compose_turn_intent_questions(
            scope_kind="private",
            memory_provider_active=True,
            affect_tracking_active=True,
            active_extension_mode="game",
        )
        self.assertIn("memory_query_focus", full_game)
        self.assertIn("affect_interaction_cue", full_game)
        self.assertIn("active_extension_control", full_game)
        self.assertEqual(set(full_game["memory_query_focus"]["criteria"]), set(MEMORY_QUERY_FOCUS_CHOICES))
        self.assertEqual(set(full_game["affect_interaction_cue"]["criteria"]), set(AFFECT_INTERACTION_CUE_CHOICES))
        self.assertEqual(set(full_game["active_extension_control"]["criteria"]), set(ACTIVE_EXTENSION_GAME_CHOICES))

        full_dsh = compose_turn_intent_questions(scope_kind="private", active_extension_mode="dsh")
        self.assertEqual(set(full_dsh["active_extension_control"]["criteria"]), set(ACTIVE_EXTENSION_DSH_CHOICES))

        # Every option description stays strictly concise (<= 48 tokens).
        for q_name in ("memory_query_focus", "affect_interaction_cue", "active_extension_control"):
            for opt, desc in full_game[q_name]["criteria"].items():
                self.assertLessEqual(len(desc), 48, f"{q_name}.{opt} exceeds 48-token budget: {desc}")

    def test_parse_bundle_validates_new_heads_and_extension_options(self):
        asked = compose_turn_intent_questions(
            scope_kind="private",
            memory_provider_active=True,
            affect_tracking_active=True,
            active_extension_mode="game",
        )
        raw = {
            "answers": {
                "turn_posture": {"type": "choice", "choice": "casual"},
                "media_request": {"type": "choice", "choice": "none"},
                "turn_tone": {"type": "choice", "choice": "neutral"},
                "memory_recall_need": {"type": "choice", "choice": "deep"},
                "memory_query_focus": {"type": "choice", "choice": "self_profile"},
                "affect_interaction_cue": {"type": "choice", "choice": "neutral"},
                "active_extension_control": {"type": "choice", "choice": "none"},
            }
        }
        bundle = parse_turn_intent_bundle(raw, asked_questions=asked, scope_kind="private")
        self.assertTrue(bundle.is_laya_bundle)
        self.assertEqual(bundle.memory_query_focus, "self_profile")
        self.assertEqual(bundle.affect_interaction_cue, "neutral")
        self.assertEqual(bundle.active_extension_control, "none")
        self.assertTrue(bundle.evaluated_extension_control("give_up"))
        self.assertFalse(bundle.evaluated_extension_control("detail_more"))
        self.assertEqual(bundle.memory_bridge_payload()["memory_query_focus"], "self_profile")


class UnifiedTurnSemanticsBusTests(unittest.IsolatedAsyncioTestCase):
    async def test_standalone_bus_publishes_once_and_deduplicates_per_turn(self):
        host = SimpleNamespace()
        bus = TurnSemanticsBus(host, install=True)
        received = []
        bus.subscribe(lambda payload: received.append(payload), subscriber_id="mc_consumer")

        bundle = TurnIntentBundle(
            turn_posture="distressed",
            turn_tone="upset",
            memory_recall_need="light",
            memory_query_focus="open_loop_followup",
            affect_interaction_cue="neutral",
            sticker_pref_signal="opt_out",
            source="laya_bundle",
            evaluated_heads=("turn_posture", "turn_tone", "memory_recall_need", "memory_query_focus", "affect_interaction_cue", "sticker_pref_signal"),
        )
        first = publish_turn_semantics("turn-101", bundle, host_context=host)
        second = publish_turn_semantics("turn-101", bundle, host_context=host)

        self.assertEqual(first["schema"], TURN_SEMANTICS_SCHEMA)
        self.assertEqual(first["turn_id"], "turn-101")
        self.assertEqual(first["memory_query_focus"], "open_loop_followup")
        self.assertEqual(first["sticker_pref_signal"], "opt_out")
        self.assertEqual(second["turn_id"], "turn-101")
        # Single-pass guarantee: delivered at most once per turn_id.
        self.assertEqual(len(received), 1)
        fetched = get_turn_semantics("turn-101", host_context=host)
        self.assertIsNotNone(fetched)
        self.assertEqual(fetched["turn_tone"], "upset")

    async def test_cep_v1_bridge_forwards_turn_semantics_resolved_topic(self):
        emitted = []

        class _FakeCepBus:
            def is_live(self):
                return True

            def emit_event_nowait(self, topic, payload):
                emitted.append((topic, payload))

        host = SimpleNamespace()
        setattr(host, CEP_EXTENSION_BUS_ATTRIBUTE, _FakeCepBus())

        class _StubLayaClient:
            mode = "stub"

            async def classify_questions(self, _state, questions, **_kw):
                answers = {
                    name: {"type": "choice", "choice": next(iter(spec["criteria"]))}
                    for name, spec in questions.items()
                }
                answers["turn_tone"] = {"type": "choice", "choice": "warm"}
                answers["affect_interaction_cue"] = {"type": "choice", "choice": "warm_affection"}
                return {"answers": answers}

        prepared = {"turn_id": "turn-cep-42", "text": "有你真好"}
        bundle = await prepare_turn_intent_bundle(
            prepared=prepared,
            scope_kind="private",
            user_text="有你真好",
            affect_tracking_active=True,
            host_context=host,
            client=_StubLayaClient(),
            enabled=True,
        )
        self.assertIsNotNone(bundle)
        self.assertEqual(len(emitted), 1)
        self.assertEqual(emitted[0][0], TURN_SEMANTICS_TOPIC)
        self.assertEqual(emitted[0][1]["turn_id"], "turn-cep-42")
        self.assertEqual(emitted[0][1]["affect_interaction_cue"], "warm_affection")
        self.assertEqual(prepared["turn_semantics"]["schema"], TURN_SEMANTICS_SCHEMA)
        self.assertEqual(get_turn_semantics("turn-cep-42", host_context=host)["turn_tone"], "warm")


class EmbeddingPrototypeRouterAndPurgeTests(unittest.IsolatedAsyncioTestCase):
    async def test_prototype_router_sub_0_3ms_latency_and_tau_0_62_fail_open(self):
        # 12 routes x 384 dims realistic benchmark.
        rng = np.random.default_rng(42)
        dim = 384
        routes = [
            PrototypeRoute(name=f"route_{i}", anchors=(f"示例语义原型句子编号 {i} 用于向量中心测试。",))
            for i in range(12)
        ]
        vecs = rng.normal(size=(12, dim)).astype(np.float32)
        vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
        centroids = {routes[i].name: vecs[i].tolist() for i in range(12)}
        router = SemanticPrototypeRouter(routes=routes, centroids=centroids, threshold=DEFAULT_PROTOTYPE_THRESHOLD)
        self.assertTrue(router.is_ready)

        # Exact match clears tau=0.62.
        q_hit = (vecs[3] * 0.95 + vecs[1] * 0.05).astype(np.float32)
        hit = router.route_vector(q_hit)
        self.assertTrue(hit.matched)
        self.assertEqual(hit.route, "route_3")
        self.assertGreaterEqual(hit.score, DEFAULT_PROTOTYPE_THRESHOLD)

        # Orthogonal / low-similarity vector MUST Fail Open (< 0.62).
        low_vec = np.zeros(dim, dtype=np.float32)
        low_vec[0] = 1.0
        # Build explicit orthogonal router to verify exact threshold gate.
        ortho_router = SemanticPrototypeRouter(
            routes=(
                PrototypeRoute(name="a", anchors=("这是第一类自然句原型测试样本。",)),
                PrototypeRoute(name="b", anchors=("这是第二类自然句原型测试样本。",)),
            ),
            centroids={"a": [1.0, 0.0, 0.0], "b": [0.0, 1.0, 0.0]},
            threshold=0.62,
        )
        miss = ortho_router.route_vector([0.5, 0.5, 0.7071])  # max cos = 0.5 < 0.62
        self.assertFalse(miss.matched)
        self.assertIsNone(miss.route)

        # Zero/NaN/dimension mismatch strictly Fail Open without raising.
        self.assertFalse(ortho_router.route_vector([0.0, 0.0, 0.0]).matched)
        self.assertFalse(ortho_router.route_vector([float("nan"), 1.0, 0.0]).matched)
        self.assertFalse(ortho_router.route_vector([1.0, 0.0]).matched)

        # Warm latency benchmark over 200 queries must be strictly < 0.3 ms/query.
        router.route_vector(q_hit)
        t0 = perf_counter()
        for _ in range(200):
            router.route_vector(q_hit)
        avg_ms = ((perf_counter() - t0) * 1000.0) / 200.0
        self.assertLess(avg_ms, 0.3, f"Prototype routing average latency {avg_ms:.4f}ms exceeded 0.3ms")

    async def test_prototype_router_cache_builds_once_per_model(self):
        calls = []

        async def fake_embed(texts: list[str]):
            calls.append(len(texts))
            out = []
            for idx, _ in enumerate(texts):
                v = [0.0] * 4
                v[idx % 4] = 1.0
                out.append(v)
            return out

        cache = PrototypeRouterCache()
        r1 = await cache.get_or_build(model_id="m1", routes=OFFLINE_WAKE_URGENCY_ROUTES, embed_fn=fake_embed)
        r2 = await cache.get_or_build(model_id="m1", routes=OFFLINE_WAKE_URGENCY_ROUTES, embed_fn=fake_embed)
        self.assertIs(r1, r2)
        self.assertEqual(len(calls), 1)

    def test_lexicons_genuinely_removed_and_adversarial_cases_pass(self):
        # Verify hand-written lexicons are genuinely deleted (not relocated).
        for deleted_attr in (
            "_APOLOGY_RE", "_COMFORT_RE", "_AFFECTION_RE", "_WARM_RE", "_HURT_SECOND_PERSON_RE", "_AVOIDANT_RE",
        ):
            self.assertFalse(hasattr(affect_dynamics, deleted_attr), f"affect_dynamics still defines {deleted_attr}")
        for deleted_attr in ("CLUSTERS", "NEGATION", "_ALIASES"):
            self.assertFalse(hasattr(reaction_lexicon, deleted_attr), f"reaction_lexicon still defines {deleted_attr}")
        for deleted_attr in ("WAKEUP_PATTERN", "QUIET_PATTERN", "URGENT_PATTERN", "NO_REPLY_PATTERN"):
            self.assertFalse(hasattr(rest_gate, deleted_attr), f"rest_gate still defines {deleted_attr}")
        for deleted_attr in ("GOODNIGHT_TOKENS", "FAREWELL_TOKENS", "ACK_TOKENS", "_QUESTION_OR_REQUEST"):
            self.assertFalse(hasattr(private_closing, deleted_attr), f"private_closing still defines {deleted_attr}")

        # Adversarial Group 1 & 2: polite inquiry, negated food, casual choice, third-party venting -> neutral.
        for trap in (
            "不好意思问下这题怎么解",
            "这家店一点都不好吃",
            "随便吧",
            "同事说他好累好难过",
            "我朋友说别发表情包",
        ):
            sig = affect_dynamics.classify_interaction_signal(trap)
            self.assertEqual(sig.kind, "neutral", trap)

        # Rest gate offline prototype routing + Class-A hard safety guardrail.
        wake_router = SemanticPrototypeRouter(
            routes=OFFLINE_WAKE_URGENCY_ROUTES,
            centroids={"urgent": [1.0, 0.0, 0.0], "quiet_respect": [0.0, 1.0, 0.0], "normal": [0.0, 0.0, 1.0]},
            threshold=0.62,
        )
        # Colloquial / third-party text without urgent vector stays normal (0).
        self.assertEqual(rest_gate.boundary_score("今天急着买奶茶", prototype_router=wake_router, query_vector=[0.0, 0.0, 0.99])[0], 0)
        self.assertEqual(rest_gate.boundary_score("我妈叫我别说话", prototype_router=wake_router, query_vector=[0.0, 0.0, 0.99])[0], 0)
        # Urgent vector wakes cleanly.
        self.assertEqual(rest_gate.boundary_score("突发急事快醒醒", prototype_router=wake_router, query_vector=[0.99, 0.0, 0.0]), (100, "prototype_wake_urgent"))
        # Quiet vector holds cleanly.
        self.assertEqual(rest_gate.boundary_score("今晚不用回我先睡", prototype_router=wake_router, query_vector=[0.0, 0.99, 0.0]), (-100, "prototype_quiet_respect"))
        # Class-A hard safety crisis ALWAYS triggers 100% deterministically even with NO bundle and NO router!
        self.assertTrue(has_hard_crisis_signal("我不想活了"))
        self.assertEqual(rest_gate.boundary_score("我不想活了"), (100, "hard_safety_crisis"))

        # Private closing offline prototype routing + question punctuation guard.
        close_router = SemanticPrototypeRouter(
            routes=OFFLINE_PRIVATE_CLOSING_ROUTES,
            centroids={"closing": [1.0, 0.0, 0.0], "playful_goodnight": [0.0, 1.0, 0.0], "continue": [0.0, 0.0, 1.0]},
            threshold=0.62,
        )
        now = datetime(2026, 12, 7, 23, 0, tzinfo=timezone.utc)
        dialogue = [
            {"speaker": "assistant", "text": "早点休息吧，晚安<pc_closing/>", "at": (now - timedelta(minutes=2)).isoformat()},
        ]
        settings = private_closing.Settings(enabled=True, window_seconds=1800, prompt_enabled=True)
        # Follow-up question never suppressed even with closing vector.
        q_dec = private_closing.closing_decision(
            settings, dialogue, current_text="晚安玛卡巴卡，对了明天几点？", at=now,
            prototype_router=close_router, query_vector=[0.99, 0.0, 0.0],
        )
        self.assertFalse(q_dec["suppress_reply"])
        # Pure closing vector after role closing suppresses cleanly.
        c_dec = private_closing.closing_decision(
            settings, dialogue, current_text="好的晚安啦", at=now,
            prototype_router=close_router, query_vector=[0.99, 0.0, 0.0],
        )
        self.assertTrue(c_dec["suppress_reply"])

        # Offline affect prototype routing.
        affect_router = SemanticPrototypeRouter(
            routes=OFFLINE_AFFECT_CUE_ROUTES,
            centroids={"apology": [1.0, 0.0, 0.0], "hurt_directed": [0.0, 1.0, 0.0], "neutral": [0.0, 0.0, 1.0]},
            threshold=0.62,
        )
        self.assertEqual(
            affect_dynamics.classify_interaction_signal(
                "不好意思问下这题怎么解",
                prototype_router=affect_router,
                query_vector=[0.0, 0.0, 0.99],
            ).kind,
            "neutral",
        )
        self.assertEqual(
            affect_dynamics.classify_interaction_signal(
                "对不起刚才是我说重了",
                prototype_router=affect_router,
                query_vector=[0.99, 0.0, 0.0],
            ).kind,
            "apology",
        )


if __name__ == "__main__":
    unittest.main()
