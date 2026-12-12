"""Tests for Q1/Q3 backend wiring fixes: temporal_recall_scope, 2-axis AttentionDrift, and style_laya_selected_ids."""

from __future__ import annotations

from contextlib import nullcontext
from datetime import datetime, timezone
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from tests import test_astrbot_staging_host as _host_import  # noqa: F401
from astrbot_host.core_reply_context import (
    build_core_reply_prompt,
    extract_style_laya_selected_ids,
)
from astrbot_host.private_debounce_prewarm import _build_expression_preferences_block
from astrbot_host.turn_intent_router import (
    _detect_memory_provider_active,
    prepare_turn_intent_bundle,
)
from companion_v2.conversation.reply_settings import GROUP as REPLY_GROUP
from companion_v2.conversation.text_processing import EXPRESSION_PREFERENCE_FIELDS, text_policy
from companion_v2.execution.models import digest
from companion_v2.expression.style_vector_index import StyleRuleDescriptor, StyleVectorIndex
from companion_v2.foundation.refs import ScopeKind
from tests.test_pr_pc5_expression_vector_recall import _basis, _make_contribution, _summary_contribution


NOW = datetime(2026, 12, 12, 12, 0, 0, tzinfo=timezone.utc)


class TemporalRecallScopeWiringTests(unittest.IsolatedAsyncioTestCase):
    async def test_turn_intent_router_activates_temporal_recall_scope_when_memory_provider_active(self):
        captured_questions: list[dict] = []

        async def fake_classify(_state, questions, timeout_seconds=None):
            del timeout_seconds
            captured_questions.append(dict(questions))
            return {
                "status": "ok",
                "answers": {
                    "turn_posture": "casual",
                    "media_request": "none",
                    "turn_tone": "neutral",
                    "memory_recall_need": "deep",
                    "memory_query_focus": "past_episode_why",
                    "temporal_recall_scope": "recent_days",
                },
            }

        client = NS(classify_questions=fake_classify, mode="remote")
        prepared: dict = {"turn_id": "t-temporal-1", "channel": "private"}

        # 1. Explicit memory_provider_active=True automatically enables temporal_recall_scope!
        bundle = await prepare_turn_intent_bundle(
            prepared=prepared,
            scope_kind="private",
            user_text="前几天我们聊的那家拉面店叫什么来着？",
            client=client,
            memory_provider_active=True,
        )
        self.assertIsNotNone(bundle)
        self.assertIn("temporal_recall_scope", captured_questions[-1])
        self.assertIn("memory_query_focus", captured_questions[-1])
        self.assertEqual(bundle.temporal_recall_scope, "recent_days")
        self.assertEqual(prepared["turn_semantics"]["temporal_recall_scope"], "recent_days")

        # 2. Auto-detection via delegated application.messages.memory_context also activates it!
        app = NS(
            messages=NS(
                memory_context=NS(
                    delegated=lambda _ctx=None: True,
                    ownership=lambda: {"provider": "memory_companion"},
                )
            )
        )
        self.assertTrue(_detect_memory_provider_active(app, NS()))
        prepared_auto: dict = {"turn_id": "t-temporal-2", "channel": "private"}
        bundle_auto = await prepare_turn_intent_bundle(
            application=app,
            context=NS(scope=NS(kind=ScopeKind.PRIVATE)),
            prepared=prepared_auto,
            scope_kind="private",
            user_text="昨天我跟你说过什么？",
            client=client,
        )
        self.assertIsNotNone(bundle_auto)
        self.assertIn("temporal_recall_scope", captured_questions[-1])
        self.assertEqual(bundle_auto.temporal_recall_scope, "recent_days")

        # 3. Explicit include_temporal_recall_scope=False suppresses it even if memory_provider_active=True.
        prepared_off: dict = {"turn_id": "t-temporal-3", "channel": "private"}
        await prepare_turn_intent_bundle(
            prepared=prepared_off,
            scope_kind="private",
            user_text="随便聊聊",
            client=client,
            memory_provider_active=True,
            include_temporal_recall_scope=False,
        )
        self.assertNotIn("temporal_recall_scope", captured_questions[-1])

        # 4. No memory provider and no explicit opt-in -> zero wasted temporal_recall_scope head.
        prepared_none: dict = {"turn_id": "t-temporal-4", "channel": "private"}
        await prepare_turn_intent_bundle(
            prepared=prepared_none,
            scope_kind="private",
            user_text="早安",
            client=client,
        )
        self.assertNotIn("temporal_recall_scope", captured_questions[-1])


