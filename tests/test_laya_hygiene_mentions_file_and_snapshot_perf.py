"""Synthetic regression tests for Laya prompt hygiene, quote/mention cleanup,
batched turn-intent snapshot reads, and non-blocking async File inspection.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from tests import astrbot_data_root  # noqa: F401 - isolate AstrBot paths before SDK imports

from astrbot.core.message.components import At, File, Plain, Reply
from astrbot_host.core_reply_decision import _recent_group_bot_messages
from astrbot_host.core_reply_mentions import (
    BARE_MENTION_SENTINEL_PROMPT,
    restore_bare_mention_prompt,
    restore_group_mentions,
)
from astrbot_host.core_reply_perception import event_has_video
from astrbot_host.core_reply_steering import (
    SteeringSupplement,
    format_steering_event_text,
    merge_steering_input,
)
from astrbot_host.private_debounce import PrivateDebounce
from astrbot_host.private_reply_followup import _transfer_attachment_files as transfer_followup_files
from astrbot_host.turn_intent_router import prepare_turn_intent_bundle
from companion_v2.adapters.astrbot.group import NativeGroupBridge
from companion_v2.conversation.group_timing import SELF_MENTION
from companion_v2.conversation.style_context import ConversationExpressionStyleContext
from companion_v2.decision.turn_intent_bundle import (
    compose_turn_intent_questions,
    parse_turn_intent_bundle,
)
from companion_v2.execution.models import TaskContext, digest, encode, stamp
from companion_v2.expression.configuration import ExpressionLearningSettings
from companion_v2.expression.sample_review import ExpressionSampleReviewStore
from companion_v2.expression.style_evidence import ExpressionSampleCatalog
from companion_v2.foundation.refs import (
    ScopeKind,
    ScopeRef,
    SubjectKind,
    SubjectRef,
)
from companion_v2.identity_policy.group_audience import group_audience
from companion_v2.identity_policy.models import (
    AuthenticatedHostPrincipal,
    ResolvedIdentity,
    RoleBinding,
)
from companion_v2.sources.dependencies import active_validation_batch
from companion_v2.storage.runtime import StorageRuntime


NOW = datetime(2026, 12, 22, 1, 30, 0, tzinfo=timezone.utc)


def _group_context(conversation_id: str = "conv-1", *, group_id: str = "group-synth-1",
                   speaker_id: str = "user-synth-1", role_id: str = "role-synth-1") -> TaskContext:
    scope = ScopeRef(
        installation_id="inst-synth",
        platform="onebot",
        kind=ScopeKind.GROUP,
        native_scope_id=group_id,
        bot_id="bot-synth",
        account_id="acc-synth",
        conversation_id=conversation_id,
        session_id=group_id,
    )
    role = SubjectRef("inst-synth", SubjectKind.BOT, role_id)
    user = SubjectRef("inst-synth", SubjectKind.HUMAN, f"human:{speaker_id}")
    principal = AuthenticatedHostPrincipal(
        installation_id="inst-synth",
        host_id="host-synth",
        platform="onebot",
        native_account_id=speaker_id,
        bot_id="bot-synth",
        account_id="acc-synth",
    )
    actor = ResolvedIdentity(
        principal=principal,
        subject=user,
        binding_id="bind-1",
        binding_revision=1,
        policy_revision=1,
    )
    role_binding = RoleBinding(scope=scope, role=role, revision=1)
    audience = group_audience(scope, user)
    return TaskContext(actor=actor, role_binding=role_binding, audience=audience)


class LayaTemporalAndMediaPromptHygieneTests(unittest.TestCase):
    def test_temporal_recall_scope_excludes_late_night_clock_and_routine_quote_banter(self):
        questions = compose_turn_intent_questions(
            scope_kind="group",
            memory_provider_active=True,
            include_temporal_recall_scope=True,
        )
        temporal = questions["temporal_recall_scope"]
        self.assertIn("00:00", temporal["instructions"])
        self.assertIn("系统", temporal["instructions"])
        self.assertIn("none", temporal["instructions"])
        self.assertIn("深夜", temporal["criteria"]["none"])
        self.assertIn("引用", temporal["criteria"]["none"])
        self.assertIn("非仅因当前时钟", temporal["criteria"]["today_evening"])

        parsed = parse_turn_intent_bundle(
            {"answers": {"temporal_recall_scope": {"type": "choice", "choice": "none"}}},
            asked_questions=questions,
            scope_kind="group",
        )
        self.assertEqual(parsed.temporal_recall_scope, "none")

    def test_media_request_covers_cosplay_and_attached_image_reference_generation(self):
        questions = compose_turn_intent_questions(scope_kind="group")
        media = questions["media_request"]
        self.assertIn("cos一下这个", media["instructions"])
        self.assertIn("按这张图画", media["instructions"])
        self.assertIn("帮我改一下这张图", media["instructions"])
        self.assertIn("cos", media["criteria"]["image_gen"].lower())
        self.assertIn("换装", media["criteria"]["image_gen"])
        self.assertIn("风格化", media["criteria"]["image_gen"])
        self.assertIn("帮我改一下这张图", media["criteria"]["image_edit"])

        for choice in ("image_gen", "image_edit", "none"):
            parsed = parse_turn_intent_bundle(
                {"answers": {"media_request": {"type": "choice", "choice": choice}}},
                asked_questions=questions,
                scope_kind="group",
            )
            self.assertEqual(parsed.media_request, choice)


class GroupResolvedQuotePlaceholderTests(unittest.TestCase):
    def _event(self, native_parts, raw_segments=None):
        raw_message = {"message": raw_segments} if raw_segments is not None else None
        return NS(
            message_obj=NS(
                message=list(native_parts),
                raw_message=raw_message,
                self_id="bot-100",
            ),
            platform_meta=NS(name="aiocqhttp"),
            get_extra=lambda _k, default=None: default,
        )

    def test_omits_unavailable_quote_placeholder_when_raw_reply_has_resolved_native_text(self):
        ev = self._event(
            native_parts=[
                Reply(id="m-10", message_str="上一条内容"),
                At(qq="bot-100", name="测试助手"),
                Plain(text=" 我睡沙发"),
            ],
            raw_segments=[
                {"type": "reply", "data": {"id": "m-10"}},
                {"type": "at", "data": {"qq": "bot-100"}},
                {"type": "text", "data": {"text": " 我睡沙发"}},
            ],
        )
        rendered = NativeGroupBridge._text_only_parts(ev, NS(account_id="bot-100"))
        self.assertNotIn("[引用消息不可用]", rendered)
        self.assertIn("我睡沙发", rendered)

    def test_omits_unavailable_quote_placeholder_when_native_reply_has_chain(self):
        ev = self._event(
            native_parts=[
                Reply(id="m-11", chain=[Plain(text="被引用的内容")]),
                Plain(text="同意"),
            ],
        )
        rendered = NativeGroupBridge._text_only_parts(ev, NS(account_id="bot-100"))
        self.assertEqual(rendered, "同意")
        self.assertNotIn("[引用消息不可用]", rendered)

    def test_resolved_reply_only_message_stays_nonempty_without_unavailable_placeholder(self):
        ev = self._event(
            native_parts=[Reply(id="m-12", message_str="被引用的内容")],
        )
        rendered = NativeGroupBridge._text_only_parts(ev, NS(account_id="bot-100"))
        self.assertEqual(rendered, "[引用消息]")
        self.assertNotIn("[引用消息不可用]", rendered)

    def test_unresolved_empty_reply_still_emits_unavailable_placeholder(self):
        ev = self._event(
            native_parts=[Reply(id="m-99"), Plain(text="看看这条")],
        )
        rendered = NativeGroupBridge._text_only_parts(ev, NS(account_id="bot-100"))
        self.assertIn("[引用消息不可用]", rendered)
        self.assertIn("看看这条", rendered)


class SelfMentionHygieneTests(unittest.TestCase):
    def test_steering_strips_mid_sentence_and_trailing_self_mentions_while_preserving_bare(self):
        ev = NS(message_obj=NS(message=[Plain(text="我睡沙发")], raw_message=None, self_id="bot-100"))
        cleaned = format_steering_event_text(
            ev,
            fallback_text="@测试助手\n我睡沙发<提及自己>\n给你",
            account_id="bot-100",
        )
        self.assertEqual(cleaned, "@测试助手\n我睡沙发\n给你")
        self.assertNotIn(SELF_MENTION, cleaned)

        bare = format_steering_event_text(
            NS(message_obj=NS(message=[], raw_message=None, self_id="bot-100")),
            fallback_text="",
            account_id="bot-100",
            group_message_text=SELF_MENTION,
        )
        self.assertEqual(bare, SELF_MENTION)

        merged = merge_steering_input(
            "我睡沙发<提及自己>",
            [SteeringSupplement(event_id="e-2", sender_id="u-1", text="<提及自己> 给你")],
        )
        self.assertEqual(merged, "我睡沙发\n给你")

        merged_from_bare = merge_steering_input(
            SELF_MENTION,
            [SteeringSupplement(event_id="e-3", sender_id="u-1", text="帮我看一下")],
        )
        self.assertEqual(merged_from_bare, "帮我看一下")

        merged_bare_only = merge_steering_input(SELF_MENTION, [])
        self.assertEqual(merged_bare_only, SELF_MENTION)

    def test_restore_bare_mention_skips_or_strips_duplicate_when_native_at_bot_present(self):
        event = NS(
            message_obj=NS(
                message=[Reply(id="q-1", message_str="原消息"), At(qq="bot-100", name="测试助手")],
                self_id="bot-100",
            )
        )
        prepared = {
            "group_trigger": {"mentioned": True, "bare_mention": True},
        }
        # Duplicate <提及自己> alongside native @bot after </Quoted Message> is stripped cleanly.
        req_dup = NS(
            prompt=f"{SELF_MENTION} \n<Quoted Message>\n群友甲: 哈喽\n</Quoted Message>\n@测试助手",
            retrieval_query=SELF_MENTION,
        )
        restore_bare_mention_prompt(req_dup, prepared, event=event)
        self.assertEqual(req_dup.prompt, "<Quoted Message>\n群友甲: 哈喽\n</Quoted Message>\n@测试助手")
        self.assertNotIn(SELF_MENTION, req_dup.prompt)
        self.assertEqual(req_dup.retrieval_query, "")

        # When extra_user_content_parts already has native @bot, sentinel prompt is NOT replaced by <提及自己>.
        req_extra = NS(
            prompt=BARE_MENTION_SENTINEL_PROMPT,
            extra_user_content_parts=[
                NS(text="<Quoted Message>\n群友甲: 哈喽\n</Quoted Message>"),
                NS(text="@测试助手"),
            ],
        )
        restore_group_mentions(event, req_extra, NS(text="", group_message_text=SELF_MENTION), None)
        restore_bare_mention_prompt(req_extra, prepared, event=event)
        self.assertNotIn(SELF_MENTION, req_extra.prompt)

        # True bare mention without native @bot anywhere still restores <提及自己>.
        req_true_bare = NS(prompt=BARE_MENTION_SENTINEL_PROMPT, extra_user_content_parts=[])
        restore_bare_mention_prompt(req_true_bare, prepared, event=NS(message_obj=NS(message=[], self_id="bot-100")))
        self.assertEqual(req_true_bare.prompt, SELF_MENTION)

    def test_restore_bare_mention_does_not_strip_when_only_other_user_or_quoted_body_has_at(self):
        event = NS(
            message_obj=NS(
                message=[At(qq="bot-100", name="测试助手"), At(qq="user-200", name="林小夏")],
                self_id="bot-100",
            )
        )
        prepared = {"group_trigger": {"mentioned": True, "bare_mention": False}}
        req_other = NS(prompt=f"{SELF_MENTION} 帮我问问 @林小夏")
        restore_bare_mention_prompt(req_other, prepared, event=event)
        self.assertEqual(req_other.prompt, f"{SELF_MENTION} 帮我问问 @林小夏")

        req_quoted_only = NS(prompt=f"{SELF_MENTION} 看看这条\n<Quoted Message>\n@测试助手 昨天说了啥\n</Quoted Message>")
        restore_bare_mention_prompt(req_quoted_only, prepared, event=event)
        self.assertEqual(
            req_quoted_only.prompt,
            f"{SELF_MENTION} 看看这条\n<Quoted Message>\n@测试助手 昨天说了啥\n</Quoted Message>",
        )

        # Prefix-similar nickname, email address, or missing event context must NOT falsely strip leading <提及自己>.
        req_prefix_collision = NS(prompt=f"{SELF_MENTION} 问问 @测试助手二号 和 foo@bot-100.com 以及 @bot-10086")
        restore_bare_mention_prompt(req_prefix_collision, prepared, event=event)
        self.assertEqual(
            req_prefix_collision.prompt,
            f"{SELF_MENTION} 问问 @测试助手二号 和 foo@bot-100.com 以及 @bot-10086",
        )

        req_no_event = NS(prompt=f"{SELF_MENTION} 帮我问问 @林小夏")
        restore_bare_mention_prompt(req_no_event, prepared, event=None)
        self.assertEqual(req_no_event.prompt, f"{SELF_MENTION} 帮我问问 @林小夏")


class TurnIntentSnapshotBatchingPerfTests(unittest.IsolatedAsyncioTestCase):
    def test_style_context_capture_batches_group_evidence_and_sample_reviews(self):
        from astrbot_host.core_reply_context import has_narrow_expression_style_candidates
        from astrbot_host.turn_intent_router import _detect_narrow_style_rules_present
        from companion_v2.storage.native_conversation_schema import ensure_native_conversation_schema
        from companion_v2.storage.native_dedup import DEDUP_INDEX_STATEMENTS, DEDUP_TABLE_STATEMENTS

        with TemporaryDirectory() as tmpdir:
            runtime = StorageRuntime.open(data_root=Path(tmpdir), installation_id="inst-synth")
            try:
                ensure_native_conversation_schema(runtime)
                with runtime.transaction() as conn:
                    for stmt in (*DEDUP_TABLE_STATEMENTS, *DEDUP_INDEX_STATEMENTS):
                        conn.execute(stmt)
                current_ctx = _group_context(conversation_id="conv-cur")
                older_ctxs = [_group_context(conversation_id=f"conv-old-{i}") for i in range(6)]
                catalog = ExpressionSampleCatalog(runtime)
                owner_key = digest(catalog.role_owner(current_ctx))
                reviews = ExpressionSampleReviewStore(runtime)

                revoked_handle = "native-input:obs-revoked"
                rb_key = encode(current_ctx.role_binding)
                with runtime.transaction() as conn:
                    for idx, ctx in enumerate([current_ctx, *older_ctxs]):
                        ctx_json = encode(ctx)
                        ctx_hash = digest(ctx_json)
                        obs_at = stamp(NOW - timedelta(minutes=idx + 1))
                        ctx_ref = json.dumps({"_ctx_ref": ctx_hash}, separators=(",", ":"))
                        conn.execute(
                            """INSERT INTO conversation_contexts
                               (context_hash, context_key, scope_kind, role_binding_key, context_json, byte_size, created_at)
                               VALUES (?, ?, 'group', ?, ?, ?, ?)""",
                            (ctx_hash, ctx.key, rb_key, ctx_json, len(ctx_json), stamp(NOW)),
                        )
                        conn.execute(
                            """INSERT INTO conversation_native_turns
                               (turn_id, context_key, context_json, role_instruction, input_observation_id,
                                observed_at, generation_state, phase_at, last_sent_at, scope_kind, role_binding_key, context_hash)
                               VALUES (?, ?, ?, 'synth-role', ?, ?, 'completed', ?, ?, 'group', ?, ?)""",
                            (f"turn-{idx}", ctx.key, ctx_ref, f"obs-{idx}", obs_at, obs_at, obs_at, rb_key, ctx_hash),
                        )
                        conn.execute(
                            """INSERT INTO conversation_native_observations
                               (observation_id, context_key, memory_owner, conversation_owner, turn_id, event_id,
                                kind, delivery_state, context_json, source_json, content_hash, observed_at,
                                effective_at, scope_kind, role_binding_key, context_hash)
                               VALUES (?, ?, 'mem-owner', 'conv-owner', ?, ?, 'input', 'input_observed',
                                       ?, '{}', ?, ?, ?, 'group', ?, ?)""",
                            (f"obs-{idx}", ctx.key, f"turn-{idx}", f"ev-{idx}", ctx_ref,
                             digest(f"body-{idx}"), obs_at, obs_at, rb_key, ctx_hash),
                        )
                    # Insert 120 adopted conversation_input rules across 7 windows (2 handles each = 240 handles).
                    for i in range(120):
                        src_ctx = older_ctxs[i % len(older_ctxs)] if i % 3 else current_ctx
                        scope_k = digest(src_ctx.scope)
                        run_id = f"run-{i}"
                        sig_id = f"sig-{i:03d}"
                        handles = (
                            [revoked_handle]
                            if i == 5
                            else [f"native-input:obs-h-{i}-a", f"native-input:obs-h-{i}-b"]
                        )
                        sample = {
                            "source_kind": "conversation_input",
                            "context_key": src_ctx.key,
                            "opened_at": stamp(NOW - timedelta(hours=2)),
                            "closed_at": stamp(NOW - timedelta(hours=1)),
                        }
                        created = stamp(NOW - timedelta(hours=1))
                        conn.execute(
                            """INSERT INTO expression_style_runs
                               (run_id, owner_key, scope_key, sample_json, material_hash, summary, state, created_at, decided_at)
                               VALUES (?, ?, ?, ?, ?, 'synth-summary', 'decided', ?, ?)""",
                            (run_id, owner_key, scope_k, json.dumps(sample), digest(f"mat-{i}"), created, created),
                        )
                        conn.execute(
                            """INSERT INTO expression_style_signals
                               (signal_id, run_id, owner_key, scope_key, dimension, observation, proposal,
                                confidence, evidence_json, state, created_at, decided_at, decided_by,
                                decision_key, ordinal, applicability_json)
                               VALUES (?, ?, ?, ?, 'diction', 'obs', ?, 0.8, ?, 'adopted', ?, ?, 'operator', ?, ?, ?)""",
                            (
                                sig_id, run_id, owner_key, scope_k, f"表达习惯-{i}",
                                json.dumps(handles), created, created, f"dk-{i}", i,
                                json.dumps({"channels": ["group"], "intent": "tease"}),
                            ),
                        )
                    # Mark sig-005's sample as rejected in its originating window.
                    revoked_src = older_ctxs[5 % len(older_ctxs)]
                    conn.execute(
                        "INSERT INTO runtime_metadata(key, value) VALUES (?, ?)",
                        (
                            reviews.key(revoked_src, revoked_handle),
                            json.dumps({"handle": revoked_handle, "state": "rejected", "revision": 1}),
                        ),
                    )

                style_ctx = ConversationExpressionStyleContext(catalog)
                policy = ExpressionLearningSettings.from_values({
                    "enabled": True,
                    "group_learning_enabled": True,
                    "group_application_enabled": True,
                    "rotation_candidate_limit": 64,
                })

                read_calls = 0
                orig_read_one = runtime.read_one
                orig_read_all = runtime.read_all

                def _count_one(*args, **kwargs):
                    nonlocal read_calls
                    read_calls += 1
                    return orig_read_one(*args, **kwargs)

                def _count_all(*args, **kwargs):
                    nonlocal read_calls
                    read_calls += 1
                    return orig_read_all(*args, **kwargs)

                with patch.object(runtime, "read_one", side_effect=_count_one), \
                     patch.object(runtime, "read_all", side_effect=_count_all):
                    with runtime.read_snapshot():
                        snap = style_ctx.capture(current_ctx, NOW, policy=policy)

                self.assertEqual(snap["state"], "ready")
                self.assertTrue(snap["truncated"])
                self.assertEqual(len(snap["references"]), 64)
                picked_ids = {ref["signal_id"] for ref in snap["references"]}
                self.assertNotIn("sig-005", picked_ids)
                # Previously ~500+ SQLite point reads for 120 rules / 240 handles; now bounded O(1).
                self.assertLessEqual(read_calls, 25, f"Expected cold batched reads <= 25, got {read_calls}")

                # Steady-state warm capture + router narrow-style detection stay bounded O(1).
                fake_app = NS(runtime=runtime, messages=NS(expression_style_context=style_ctx))
                read_calls = 0
                with patch.object(runtime, "read_one", side_effect=_count_one), \
                     patch.object(runtime, "read_all", side_effect=_count_all):
                    with runtime.read_snapshot():
                        warm_snap = style_ctx.capture(current_ctx, NOW, policy=policy)
                self.assertEqual(warm_snap["references"], snap["references"])
                self.assertLessEqual(read_calls, 16, f"Expected warm batched reads <= 16, got {read_calls}")

                # Exact equivalence check: batched capture must match unbatched evidence_context/handles_allowed 100%.
                def _legacy_allows(ctx, handles):
                    return all(
                        (v := catalog.reviews.read(ctx, h)) is None or v["state"] != "rejected"
                        for h in handles
                    )

                with patch.object(catalog, "batch_group_evidence_contexts", None), \
                     patch.object(catalog.reviews, "read_raw_keys", None), \
                     patch.object(catalog.reviews, "allows_handles", side_effect=_legacy_allows):
                    unbatched_snap = style_ctx.capture(current_ctx, NOW, policy=policy)
                self.assertEqual(snap["references"], unbatched_snap["references"])
                self.assertEqual(snap["truncated"], unbatched_snap["truncated"])

                read_calls = 0
                with patch("companion_v2.expression.configuration.read_settings", return_value=policy), \
                     patch.object(runtime, "read_one", side_effect=_count_one), \
                     patch.object(runtime, "read_all", side_effect=_count_all):
                    with runtime.read_snapshot():
                        self.assertTrue(has_narrow_expression_style_candidates(fake_app, current_ctx, NOW))
                        self.assertTrue(_detect_narrow_style_rules_present(fake_app, current_ctx, at=NOW))
                self.assertLessEqual(read_calls, 35, f"Expected two warm narrow checks <= 35 reads, got {read_calls}")
            finally:
                runtime.close()

    def test_batch_group_evidence_contexts_equivalence_and_zero_n_plus_1_for_legacy_and_foreign_keys(self):
        from companion_v2.execution.models import TaskError
        from companion_v2.storage.native_conversation_schema import ensure_native_conversation_schema
        from companion_v2.storage.native_dedup import DEDUP_INDEX_STATEMENTS, DEDUP_TABLE_STATEMENTS

        with TemporaryDirectory() as tmpdir:
            runtime = StorageRuntime.open(data_root=Path(tmpdir), installation_id="inst-synth")
            try:
                ensure_native_conversation_schema(runtime)
                with runtime.transaction() as conn:
                    for stmt in (*DEDUP_TABLE_STATEMENTS, *DEDUP_INDEX_STATEMENTS):
                        conn.execute(stmt)
                current_ctx = _group_context(conversation_id="conv-cur")
                batch_ctx = _group_context(conversation_id="conv-batch")
                dedup_ctx = _group_context(conversation_id="conv-dedup")
                legacy_ctx = _group_context(conversation_id="conv-legacy")
                foreign_ctxs = [_group_context(conversation_id=f"conv-for-{i}", group_id=f"group-other-{i}") for i in range(12)]
                missing_keys = [digest(f"missing-ctx-{i}") for i in range(12)]

                rb_key = encode(current_ctx.role_binding)
                obs_at = stamp(NOW - timedelta(minutes=5))
                with runtime.transaction() as conn:
                    # 1. conversation_batches (2 rows for same origin_key)
                    for bidx in range(2):
                        conn.execute(
                            """INSERT INTO conversation_batches
                               (batch_id, origin_key, context_json, role_instruction, state, revision, created_at, contributions_json)
                               VALUES (?, ?, ?, 'synth-role', 'ready', 1, ?, '[]')""",
                            (f"batch-{bidx}", batch_ctx.key, encode(batch_ctx), obs_at),
                        )
                    # 2. conversation_contexts + deduped observation
                    dedup_json = encode(dedup_ctx)
                    dedup_hash = digest(dedup_json)
                    dedup_ref = json.dumps({"_ctx_ref": dedup_hash}, separators=(",", ":"))
                    conn.execute(
                        """INSERT INTO conversation_contexts
                           (context_hash, context_key, scope_kind, role_binding_key, context_json, byte_size, created_at)
                           VALUES (?, ?, 'group', ?, ?, ?, ?)""",
                        (dedup_hash, dedup_ctx.key, rb_key, dedup_json, len(dedup_json), obs_at),
                    )
                    conn.execute(
                        """INSERT INTO conversation_native_observations
                           (observation_id, context_key, memory_owner, conversation_owner, turn_id, event_id,
                            kind, delivery_state, context_json, source_json, content_hash, observed_at,
                            effective_at, scope_kind, role_binding_key, context_hash)
                           VALUES ('obs-dedup', ?, 'mem', 'conv', 't-dedup', 'e-dedup',
                                   'input', 'input_observed', ?, '{}', ?, ?, ?, 'group', ?, ?)""",
                        (dedup_ctx.key, dedup_ref, digest("dedup"), obs_at, obs_at, rb_key, dedup_hash),
                    )
                    # 3. legacy inline observation (NOT in conversation_contexts)
                    conn.execute(
                        """INSERT INTO conversation_native_observations
                           (observation_id, context_key, memory_owner, conversation_owner, turn_id, event_id,
                            kind, delivery_state, context_json, source_json, content_hash, observed_at,
                            effective_at, scope_kind, role_binding_key, context_hash)
                           VALUES ('obs-legacy', ?, 'mem', 'conv', 't-legacy', 'e-legacy',
                                   'input', 'input_observed', ?, '{}', ?, ?, ?, 'group', ?, '')""",
                        (legacy_ctx.key, encode(legacy_ctx), digest("legacy"), obs_at, obs_at, rb_key),
                    )
                    # 4. foreign-group observations (in conversation_contexts + native_observations)
                    for idx, fctx in enumerate(foreign_ctxs):
                        fjson = encode(fctx)
                        fhash = digest(fjson)
                        fref = json.dumps({"_ctx_ref": fhash}, separators=(",", ":"))
                        conn.execute(
                            """INSERT INTO conversation_contexts
                               (context_hash, context_key, scope_kind, role_binding_key, context_json, byte_size, created_at)
                               VALUES (?, ?, 'group', ?, ?, ?, ?)""",
                            (fhash, fctx.key, encode(fctx.role_binding), fjson, len(fjson), obs_at),
                        )
                        conn.execute(
                            """INSERT INTO conversation_native_observations
                               (observation_id, context_key, memory_owner, conversation_owner, turn_id, event_id,
                                kind, delivery_state, context_json, source_json, content_hash, observed_at,
                                effective_at, scope_kind, role_binding_key, context_hash)
                               VALUES (?, ?, 'mem', 'conv', ?, ?,
                                       'input', 'input_observed', ?, '{}', ?, ?, ?, 'group', ?, ?)""",
                            (f"obs-for-{idx}", fctx.key, f"t-for-{idx}", f"e-for-{idx}",
                             fref, digest(f"for-{idx}"), obs_at, obs_at, encode(fctx.role_binding), fhash),
                        )

                catalog = ExpressionSampleCatalog(runtime)
                all_keys = [
                    batch_ctx.key, dedup_ctx.key, legacy_ctx.key,
                    *(f.key for f in foreign_ctxs),
                    *missing_keys,
                ]
                read_calls = 0
                orig_read_all = runtime.read_all
                orig_read_one = runtime.read_one

                def _count_all(*args, **kwargs):
                    nonlocal read_calls
                    read_calls += 1
                    return orig_read_all(*args, **kwargs)

                def _count_one(*args, **kwargs):
                    nonlocal read_calls
                    read_calls += 1
                    return orig_read_one(*args, **kwargs)

                with patch.object(runtime, "read_all", side_effect=_count_all), \
                     patch.object(runtime, "read_one", side_effect=_count_one):
                    batched = catalog.batch_group_evidence_contexts(all_keys, current_ctx)

                # Compare 1-to-1 with unbatched evidence_context() on every single key.
                expected = {}
                for k in all_keys:
                    try:
                        expected[k] = catalog.evidence_context({"context_key": k}, current_ctx)
                    except TaskError:
                        pass

                self.assertEqual(set(batched.keys()), set(expected.keys()))
                self.assertEqual(set(batched.keys()), {batch_ctx.key, dedup_ctx.key, legacy_ctx.key})
                for k, ctx_val in expected.items():
                    self.assertEqual(batched[k], ctx_val)
                # 27 unique keys across batches + dedup + legacy + 12 foreign + 12 missing -> O(1) SQL reads!
                self.assertLessEqual(read_calls, 6, f"Expected <= 6 SQL reads, got {read_calls}")
            finally:
                runtime.close()

    async def test_prepare_turn_intent_bundle_activates_validation_batch_inside_read_snapshot(self):
        with TemporaryDirectory() as tmpdir:
            runtime = StorageRuntime.open(data_root=Path(tmpdir), installation_id="inst-synth")
            try:
                ctx = _group_context()
                batch_seen = []

                def _fake_facts(event, prepared, application, *, at):
                    batch_seen.append(active_validation_batch(runtime, at) is not None)
                    return {
                        "scope_kind": "group",
                        "message_kind": "text",
                        "user_text": "今天一起玩吗",
                        "has_image": False,
                        "has_audio": False,
                        "has_video": False,
                    }

                client = NS(
                    classify_questions=AsyncMock(return_value={
                        "answers": {
                            "turn_posture": {"type": "choice", "choice": "casual"},
                            "media_request": {"type": "choice", "choice": "none"},
                            "turn_tone": {"type": "choice", "choice": "playful"},
                            "memory_recall_need": {"type": "choice", "choice": "none"},
                        }
                    })
                )
                app = NS(runtime=runtime, messages=None, tools=None, role_state=None)
                event = NS(
                    message_str="今天一起玩吗",
                    message_obj=NS(message=[Plain(text="今天一起玩吗")]),
                    get_extra=lambda _k, d=None: d,
                    set_extra=lambda _k, _v: None,
                    get_platform_name=lambda: "onebot",
                )
                with patch("astrbot_host.turn_intent_router.core_decision_facts", side_effect=_fake_facts):
                    bundle = await prepare_turn_intent_bundle(
                        event=event,
                        prepared={"channel": "group", "context": ctx, "text": "今天一起玩吗"},
                        application=app,
                        context=ctx,
                        client=client,
                        scope_kind="group",
                        at=NOW,
                    )
                self.assertIsNotNone(bundle)
                self.assertEqual(batch_seen, [True])
            finally:
                runtime.close()


class AsyncFileComponentNonBlockingTests(unittest.IsolatedAsyncioTestCase):
    async def test_event_has_video_and_attachment_transfer_never_trigger_sync_file_download(self):
        # Construct real AstrBot File components with a remote URL and missing local path.
        doc_file = File(name="notes.pdf", file="", url="https://example.invalid/notes.pdf")
        video_file = File(name="clip.mp4", file="", url="https://example.invalid/clip.mp4")
        local_doc = File(name="cached.txt", file="/synthetic/temp/cached.txt", url="https://example.invalid/cached.txt")

        reply_with_doc = Reply(id="q-doc", chain=[doc_file])
        reply_with_video = Reply(id="q-vid", chain=[video_file])
        reply_with_local = Reply(id="q-loc", chain=[local_doc])

        ev_doc = NS(message_obj=NS(message=[reply_with_doc, Plain(text="帮我看下")]))
        ev_vid = NS(message_obj=NS(message=[reply_with_video, Plain(text="看看视频")]))

        with patch("astrbot.core.message.components.logger.warning") as mock_warn:
            self.assertFalse(event_has_video(ev_doc, include_quoted=True))
            self.assertTrue(event_has_video(ev_vid, include_quoted=True))

            tracked: set[str] = {"/synthetic/temp/cached.txt"}
            transferred: list[str] = []
            src = NS(
                _temporary_local_files=set(tracked),
                untrack_temporary_local_file=lambda p: tracked.discard(p),
            )
            dst = NS(track_temporary_local_file=lambda p: transferred.append(p))

            PrivateDebounce._transfer_attachment_files([reply_with_doc, reply_with_local], src, dst)
            self.assertEqual(transferred, ["/synthetic/temp/cached.txt"])
            self.assertNotIn("/synthetic/temp/cached.txt", tracked)

            # Detach and followup transfer must also inspect file_ without invoking File.file.
            tracked2: set[str] = {"/synthetic/temp/cached.txt"}
            src2 = NS(
                _temporary_local_files=set(tracked2),
                untrack_temporary_local_file=lambda p: tracked2.discard(p),
            )
            detached = PrivateDebounce._detach_attachment_files([doc_file, reply_with_local], src2)
            self.assertEqual(detached, ("/synthetic/temp/cached.txt",))

            tracked3: set[str] = {"/synthetic/temp/cached.txt"}
            transferred3: list[str] = []
            src3 = NS(
                _temporary_local_files=set(tracked3),
                untrack_temporary_local_file=lambda p: tracked3.discard(p),
            )
            dst3 = NS(track_temporary_local_file=lambda p: transferred3.append(p))
            transfer_followup_files([doc_file, reply_with_local], src3, dst3)
            self.assertEqual(transferred3, ["/synthetic/temp/cached.txt"])

            mock_warn.assert_not_called()


if __name__ == "__main__":
    unittest.main()
