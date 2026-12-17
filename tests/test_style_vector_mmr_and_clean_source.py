"""Regression suite for cross-group vector isolation, MMR diversity, clean source, auto-trial & AST dedup."""

from __future__ import annotations

import ast
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import time
from types import SimpleNamespace as NS
import unittest

from astrbot_host.core_reply_context import build_core_reply_prompt, prepare_live_style_recall
from companion_v2.conversation.foreground import ContextContribution, ContributionState
from companion_v2.conversation.style_context import (
    compute_style_soft_weight,
    select_semantic_style_contributions,
    style_index_owner_key,
)
from companion_v2.execution.models import digest
from companion_v2.expression.clean_source import (
    AUTO_TRIAL_DECIDED_BY,
    TRIAL_HABIT_SOFT_WEIGHT,
    extract_top_level_user_plain_text,
    is_low_risk_light_habit_for_auto_trial,
)
from companion_v2.expression.configuration import (
    DEFAULTS as EXPR_DEFAULTS,
    GROUP as EXPR_GROUP,
    ExpressionLearningSettings,
    configuration_fields as expr_configuration_fields,
)
from companion_v2.expression.semantic_service import SemanticService
from companion_v2.expression.style_vector_index import (
    DEFAULT_STYLE_MMR_LAMBDA,
    StyleRuleDescriptor,
    StyleVectorIndex,
    rule_index_text,
)
from companion_v2.foundation.refs import RoleOwnerRef, ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.model_gateway.embedding import EmbeddingGateway, QueryEmbeddingCache, unit


def _unit_vec(dim: int, primary_axis: int, *, secondary_axis: int | None = None, secondary_weight: float = 0.0) -> tuple[float, ...]:
    vals = [0.005] * dim
    vals[primary_axis] = 1.0
    if secondary_axis is not None:
        vals[secondary_axis] += secondary_weight
    return unit(vals)