class TwoAxisAttentionDriftAndStyleHookWiringTests(unittest.TestCase):
    def test_prewarm_expression_preferences_extracts_all_two_axis_keys_and_honors_scope(self):
        self.assertIn("attention_anchor_policy", EXPRESSION_PREFERENCE_FIELDS)
        self.assertIn("group_attention_drift_level", EXPRESSION_PREFERENCE_FIELDS)
        self.assertIn("group_attention_anchor_policy", EXPRESSION_PREFERENCE_FIELDS)

        snapshot = NS(
            values={
                f"{REPLY_GROUP}.style_prompt": "",
                f"{REPLY_GROUP}.prompt_style_mode": "free",
                f"{REPLY_GROUP}.enable_humanized_expression": False,
                f"{REPLY_GROUP}.humanized_expression_prompt": "",
                f"{REPLY_GROUP}.reply_length_preference": "balanced",
                f"{REPLY_GROUP}.attention_drift_level": "off",
                f"{REPLY_GROUP}.attention_anchor_policy": "strict",
                f"{REPLY_GROUP}.group_attention_drift_level": "lively",
                f"{REPLY_GROUP}.group_attention_anchor_policy": "loose",
            }
        )
        priv_block = _build_expression_preferences_block(snapshot, scope="private")
        grp_block = _build_expression_preferences_block(snapshot, scope="group")
        self.assertEqual(priv_block, "")
        self.assertIn("灵动", grp_block)
        self.assertIn("松弛", grp_block)

        strict_priv_snap = NS(
            values={
                **snapshot.values,
                f"{REPLY_GROUP}.attention_drift_level": "scattered",
                f"{REPLY_GROUP}.attention_anchor_policy": "strict",
            }
        )
        strict_priv_block = _build_expression_preferences_block(strict_priv_snap, scope="private")
        self.assertIn("跳跃", strict_priv_block)
        self.assertIn("严格", strict_priv_block)

    def test_extract_style_laya_selected_ids_handles_present_empty_and_invalid(self):
        self.assertIsNone(extract_style_laya_selected_ids(None))
        self.assertIsNone(extract_style_laya_selected_ids({}))
        self.assertIsNone(extract_style_laya_selected_ids({"style_laya_selected_ids": []}))
        self.assertIsNone(extract_style_laya_selected_ids({"style_laya_selected_ids": "sig-1"}))
        self.assertEqual(
            extract_style_laya_selected_ids({"style_laya_selected_ids": [" sig-1 ", "", "sig-2"]}),
            ("sig-1", "sig-2"),
        )
        self.assertEqual(
            extract_style_laya_selected_ids(NS(laya_selected_ids=("sig-x",))),
            ("sig-x",),
        )

    def test_build_core_reply_prompt_live_wires_two_axis_drift_and_style_laya_selected_ids(self):
        values = {
            f"{REPLY_GROUP}.style_prompt": "",
            f"{REPLY_GROUP}.prompt_style_mode": "free",
            f"{REPLY_GROUP}.enable_humanized_expression": False,
            f"{REPLY_GROUP}.humanized_expression_prompt": "",
            f"{REPLY_GROUP}.reply_length_preference": "balanced",
            f"{REPLY_GROUP}.attention_drift_level": "off",
            f"{REPLY_GROUP}.attention_anchor_policy": "strict",
            f"{REPLY_GROUP}.group_attention_drift_level": "scattered",
            f"{REPLY_GROUP}.group_attention_anchor_policy": "loose",
        }
        owner_key = digest("role-owner-wiring")
        style_index = StyleVectorIndex()
        style_index.put_vectors(
            owner_key,
            rules=(
                StyleRuleDescriptor("sig-a", "run-1", "一起吐槽玩梗A"),
                StyleRuleDescriptor("sig-b", "run-1", "一起吐槽玩梗B"),
            ),
            vectors=(_basis(0), _basis(0, jitter=0.05)),
            binding="stub:v1",
        )
        contribs = (
            _summary_contribution(2),
            _make_contribution("sig-a", situation="吐槽A", pattern="模式A"),
            _make_contribution("sig-b", situation="吐槽B", pattern="模式B"),
        )
        style_ctx = NS(
            catalog=NS(role_owner=lambda _c: "role-owner-wiring"),
            capture=lambda _c, _at, policy=None: {"rules_per_turn": 2},
            contributions=lambda snap, _c, _at, policy=None, candidate_pool=False, on_injection=None: contribs,
            usage_map_for=lambda _c: {},
        )
        app = NS(
            runtime=None,
            messages=NS(expression_style_context=style_ctx),
            reply_settings=NS(snapshot=lambda _actor, _ctx, _at: NS(values=values)),
            router=NS(profiles={}),
            tools=NS(semantic=NS(style_index=style_index)),
        )

        def make_ctx(kind: ScopeKind):
            return NS(
                key=f"ctx-wiring-{kind.value}",
                scope=NS(
                    kind=kind,
                    installation_id="inst",
                    platform="onebot",
                    bot_id="bot1",
                    account_id="acc1",
                    native_scope_id="grp1" if kind is ScopeKind.GROUP else "user1",
                    conversation_id="conv1",
                    session_id="sess1",
                ),
                role_binding=NS(role=NS(subject_id="role1")),
                actor=NS(principal=NS(native_account_id="user1")),
            )

        native_in = NS(text="哈哈这波笑死", at=NOW, event_id="ev-wire-1")

        with (
            patch(
                "companion_v2.expression.configuration.read_settings",
                return_value={"enabled": True, "rules_per_turn": 2},
            ),
            patch("astrbot_host.core_reply_context.validation_batch", lambda *_a, **_kw: nullcontext()),
        ):
            # Private scope: drift_level="off" -> NO drift guidance injected!
            priv_prompt = build_core_reply_prompt(
                app,
                make_ctx(ScopeKind.PRIVATE),
                native_in,
                at=NOW,
                style_query_vector=_basis(0),
                style_vector_index=style_index,
                laya_decision={"style_laya_selected_ids": ("sig-b",)},
            )
            self.assertNotIn("跳跃", priv_prompt.stable_instruction)
            # style_laya_selected_ids carried on laya_decision narrowed top-K down to sig-b!
            self.assertEqual(priv_prompt.expression_signal_ids, ("sig-b",))

            # Group scope: group_attention_drift_level="scattered" + group_attention_anchor_policy="loose"
            # MUST fire via .instruction_for_scope("group")!
            grp_prompt = build_core_reply_prompt(
                app,
                make_ctx(ScopeKind.GROUP),
                native_in,
                at=NOW,
                style_query_vector=_basis(0),
                style_vector_index=style_index,
            )
            self.assertIn("跳跃", grp_prompt.stable_instruction)
            self.assertIn("松弛", grp_prompt.stable_instruction)
            # Graceful no-op when style_laya_selected_ids is absent -> both semantic top-K rules survive!
            self.assertEqual(grp_prompt.expression_signal_ids, ("sig-a", "sig-b"))

        # Verify TextPolicy consistency directly.
        pol = text_policy({k.rsplit(".", 1)[1]: v for k, v in values.items()})
        self.assertEqual(pol.instruction_for_scope("private"), "")
        self.assertIn("跳跃", pol.instruction_for_scope("group"))
        self.assertIn("松弛", pol.instruction_for_scope("group"))
