"""Tests for PR-PC5: Expression vector recall (StyleVectorIndex + Fail-Empty + shared cache)."""

from datetime import datetime, timedelta, timezone
import json
import math
import unittest

from companion_v2.conversation.foreground import ContextContribution, ContributionState
from companion_v2.conversation.style_context import select_semantic_style_contributions
from companion_v2.expression.style_vector_index import (
    DEFAULT_STYLE_MIN_SIMILARITY,
    StyleRuleDescriptor,
    StyleVectorIndex,
    build_query_text,
    rotation_penalty_factor,
    rule_index_text,
    rules_version_fingerprint,
)
from companion_v2.model_gateway.embedding import EmbeddingGateway, QueryEmbeddingCache


NOW = datetime(2026, 12, 12, 12, 0, 0, tzinfo=timezone.utc)


def _basis(axis: int, dims: int = 4, jitter: float = 0.0) -> tuple[float, ...]:
    vec = [0.0] * dims
    vec[axis] = 1.0
    if jitter:
        vec[(axis + 1) % dims] = jitter
    norm = math.hypot(*vec)
    return tuple(v / norm for v in vec)


def _make_contribution(signal_id: str, *, situation: str, pattern: str, intent: str = "any") -> ContextContribution:
    payload = json.dumps(
        {
            "signal_id": signal_id,
            "basis": "adopted_dialogue_expression",
            "dimension": "diction",
            "expression": {"kind": "style", "situation": situation, "pattern": pattern, "avoid": ""},
            "proposal": f"{situation}: {pattern}",
            "applicability": {
                "channels": ["private", "group"],
                "relationship_stages": ["any"],
                "emotion_gates": ["any"],
                "intent": intent,
                "keywords": [],
            },
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return ContextContribution(
        f"expression-style:{signal_id}",
        "role.expression",
        "expression_style_rule",
        ContributionState.READY,
        payload,
    )


def _summary_contribution(available: int) -> ContextContribution:
    info = json.dumps(
        {
            "context_at": NOW.isoformat(),
            "selection_partial": False,
            "rules_injected": 0,
            "rules_available": available,
            "learning_mode": "balanced",
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return ContextContribution(
        "expression-style-context",
        "role.expression",
        "expression_style_context",
        ContributionState.READY,
        info,
    )


class _StubEmbeddingPort:
    def __init__(self, vectors_by_text: dict[str, tuple[float, ...]]):
        self.vectors_by_text = dict(vectors_by_text)
        self.calls: list[list[str]] = []
        self._binding_version = "embed-v1"

    def binding(self, provider_id: str, kind: str) -> str:
        return f"{provider_id or 'default'}:{kind}:{self._binding_version}"

    async def embed(self, provider_id: str, texts: list[str]):
        del provider_id
        self.calls.append(list(texts))
        return [self.vectors_by_text.get(t, _basis(3)) for t in texts]


class StyleVectorIndexTests(unittest.TestCase):
    def test_s08_20_rules_three_clusters_sad_never_recalls_meme_and_tech_fails_empty(self):
        # 20 rules across 3 clusters:
        # axis 0 = 惊叹 (7 rules), axis 1 = 安慰 (7 rules), axis 2 = 玩梗 (6 rules)
        rules: list[StyleRuleDescriptor] = []
        vectors: list[tuple[float, ...]] = []
        contribs: list[ContextContribution] = [_summary_contribution(20)]

        clusters = [
            ("exclaim", 7, 0, "对方分享惊喜", "哇塞真的假的"),
            ("comfort", 7, 1, "对方难过受挫", "摸摸头，别太自责啦"),
            ("meme", 6, 2, "群友搞笑玩梗", "哈哈哈哈草生出来了"),
        ]
        for prefix, count, axis, sit, pat in clusters:
            for idx in range(count):
                sid = f"sig-{prefix}-{idx}"
                text = rule_index_text(form={"situation": f"{sit}{idx}", "pattern": f"{pat}{idx}"})
                rules.append(StyleRuleDescriptor(signal_id=sid, run_id="run-1", index_text=text))
                vectors.append(_basis(axis, dims=4, jitter=0.02 * idx))
                contribs.append(_make_contribution(sid, situation=f"{sit}{idx}", pattern=f"{pat}{idx}"))

        index = StyleVectorIndex()
        owner_key = "owner-role-1"
        index.put_vectors(owner_key, rules, vectors, binding="default:embedding:v1")

        # 1. Sad / upset input (aligned with axis 1 = 安慰)
        sad_query = _basis(1, dims=4)
        narrowed, selected_ids = select_semantic_style_contributions(
            tuple(contribs),
            owner_key=owner_key,
            vector_index=index,
            query_vector=sad_query,
            max_rules=2,
            candidate_top_k=6,
            min_similarity=DEFAULT_STYLE_MIN_SIMILARITY,
        )
        self.assertEqual(len(selected_ids), 2)
        self.assertTrue(all(sid.startswith("sig-comfort-") for sid in selected_ids), selected_ids)
        self.assertFalse(any(sid.startswith("sig-meme-") for sid in selected_ids))
        summary_item = next(c for c in narrowed if c.purpose == "expression_style_context")
        summary_data = json.loads(summary_item.payload)
        self.assertEqual(summary_data["selection_mode"], "semantic_vector")
        self.assertEqual(summary_data["rules_injected"], 2)

        # 2. Pure technical question (aligned with axis 3 = orthogonal to all 3 clusters -> cosine ~0.0 < 0.52)
        tech_query = _basis(3, dims=4)
        narrowed_tech, selected_tech = select_semantic_style_contributions(
            tuple(contribs),
            owner_key=owner_key,
            vector_index=index,
            query_vector=tech_query,
            max_rules=2,
            candidate_top_k=6,
            min_similarity=DEFAULT_STYLE_MIN_SIMILARITY,
        )
        # Strict Fail-Empty: zero rules injected!
        self.assertEqual(selected_tech, ())
        self.assertEqual(narrowed_tech, ())

    def test_cosine_times_rotation_decay_and_fail_empty_floor(self):
        rules = [
            StyleRuleDescriptor("sig-overused", "run-1", "situation: 安慰 | pattern: 抱抱"),
            StyleRuleDescriptor("sig-fresh", "run-1", "situation: 安慰 | pattern: 辛苦啦"),
            StyleRuleDescriptor("sig-irrelevant", "run-1", "situation: 玩梗 | pattern: 笑死"),
        ]
        # Both comfort rules have nearly identical similarity (~0.98); irrelevant has ~0.0
        vectors = [
            (0.99, 0.14, 0.0, 0.0),
            (0.96, 0.28, 0.0, 0.0),
            (0.0, 0.0, 1.0, 0.0),
        ]
        index = StyleVectorIndex()
        index.put_vectors("owner-1", rules, vectors, binding="b1")

        usage_map = {
            "sig-overused": (6, NOW - timedelta(minutes=10)),
            "sig-fresh": (0, None),
            "sig-irrelevant": (0, None),
        }
        penalties = {
            sid: rotation_penalty_factor(entry, at=NOW)
            for sid, entry in usage_map.items()
        }
        self.assertLess(penalties["sig-overused"], 0.4)
        self.assertEqual(penalties["sig-fresh"], 1.0)

        ranked = index.rank_candidates(
            "owner-1",
            (1.0, 0.0, 0.0, 0.0),
            rotation_penalties=penalties,
            top_k=6,
            min_similarity=0.52,
        )
        # Fresh comfort rule outranks overused comfort rule; irrelevant unused rule still dropped by min_similarity
        self.assertEqual([m.signal_id for m in ranked], ["sig-fresh", "sig-overused"])

    def test_optional_laya_selector_respects_top6_semantic_gate(self):
        rules = [
            StyleRuleDescriptor("sig-a", "run-1", "situation: 安慰A | pattern: 摸摸"),
            StyleRuleDescriptor("sig-b", "run-1", "situation: 安慰B | pattern: 拍拍"),
            StyleRuleDescriptor("sig-meme", "run-1", "situation: 玩梗 | pattern: 乐"),
        ]
        contribs = (
            _summary_contribution(3),
            _make_contribution("sig-a", situation="安慰A", pattern="摸摸"),
            _make_contribution("sig-b", situation="安慰B", pattern="拍拍"),
            _make_contribution("sig-meme", situation="玩梗", pattern="乐"),
        )
        index = StyleVectorIndex()
        index.put_vectors("owner-1", rules, [_basis(1), _basis(1, jitter=0.05), _basis(2)], binding="b1")
        # Laya tries to pick sig-meme + sig-b; sig-meme fails similarity threshold so only sig-b survives!
        _, selected = select_semantic_style_contributions(
            contribs,
            owner_key="owner-1",
            vector_index=index,
            query_vector=_basis(1),
            laya_selected_ids=("sig-meme", "sig-b"),
            max_rules=2,
        )
        self.assertEqual(selected, ("sig-b",))

    def test_version_fingerprint_invalidates_atomically_on_rule_change(self):
        r1 = [StyleRuleDescriptor("s1", "r1", "situation: a | pattern: b")]
        r2 = [
            StyleRuleDescriptor("s1", "r1", "situation: a | pattern: b"),
            StyleRuleDescriptor("s2", "r1", "situation: c | pattern: d"),
        ]
        fp1 = rules_version_fingerprint(r1, binding="b1")
        fp2 = rules_version_fingerprint(r2, binding="b1")
        fp1_b2 = rules_version_fingerprint(r1, binding="b2")
        self.assertNotEqual(fp1, fp2)
        self.assertNotEqual(fp1, fp1_b2)

        index = StyleVectorIndex()
        index.put_vectors("owner-1", r1, [_basis(0)], binding="b1")
        self.assertTrue(index.has_index("owner-1", expected_fingerprint=fp1))
        self.assertFalse(index.has_index("owner-1", expected_fingerprint=fp2))
        index.put_vectors("owner-1", r2, [_basis(0), _basis(1)], binding="b1")
        self.assertTrue(index.has_index("owner-1", expected_fingerprint=fp2))
        self.assertEqual(build_query_text("当前句", ["上上句", "上一句"]), "上上句\n上一句\n当前句")


class StyleVectorSharedCacheAsyncTests(unittest.IsolatedAsyncioTestCase):
    async def test_zero_extra_embedding_api_calls_when_query_already_cached(self):
        query_text = "今天项目延期了好难过"
        rule_text = rule_index_text(form={"situation": "对方受挫难过", "pattern": "抱抱你，先歇会儿"})
        port = _StubEmbeddingPort({
            query_text: _basis(1),
            rule_text: _basis(1, jitter=0.05),
        })
        shared_cache = QueryEmbeddingCache()
        gateway = EmbeddingGateway(port, cache=shared_cache)
        index = StyleVectorIndex()

        # Simulate memory recall embedding the turn query text first.
        semantic_owner = "sem-owner-turn-1"
        await gateway.embed(semantic_owner, [query_text])
        self.assertEqual(gateway.metrics["calls"], 1)

        # Index the adopted rule (one-time build; second ensure_indexed hits fingerprint = 0 calls).
        rules = [StyleRuleDescriptor("sig-comfort", "run-1", rule_text)]
        self.assertTrue(await index.ensure_indexed("role-owner-1", rules, gateway=gateway))
        calls_after_index = gateway.metrics["calls"]
        self.assertEqual(calls_after_index, 2)
        # Re-checking unchanged rules consumes 0 calls.
        self.assertTrue(await index.ensure_indexed("role-owner-1", rules, gateway=gateway))
        self.assertEqual(gateway.metrics["calls"], calls_after_index)

        # Sync peek & async reuse hit the shared cache populated by memory recall -> ZERO extra API calls!
        peeked = index.peek_cached_query_vector(
            gateway, "role-owner-1", query_text, alternate_owners=(semantic_owner,)
        )
        self.assertIsNotNone(peeked)
        reused = await index.embed_query_reusing_cache(
            gateway, "role-owner-1", query_text, alternate_owners=(semantic_owner,)
        )
        self.assertEqual(reused, peeked)
        self.assertEqual(gateway.metrics["calls"], calls_after_index)

        ranked = index.rank_candidates("role-owner-1", reused)
        self.assertEqual([m.signal_id for m in ranked], ["sig-comfort"])
        self.assertGreater(ranked[0].similarity, 0.95)

    async def test_fix4_live_prepare_style_recall_populates_active_index_and_reuses_cache(self):
        from types import SimpleNamespace as NS
        from astrbot_host.core_reply_context import (
            build_core_reply_prompt_async,
            prepare_live_style_recall,
        )
        from companion_v2.execution.models import digest
        from companion_v2.expression.semantic_service import SemanticService
        from companion_v2.foundation.refs import ScopeKind

        query_comfort = "今天项目延期了好难过"
        query_tech = "如何排查 SQLite WAL checkpoint 锁超时"
        comfort_text = rule_index_text(form={"situation": "对方受挫难过", "pattern": "抱抱你，先歇会儿"})
        meme_text = rule_index_text(form={"situation": "大家一起玩梗搞笑", "pattern": "哈哈哈草"})
        port = _StubEmbeddingPort({
            query_comfort: _basis(1),
            query_tech: _basis(3),
            comfort_text: _basis(1, jitter=0.04),
            meme_text: _basis(2, jitter=0.04),
        })
        shared_cache = QueryEmbeddingCache()
        gateway = EmbeddingGateway(port, cache=shared_cache)
        style_index = StyleVectorIndex()

        ctx = NS(
            key="ctx-live-style-1",
            scope=NS(
                kind=ScopeKind.PRIVATE,
                installation_id="inst",
                platform="onebot",
                bot_id="bot1",
                account_id="acc1",
                native_scope_id="user1",
                conversation_id="conv1",
                session_id="sess1",
            ),
            role_binding=NS(role=NS(subject_id="role1")),
            actor=NS(principal=NS(native_account_id="user1")),
        )
        rules = (
            StyleRuleDescriptor("sig-comfort", "run-1", comfort_text),
            StyleRuleDescriptor("sig-meme", "run-1", meme_text),
        )
        owner_key = digest("role-owner-live")

        # Bind SemanticService.prepare_style_recall / peek_style_query_vector on a live-like stub.
        semantic = NS(
            store=NS(settings=lambda: {"enabled": True, "embedding_provider": "stub-emb", "timeout_seconds": 5.0}),
            gateway=gateway,
            style_index=style_index,
            owner=lambda _c: "sem-owner-live",
        )
        semantic.prepare_style_recall = lambda *a, **kw: SemanticService.prepare_style_recall(semantic, *a, **kw)
        semantic.peek_style_query_vector = lambda *a, **kw: SemanticService.peek_style_query_vector(semantic, *a, **kw)

        contribs = (
            _summary_contribution(2),
            _make_contribution("sig-comfort", situation="对方受挫难过", pattern="抱抱你，先歇会儿"),
            _make_contribution("sig-meme", situation="大家一起玩梗搞笑", pattern="哈哈哈草"),
        )
        style_ctx = NS(
            catalog=NS(role_owner=lambda _c: "role-owner-live"),
            adopted_rule_descriptors=lambda _c: rules,
            capture=lambda _c, _at, policy=None: {"rules_per_turn": 2},
            contributions=lambda snap, _c, _at, policy=None, candidate_pool=False, on_injection=None: contribs,
            usage_map_for=lambda _c: {},
        )
        app = NS(
            tools=NS(semantic=semantic),
            messages=NS(expression_style_context=style_ctx),
            runtime=None,
        )

        # Pre-populate shared_query_embedding_cache (as memory/reaction retrieval does earlier in the turn).
        await gateway.embed("sem-owner-live", [query_comfort], provider_id="stub-emb")
        calls_before = gateway.metrics["calls"]
        self.assertEqual(calls_before, 1)

        # Live host hook prepares index + reuses cached query embedding with 0 extra query calls!
        native_comfort = NS(text=query_comfort, at=NOW, event_id="ev-style-1")
        self.assertFalse(style_index.has_index(owner_key))
        vec = await prepare_live_style_recall(app, ctx, native_comfort)
        self.assertIsNotNone(vec)
        self.assertTrue(style_index.has_index(owner_key))
        # Only 1 batch embed call for building the rules index; 0 calls for query!
        calls_after_first = gateway.metrics["calls"]
        self.assertEqual(calls_after_first, 2)

        # Second turn with same cached query + unchanged rules -> ZERO additional embedding API calls!
        vec2 = await prepare_live_style_recall(app, ctx, native_comfort)
        self.assertEqual(vec2, vec)
        self.assertEqual(gateway.metrics["calls"], calls_after_first)

        # Verify select_semantic_style_contributions chooses comfort rule and skips meme rule.
        narrowed, selected_ids = select_semantic_style_contributions(
            contribs,
            owner_key=owner_key,
            vector_index=style_index,
            query_vector=vec,
            max_rules=2,
        )
        self.assertEqual(selected_ids, ("sig-comfort",))
        self.assertTrue(any("selection_mode" in item.payload and "semantic_vector" in item.payload for item in narrowed))

        # Orthogonal query -> strict Fail-Empty!
        vec_tech = await prepare_live_style_recall(app, ctx, NS(text=query_tech, at=NOW, event_id="ev-style-2"))
        self.assertIsNotNone(vec_tech)
        _, selected_tech = select_semantic_style_contributions(
            contribs,
            owner_key=owner_key,
            vector_index=style_index,
            query_vector=vec_tech,
            max_rules=2,
        )
        self.assertEqual(selected_tech, ())

        # Verify build_core_reply_prompt_async signature forwards style_query_vector cleanly.
        import inspect
        sig = inspect.signature(build_core_reply_prompt_async)
        self.assertIn("style_query_vector", sig.parameters)
        self.assertIn("style_vector_index", sig.parameters)


if __name__ == "__main__":
    unittest.main()