def _cosine(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    ua, ub = unit(a), unit(b)
    return sum(x * y for x, y in zip(ua, ub))


class _StubEmbeddingPort:
    def __init__(self, vectors_by_text: dict[str, tuple[float, ...]], dim: int = 32):
        self._map = dict(vectors_by_text)
        self._dim = dim

    def binding(self, provider_id: str, kind: str) -> str:
        return f"{provider_id or 'default'}:{kind}:v1"

    async def embed(self, provider_id: str, texts):
        del provider_id
        return [
            self._map.get(txt) or _unit_vec(self._dim, idx % self._dim)
            for idx, txt in enumerate(texts)
        ]


def _rule_contribution(
    signal_id: str,
    *,
    dimension: str = "punctuation",
    intent: str = "any",
    pattern: str = "句末轻收",
    decided_by: str | None = None,
) -> ContextContribution:
    payload = {
        "signal_id": signal_id,
        "basis": "adopted_dialogue_expression_snapshot",
        "dimension": dimension,
        "expression": {"kind": "style", "situation": "日常闲聊", "pattern": pattern, "avoid": ""},
        "proposal": pattern,
        "applicability": {
            "channels": ["private", "group"],
            "relationship_stages": ["any"],
            "emotion_gates": ["any"],
            "intent": intent,
            "keywords": [],
        },
    }
    if decided_by:
        payload["decided_by"] = decided_by
    return ContextContribution(
        "expression-style:" + digest(signal_id),
        "role.expression",
        "expression_style_rule",
        ContributionState.READY,
        json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
    )


class CrossGroupStyleVectorIsolationTests(unittest.IsolatedAsyncioTestCase):
    async def test_100_alternating_group_turns_achieve_100pct_index_hit_and_zero_cross_group_overwrite(self):
        dim = 32
        query_text = "今晚大家准备听哪首曲子"
        q_vec = _unit_vec(dim, 0)
        grp_a_t1 = rule_index_text(form={"situation": "群A讨论音乐", "pattern": "群A专属短促反问"})
        grp_a_t2 = rule_index_text(form={"situation": "群A接梗", "pattern": "群A专属停顿省略号"})
        grp_b_t1 = rule_index_text(form={"situation": "群B讨论曲谱", "pattern": "群B专属干脆收尾"})
        grp_b_t2 = rule_index_text(form={"situation": "群B日常搭话", "pattern": "群B专属轻微傲娇哼声"})

        port = _StubEmbeddingPort(
            {
                query_text: q_vec,
                grp_a_t1: _unit_vec(dim, 0, secondary_axis=1, secondary_weight=0.15),
                grp_a_t2: _unit_vec(dim, 0, secondary_axis=2, secondary_weight=0.45),
                grp_b_t1: _unit_vec(dim, 0, secondary_axis=3, secondary_weight=0.15),
                grp_b_t2: _unit_vec(dim, 0, secondary_axis=4, secondary_weight=0.45),
            },
            dim=dim,
        )
        shared_cache = QueryEmbeddingCache()
        gateway = EmbeddingGateway(port, cache=shared_cache)
        style_index = StyleVectorIndex()

        role = SubjectRef("inst", SubjectKind.BOT, "kazusa")
        scope_a = ScopeRef("inst", "onebot", ScopeKind.GROUP, "group-A", "bot1", "acc1", "conv-A", "sess-A")
        scope_b = ScopeRef("inst", "onebot", ScopeKind.GROUP, "group-B", "bot1", "acc1", "conv-B", "sess-B")
        ctx_a = NS(key="ctx-A", scope=scope_a, role_binding=NS(role=role), actor=NS(principal=NS(native_account_id="u1")))
        ctx_b = NS(key="ctx-B", scope=scope_b, role_binding=NS(role=role), actor=NS(principal=NS(native_account_id="u2")))

        rules_a = (
            StyleRuleDescriptor("sig-A1", "run-A", grp_a_t1, scope_key=digest(scope_a)),
            StyleRuleDescriptor("sig-A2", "run-A", grp_a_t2, scope_key=digest(scope_a)),
        )
        rules_b = (
            StyleRuleDescriptor("sig-B1", "run-B", grp_b_t1, scope_key=digest(scope_b)),
            StyleRuleDescriptor("sig-B2", "run-B", grp_b_t2, scope_key=digest(scope_b)),
        )
        contribs_a = (_rule_contribution("sig-A1", pattern="群A专属短促反问"), _rule_contribution("sig-A2", pattern="群A专属停顿省略号"))
        contribs_b = (_rule_contribution("sig-B1", pattern="群B专属干脆收尾"), _rule_contribution("sig-B2", pattern="群B专属轻微傲娇哼声"))

        semantic = NS(
            store=NS(settings=lambda: {"enabled": True, "embedding_provider": "stub", "timeout_seconds": 3.0}),
            gateway=gateway,
            style_index=style_index,
            owner=lambda c: f"sem-win:{c.scope.native_scope_id}",
        )
        semantic.prepare_style_recall = lambda *a, **kw: SemanticService.prepare_style_recall(semantic, *a, **kw)
        semantic.peek_style_query_vector = lambda *a, **kw: SemanticService.peek_style_query_vector(semantic, *a, **kw)

        style_ctx = NS(
            runtime=None,
            catalog=NS(role_owner=lambda c: RoleOwnerRef(c.scope.installation_id, c.scope.bot_id, c.role_binding.role.subject_id)),
            adopted_rule_descriptors=lambda c: rules_a if c.scope.native_scope_id == "group-A" else rules_b,
        )
        key_a = style_index_owner_key(style_ctx, ctx_a)
        key_b = style_index_owner_key(style_ctx, ctx_b)
        self.assertNotEqual(key_a, key_b)

        app = NS(tools=NS(semantic=semantic), messages=NS(expression_style_context=style_ctx), runtime=None)
        # Pre-populate shared query cache under each group's semantic owner (simulating memory/reaction recall).
        await gateway.embed("sem-win:group-A", [query_text], provider_id="stub")
        await gateway.embed("sem-win:group-B", [query_text], provider_id="stub")
        self.assertEqual(gateway.metrics["calls"], 2)

        now = datetime(2026, 12, 16, 15, 0, tzinfo=timezone.utc)
        for turn in range(100):
            active_ctx = ctx_a if turn % 2 == 0 else ctx_b
            active_key = key_a if turn % 2 == 0 else key_b
            active_contribs = contribs_a if turn % 2 == 0 else contribs_b
            expected_prefix = "sig-A" if turn % 2 == 0 else "sig-B"

            q_resolved = await prepare_live_style_recall(app, active_ctx, NS(text=query_text, at=now, event_id=f"e-{turn}"))
            self.assertIsNotNone(q_resolved)
            _, selected_ids = select_semantic_style_contributions(
                active_contribs,
                owner_key=active_key,
                vector_index=style_index,
                query_vector=q_resolved,
                max_rules=2,
            )
            self.assertTrue(selected_ids)
            self.assertTrue(all(sid.startswith(expected_prefix) for sid in selected_ids))

        # 2 pre-populated query embeds + 1 index build for Group A + 1 index build for Group B = 4 total!
        # Turns 3..100 incurred ZERO rule re-indexing overwrites and ZERO query embed calls!
        self.assertEqual(gateway.metrics["calls"], 4)
        self.assertTrue(style_index.has_index(key_a))
        self.assertTrue(style_index.has_index(key_b))


class MMRDiversityAndSoftWeightTests(unittest.TestCase):
    def test_mmr_eliminates_near_duplicate_rules_under_0_3ms_with_pairwise_cosine_below_0_85(self):
        dim = 64
        index = StyleVectorIndex()
        owner_key = "owner-mmr-bench"
        q_vec = _unit_vec(dim, 0, secondary_axis=1, secondary_weight=0.75)

        rules: list[StyleRuleDescriptor] = []
        vectors: list[tuple[float, ...]] = []
        # 5 near-duplicate clones around axis 0 (pairwise cosine > 0.98)
        for i in range(5):
            rules.append(StyleRuleDescriptor(f"clone-{i}", "r1", f"句尾加呀变体{i}"))
            vectors.append(_unit_vec(dim, 0, secondary_axis=2 + i, secondary_weight=0.03 * (i + 1)))
        # Distinct complementary habit along axis 1 (clears min_similarity >= 0.52, orthogonal to axis 0 clones!)
        rules.append(StyleRuleDescriptor("distinct-rhythm", "r1", "短句先应一声再补半句吐槽"))
        vectors.append(_unit_vec(dim, 1, secondary_axis=0, secondary_weight=0.22))
        # 26 background rules on other axes
        for k in range(6, 32):
            rules.append(StyleRuleDescriptor(f"bg-{k}", "r1", f"其他场景规则{k}"))
            vectors.append(_unit_vec(dim, k % dim))

        index.put_vectors(owner_key, rules, vectors, binding="emb:v1")
        vec_by_id = {r.signal_id: v for r, v in zip(rules, vectors)}

        without_mmr = index.rank_candidates(owner_key, q_vec, top_k=2, mmr_enabled=False)
        self.assertEqual([m.signal_id for m in without_mmr], ["clone-0", "clone-1"])
        self.assertGreater(_cosine(vec_by_id[without_mmr[0].signal_id], vec_by_id[without_mmr[1].signal_id]), 0.95)

        with_mmr = index.rank_candidates(
            owner_key,
            q_vec,
            top_k=2,
            mmr_enabled=True,
            mmr_lambda=DEFAULT_STYLE_MMR_LAMBDA,
        )
        self.assertEqual(len(with_mmr), 2)
        self.assertEqual(with_mmr[0].signal_id, "clone-0")
        self.assertEqual(with_mmr[1].signal_id, "distinct-rhythm")
        pairwise = _cosine(vec_by_id[with_mmr[0].signal_id], vec_by_id[with_mmr[1].signal_id])
        self.assertLess(pairwise, 0.85)

        # Latency benchmark: 200 MMR rank calls must average < 0.3 ms per call.
        iterations = 200
        t0 = time.perf_counter()
        for _ in range(iterations):
            index.rank_candidates(owner_key, q_vec, top_k=6, mmr_enabled=True)
        avg_ms = ((time.perf_counter() - t0) * 1000.0) / iterations
        self.assertLess(avg_ms, 0.3, f"MMR ranking averaged {avg_ms:.4f} ms (>= 0.3 ms budget)")

    def test_prefer_avoid_and_auto_trial_soft_weights_guide_ranking(self):
        dim = 16
        index = StyleVectorIndex()
        owner = "owner-soft-weights"
        q_vec = _unit_vec(dim, 0)
        rules = (
            StyleRuleDescriptor("sig-emoji", "r1", "表情习惯"),
            StyleRuleDescriptor("sig-rhythm", "r1", "短句节奏"),
        )
        # Give emoji slightly higher raw cosine than rhythm, then prefer sentence_rhythm & avoid emoji.
        index.put_vectors(
            owner,
            rules,
            (
                _unit_vec(dim, 0, secondary_axis=1, secondary_weight=0.05),
                _unit_vec(dim, 0, secondary_axis=2, secondary_weight=0.22),
            ),
            binding="emb:v1",
        )
        contribs = (
            _rule_contribution("sig-emoji", dimension="emoji", pattern="句末小表情"),
            _rule_contribution("sig-rhythm", dimension="sentence_rhythm", pattern="两短句一停顿"),
        )
        _, chosen = select_semantic_style_contributions(
            contribs,
            owner_key=owner,
            vector_index=index,
            query_vector=q_vec,
            max_rules=1,
            style_decision={"prefer": ["sentence_rhythm"], "avoid": ["emoji"]},
        )
        self.assertEqual(chosen, ("sig-rhythm",))

        trial_payload = {"signal_id": "sig-t", "dimension": "punctuation", "decided_by": AUTO_TRIAL_DECIDED_BY}
        self.assertTrue(
            math.isclose(compute_style_soft_weight(trial_payload, {"intent": "any"}, None), TRIAL_HABIT_SOFT_WEIGHT)
        )


class CleanSourceAndLowRiskAutoTrialTests(unittest.TestCase):
    def test_extract_top_level_user_plain_text_strips_quotes_forwards_ocr_and_stt(self):
        # Pure polluted inputs must yield "" (0 polluted samples entering learning pool).
        polluted_only = (
            '<Quoted Message sender="Alice">哈哈笑死喵～</Quoted Message>',
            "[引用 Alice: 救命啊www]",
            "【合并转发聊天记录】\nAlice: 今天吃什么\nBob: 火锅走起",
            "[图片: OCR 识别文字：特价优惠满100减30]",
            "【图片描述：一张动漫少女弹钢琴的插画】",
            "[语音消息转写：喂喂听得到吗今天风好大]",
            "<system_reminder>Current time: 2026-12-16 23:00</system_reminder>",
            "> 引用别人的长段发言不应该被当成我自己的口癖",
            "[提及机器人] [动画表情]",
        )
        for sample in polluted_only:
            with self.subTest(sample=sample[:28]):
                self.assertEqual(extract_top_level_user_plain_text(sample), "")

        # Mixed message keeps ONLY the user's own top-level typed text.
        mixed = (
            '<Quoted Message sender="Bob">你昨天不是说要去琴房吗喵</Quoted Message>\n'
            "[提及机器人] 哼，我早就练完回来了，少操心。"
            "<system_reminder>In the user message above, @和纱 refers to you (Your ID: 1001).</system_reminder>"
        )
        self.assertEqual(extract_top_level_user_plain_text(mixed), "哼，我早就练完回来了，少操心。")

    def test_low_risk_light_habit_auto_trial_filter_and_settings_registration(self):
        settings = ExpressionLearningSettings.from_values()
        self.assertTrue(settings.mmr_diversity_enabled)
        self.assertTrue(settings.top_level_text_only)
        self.assertIs(EXPR_DEFAULTS["mmr_diversity_enabled"], True)
        self.assertIs(EXPR_DEFAULTS["top_level_text_only"], True)
        field_ids = {f.field_id for f in expr_configuration_fields()}
        self.assertIn(EXPR_GROUP + ".mmr_diversity_enabled", field_ids)
        self.assertIn(EXPR_GROUP + ".top_level_text_only", field_ids)

        good_habit = NS(
            dimension="sentence_rhythm",
            confidence=0.88,
            evidence_handles=("input:h1", "input:h2"),
            applicability={"intent": "casual"},
            expression={"kind": "grammar", "situation": "日常搭话", "pattern": "先简短哼一声再给正经回答"},
            proposal="日常被追问时先简短哼一声再正面答复",
        )
        self.assertTrue(is_low_risk_light_habit_for_auto_trial(good_habit))

        # Reject PII/account IDs, sensitive intents, single-handle flukes, or low confidence.
        with_pii = NS(**{**good_habit.__dict__, "proposal": "联系QQ号 123456789 找群主"})
        self.assertFalse(is_low_risk_light_habit_for_auto_trial(with_pii))

        intimate_habit = NS(**{**good_habit.__dict__, "applicability": {"intent": "intimacy"}})
        self.assertFalse(is_low_risk_light_habit_for_auto_trial(intimate_habit))

        single_handle = NS(**{**good_habit.__dict__, "evidence_handles": ("input:h1",)})
        self.assertFalse(is_low_risk_light_habit_for_auto_trial(single_handle))

    def test_turn_intent_router_defines_detect_memory_provider_active_strictly_once(self):
        router_path = Path(__file__).resolve().parents[1] / "astrbot_host" / "turn_intent_router.py"
        tree = ast.parse(router_path.read_text(encoding="utf-8"), filename=str(router_path))
        defs = [
            node
            for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == "_detect_memory_provider_active"
        ]
        self.assertEqual(len(defs), 1, f"Expected 1 definition of _detect_memory_provider_active, found {len(defs)}")

    def test_mock_expression_owner_without_catalog_does_not_fail_build_core_reply_prompt(self):
        # Regression guard for stubs where expression_style_context has no .catalog attribute.
        expr_owner = NS(
            capture=lambda *_a, **_kw: {"v": "ok"},
            contributions=lambda *_a, **_kw: (
                ContextContribution(
                    "expr-stub", "role.expression", "expression_style_rule",
                    ContributionState.READY, json.dumps({"rule": "短句干脆收尾"}),
                ),
            ),
        )
        app = NS(
            runtime=None,
            background_history=None,
            memory=None,
            tools=NS(semantic=None, group_participation=None),
            router=NS(profiles={}),
            perception_settings=NS(capture=lambda *_a: {"settings": {
                "guidance": "", "calendar_timezone": "Asia/Shanghai", "calendar_enabled": False,
                "current_time_enabled": False, "health_enabled": False, "platform_enabled": False,
                "model_route_enabled": False, "configured_modalities_enabled": False,
            }}),
            messages=NS(
                role_profile_context=None,
                acquaintance=NS(card_contribution=lambda *_a, **_kw: None),
                knowledge=None,
                proactive_inspirations=None,
                relationship_profile_context=None,
                memory_context=None,
                relationship_context=None,
                life_context=None,
                role_growth_context=None,
                role_self_review_context=None,
                open_items_context=None,
                role_state_context=None,
                expression_style_context=expr_owner,
                cross_window_context=None,
            ),
        )
        ctx = NS(
            key="priv:1",
            scope=NS(kind=ScopeKind.PRIVATE, installation_id="i", platform="qq", bot_id="b", account_id="a", native_scope_id="u1"),
            role_binding=NS(role=NS(subject_id="kazusa")),
            actor=NS(subject=NS(subject_id="u1"), principal=NS(native_account_id="u1")),
        )
        from unittest.mock import patch
        with patch("companion_v2.expression.configuration.read_settings", return_value=NS(enabled=True)):
            prompt = build_core_reply_prompt(
                app, ctx, NS(text="早", event_id="ev1"), at=datetime(2026, 12, 16, 1, 0, tzinfo=timezone.utc)
            )
        self.assertIn("短句干脆收尾", prompt.context_instruction)


if __name__ == "__main__":
    unittest.main()
