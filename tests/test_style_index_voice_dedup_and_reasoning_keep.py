"""Regression tests for style vector persistence/warmup, proactive voice dedup,
time-neutral voice examples, untranslated foreign-text suppression, and bounded
recent reasoning retention.
"""

from __future__ import annotations

import ast
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from astrbot.api.message_components import Plain, Record
from astrbot.core.message.message_event_result import MessageChain

from astrbot_host.core_reply import (
    CORE_REPLY_CONTEXT_EXTRA,
    activate_core_reply_delivery_guard,
    prepare_core_reply_event,
)
from astrbot_host.core_reply_context import (
    _is_semantic_style_recall_active,
    build_core_reply_prompt,
    prepare_live_style_recall,
)
from astrbot_host.core_reply_history_guard import (
    MAX_KEEP_RECENT_REASONING_TURNS,
    parse_keep_recent_reasoning_turns,
    repair_request_history,
    repair_run_context_history,
)
from astrbot_host.core_reply_perception import (
    _host_entry_matches_timeline_item,
    _persist_synced_proactive_entries,
    _strip_voice_transcript_annotation,
    _sync_native_contact_history,
    eager_append_background_delivery_to_conversation,
)
from astrbot_host.core_reply_reaction_delivery import _reaction_turn_note
from astrbot_host.core_reply_segmentation import (
    _StreamingVoiceProtocolFilter,
    prepare_core_reply_segmentation,
    send_managed_core_stream,
)
from astrbot_host.core_reply_voice import (
    prepare_core_reply_voice_message,
    synthesize_deferred_whole_voice,
)
from astrbot_host.core_reply_wire_projection import project_wire_messages
from astrbot_host.host_options_api import (
    MODEL_RUNTIME_SPECS,
    _laya_runtime_value_ok,
    _model_runtime_view,
)
from companion_v2.conversation.foreground import ContextContribution, ContributionState
from companion_v2.conversation.segmentation import LLM_SEGMENT_MARKER
from companion_v2.conversation.style_context import style_index_owner_key
from companion_v2.conversation.voice_reply import VoiceReplyPolicy, with_minimal_persona_mode
from companion_v2.execution.models import digest
from companion_v2.expression.semantic_service import (
    SemanticService,
    _has_active_style_embedding_binding,
)
from companion_v2.system_prompts.catalog import SLIM_VOICE_RULES, VOICE_RULES
from companion_v2.expression.style_vector_index import (
    EMBED_BATCH_SIZE,
    STYLE_VECTOR_PERSIST_PREFIX,
    StyleRuleDescriptor,
    StyleVectorIndex,
    rule_index_text,
)
from companion_v2.foundation.refs import RoleOwnerRef, ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.model_gateway.embedding import EmbeddingGateway, QueryEmbeddingCache, unit
from companion_v2.storage.runtime import StorageRuntime


NOW = datetime(2026, 12, 28, 5, 38, tzinfo=timezone.utc)


def _basis(axis: int, dim: int = 16, *, jitter: float = 0.0) -> tuple[float, ...]:
    vals = [0.005] * dim
    vals[axis % dim] = 1.0
    if jitter:
        vals[(axis + 1) % dim] += jitter
    return unit(vals)


class _RecordingEmbeddingPort:
    def __init__(
        self,
        vectors_by_text: dict[str, tuple[float, ...]],
        *,
        delay_seconds: float = 0.0,
        gate: asyncio.Event | None = None,
        dim: int = 16,
    ) -> None:
        self._vectors = dict(vectors_by_text)
        self._delay = delay_seconds
        self._gate = gate
        self._dim = dim
        self.calls: list[list[str]] = []

    def binding(self, provider_id: str, kind: str) -> str:
        return f"{provider_id or 'default'}:{kind}:v1"

    async def embed(self, provider_id: str, texts):
        del provider_id
        batch = list(texts)
        self.calls.append(batch)
        if self._delay > 0:
            await asyncio.sleep(self._delay)
        if self._gate is not None:
            await self._gate.wait()
        return [
            self._vectors.get(text) or _basis(idx, dim=self._dim)
            for idx, text in enumerate(batch)
        ]


def _make_context(scope_id: str = "user-1", *, kind: ScopeKind = ScopeKind.PRIVATE):
    role = SubjectRef("inst", SubjectKind.BOT, "role-alpha")
    scope = ScopeRef(
        "inst",
        "onebot",
        kind,
        scope_id,
        "bot-1",
        "acc-1",
        f"astrbot-conversation:conv-{scope_id}",
        f"sess-{scope_id}",
    )
    return NS(
        key=f"{kind.value}:{scope_id}",
        scope=scope,
        role_binding=NS(role=role),
        actor=NS(
            subject=SubjectRef("inst", SubjectKind.HUMAN, scope_id),
            principal=NS(native_account_id=scope_id),
        ),
    )


def _make_rule_contribution(signal_id: str, *, situation: str, pattern: str) -> ContextContribution:
    payload = {
        "signal_id": signal_id,
        "basis": "adopted_dialogue_expression_snapshot",
        "dimension": "tone",
        "expression": {"kind": "style", "situation": situation, "pattern": pattern, "avoid": ""},
        "proposal": pattern,
        "applicability": {
            "channels": ["private", "group"],
            "relationship_stages": ["any"],
            "emotion_gates": ["any"],
            "intent": "any",
            "keywords": [],
        },
    }
    return ContextContribution(
        "expression-style:" + digest(signal_id),
        "role.expression",
        "expression_style_rule",
        ContributionState.READY,
        json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
    )


class StyleVectorPersistenceAndWarmupTests(unittest.IsolatedAsyncioTestCase):
    async def test_prepare_style_recall_persists_to_sqlite_and_reuses_across_reload(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst")
            try:
                query_text = "今天排练结束了好累"
                comfort_text = rule_index_text(form={"situation": "对方累了", "pattern": "简短关切并递水"})
                joke_text = rule_index_text(form={"situation": "一起开玩笑", "pattern": "干脆吐槽"})
                port = _RecordingEmbeddingPort({
                    query_text: _basis(1),
                    comfort_text: _basis(1, jitter=0.05),
                    joke_text: _basis(4, jitter=0.05),
                })
                ctx = _make_context("u-persist")
                rules = (
                    StyleRuleDescriptor("sig-comfort", "run-1", comfort_text),
                    StyleRuleDescriptor("sig-joke", "run-1", joke_text),
                )
                style_ctx = NS(
                    catalog=NS(role_owner=lambda c: RoleOwnerRef("inst", "bot-1", "role-alpha")),
                    adopted_rule_descriptors=lambda _c: rules,
                )
                owner_key = style_index_owner_key(style_ctx, ctx)

                # First boot: build index and verify SQLite runtime_metadata persistence.
                app1 = NS(
                    runtime=runtime,
                    memory=NS(),
                    proactive=NS(sources=NS()),
                    messages=NS(group_memory=NS(), expression_style_context=style_ctx),
                )
                service1 = SemanticService(app1, port)
                try:
                    app1.tools = NS(semantic=service1)
                    vec1 = await prepare_live_style_recall(app1, ctx, NS(text=query_text, at=NOW, event_id="ev-1"))
                    self.assertIsNotNone(vec1)
                    self.assertTrue(service1.style_index.has_index(owner_key))
                    rows = runtime.read_all(
                        "SELECT key FROM runtime_metadata WHERE key LIKE ?",
                        (f"{STYLE_VECTOR_PERSIST_PREFIX}%",),
                    )
                    self.assertEqual(len(rows), 1)
                finally:
                    await service1.close()

                # Simulated restart: fresh SemanticService + fresh StyleVectorIndex + fresh query cache.
                port2 = _RecordingEmbeddingPort({query_text: _basis(1)})
                app2 = NS(
                    runtime=runtime,
                    memory=NS(),
                    proactive=NS(sources=NS()),
                    messages=NS(group_memory=NS(), expression_style_context=style_ctx),
                )
                service2 = SemanticService(app2, port2)
                try:
                    # Pre-seed shared cache with the query vector (as memory recall does earlier in turn).
                    await service2.gateway.embed(service2.owner(ctx), [query_text], provider_id="")
                    calls_before = len(port2.calls)
                    self.assertEqual(calls_before, 1)
                    app2.tools = NS(semantic=service2)
                    self.assertFalse(service2.style_index.has_index(owner_key))

                    vec2 = await prepare_live_style_recall(app2, ctx, NS(text=query_text, at=NOW, event_id="ev-2"))
                    self.assertIsNotNone(vec2)
                    self.assertTrue(service2.style_index.has_index(owner_key))
                    # Loaded straight from SQLite runtime_metadata + shared cache: ZERO extra API calls!
                    self.assertEqual(len(port2.calls), calls_before)
                finally:
                    await service2.close()
            finally:
                runtime.close()

    async def test_large_cold_batch_warms_in_background_with_zero_block_and_deduplication(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst")
            try:
                gate = asyncio.Event()
                query_text = "今天练琴挺顺的"
                rules = tuple(
                    StyleRuleDescriptor(
                        f"sig-{i:03d}",
                        "run-bulk",
                        rule_index_text(form={"situation": f"日常话题{i}", "pattern": f"简短自然回应{i}"}),
                    )
                    for i in range(EMBED_BATCH_SIZE + 12)
                )
                vectors = {query_text: _basis(0)}
                vectors[rules[0].index_text] = _basis(0, jitter=0.02)
                port = _RecordingEmbeddingPort(vectors, gate=gate)
                ctx = _make_context("u-large")
                style_ctx = NS(
                    catalog=NS(role_owner=lambda c: RoleOwnerRef("inst", "bot-1", "role-alpha")),
                    adopted_rule_descriptors=lambda _c: rules,
                )
                owner_key = style_index_owner_key(style_ctx, ctx)

                app = NS(
                    runtime=runtime,
                    memory=NS(),
                    proactive=NS(sources=NS()),
                    messages=NS(group_memory=NS(), expression_style_context=style_ctx),
                )
                service = SemanticService(app, port)
                try:
                    app.tools = NS(semantic=service)

                    # Turn 1: > EMBED_BATCH_SIZE returns immediately without blocking for remote embed.
                    t0 = time.monotonic()
                    vec1 = await prepare_live_style_recall(
                        app, ctx, NS(text=query_text, at=NOW, event_id="ev-bulk-1"),
                        timeout_seconds=1.5,
                    )
                    elapsed1 = time.monotonic() - t0
                    self.assertIsNone(vec1)
                    self.assertLess(elapsed1, 0.25)
                    self.assertTrue(service.style_index.is_warming(owner_key))

                    # Turn 2 while still warming: deduplicated, returns immediately with 0 duplicate tasks.
                    t1 = time.monotonic()
                    vec2 = await prepare_live_style_recall(
                        app, ctx, NS(text=query_text, at=NOW, event_id="ev-bulk-2"),
                        timeout_seconds=1.5,
                    )
                    elapsed2 = time.monotonic() - t1
                    self.assertIsNone(vec2)
                    self.assertLess(elapsed2, 0.25)
                    self.assertEqual(len(service.background), 1)

                    # Release background embed batches and wait for warmup to persist to SQLite.
                    gate.set()
                    bg_task = next(iter(service.background.values()))
                    await asyncio.wait_for(bg_task, timeout=2.0)
                    self.assertFalse(service.style_index.is_warming(owner_key))
                    self.assertTrue(service.style_index.has_index(owner_key))
                    # Exactly 2 batches (64 + 12) for one deduplicated build, NOT 4 batches!
                    self.assertEqual(len(port.calls), 2)
                    rows = runtime.read_all(
                        "SELECT key FROM runtime_metadata WHERE key LIKE ?",
                        (f"{STYLE_VECTOR_PERSIST_PREFIX}%",),
                    )
                    self.assertEqual(len(rows), 1)

                    # Turn 3: warm cache resolves query vector and runs semantic recall cleanly.
                    vec3 = await prepare_live_style_recall(
                        app, ctx, NS(text=query_text, at=NOW, event_id="ev-bulk-3"),
                        timeout_seconds=1.5,
                    )
                    self.assertIsNotNone(vec3)
                finally:
                    gate.set()
                    await service.close()
            finally:
                runtime.close()

    async def test_small_batch_timeout_shields_background_build_and_preserves_fail_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst")
            try:
                gate = asyncio.Event()
                query_text = "早安"
                rule_text = rule_index_text(form={"situation": "日常打招呼", "pattern": "简短应一声"})
                port = _RecordingEmbeddingPort({query_text: _basis(2), rule_text: _basis(2)}, gate=gate)
                ctx = _make_context("u-shield")
                rules = (StyleRuleDescriptor("sig-greet", "run-1", rule_text),)
                contribs = (_make_rule_contribution("sig-greet", situation="日常打招呼", pattern="简短应一声"),)
                style_ctx = NS(
                    catalog=NS(role_owner=lambda _c: RoleOwnerRef("inst", "bot-1", "role-alpha")),
                    adopted_rule_descriptors=lambda _c: rules,
                    capture=lambda _c, _at, policy=None: {"rules_per_turn": 2},
                    contributions=lambda snap, _c, _at, policy=None, candidate_pool=False, on_injection=None: contribs,
                    usage_map_for=lambda _c: {},
                )
                owner_key = style_index_owner_key(style_ctx, ctx)

                app = NS(
                    runtime=runtime,
                    memory=NS(),
                    proactive=NS(sources=NS()),
                    messages=NS(
                        group_memory=NS(),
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
                        expression_style_context=style_ctx,
                        cross_window_context=None,
                    ),
                )
                service = SemanticService(app, port)
                try:
                    app.tools = NS(semantic=service, group_participation=None)
                    app.router = NS(profiles={})
                    app.background_history = None
                    app.reply_settings = NS(snapshot=lambda *_a, **_kw: NS(values={
                        "reply.style_prompt": "",
                        "reply.prompt_style_mode": "balanced",
                        "reply.enable_humanized_expression": False,
                        "reply.humanized_expression_prompt": "",
                    }))
                    app.perception_settings = NS(capture=lambda *_a: {"settings": {
                        "guidance": "", "calendar_timezone": "Asia/Shanghai", "calendar_enabled": False,
                        "current_time_enabled": False, "health_enabled": False, "platform_enabled": False,
                        "model_route_enabled": False, "configured_modalities_enabled": False,
                    }})

                    # Timeout fires at 0.2s, returning None without cancelling the background warmup.
                    vec_timeout = await prepare_live_style_recall(
                        app, ctx, NS(text=query_text, at=NOW, event_id="ev-t1"),
                        timeout_seconds=0.2,
                    )
                    self.assertIsNone(vec_timeout)
                    self.assertTrue(service.style_index.is_warming(owner_key))

                    # While warming up, build_core_reply_prompt MUST preserve Strict Fail-Empty
                    # (never dump blind-rotation style rules even if laya_decision is present).
                    with patch(
                        "companion_v2.expression.configuration.read_settings",
                        return_value=NS(enabled=True, rules_per_turn=2, mmr_diversity_enabled=True, rotation_decay_hours=24),
                    ):
                        warming_prompt = build_core_reply_prompt(
                            app,
                            ctx,
                            NS(text=query_text, event_id="ev-t1", at=NOW),
                            at=NOW,
                            laya_decision={"reply_intent": "answer", "reply_style": "normal"},
                            style_query_vector=None,
                        )
                    self.assertEqual(warming_prompt.expression_signal_ids, ())
                    self.assertNotIn("简短应一声", warming_prompt.context_instruction)

                    # Release gate: shielded task finishes cleanly and writes SQLite persistence!
                    gate.set()
                    bg_task = next(iter(service.background.values()))
                    await asyncio.wait_for(bg_task, timeout=2.0)
                    self.assertTrue(service.style_index.has_index(owner_key))

                    # Once warmed, normal semantic recall succeeds cleanly.
                    vec_ready = await prepare_live_style_recall(
                        app, ctx, NS(text=query_text, at=NOW, event_id="ev-t2"),
                        timeout_seconds=1.0,
                    )
                    self.assertIsNotNone(vec_ready)
                    with patch(
                        "companion_v2.expression.configuration.read_settings",
                        return_value=NS(enabled=True, rules_per_turn=2, mmr_diversity_enabled=True, rotation_decay_hours=24),
                    ):
                        warm_prompt = build_core_reply_prompt(
                            app,
                            ctx,
                            NS(text=query_text, event_id="ev-t2", at=NOW),
                            at=NOW,
                            style_query_vector=vec_ready,
                        )
                    self.assertEqual(warm_prompt.expression_signal_ids, ("sig-greet",))
                    self.assertIn("简短应一声", warm_prompt.context_instruction)
                finally:
                    gate.set()
                    await service.close()
            finally:
                runtime.close()

    async def test_pre_first_step_cancel_on_configure_clears_warming_and_restores_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst")
            try:
                gate = asyncio.Event()
                rules = tuple(
                    StyleRuleDescriptor(
                        f"sig-c-{i:03d}",
                        "run-cancel",
                        rule_index_text(form={"situation": f"话题{i}", "pattern": f"表达{i}"}),
                    )
                    for i in range(EMBED_BATCH_SIZE + 6)
                )
                port = _RecordingEmbeddingPort({}, gate=gate)
                ctx = _make_context("u-precancel")
                style_ctx = NS(
                    catalog=NS(role_owner=lambda _c: RoleOwnerRef("inst", "bot-1", "role-alpha")),
                    adopted_rule_descriptors=lambda _c: rules,
                )
                owner_key = style_index_owner_key(style_ctx, ctx)
                app = NS(
                    runtime=runtime,
                    memory=NS(),
                    proactive=NS(sources=NS()),
                    messages=NS(group_memory=NS(), expression_style_context=style_ctx),
                )
                service = SemanticService(app, port)
                try:
                    # Large cold batch returns immediately BEFORE _build() enters its first await.
                    res = await service.prepare_style_recall(
                        ctx, rules, owner_key=owner_key, query_text="今天怎么样",
                    )
                    self.assertIsNone(res)
                    self.assertTrue(service.style_index.is_warming(owner_key))

                    # Immediately disable semantic recall before the warmup coroutine steps:
                    # done_callback + invalidate() must clear _warming and remove background task.
                    rev = service.store.configuration_snapshot()["revision"]
                    await service.configure({"enabled": False}, revision=rev)
                    self.assertFalse(service.style_index.is_warming(owner_key))
                    self.assertEqual(service.background, {})
                    self.assertFalse(
                        _is_semantic_style_recall_active(service, service.style_index, owner_key)
                    )
                finally:
                    gate.set()
                    await service.close()
            finally:
                runtime.close()

    async def test_configure_cancel_during_small_batch_warmup_does_not_abort_live_reply_and_close_is_noop(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst")
            try:
                gate = asyncio.Event()
                started = asyncio.Event()
                rule_text = rule_index_text(form={"situation": "打招呼", "pattern": "简短应答"})

                class _SignalingPort(_RecordingEmbeddingPort):
                    async def embed(self, provider_id: str, texts):
                        started.set()
                        return await super().embed(provider_id, texts)

                port = _SignalingPort({rule_text: _basis(0), "早": _basis(0)}, gate=gate)
                ctx = _make_context("u-reconfig")
                rules = (StyleRuleDescriptor("sig-small", "run-1", rule_text),)
                style_ctx = NS(
                    catalog=NS(role_owner=lambda _c: RoleOwnerRef("inst", "bot-1", "role-alpha")),
                    adopted_rule_descriptors=lambda _c: rules,
                )
                owner_key = style_index_owner_key(style_ctx, ctx)
                app = NS(
                    runtime=runtime,
                    memory=NS(),
                    proactive=NS(sources=NS()),
                    messages=NS(group_memory=NS(), expression_style_context=style_ctx),
                )
                service = SemanticService(app, port)
                try:
                    app.tools = NS(semantic=service)
                    reply_task = asyncio.create_task(
                        prepare_live_style_recall(
                            app, ctx, NS(text="早", at=NOW, event_id="ev-cfg"), timeout_seconds=3.0,
                        )
                    )
                    await asyncio.wait_for(started.wait(), timeout=2.0)
                    # WebUI configure() cancels background tasks while the live reply is awaiting.
                    rev = service.store.configuration_snapshot()["revision"]
                    await service.configure({"timeout_seconds": 6}, revision=rev)
                    # Caller MUST fail open with None instead of raising asyncio.CancelledError!
                    result = await asyncio.wait_for(reply_task, timeout=2.0)
                    self.assertIsNone(result)
                    self.assertFalse(service.style_index.is_warming(owner_key))
                    self.assertEqual(service.background, {})
                finally:
                    gate.set()
                    await service.close()

                # Post-close calls must be strict no-ops (0 API calls, 0 spawned background tasks).
                self.assertFalse(_has_active_style_embedding_binding(service))
                calls_after_close = len(port.calls)
                post_close = await service.prepare_style_recall(
                    ctx, rules, owner_key=owner_key, query_text="早",
                )
                self.assertIsNone(post_close)
                self.assertEqual(len(port.calls), calls_after_close)
                self.assertEqual(service.background, {})
                self.assertFalse(service.style_index.has_index(owner_key))
            finally:
                runtime.close()

    async def test_configure_disable_during_thread_cache_load_invalidates_stale_vectors_and_skips_embed(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst")
            try:
                rule_text = rule_index_text(form={"situation": "闲聊", "pattern": "先接话再追问"})
                port = _RecordingEmbeddingPort({rule_text: _basis(0), "今天累吗": _basis(0)})
                ctx = _make_context("u-race")
                rules = (StyleRuleDescriptor("sig-race", "run-1", rule_text),)
                owner_key = digest(["style-owner", "u-race"])
                app = NS(runtime=runtime, memory=NS(), proactive=NS(sources=NS()), messages=NS(group_memory=NS()))
                service = SemanticService(app, port)
                try:
                    # Seed persisted SQLite index once, then drop in-memory bucket so next call reads SQLite in worker thread.
                    ok = await service.style_index.ensure_indexed(
                        owner_key, rules, gateway=service.gateway, provider_id="", runtime=runtime,
                    )
                    self.assertTrue(ok)
                    service.style_index.invalidate(owner_key)
                    self.assertFalse(service.style_index.has_index(owner_key))

                    entered_read = threading.Event()
                    release_read = threading.Event()
                    orig_read_one = runtime.read_one

                    def _paused_read_one(sql, params=()):
                        if "runtime_metadata" in sql:
                            entered_read.set()
                            release_read.wait(timeout=5.0)
                        return orig_read_one(sql, params)

                    runtime.read_one = _paused_read_one
                    calls_before = len(port.calls)
                    recall_task = asyncio.create_task(
                        service.prepare_style_recall(
                            ctx, rules, owner_key=owner_key, query_text="今天累吗",
                        )
                    )
                    self.assertTrue(await asyncio.to_thread(entered_read.wait, 2.0))
                    rev = service.store.configuration_snapshot()["revision"]
                    await service.configure({"enabled": False}, revision=rev)
                    release_read.set()
                    result = await asyncio.wait_for(recall_task, timeout=2.0)
                    self.assertIsNone(result)
                    self.assertFalse(service.style_index.has_index(owner_key))
                    self.assertEqual(len(port.calls), calls_before)
                finally:
                    await service.close()
            finally:
                runtime.close()

    async def test_load_from_runtime_survives_transient_db_error_and_falls_back_to_warmup(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst")
            try:
                rule_text = rule_index_text(form={"situation": "安慰", "pattern": "先共情"})
                port = _RecordingEmbeddingPort({rule_text: _basis(1), "有点烦": _basis(1)})
                ctx = _make_context("u-dberr")
                rules = (StyleRuleDescriptor("sig-dberr", "run-1", rule_text),)
                owner_key = digest(["style-owner", "u-dberr"])
                app = NS(runtime=runtime, memory=NS(), proactive=NS(sources=NS()), messages=NS(group_memory=NS()))
                service = SemanticService(app, port)
                try:
                    orig_read_one = runtime.read_one
                    failed = {"n": 0}

                    def _flaky_read_one(sql, params=()):
                        if "runtime_metadata" in sql and failed["n"] < 2:
                            failed["n"] += 1
                            raise RuntimeError("database is locked")
                        return orig_read_one(sql, params)

                    runtime.read_one = _flaky_read_one
                    qvec = await service.prepare_style_recall(
                        ctx, rules, owner_key=owner_key, query_text="有点烦", wait_budget=2.0,
                    )
                    self.assertIsNotNone(qvec)
                    self.assertTrue(service.style_index.has_index(owner_key))
                    # Cold small-batch miss must read runtime_metadata only once (not twice in ensure_indexed).
                    self.assertEqual(failed["n"], 1)
                finally:
                    await service.close()
            finally:
                runtime.close()

    async def test_stale_generation_prepare_style_recall_never_wipes_newer_generation_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst")
            try:
                rule_a = rule_index_text(form={"situation": "打招呼", "pattern": "先接话"})
                rule_b = rule_index_text(form={"situation": "道别", "pattern": "自然收尾"})
                rules_a = (StyleRuleDescriptor("sig-a", "run-1", rule_a),)
                rules_b = (StyleRuleDescriptor("sig-b", "run-2", rule_b),)
                owner_key = digest(["style-owner", "u-gen-preserve"])
                ctx = _make_context("u-gen-preserve")

                # (a) Query-embed race: Call A (gen=0) pauses inside embed_query_reusing_cache,
                # configure() bumps gen=1, Call B (gen=1) populates owner_key, Call A wakes ->
                # returns None WITHOUT wiping Call B's live index!
                query_entered = asyncio.Event()
                query_release = asyncio.Event()

                class _QueryGatePort(_RecordingEmbeddingPort):
                    async def embed(self, provider_id: str, texts):
                        if any(t == "slow-query" for t in texts):
                            query_entered.set()
                            await query_release.wait()
                        return await super().embed(provider_id, texts)

                port = _QueryGatePort({
                    rule_a: _basis(0),
                    rule_b: _basis(1),
                    "slow-query": _basis(0),
                    "fresh-query": _basis(1),
                })
                app = NS(runtime=runtime, memory=NS(), proactive=NS(sources=NS()), messages=NS(group_memory=NS()))
                service = SemanticService(app, port)
                try:
                    # Warm index once so Call A enters embed_query_reusing_cache directly.
                    await service.style_index.ensure_indexed(
                        owner_key, rules_a, gateway=service.gateway, provider_id="", runtime=runtime,
                    )
                    call_a = asyncio.create_task(
                        service.prepare_style_recall(ctx, rules_a, owner_key=owner_key, query_text="slow-query")
                    )
                    await asyncio.wait_for(query_entered.wait(), timeout=2.0)

                    rev = service.store.configuration_snapshot()["revision"]
                    await service.configure({"timeout_seconds": 8}, revision=rev)
                    qvec_b = await service.prepare_style_recall(
                        ctx, rules_b, owner_key=owner_key, query_text="fresh-query", wait_budget=2.0,
                    )
                    self.assertIsNotNone(qvec_b)
                    self.assertTrue(service.style_index.has_index(owner_key))
                    fp_b = service.style_index.fingerprint_for(owner_key)

                    query_release.set()
                    res_a = await asyncio.wait_for(call_a, timeout=2.0)
                    self.assertIsNone(res_a)
                    self.assertTrue(service.style_index.has_index(owner_key))
                    self.assertEqual(service.style_index.fingerprint_for(owner_key), fp_b)

                    # (b) Worker-thread cache-miss race: Call A2 (gen=1) pauses on empty miss read,
                    # configure() bumps gen=2, Call B2 (gen=2) warms owner2, Call A2 wakes ->
                    # returns None WITHOUT wiping Call B2's live index!
                    owner2 = digest(["style-owner", "u-gen-miss"])
                    entered_miss = threading.Event()
                    release_miss = threading.Event()
                    orig_read_one = runtime.read_one
                    paused_once = {"done": False}

                    def _pause_miss_read(sql, params=()):
                        if "runtime_metadata" in sql and not paused_once["done"]:
                            paused_once["done"] = True
                            entered_miss.set()
                            release_miss.wait(timeout=5.0)
                        return orig_read_one(sql, params)

                    runtime.read_one = _pause_miss_read
                    call_a2 = asyncio.create_task(
                        service.prepare_style_recall(ctx, rules_a, owner_key=owner2, query_text="fresh-query")
                    )
                    self.assertTrue(await asyncio.to_thread(entered_miss.wait, 2.0))
                    rev2 = service.store.configuration_snapshot()["revision"]
                    await service.configure({"timeout_seconds": 9}, revision=rev2)
                    qvec_b2 = await service.prepare_style_recall(
                        ctx, rules_b, owner_key=owner2, query_text="fresh-query", wait_budget=2.0,
                    )
                    self.assertIsNotNone(qvec_b2)
                    self.assertTrue(service.style_index.has_index(owner2))
                    fp_b2 = service.style_index.fingerprint_for(owner2)
                    release_miss.set()
                    res_a2 = await asyncio.wait_for(call_a2, timeout=2.0)
                    self.assertIsNone(res_a2)
                    self.assertTrue(service.style_index.has_index(owner2))
                    self.assertEqual(service.style_index.fingerprint_for(owner2), fp_b2)

                    # (c) Worker-thread cache-hit race: Call A3 (gen=2) pauses reading persisted rules_b,
                    # configure() bumps gen=3, Call B3 (gen=3) writes rules_a -> Call A3 refuses to
                    # overwrite Call B3's bucket atomically under StyleVectorIndex._lock!
                    service.style_index.invalidate(owner2)
                    entered_hit = threading.Event()
                    release_hit = threading.Event()
                    hit_once = {"done": False}

                    def _pause_hit_read(sql, params=()):
                        if "runtime_metadata" in sql and not hit_once["done"]:
                            hit_once["done"] = True
                            entered_hit.set()
                            release_hit.wait(timeout=5.0)
                        return orig_read_one(sql, params)

                    runtime.read_one = _pause_hit_read
                    call_a3 = asyncio.create_task(
                        service.prepare_style_recall(ctx, rules_b, owner_key=owner2, query_text="fresh-query")
                    )
                    self.assertTrue(await asyncio.to_thread(entered_hit.wait, 2.0))
                    rev3 = service.store.configuration_snapshot()["revision"]
                    await service.configure({"timeout_seconds": 10}, revision=rev3)
                    qvec_b3 = await service.prepare_style_recall(
                        ctx, rules_a, owner_key=owner2, query_text="fresh-query", wait_budget=2.0,
                    )
                    self.assertIsNotNone(qvec_b3)
                    fp_b3 = service.style_index.fingerprint_for(owner2)
                    self.assertNotEqual(fp_b3, fp_b2)
                    release_hit.set()
                    res_a3 = await asyncio.wait_for(call_a3, timeout=2.0)
                    self.assertIsNone(res_a3)
                    self.assertEqual(service.style_index.fingerprint_for(owner2), fp_b3)

                    # (d) Owner-scoped invalidate() during try_load_cached miss does NOT spawn a doomed warmup task.
                    owner3 = digest(["style-owner", "u-gen-owner-inv"])
                    entered_o3 = threading.Event()
                    release_o3 = threading.Event()
                    o3_once = {"done": False}

                    def _pause_o3_read(sql, params=()):
                        if "runtime_metadata" in sql and not o3_once["done"]:
                            o3_once["done"] = True
                            entered_o3.set()
                            release_o3.wait(timeout=5.0)
                        return orig_read_one(sql, params)

                    runtime.read_one = _pause_o3_read
                    calls_before_o3 = len(port.calls)
                    call_o3 = asyncio.create_task(
                        service.prepare_style_recall(ctx, rules_a, owner_key=owner3, query_text="fresh-query")
                    )
                    self.assertTrue(await asyncio.to_thread(entered_o3.wait, 2.0))
                    service.style_index.invalidate(owner3)
                    release_o3.set()
                    res_o3 = await asyncio.wait_for(call_o3, timeout=2.0)
                    self.assertIsNone(res_o3)
                    self.assertEqual(len(port.calls), calls_before_o3)
                    self.assertFalse(service.style_index.is_warming(owner3))

                    # (e) Owner-scoped invalidate() during save_to_runtime() makes ensure_indexed()
                    # return False cleanly so prepare_style_recall skips any wasted query embed call.
                    owner4 = digest(["style-owner", "u-gen-save-inv"])
                    entered_save = threading.Event()
                    release_save = threading.Event()
                    orig_save = service.style_index.save_to_runtime

                    def _paused_save(rt, okey, **kw):
                        if okey == owner4:
                            entered_save.set()
                            release_save.wait(timeout=5.0)
                        return orig_save(rt, okey, **kw)

                    service.style_index.save_to_runtime = _paused_save
                    query_calls_before = [t for batch in port.calls for t in batch if t == "fresh-query"]
                    try:
                        call_o4 = asyncio.create_task(
                            service.prepare_style_recall(
                                ctx, rules_a, owner_key=owner4, query_text="fresh-query", wait_budget=2.0,
                            )
                        )
                        self.assertTrue(await asyncio.to_thread(entered_save.wait, 2.0))
                        service.style_index.invalidate(owner4)
                        release_save.set()
                        res_o4 = await asyncio.wait_for(call_o4, timeout=2.0)
                    finally:
                        service.style_index.save_to_runtime = orig_save
                    self.assertIsNone(res_o4)
                    query_calls_after = [t for batch in port.calls for t in batch if t == "fresh-query"]
                    self.assertEqual(len(query_calls_after), len(query_calls_before))
                finally:
                    query_release.set()
                    await service.close()
            finally:
                runtime.close()

    async def test_ensure_indexed_isolates_malformed_batch_length_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst")
            try:
                rule_ok = rule_index_text(form={"situation": "打招呼", "pattern": "轻快简短"})
                rule_bad = rule_index_text(form={"situation": "深夜道别", "pattern": "轻声道别"})
                rules = (
                    StyleRuleDescriptor("sig-ok", "run-1", rule_ok),
                    StyleRuleDescriptor("sig-bad", "run-1", rule_bad),
                )
                owner_key = digest(["style-owner", "u-batch-mismatch"])

                class _ShortBatchGateway:
                    def __init__(self) -> None:
                        self.calls: list[list[str]] = []
                        self.port = NS(binding=lambda _pid, _kind: "default:embedding:v1")

                    async def embed(self, _owner: str, texts, provider_id: str = ""):
                        del provider_id
                        items = list(texts)
                        self.calls.append(items)
                        if len(items) > 1:
                            # Malformed gateway/provider: drops one vector from batch without raising.
                            return "default:embedding:v1", [_basis(0)]
                        if items[0] == rule_bad:
                            return "default:embedding:v1", []
                        return "default:embedding:v1", [_basis(0)]

                index = StyleVectorIndex()
                gw = _ShortBatchGateway()
                ok = await index.ensure_indexed(
                    owner_key, rules, gateway=gw, provider_id="", runtime=runtime,
                )
                self.assertTrue(ok)
                self.assertTrue(index.has_index(owner_key))
                self.assertEqual(len(gw.calls), 3)
                ranked = index.rank_candidates(owner_key, _basis(0), top_k=2)
                self.assertEqual([item.signal_id for item in ranked], ["sig-ok"])
                self.assertGreater(index._poison[(owner_key, "sig-bad")][0], 0)
            finally:
                runtime.close()

    async def test_ensure_indexed_isolates_malformed_vectors_and_cross_batch_dimension_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst")
            try:
                # (a) Right-length batch containing zero-norm and NaN vectors isolates only the bad rules.
                r_ok = StyleRuleDescriptor("sig-ok", "run-1", rule_index_text(form={"situation": "早安", "pattern": "简短"}))
                r_zero = StyleRuleDescriptor("sig-zero", "run-1", rule_index_text(form={"situation": "午安", "pattern": "轻快"}))
                r_nan = StyleRuleDescriptor("sig-nan", "run-1", rule_index_text(form={"situation": "晚安前", "pattern": "柔和"}))
                owner_a = digest(["style-owner", "u-zero-nan"])

                class _ZeroNanGateway:
                    port = NS(binding=lambda _pid, _kind: "default:embedding:v1")

                    async def embed(self, _owner: str, texts, provider_id: str = ""):
                        del provider_id
                        vecs = []
                        for t in texts:
                            if t == r_zero.index_text:
                                vecs.append((0.0, 0.0, 0.0, 0.0))
                            elif t == r_nan.index_text:
                                vecs.append((float("nan"), 1.0, 0.0, 0.0))
                            else:
                                vecs.append((1.0, 0.0, 0.0, 0.0))
                        return "default:embedding:v1", vecs

                idx = StyleVectorIndex()
                ok_a = await idx.ensure_indexed(
                    owner_a, (r_ok, r_zero, r_nan), gateway=_ZeroNanGateway(), provider_id="", runtime=runtime,
                )
                self.assertTrue(ok_a)
                self.assertTrue(idx.has_index(owner_a))
                self.assertEqual([m.signal_id for m in idx.rank_candidates(owner_a, (1.0, 0.0, 0.0, 0.0))], ["sig-ok"])
                self.assertGreater(idx._poison[(owner_a, "sig-zero")][0], 0)
                self.assertGreater(idx._poison[(owner_a, "sig-nan")][0], 0)

                # (b) Cross-batch dimension drift across 65 rules (batch 1 dim=4, batch 2 dim=2) isolates rule 65.
                rules_65 = tuple(
                    StyleRuleDescriptor(
                        f"sig-b-{i}",
                        "run-1",
                        rule_index_text(form={"situation": f"场景{i}", "pattern": f"风格{i}"}),
                    )
                    for i in range(65)
                )
                owner_b = digest(["style-owner", "u-65-dim-drift"])

                class _DimDriftGateway:
                    port = NS(binding=lambda _pid, _kind: "default:embedding:v1")

                    async def embed(self, _owner: str, texts, provider_id: str = ""):
                        del provider_id
                        vecs = [
                            (1.0, 0.0) if t == rules_65[64].index_text else (1.0, 0.0, 0.0, 0.0)
                            for t in texts
                        ]
                        return "default:embedding:v1", vecs

                ok_b = await idx.ensure_indexed(
                    owner_b, rules_65, gateway=_DimDriftGateway(), provider_id="", runtime=runtime,
                )
                self.assertTrue(ok_b)
                self.assertTrue(idx.has_index(owner_b))
                self.assertEqual(len(idx.rank_candidates(owner_b, (1.0, 0.0, 0.0, 0.0), top_k=100, mmr_enabled=False)), 64)
                self.assertGreater(idx._poison[(owner_b, "sig-b-64")][0], 0)
            finally:
                runtime.close()

    async def test_prepare_style_recall_propagates_caller_cancellation_even_when_warmup_also_cancelled(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst")
            try:
                rule_text = rule_index_text(form={"situation": "闲聊", "pattern": "简短应答"})
                rules = (StyleRuleDescriptor("sig-dual-cancel", "run-1", rule_text),)
                owner_key = digest(["style-owner", "u-dual-cancel"])
                ctx = _make_context("u-dual-cancel")
                gate = asyncio.Event()
                started = asyncio.Event()

                class _SignalPort(_RecordingEmbeddingPort):
                    async def embed(self, provider_id: str, texts):
                        started.set()
                        return await super().embed(provider_id, texts)

                port = _SignalPort({rule_text: _basis(0), "早": _basis(0)}, gate=gate)
                app = NS(runtime=runtime, memory=NS(), proactive=NS(sources=NS()), messages=NS(group_memory=NS()))
                service = SemanticService(app, port)
                try:
                    caller = asyncio.create_task(
                        service.prepare_style_recall(
                            ctx, rules, owner_key=owner_key, query_text="早", wait_budget=5.0,
                        )
                    )
                    await asyncio.wait_for(started.wait(), timeout=2.0)
                    bg_task = next(iter(service.background.values()))
                    # Cancel BOTH the background warmup task AND the awaiting caller task concurrently!
                    bg_task.cancel()
                    caller.cancel()
                    with self.assertRaises(asyncio.CancelledError):
                        await caller
                    self.assertTrue(caller.cancelled())
                finally:
                    gate.set()
                    await service.close()
            finally:
                runtime.close()

    async def test_stale_save_to_runtime_blocked_inside_transaction_from_overwriting_newer_generation(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst")
            try:
                rule_old = rule_index_text(form={"situation": "旧规则", "pattern": "旧回复"})
                rule_new = rule_index_text(form={"situation": "新规则", "pattern": "新回复"})
                rules_old = (StyleRuleDescriptor("sig-old", "run-1", rule_old),)
                rules_new = (StyleRuleDescriptor("sig-new", "run-2", rule_new),)
                owner_key = digest(["style-owner", "u-save-race"])
                port = _RecordingEmbeddingPort({rule_old: _basis(0), rule_new: _basis(1)})
                gateway = EmbeddingGateway(port, timeout=5)
                idx = StyleVectorIndex()

                # Populate gen-0 in memory and pause its save_to_runtime right before runtime.transaction().
                gen0 = idx.generation_for(owner_key)
                fp_old = idx.put_vectors(owner_key, rules_old, [_basis(0)], binding="fake-embed:v1")
                entered_tx = threading.Event()
                release_tx = threading.Event()
                orig_tx = runtime.transaction
                paused_once = {"done": False}

                def _paused_transaction():
                    if not paused_once["done"]:
                        paused_once["done"] = True
                        entered_tx.set()
                        release_tx.wait(timeout=5.0)
                    return orig_tx()

                runtime.transaction = _paused_transaction
                stale_save = asyncio.create_task(
                    asyncio.to_thread(
                        idx.save_to_runtime,
                        runtime,
                        owner_key,
                        expected_generation=gen0,
                    )
                )
                self.assertTrue(await asyncio.to_thread(entered_tx.wait, 2.0))

                # Meanwhile invalidate() bumps generation and gen-1 persists rules_new into SQLite.
                idx.invalidate()
                gen1 = idx.generation_for(owner_key)
                fp_new = idx.put_vectors(owner_key, rules_new, [_basis(1)], binding="fake-embed:v1")
                self.assertTrue(
                    idx.save_to_runtime(runtime, owner_key, expected_generation=gen1)
                )

                # Now release stale gen-0 save thread -> must refuse to overwrite gen-1 inside transaction!
                release_tx.set()
                wrote_stale = await asyncio.wait_for(stale_save, timeout=2.0)
                self.assertFalse(wrote_stale)

                # Fresh StyleVectorIndex after restart MUST load gen-1 and NOT stale gen-0!
                reloaded = StyleVectorIndex()
                self.assertTrue(
                    reloaded.load_from_runtime(
                        runtime, owner_key, expected_fingerprint=fp_new, expected_binding="fake-embed:v1",
                    )
                )
                self.assertFalse(
                    reloaded.load_from_runtime(
                        runtime, owner_key, expected_fingerprint=fp_old, expected_binding="fake-embed:v1",
                    )
                )
            finally:
                runtime.close()

    def test_pure_domain_modules_contain_zero_astrbot_imports(self):
        repo_root = Path(__file__).resolve().parents[1]
        for rel in (
            "companion_v2/expression/style_vector_index.py",
            "companion_v2/expression/semantic_service.py",
            "companion_v2/conversation/voice_reply.py",
            "companion_v2/conversation/multimodal_gate.py",
            "companion_v2/system_prompts/catalog.py",
        ):
            tree = ast.parse((repo_root / rel).read_text(encoding="utf-8"), filename=rel)
            forbidden = []
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name.startswith(("astrbot", "astrbot_host")):
                            forbidden.append(alias.name)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    if node.module.startswith(("astrbot", "astrbot_host")):
                        forbidden.append(node.module)
            self.assertEqual(forbidden, [], f"{rel} imported host modules: {forbidden}")


class ProactiveVoiceAnnotationDedupTests(unittest.IsolatedAsyncioTestCase):
    def test_strip_voice_transcript_annotation_preserves_voice_only_entries(self):
        self.assertEqual(
            _strip_voice_transcript_annotation("待会儿还得继续练习\n[语音] 外が冷えてさ、そろそろ練習しないと"),
            "待会儿还得继续练习",
        )
        self.assertEqual(
            _strip_voice_transcript_annotation("待会儿还得继续练习\n[语音] 第一句\n第二句\n[图片] 乐谱"),
            "待会儿还得继续练习\n[图片] 乐谱",
        )
        self.assertEqual(
            _strip_voice_transcript_annotation("[语音] 外が冷えてさ"),
            "[语音] 外が冷えてさ",
        )
        self.assertEqual(
            _strip_voice_transcript_annotation("   \n[语音] 外が冷えてさ\n[图片] 乐谱"),
            "[语音] 外が冷えてさ\n[图片] 乐谱",
        )

    def test_host_entry_and_sync_deduplicate_proactive_voice_transcript_variants(self):
        item_plain = {
            "sent_ref": "sent-1",
            "at": "2026-12-28T05:35:37+00:00",
            "text": "待会儿还得继续练习",
            "part": {"sequence": 1},
        }
        item_voiced = {
            "sent_ref": "sent-2",
            "at": "2026-12-28T05:35:37+00:00",
            "text": "待会儿还得继续练习",
            "voice_speech": "外が冷えてさ、そろそろ練習しないと",
            "part": {"sequence": 1},
        }
        self.assertTrue(
            _host_entry_matches_timeline_item(
                ("assistant", "待会儿还得继续练习\n[语音] 外が冷えてさ、そろそろ練習しないと"),
                item_plain,
            )
        )
        self.assertTrue(
            _host_entry_matches_timeline_item(
                ("assistant", "待会儿还得继续练习"),
                item_voiced,
            )
        )

        # Full _sync_native_contact_history must NOT append a duplicate assistant row
        # when host history already carries the \n[语音] annotated variant (or vice versa),
        # while distinct voice-only entries stay distinct.
        ctx = _make_context("u-dedup")
        cid = "conv-u-dedup"
        req = NS(
            conversation=NS(cid=cid, updated_at=0),
            contexts=[
                {"role": "user", "content": "早"},
                {"role": "assistant", "content": "待会儿还得继续练习\n[语音] 外が冷えてさ"},
                {"role": "assistant", "content": "[语音] 刚才那段旋律"},
            ],
        )
        prepared = {
            "context": ctx,
            "native_contact_parts": {("sent-1", 1), ("sent-vo", 1)},
        }
        timeline = {
            "before_input": [
                item_plain,
                {
                    "sent_ref": "sent-vo",
                    "at": "2026-12-28T05:36:10+00:00",
                    "text": "",
                    "voice_speech": "另一段完全不同的语音",
                    "voice_delivery_mode": "voice_only",
                    "part": {"sequence": 1},
                },
            ],
        }
        appended = _sync_native_contact_history(req, prepared, timeline)
        self.assertEqual(len(appended), 1)
        self.assertEqual(appended[0][3], "[语音] 另一段完全不同的语音")
        self.assertEqual(
            [m["content"] for m in req.contexts if m["role"] == "assistant"],
            [
                "待会儿还得继续练习\n[语音] 外が冷えてさ",
                "[语音] 刚才那段旋律",
                "[语音] 另一段完全不同的语音",
            ],
        )

    async def test_eager_append_and_persist_dedup_voice_annotation_variants(self):
        ctx = _make_context("u-eager")
        umo = "onebot:FriendMessage:u-eager"
        cid = ctx.scope.conversation_id
        stored_history = [
            {"role": "user", "content": "嗨"},
            {"role": "assistant", "content": "待会儿还得继续练习\n[语音] 外が冷えてさ"},
        ]
        updates: list[list[dict]] = []

        async def get_conv(_u, _c, **_kw):
            return NS(user_id=umo, history=list(stored_history))

        async def update_conv(_u, _c, *, history):
            updates.append(list(history))
            stored_history[:] = list(history)

        native_ctx = NS(
            conversation_manager=NS(get_conversation=get_conv, update_conversation=update_conv)
        )
        with patch(
            "astrbot_host.core_reply_perception._canonical_umo_and_cid",
            return_value=(umo, cid),
        ):
            appended = await eager_append_background_delivery_to_conversation(
                native_ctx,
                {
                    "owner": "proactive.contact",
                    "context": ctx,
                    "text": "待会儿还得继续练习",
                    "delivered_at": "2026-12-28T05:36:06+00:00",
                    "part": {"sequence": 2},
                },
                allow_stale=True,
            )
        self.assertFalse(appended)
        self.assertEqual(updates, [])

        persisted = await _persist_synced_proactive_entries(
            native_ctx,
            umo,
            cid,
            [("k-dup", "2026-12-28T05:36:06+00:00", "assistant", "待会儿还得继续练习")],
            acquire_lock=False,
        )
        self.assertFalse(persisted)
        self.assertEqual(updates, [])


class VoicePromptNeutralityAndForeignLeakTests(unittest.IsolatedAsyncioTestCase):
    def test_voice_and_reaction_prompt_examples_are_time_of_day_neutral(self):
        for lang in ("ja", "en"):
            for mode in ("translation", "bilingual"):
                policy = VoiceReplyPolicy(
                    trigger_mode="always",
                    generation_mode="model_tag",
                    language=lang,
                    foreign_text_mode=mode,
                )
                for text in (
                    policy.instruction,
                    with_minimal_persona_mode(policy, True).instruction,
                ):
                    self.assertNotIn("晚安", text)
                    self.assertNotIn("おやすみ", text)
                    self.assertNotIn("Good night", text)
                    if mode == "translation":
                        self.assertIn("知道了，待会儿我看一下", text)
        reaction_note = _reaction_turn_note(
            True,
            True,
            voice_policy=VoiceReplyPolicy(
                trigger_mode="always",
                generation_mode="model_tag",
                language="ja",
                foreign_text_mode="translation",
            ),
        )
        self.assertNotIn("晚安", reaction_note)
        self.assertNotIn("おやすみ", reaction_note)
        self.assertIn("知道了，待会儿我看一下", reaction_note)
        for catalog_rule in (VOICE_RULES, SLIM_VOICE_RULES):
            self.assertNotIn("晚安", catalog_rule)
            self.assertIn("知道了，待会儿我看一下", catalog_rule)

    def test_streaming_filter_never_leaks_untranslated_foreign_tts_as_chinese_bubble(self):
        policy = VoiceReplyPolicy(
            trigger_mode="always",
            generation_mode="model_tag",
            language="ja",
            foreign_text_mode="translation",
        )
        # Case 1: Raw untranslated Japanese inside <pc_tts> with no paired Chinese.
        for step in (1, 5, 64):
            raw = "<pc_tts>ふーん、そんなに競ってどうするのよ。</pc_tts>"
            filt = _StreamingVoiceProtocolFilter(policy)
            out = "".join(filt.feed(raw[i : i + step]) for i in range(0, len(raw), step)) + filt.finish()
            self.assertEqual(out, "")
            self.assertEqual(len(filt.voice_spans()), 1)
            self.assertEqual(filt.voice_spans()[0][1], "ふーん、そんなに競ってどうするのよ。")

        # Case 2: Preceding Chinese prose followed by bare foreign <pc_tts> anchors cleanly without leak.
        source_pre = "今天辛苦了，早点歇着吧。<pc_tts>今日もお疲れ様。</pc_tts>"
        filt_pre = _StreamingVoiceProtocolFilter(policy)
        out_pre = filt_pre.feed(source_pre) + filt_pre.finish()
        self.assertEqual(out_pre, "今天辛苦了，早点歇着吧。")
        self.assertEqual(len(filt_pre.voice_spans()), 1)
        self.assertEqual(filt_pre.voice_spans()[0][0], 0)

        # Case 2b: Preceding Chinese prose followed by pure-Kanji lang="ja" <pc_tts> anchors cleanly.
        source_kanji = '放心吧，没问题的。<pc_tts lang="ja">大丈夫</pc_tts>'
        filt_kanji = _StreamingVoiceProtocolFilter(policy)
        out_kanji = filt_kanji.feed(source_kanji) + filt_kanji.finish()
        self.assertEqual(out_kanji, "放心吧，没问题的。")
        self.assertEqual(len(filt_kanji.voice_spans()), 1)
        self.assertEqual(filt_kanji.voice_spans()[0][0], 0)

        # Case 3: Chinese translation containing a kana loanword never duplicates raw Japanese tag text.
        source_mixed = "<pc_tts>アニメ見よう。</pc_tts>一起看アニメ吧"
        filt_mixed = _StreamingVoiceProtocolFilter(policy)
        out_mixed = filt_mixed.feed(source_mixed) + filt_mixed.finish()
        self.assertEqual(out_mixed, "一起看アニメ吧")
        self.assertEqual(len(filt_mixed.voice_spans()), 1)

        # Case 4: Multi-segment turn where one segment drops translation only leaks zero Japanese.
        source_multi = (
            f"<pc_tts>おはよう。</pc_tts>早啊。\n{LLM_SEGMENT_MARKER}\n"
            "<pc_tts>ふーん、そんなに競ってどうするのよ。</pc_tts>"
        )
        filt_multi = _StreamingVoiceProtocolFilter(policy)
        out_multi = filt_multi.feed(source_multi) + filt_multi.finish()
        self.assertIn("早啊。", out_multi)
        self.assertNotIn("ふーん", out_multi)
        self.assertEqual(len(filt_multi.voice_spans()), 2)

    async def test_stream_delivers_voice_without_leaking_untranslated_foreign_bubble_across_all_segment_modes(self):
        from companion_v2.execution.models import Outcome

        class _FakeEvent:
            def __init__(self):
                self._extras = {}
                self.sent: list[MessageChain] = []

            def get_extra(self, key, default=None):
                return self._extras.get(key, default)

            def set_extra(self, key, value):
                self._extras[key] = value

            async def send(self, chain):
                self.sent.append(chain)

        for seg_mode, expected_texts in (
            ("whole", ["ふーん、そんなに競ってどうするのよ。", "もう一回だけだよ。"]),
            ("each", ["ふーん、そんなに競ってどうするのよ。", "もう一回だけだよ。"]),
            ("first", ["ふーん、そんなに競ってどうするのよ。"]),
            ("last", ["もう一回だけだよ。"]),
        ):
            with self.subTest(segment_mode=seg_mode):
                policy = VoiceReplyPolicy(
                    trigger_mode="always",
                    generation_mode="model_tag",
                    language="ja",
                    foreign_text_mode="translation",
                    segment_mode=seg_mode,
                    delivery_mode="voice_and_text",
                )
                event = _FakeEvent()
                dispatched: list[dict] = []
                prepare_send_calls: list[tuple] = []
                auth_calls: list[object] = []

                # Enforce real production 1-arg authorize_core_send(current) signature!
                async def _real_sig_authorize(current):
                    auth_calls.append(current)
                    return Outcome.success(True)

                async def _side_effectful_prepare_send(current, msg, auth_zero_arg, idx, cnt):
                    # Production prepare_core_voice expects 0-arg _authorize_delivery!
                    await auth_zero_arg()
                    prepare_send_calls.append((idx, cnt))
                    return msg

                def _fake_renderer(*_a, **_kw):
                    return None

                prepared = {
                    "context": _make_context(f"u-stream-{seg_mode}"),
                    "event_id": f"ev-stream-{seg_mode}",
                    "event_ref": f"ref-stream-{seg_mode}",
                    "channel": "private",
                    "voice_reply_policy": policy,
                    "segmentation_settings": {"enabled": True, "streaming_mode": "incremental"},
                    "streaming_mode": "incremental",
                    "post_delivery_sync": True,
                }
                prepare_core_reply_event(
                    event,
                    prepared,
                    authorize=_real_sig_authorize,
                    prepare_send=_side_effectful_prepare_send,
                    voice_runtime_resolver=lambda: {"renderer": _fake_renderer, "delivery": None},
                )
                core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)

                def _capture_dispatch(*, voice_spec=None, deliver_reaction=False):
                    dispatched.append({"voice_spec": voice_spec, "deliver_reaction": deliver_reaction})
                    return None

                core["_dispatch_post_text_delivery"] = _capture_dispatch
                prepare_core_reply_segmentation(event)

                async def _gen():
                    yield MessageChain(
                        chain=[
                            Plain(
                                "<pc_tts>ふーん、そんなに競ってどうするのよ。</pc_tts>"
                                f"\n{LLM_SEGMENT_MARKER}\n"
                                "<pc_tts>もう一回だけだよ。</pc_tts>"
                            )
                        ]
                    )

                await send_managed_core_stream(event, _gen())
                # Zero raw untranslated Japanese bubbles sent, zero side-effectful prepare_send on empty chain!
                self.assertEqual(event.sent, [])
                self.assertEqual(prepare_send_calls, [])
                self.assertEqual(len(dispatched), 1)
                voice_spec = dispatched[0]["voice_spec"]
                self.assertIsNotNone(voice_spec)
                self.assertIs(voice_spec["renderer"], _fake_renderer)
                self.assertEqual([sp[1] for sp in voice_spec["spans"]], expected_texts)

    async def test_stream_untranslated_foreign_e2e_passes_min_speech_chars_gate_and_renders_audio(self):
        from companion_v2.execution.models import Outcome

        class _FakeEvent:
            def __init__(self):
                self._extras = {}
                self.sent: list[MessageChain] = []

            def get_extra(self, key, default=None):
                return self._extras.get(key, default)

            def set_extra(self, key, value):
                self._extras[key] = value

            async def send(self, chain):
                self.sent.append(chain)

        for seg_mode, expected_rendered in (
            ("whole", ["ふーん、そんなに競ってどうするのよ。\nもう一回だけだよ。"]),
            ("each", ["ふーん、そんなに競ってどうするのよ。\nもう一回だけだよ。"]),
            ("first", ["ふーん、そんなに競ってどうするのよ。"]),
            ("last", ["もう一回だけだよ。"]),
        ):
            with self.subTest(segment_mode=seg_mode):
                policy = VoiceReplyPolicy(
                    trigger_mode="always",
                    generation_mode="model_tag",
                    language="ja",
                    foreign_text_mode="translation",
                    segment_mode=seg_mode,
                    delivery_mode="voice_and_text",
                    min_speech_chars=6,
                )
                event = _FakeEvent()
                rendered: list[str] = []

                async def _authorize(_current):
                    return Outcome.success(True)

                async def _renderer(_ctx, text, **_kw):
                    rendered.append(text)
                    return {"type": "record", "data": {"file": "base64://ZmFrZS1hdWRpbw=="}}

                async def _prepare_send(prepared_arg, message, authorize_fn, idx, cnt):
                    return await prepare_core_reply_voice_message(
                        event,
                        prepared_arg,
                        message,
                        renderer=_renderer,
                        delivery=None,
                        authorize=authorize_fn,
                        segment_index=idx,
                        segment_count=cnt,
                    )

                prepared = {
                    "context": _make_context(f"u-e2e-gate-{seg_mode}"),
                    "event_id": f"ev-e2e-gate-{seg_mode}",
                    "event_ref": f"ref-e2e-gate-{seg_mode}",
                    "channel": "private",
                    "text": "你在干嘛",
                    "voice_reply_policy": policy,
                    "segmentation_settings": {
                        "enabled": True,
                        "llm_controlled": True,
                        "min_segment_chars": 1,
                        "streaming_mode": "incremental",
                    },
                    "streaming_mode": "incremental",
                    "post_delivery_sync": True,
                }
                prepare_core_reply_event(
                    event,
                    prepared,
                    authorize=_authorize,
                    prepare_send=_prepare_send,
                    voice_runtime_resolver=lambda: {"renderer": _renderer, "delivery": None},
                )
                activate_core_reply_delivery_guard(event)
                prepare_core_reply_segmentation(event)

                async def _gen():
                    yield MessageChain(
                        chain=[
                            Plain(
                                "<pc_tts>ふーん、そんなに競ってどうするのよ。</pc_tts>"
                                f"\n{LLM_SEGMENT_MARKER}\n"
                                "<pc_tts>もう一回だけだよ。</pc_tts>"
                            )
                        ]
                    )

                await send_managed_core_stream(event, _gen())
                plains = [c.text for msg in event.sent for c in msg.chain if isinstance(c, Plain)]
                records = [c for msg in event.sent for c in msg.chain if isinstance(c, Record)]
                self.assertEqual(plains, [])
                self.assertEqual(len(records), 1)
                self.assertEqual(rendered, expected_rendered)

        # Genuinely short untranslated utterance (< min_speech_chars=6) still respects gate.
        short_policy = VoiceReplyPolicy(
            trigger_mode="always",
            generation_mode="model_tag",
            language="ja",
            foreign_text_mode="translation",
            segment_mode="whole",
            delivery_mode="voice_and_text",
            min_speech_chars=6,
        )
        short_event = _FakeEvent()
        short_rendered: list[str] = []

        async def _short_auth(_current=None):
            return Outcome.success(True)

        async def _short_renderer(_ctx, text, **_kw):
            short_rendered.append(text)
            return {"type": "record", "data": {"file": "base64://ZmFrZQ=="}}

        short_prepared = {
            "context": _make_context("u-e2e-short"),
            "event_id": "ev-e2e-short",
            "event_ref": "ref-e2e-short",
            "channel": "private",
            "text": "嗯",
            "voice_reply_policy": short_policy,
        }
        prepare_core_reply_event(short_event, short_prepared, authorize=_short_auth)
        short_result = await synthesize_deferred_whole_voice(
            short_event,
            short_prepared,
            visible_text="",
            spans=((0, "うん"),),
            renderer=_short_renderer,
            delivery=None,
            authorize=_short_auth,
        )
        self.assertIsNone(short_result)
        self.assertEqual(short_rendered, [])

        # Non-short direct synthesize_deferred_whole_voice with empty visible_text succeeds!
        ok_result = await synthesize_deferred_whole_voice(
            short_event,
            short_prepared,
            visible_text="",
            spans=((0, "おはよ、よく眠れた？"),),
            renderer=_short_renderer,
            delivery=None,
            authorize=_short_auth,
        )
        self.assertIsNotNone(ok_result)
        self.assertEqual(short_rendered, ["おはよ、よく眠れた？"])

    async def test_multi_segment_preceding_chinese_bare_foreign_tags_anchor_and_speak(self):
        from companion_v2.execution.models import Outcome

        policy_base = VoiceReplyPolicy(
            trigger_mode="always",
            generation_mode="model_tag",
            language="ja",
            foreign_text_mode="translation",
        )
        # 1) Filter-level anchoring: Segment 2 preceding Chinese + bare <pc_tts> anchors inside Segment 2!
        for source in (
            f"第一句。<pc_tts>一番目だよ。</pc_tts>\n{LLM_SEGMENT_MARKER}\n第二句。<pc_tts>二番目だよ。</pc_tts>",
            f"<pc_tts>一番目だよ。</pc_tts>第一句。\n{LLM_SEGMENT_MARKER}\n第二句。<pc_tts>二番目だよ。</pc_tts>",
        ):
            filt = _StreamingVoiceProtocolFilter(policy_base)
            vis = filt.feed(source) + filt.finish()
            spans = filt.voice_spans()
            self.assertEqual(len(spans), 2)
            seg2_start = vis.index("第二句。")
            self.assertEqual(spans[0][0], vis.index("第一句。"))
            self.assertEqual(spans[1][0], seg2_start)
            self.assertEqual(filt.suppressed_voice_span_indices, frozenset())

        # 2) Never steal Tag 1's translation when Tag 2 immediately follows without newline/marker.
        no_steal = "<pc_tts>Hello.</pc_tts>你好。<pc_tts>Goodbye.</pc_tts>"
        filt_ns = _StreamingVoiceProtocolFilter(
            VoiceReplyPolicy(
                trigger_mode="always",
                generation_mode="model_tag",
                language="en",
                foreign_text_mode="translation",
            )
        )
        vis_ns = filt_ns.feed(no_steal) + filt_ns.finish()
        self.assertEqual(vis_ns, "你好。")
        spans_ns = filt_ns.voice_spans()
        self.assertEqual(spans_ns[0][0], 0)
        self.assertEqual(spans_ns[1][0], len(vis_ns))
        self.assertIn(1, filt_ns.suppressed_voice_span_indices)

        # 3) Full incremental SSE E2E for both each and last modes!
        class _FakeEvent:
            def __init__(self):
                self._extras = {}
                self.sent: list[MessageChain] = []

            def get_extra(self, key, default=None):
                return self._extras.get(key, default)

            def set_extra(self, key, value):
                self._extras[key] = value

            async def send(self, chain):
                self.sent.append(chain)

        for seg_mode, expected_rendered in (
            ("each", ["一番目だよ。", "二番目だよ。"]),
            ("last", ["二番目だよ。"]),
        ):
            with self.subTest(segment_mode=seg_mode):
                policy = VoiceReplyPolicy(
                    trigger_mode="always",
                    generation_mode="model_tag",
                    language="ja",
                    foreign_text_mode="translation",
                    segment_mode=seg_mode,
                    delivery_mode="voice_and_text",
                )
                event = _FakeEvent()
                rendered: list[str] = []

                async def _authorize(_current):
                    return Outcome.success(True)

                async def _renderer(_ctx, text, **_kw):
                    rendered.append(text)
                    return {"type": "record", "data": {"file": "base64://ZmFrZQ=="}}

                async def _prepare_send(prepared_arg, message, authorize_fn, idx, cnt):
                    return await prepare_core_reply_voice_message(
                        event,
                        prepared_arg,
                        message,
                        renderer=_renderer,
                        delivery=None,
                        authorize=authorize_fn,
                        segment_index=idx,
                        segment_count=cnt,
                    )

                prepared = {
                    "context": _make_context(f"u-pre2-{seg_mode}"),
                    "event_id": f"ev-pre2-{seg_mode}",
                    "event_ref": f"ref-pre2-{seg_mode}",
                    "channel": "private",
                    "text": "继续说",
                    "voice_reply_policy": policy,
                    "segmentation_settings": {
                        "enabled": True,
                        "llm_controlled": True,
                        "min_segment_chars": 1,
                        "streaming_mode": "incremental",
                    },
                    "streaming_mode": "incremental",
                    "post_delivery_sync": True,
                }
                prepare_core_reply_event(
                    event,
                    prepared,
                    authorize=_authorize,
                    prepare_send=_prepare_send,
                    voice_runtime_resolver=lambda: {"renderer": _renderer, "delivery": None},
                )
                activate_core_reply_delivery_guard(event)
                prepare_core_reply_segmentation(event)

                async def _gen():
                    yield MessageChain(
                        chain=[
                            Plain(
                                f"第一句。<pc_tts>一番目だよ。</pc_tts>\n{LLM_SEGMENT_MARKER}\n"
                                "第二句。<pc_tts>二番目だよ。</pc_tts>"
                            )
                        ]
                    )

                await send_managed_core_stream(event, _gen())
                plains = [c.text for msg in event.sent for c in msg.chain if isinstance(c, Plain)]
                self.assertEqual(plains, ["第一句。", "第二句。"])
                self.assertEqual(rendered, expected_rendered)

    async def test_mixed_translated_and_untranslated_bubbles_preserve_voice_without_leak(self):
        from companion_v2.execution.models import Outcome

        class _FakeEvent:
            def __init__(self):
                self._extras = {}
                self.sent: list[MessageChain] = []

            def get_extra(self, key, default=None):
                return self._extras.get(key, default)

            def set_extra(self, key, value):
                self._extras[key] = value

            async def send(self, chain):
                self.sent.append(chain)

        cases = (
            (
                "t1_u2_each",
                "each",
                f"<pc_tts>一番目だよ、聞いてる？</pc_tts>第一句，你在听吗？\n{LLM_SEGMENT_MARKER}\n<pc_tts>二番目だよ、まだ起きてる？</pc_tts>",
                ["第一句，你在听吗？"],
                ["一番目だよ、聞いてる？", "二番目だよ、まだ起きてる？"],
            ),
            (
                "t1_u2_last",
                "last",
                f"<pc_tts>一番目だよ、聞いてる？</pc_tts>第一句，你在听吗？\n{LLM_SEGMENT_MARKER}\n<pc_tts>二番目だよ、まだ起きてる？</pc_tts>",
                ["第一句，你在听吗？"],
                ["二番目だよ、まだ起きてる？"],
            ),
            (
                "t1_u2_first",
                "first",
                f"<pc_tts>一番目だよ、聞いてる？</pc_tts>第一句，你在听吗？\n{LLM_SEGMENT_MARKER}\n<pc_tts>二番目だよ、まだ起きてる？</pc_tts>",
                ["第一句，你在听吗？"],
                ["一番目だよ、聞いてる？"],
            ),
            (
                "u1_t2_each",
                "each",
                f"<pc_tts>一番目だよ、聞いてる？</pc_tts>\n{LLM_SEGMENT_MARKER}\n<pc_tts>二番目だよ、まだ起きてる？</pc_tts>第二句，还没睡吗？",
                ["第二句，还没睡吗？"],
                ["二番目だよ、まだ起きてる？", "一番目だよ、聞いてる？"],
            ),
            (
                "u1_t2_last",
                "last",
                f"<pc_tts>一番目だよ、聞いてる？</pc_tts>\n{LLM_SEGMENT_MARKER}\n<pc_tts>二番目だよ、まだ起きてる？</pc_tts>第二句，还没睡吗？",
                ["第二句，还没睡吗？"],
                ["二番目だよ、まだ起きてる？"],
            ),
        )
        for label, seg_mode, payload, expected_plains, expected_rendered in cases:
            with self.subTest(case=label):
                policy = VoiceReplyPolicy(
                    trigger_mode="always",
                    generation_mode="model_tag",
                    language="ja",
                    foreign_text_mode="translation",
                    segment_mode=seg_mode,
                    delivery_mode="voice_and_text",
                    min_speech_chars=6,
                )
                event = _FakeEvent()
                rendered: list[str] = []

                async def _authorize(_current):
                    return Outcome.success(True)

                async def _renderer(_ctx, text, **_kw):
                    rendered.append(text)
                    return {"type": "record", "data": {"file": "base64://ZmFrZQ=="}}

                async def _prepare_send(prepared_arg, message, authorize_fn, idx, cnt):
                    return await prepare_core_reply_voice_message(
                        event,
                        prepared_arg,
                        message,
                        renderer=_renderer,
                        delivery=None,
                        authorize=authorize_fn,
                        segment_index=idx,
                        segment_count=cnt,
                    )

                prepared = {
                    "context": _make_context(f"u-mix-{label}"),
                    "event_id": f"ev-mix-{label}",
                    "event_ref": f"ref-mix-{label}",
                    "channel": "private",
                    "text": "聊聊吧",
                    "voice_reply_policy": policy,
                    "segmentation_settings": {
                        "enabled": True,
                        "llm_controlled": True,
                        "min_segment_chars": 1,
                        "streaming_mode": "incremental",
                    },
                    "streaming_mode": "incremental",
                    "post_delivery_sync": True,
                }
                prepare_core_reply_event(
                    event,
                    prepared,
                    authorize=_authorize,
                    prepare_send=_prepare_send,
                    voice_runtime_resolver=lambda: {"renderer": _renderer, "delivery": None},
                )
                activate_core_reply_delivery_guard(event)
                prepare_core_reply_segmentation(event)

                async def _gen(_text=payload):
                    yield MessageChain(chain=[Plain(_text)])

                await send_managed_core_stream(event, _gen())
                plains = [c.text for msg in event.sent for c in msg.chain if isinstance(c, Plain)]
                records = [c for msg in event.sent for c in msg.chain if isinstance(c, Record)]
                self.assertEqual(plains, expected_plains)
                self.assertTrue(all("一番目" not in p and "二番目" not in p for p in plains))
                self.assertEqual(rendered, expected_rendered)
                self.assertEqual(len(records), len(expected_rendered))

    async def test_voice_only_fallback_spec_not_clobbered_by_short_bubble_recall_quote_or_code_fence(self):
        from astrbot_host.core_reply_followup_guard import GROUP_MULTITARGET_EXTRA
        from companion_v2.execution.models import Outcome

        class _FakeEvent:
            def __init__(self):
                self._extras = {}
                self.sent: list[MessageChain] = []

            def get_extra(self, key, default=None):
                return self._extras.get(key, default)

            def set_extra(self, key, value):
                self._extras[key] = value

            async def send(self, chain):
                self.sent.append(chain)

        def _setup_event(
            *,
            label: str,
            seg_mode: str,
            channel: str = "private",
            min_speech_chars: int = 6,
            multitarget: dict | None = None,
            capture_dispatch: list | None = None,
        ):
            policy = VoiceReplyPolicy(
                trigger_mode="always",
                generation_mode="model_tag",
                language="ja",
                foreign_text_mode="translation",
                segment_mode=seg_mode,
                delivery_mode="voice_and_text",
                min_speech_chars=min_speech_chars,
            )
            event = _FakeEvent()
            if multitarget is not None:
                event.set_extra(GROUP_MULTITARGET_EXTRA, multitarget)
            rendered: list[str] = []

            async def _authorize(_current):
                return Outcome.success(True)

            async def _renderer(_ctx, text, **_kw):
                rendered.append(text)
                return {"type": "record", "data": {"file": "base64://ZmFrZQ=="}}

            async def _prepare_send(prepared_arg, message, authorize_fn, idx, cnt):
                return await prepare_core_reply_voice_message(
                    event,
                    prepared_arg,
                    message,
                    renderer=_renderer,
                    delivery=None,
                    authorize=authorize_fn,
                    segment_index=idx,
                    segment_count=cnt,
                )

            prepared = {
                "context": _make_context(f"u-fb-{label}"),
                "event_id": f"ev-fb-{label}",
                "event_ref": f"ref-fb-{label}",
                "channel": channel,
                "text": "在吗",
                "voice_reply_policy": policy,
                "segmentation_settings": {
                    "enabled": True,
                    "llm_controlled": True,
                    "min_segment_chars": 1,
                    "streaming_mode": "incremental",
                },
                "streaming_mode": "incremental",
                "post_delivery_sync": True,
            }
            prepare_core_reply_event(
                event,
                prepared,
                authorize=_authorize,
                prepare_send=_prepare_send,
                voice_runtime_resolver=lambda: {"renderer": _renderer, "delivery": None},
            )
            if capture_dispatch is not None:
                core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
                orig_dispatch = core["_dispatch_post_text_delivery"]

                def _spy_dispatch(*, voice_spec=None, deliver_reaction=False):
                    capture_dispatch.append(voice_spec)
                    return orig_dispatch(voice_spec=voice_spec, deliver_reaction=deliver_reaction)

                core["_dispatch_post_text_delivery"] = _spy_dispatch
            activate_core_reply_delivery_guard(event)
            prepare_core_reply_segmentation(event)
            return event, rendered

        # 1) Short 1-char Bubble 1 ("嗯") + long untranslated Bubble 2 under min_speech_chars=6!
        # visible_text stays intact for suppressor checks while speech_text satisfies min_speech_chars
        # across whole, each, and last (and first properly skips Segment 2).
        for seg_mode, expect_rendered in (
            ("whole", ["二番目だよ、まだ起きてる？"]),
            ("each", ["二番目だよ、まだ起きてる？"]),
            ("last", ["二番目だよ、まだ起きてる？"]),
            ("first", []),
        ):
            with self.subTest(case=f"short-bubble-{seg_mode}"):
                dispatched_1: list = []
                ev1, ren1 = _setup_event(
                    label=f"short-bubble-{seg_mode}",
                    seg_mode=seg_mode,
                    min_speech_chars=6,
                    capture_dispatch=dispatched_1,
                )

                async def _gen1():
                    yield MessageChain(
                        chain=[Plain(f"嗯\n{LLM_SEGMENT_MARKER}\n<pc_tts>二番目だよ、まだ起きてる？</pc_tts>")]
                    )

                await send_managed_core_stream(ev1, _gen1())
                plains1 = [c.text for msg in ev1.sent for c in msg.chain if isinstance(c, Plain)]
                records1 = [c for msg in ev1.sent for c in msg.chain if isinstance(c, Record)]
                self.assertEqual(plains1, ["嗯"])
                self.assertEqual(ren1, expect_rendered)
                self.assertEqual(len(records1), len(expect_rendered))
                if expect_rendered:
                    self.assertEqual(dispatched_1[0]["visible_text"], "嗯")

        # 2) Multi-target recall: S1 recalled, S2 survives with quote_msg_id="q2" & mixed stream!
        dispatched_2: list = []
        s1 = {"slot": "S1", "sender_id": "u1", "quote_msg_id": "q1", "text": "旧消息", "recalled": True}
        s2 = {"slot": "S2", "sender_id": "u2", "quote_msg_id": "q2", "text": "在吗", "recalled": False}
        ev2, ren2 = _setup_event(
            label="mt-recall",
            seg_mode="each",
            channel="group",
            min_speech_chars=6,
            multitarget={"slots": [s1, s2], "slot_map": {"S1": s1, "S2": s2}},
            capture_dispatch=dispatched_2,
        )

        async def _gen2():
            yield MessageChain(
                chain=[
                    Plain(
                        '<pc_reply slot="S1">忽略</pc_reply>'
                        f'<pc_reply slot="S2">知道了，待会儿看一下\n{LLM_SEGMENT_MARKER}\n'
                        "<pc_tts>二番目だよ、まだ起きてる？</pc_tts></pc_reply>"
                    )
                ]
            )

        await send_managed_core_stream(ev2, _gen2())
        plains2 = [c.text for msg in ev2.sent for c in msg.chain if isinstance(c, Plain)]
        records2 = [c for msg in ev2.sent for c in msg.chain if isinstance(c, Record)]
        self.assertEqual(plains2, ["知道了，待会儿看一下"])
        self.assertEqual(ren2, ["二番目だよ、まだ起きてる？"])
        self.assertEqual(len(records2), 1)
        self.assertIsNotNone(dispatched_2[0])
        self.assertEqual(dispatched_2[0]["visible_text"], "知道了，待会儿看一下")
        self.assertEqual(dispatched_2[0].get("quote_msg_id"), "q2")
        self.assertEqual(dispatched_2[0]["slot_context"]["slot"], "S2")

        # 3) Single-slot group turn preserves quote_msg_id="q2" and full slot_context!
        dispatched_3: list = []
        ev3, ren3 = _setup_event(
            label="single-slot",
            seg_mode="each",
            channel="group",
            min_speech_chars=6,
            multitarget={"slots": [s2], "slot_map": {"S2": s2}},
            capture_dispatch=dispatched_3,
        )

        async def _gen3():
            yield MessageChain(
                chain=[
                    Plain(
                        f'<pc_reply slot="S2">知道了，待会儿看一下\n{LLM_SEGMENT_MARKER}\n'
                        "<pc_tts>二番目だよ、まだ起きてる？</pc_tts></pc_reply>"
                    )
                ]
            )

        await send_managed_core_stream(ev3, _gen3())
        self.assertEqual(ren3, ["二番目だよ、まだ起きてる？"])
        self.assertEqual(dispatched_3[0]["visible_text"], "知道了，待会儿看一下")
        self.assertEqual(dispatched_3[0].get("quote_msg_id"), "q2")
        self.assertEqual(dispatched_3[0]["slot_context"]["slot"], "S2")

        # 4) Code fence followed by untranslated <pc_tts> passes gate across ALL 4 segment modes!
        for seg_mode in ("whole", "each", "first", "last"):
            with self.subTest(case=f"code-fence-{seg_mode}"):
                ev4, ren4 = _setup_event(label=f"code-{seg_mode}", seg_mode=seg_mode, min_speech_chars=6)

                async def _gen4():
                    yield MessageChain(
                        chain=[Plain("```python\nprint(1)\n```\n<pc_tts>二番目だよ、まだ起きてる？</pc_tts>")]
                    )

                await send_managed_core_stream(ev4, _gen4())
                plains4 = [c.text for msg in ev4.sent for c in msg.chain if isinstance(c, Plain)]
                records4 = [c for msg in ev4.sent for c in msg.chain if isinstance(c, Record)]
                self.assertEqual(len(plains4), 1)
                self.assertIn("print(1)", plains4[0])
                self.assertEqual(ren4, ["二番目だよ、まだ起きてる？"])
                self.assertEqual(len(records4), 1)

        # 5) Real stack trace in visible_text MUST still suppress voice across ALL 4 segment modes!
        stack_trace_payload = (
            'Traceback (most recent call last):\n  File "app.py", line 10, in <module>\n'
            f"ZeroDivisionError: division by zero\n{LLM_SEGMENT_MARKER}\n"
            "<pc_tts>二番目だよ、まだ起きてる？</pc_tts>"
        )
        for seg_mode in ("whole", "each", "first", "last"):
            with self.subTest(case=f"stack-trace-suppress-{seg_mode}"):
                ev_st, ren_st = _setup_event(label=f"stack-{seg_mode}", seg_mode=seg_mode, min_speech_chars=6)

                async def _gen_st(_p=stack_trace_payload):
                    yield MessageChain(chain=[Plain(_p)])

                await send_managed_core_stream(ev_st, _gen_st())
                records_st = [c for msg in ev_st.sent for c in msg.chain if isinstance(c, Record)]
                self.assertEqual(ren_st, [])
                self.assertEqual(records_st, [])

        # 6) Recalled slot S1 untranslated <pc_tts> must NEVER leak onto surviving slot S2 in ANY mode!
        for seg_mode in ("whole", "each", "first", "last"):
            with self.subTest(case=f"recalled-s1-zero-width-no-leak-{seg_mode}"):
                ev_rec, ren_rec = _setup_event(
                    label=f"recalled-s1-{seg_mode}",
                    seg_mode=seg_mode,
                    channel="group",
                    min_speech_chars=6,
                    multitarget={"slots": [s1, s2], "slot_map": {"S1": s1, "S2": s2}},
                )

                async def _gen_rec():
                    yield MessageChain(
                        chain=[
                            Plain(
                                '<pc_reply slot="S1"><pc_tts>秘密の言葉だよ、内緒ね</pc_tts></pc_reply>'
                                '<pc_reply slot="S2">知道了，待会儿看一下</pc_reply>'
                            )
                        ]
                    )

                await send_managed_core_stream(ev_rec, _gen_rec())
                plains_rec = [c.text for msg in ev_rec.sent for c in msg.chain if isinstance(c, Plain)]
                records_rec = [c for msg in ev_rec.sent for c in msg.chain if isinstance(c, Record)]
                self.assertEqual(plains_rec, ["知道了，待会儿看一下"])
                self.assertEqual(ren_rec, [])
                self.assertEqual(records_rec, [])

        # 7) Active voice-only S1 + active text-only S2: S1's voice routes to S1 (q1), NEVER hijacked by S2 (q2)!
        s1_active = {"slot": "S1", "sender_id": "u1", "quote_msg_id": "q1", "text": "早安", "recalled": False}
        for seg_mode in ("whole", "each"):
            with self.subTest(case=f"active-cross-slot-{seg_mode}"):
                dispatched_cs: list = []
                ev_cs, ren_cs = _setup_event(
                    label=f"cross-slot-{seg_mode}",
                    seg_mode=seg_mode,
                    channel="group",
                    min_speech_chars=6,
                    multitarget={"slots": [s1_active, s2], "slot_map": {"S1": s1_active, "S2": s2}},
                    capture_dispatch=dispatched_cs,
                )

                async def _gen_cs():
                    yield MessageChain(
                        chain=[
                            Plain(
                                '<pc_reply slot="S1"><pc_tts>おはようAさん、元気？</pc_tts></pc_reply>'
                                '<pc_reply slot="S2">好的B先生收到</pc_reply>'
                            )
                        ]
                    )

                await send_managed_core_stream(ev_cs, _gen_cs())
                # S2's text bubble must NOT carry S1's Record inline!
                s2_msgs = [m for m in ev_cs.sent if any(isinstance(c, Plain) and "好的B先生收到" in c.text for c in m.chain)]
                self.assertEqual(len(s2_msgs), 1)
                self.assertFalse(any(isinstance(c, Record) for c in s2_msgs[0].chain))
                # S1's voice is dispatched specifically to S1 with quote_msg_id="q1"!
                self.assertEqual(ren_cs, ["おはようAさん、元気？"])
                self.assertEqual(dispatched_cs[0].get("quote_msg_id"), "q1")
                self.assertEqual(dispatched_cs[0]["slot_context"]["slot"], "S1")

        # 8) slot_voice_allowed=False is strictly enforced across ALL 4 segment modes!
        s2_blocked = {
            "slot": "S2",
            "sender_id": "u2",
            "quote_msg_id": "q2",
            "text": "在吗",
            "recalled": False,
            "voice_allowed": False,
            "voice_gate": {"reason": "slot_voice_suppressed"},
        }
        for seg_mode in ("whole", "each", "first", "last"):
            with self.subTest(case=f"slot-voice-disallowed-{seg_mode}"):
                ev_blk, ren_blk = _setup_event(
                    label=f"slot-blocked-{seg_mode}",
                    seg_mode=seg_mode,
                    channel="group",
                    min_speech_chars=6,
                    multitarget={"slots": [s2_blocked], "slot_map": {"S2": s2_blocked}},
                )

                async def _gen_blk():
                    yield MessageChain(
                        chain=[
                            Plain(
                                f'<pc_reply slot="S2">知道了，待会儿看一下\n{LLM_SEGMENT_MARKER}\n'
                                "<pc_tts>二番目だよ、まだ起きてる？</pc_tts></pc_reply>"
                            )
                        ]
                    )

                await send_managed_core_stream(ev_blk, _gen_blk())
                plains_blk = [c.text for msg in ev_blk.sent for c in msg.chain if isinstance(c, Plain)]
                records_blk = [c for msg in ev_blk.sent for c in msg.chain if isinstance(c, Record)]
                self.assertEqual(plains_blk, ["知道了，待会儿看一下"])
                self.assertEqual(ren_blk, [])
                self.assertEqual(records_blk, [])

        # 9) segment_mode="first" must NOT voice Segment 2's untranslated <pc_tts> when Segment 1 is plain text!
        ev_first, ren_first = _setup_event(label="first-plain-seg1", seg_mode="first", min_speech_chars=6)

        async def _gen_first():
            yield MessageChain(
                chain=[
                    Plain(
                        f"第一段纯中文\n{LLM_SEGMENT_MARKER}\n<pc_tts>二番目だよ、まだ起きてる？</pc_tts>"
                    )
                ]
            )

        await send_managed_core_stream(ev_first, _gen_first())
        plains_first = [c.text for msg in ev_first.sent for c in msg.chain if isinstance(c, Plain)]
        records_first = [c for msg in ev_first.sent for c in msg.chain if isinstance(c, Record)]
        self.assertEqual(plains_first, ["第一段纯中文"])
        self.assertEqual(ren_first, [])
        self.assertEqual(records_first, [])

        # 10) Whitespace/newline after </pc_tts> before kana/URL/ASCII never leaks leading spaces or drops last-mode voice!
        for case_name, payload, expected_tail, expected_speech in (
            (
                "space-kana",
                f"第一句\n{LLM_SEGMENT_MARKER}\n<pc_tts>アニメ見ようよ、今夜どう？</pc_tts> アニメ一起看吧",
                "アニメ一起看吧",
                "アニメ見ようよ、今夜どう？",
            ),
            (
                "newline-kana",
                f"第一句\n{LLM_SEGMENT_MARKER}\n<pc_tts>アニメ見ようよ、今夜どう？</pc_tts>\nアニメ一起看吧",
                "アニメ一起看吧",
                "アニメ見ようよ、今夜どう？",
            ),
            (
                "space-url",
                f"第一句\n{LLM_SEGMENT_MARKER}\n<pc_tts>こちらを見てね、面白いよ</pc_tts> https://example.com",
                "https://example.com",
                "こちらを見てね、面白いよ",
            ),
            (
                "space-ascii",
                f"第一句\n{LLM_SEGMENT_MARKER}\n<pc_tts>ありがとう、助かったよ</pc_tts> thx!!",
                "thx!!",
                "ありがとう、助かったよ",
            ),
        ):
            for seg_mode in ("last", "each"):
                with self.subTest(case=f"post-ws-{case_name}-{seg_mode}"):
                    ev_ws, ren_ws = _setup_event(
                        label=f"ws-{case_name}-{seg_mode}",
                        seg_mode=seg_mode,
                        min_speech_chars=6,
                    )

                    async def _gen_ws(_p=payload):
                        yield MessageChain(chain=[Plain(_p)])

                    await send_managed_core_stream(ev_ws, _gen_ws())
                    plains_ws = [c.text for msg in ev_ws.sent for c in msg.chain if isinstance(c, Plain)]
                    records_ws = [c for msg in ev_ws.sent for c in msg.chain if isinstance(c, Record)]
                    self.assertEqual(plains_ws, ["第一句", expected_tail])
                    self.assertFalse(any(p.startswith((" ", "\t")) for p in plains_ws))
                    self.assertEqual(ren_ws, [expected_speech])
                    self.assertEqual(len(records_ws), 1)

        # 11) Default rule-based segmentation (llm_controlled=False, rule_mode="words") chunked streaming:
        # trailing bare foreign <pc_tts> after already-flushed Bubble 1 delivers voice in ALL 4 segment modes!
        for seg_mode in ("whole", "each", "first", "last"):
            with self.subTest(case=f"rule-based-bare-tts-{seg_mode}"):
                policy = VoiceReplyPolicy(
                    trigger_mode="always",
                    generation_mode="model_tag",
                    language="ja",
                    foreign_text_mode="translation",
                    segment_mode=seg_mode,
                    delivery_mode="voice_and_text",
                    min_speech_chars=6,
                )
                ev_rb = _FakeEvent()
                ren_rb: list[str] = []

                async def _auth_rb(_current):
                    return Outcome.success(True)

                async def _render_rb(_ctx, text, **_kw):
                    ren_rb.append(text)
                    return {"type": "record", "data": {"file": "base64://ZmFrZQ=="}}

                async def _prep_rb(prepared_arg, message, authorize_fn, idx, cnt):
                    return await prepare_core_reply_voice_message(
                        ev_rb,
                        prepared_arg,
                        message,
                        renderer=_render_rb,
                        delivery=None,
                        authorize=authorize_fn,
                        segment_index=idx,
                        segment_count=cnt,
                    )

                prep_rb = {
                    "context": _make_context(f"u-rb-{seg_mode}"),
                    "event_id": f"ev-rb-{seg_mode}",
                    "event_ref": f"ref-rb-{seg_mode}",
                    "channel": "private",
                    "text": "晚安前聊一句",
                    "voice_reply_policy": policy,
                    "segmentation_settings": {
                        "enabled": True,
                        "llm_controlled": False,
                        "rule_mode": "words",
                        "streaming_mode": "incremental",
                    },
                    "streaming_mode": "incremental",
                    "post_delivery_sync": True,
                }
                prepare_core_reply_event(
                    ev_rb,
                    prep_rb,
                    authorize=_auth_rb,
                    prepare_send=_prep_rb,
                    voice_runtime_resolver=lambda: {"renderer": _render_rb, "delivery": None},
                )
                activate_core_reply_delivery_guard(ev_rb)
                prepare_core_reply_segmentation(ev_rb)

                async def _gen_rb():
                    for piece in (
                        "今天辛苦了，早点歇着吧。",
                        "明天还要早起呢。",
                        "<pc_tts>明日も早いんだから、ゆっくり休んでね。</pc_tts>",
                    ):
                        yield MessageChain(chain=[Plain(piece)])

                await send_managed_core_stream(ev_rb, _gen_rb())
                records_rb = [c for msg in ev_rb.sent for c in msg.chain if isinstance(c, Record)]
                self.assertEqual(ren_rb, ["明日も早いんだから、ゆっくり休んでね。"])
                self.assertEqual(len(records_rb), 1)

        # 12) Recalled S1 + surviving S2 with IDENTICAL short text ("好的收到") never drops S2's voice in ANY mode!
        for seg_mode in ("whole", "each", "first", "last"):
            with self.subTest(case=f"recalled-identical-text-{seg_mode}"):
                ev_id, ren_id = _setup_event(
                    label=f"ident-{seg_mode}",
                    seg_mode=seg_mode,
                    channel="group",
                    min_speech_chars=4,
                    multitarget={"slots": [s1, s2], "slot_map": {"S1": s1, "S2": s2}},
                )

                async def _gen_id():
                    yield MessageChain(
                        chain=[
                            Plain(
                                '<pc_reply slot="S1"><pc_tts>秘密だよ、内緒ね</pc_tts>好的收到</pc_reply>'
                                '<pc_reply slot="S2"><pc_tts>おはようBさん、元気？</pc_tts>好的收到</pc_reply>'
                            )
                        ]
                    )

                await send_managed_core_stream(ev_id, _gen_id())
                plains_id = [c.text for msg in ev_id.sent for c in msg.chain if isinstance(c, Plain)]
                records_id = [c for msg in ev_id.sent for c in msg.chain if isinstance(c, Record)]
                self.assertEqual(plains_id, ["好的收到"])
                self.assertEqual(ren_id, ["おはようBさん、元気？"])
                self.assertEqual(len(records_id), 1)

        # 13) Multi-target encounter order preserved when S1 is voice-only and S2 has text+voice!
        ev_ord, ren_ord = _setup_event(
            label="mt-slot-order",
            seg_mode="whole",
            channel="group",
            min_speech_chars=4,
            multitarget={"slots": [s1_active, s2], "slot_map": {"S1": s1_active, "S2": s2}},
        )

        async def _gen_ord():
            yield MessageChain(
                chain=[
                    Plain(
                        '<pc_reply slot="S1"><pc_tts>一番目だよ、聞いてる？</pc_tts></pc_reply>'
                        '<pc_reply slot="S2"><pc_tts>二番目だよ、まだ起きてる？</pc_tts>第二句</pc_reply>'
                    )
                ]
            )

        await send_managed_core_stream(ev_ord, _gen_ord())
        self.assertEqual(ren_ord, ["一番目だよ、聞いてる？\n二番目だよ、まだ起きてる？"])

    async def test_verbatim_visible_tts_no_duplicate_audio_gate_bypass_or_wrong_segment_and_trailing_marker_last(self):
        from astrbot_host.core_reply_followup_guard import GROUP_MULTITARGET_EXTRA
        from companion_v2.execution.models import Outcome

        class _FakeEvent:
            def __init__(self):
                self._extras = {}
                self.sent: list[MessageChain] = []

            def get_extra(self, key, default=None):
                return self._extras.get(key, default)

            def set_extra(self, key, value):
                self._extras[key] = value

            async def send(self, chain):
                self.sent.append(chain)

        async def _run_case(
            *,
            label: str,
            language: str,
            foreign_text_mode: str,
            seg_mode: str,
            chunks: tuple[str, ...],
            llm_controlled: bool = True,
            min_speech_chars: int = 0,
            channel: str = "private",
            multitarget: dict | None = None,
        ):
            policy = VoiceReplyPolicy(
                trigger_mode="always",
                generation_mode="model_tag",
                language=language,
                foreign_text_mode=foreign_text_mode,
                segment_mode=seg_mode,
                delivery_mode="voice_and_text",
                min_speech_chars=min_speech_chars,
            )
            ev = _FakeEvent()
            if multitarget is not None:
                ev.set_extra(GROUP_MULTITARGET_EXTRA, multitarget)
            rendered: list[str] = []

            async def _auth(_current):
                return Outcome.success(True)

            async def _renderer(_ctx, text, **_kw):
                rendered.append(text)
                return {"type": "record", "data": {"file": "base64://ZmFrZQ=="}}

            async def _prep_send(prepared_arg, message, authorize_fn, idx, cnt):
                return await prepare_core_reply_voice_message(
                    ev,
                    prepared_arg,
                    message,
                    renderer=_renderer,
                    delivery=None,
                    authorize=authorize_fn,
                    segment_index=idx,
                    segment_count=cnt,
                )

            prepared = {
                "context": _make_context(f"u-v-{label}"),
                "event_id": f"ev-v-{label}",
                "event_ref": f"ref-v-{label}",
                "channel": channel,
                "text": "聊聊吧",
                "voice_reply_policy": policy,
                "segmentation_settings": {
                    "enabled": True,
                    "llm_controlled": llm_controlled,
                    "rule_mode": "words",
                    "min_segment_chars": 1,
                    "streaming_mode": "incremental",
                },
                "streaming_mode": "incremental",
                "post_delivery_sync": True,
            }
            prepare_core_reply_event(
                ev,
                prepared,
                authorize=_auth,
                prepare_send=_prep_send,
                voice_runtime_resolver=lambda: {"renderer": _renderer, "delivery": None},
            )
            activate_core_reply_delivery_guard(ev)
            prepare_core_reply_segmentation(ev)

            async def _gen():
                for piece in chunks:
                    yield MessageChain(chain=[Plain(piece)])

            await send_managed_core_stream(ev, _gen())
            plains = [c.text for msg in ev.sent for c in msg.chain if isinstance(c, Plain)]
            records = [c for msg in ev.sent for c in msg.chain if isinstance(c, Record)]
            return plains, rendered, records

        # 1) zh each 2 bubbles -> 1x per bubble (2 records, NOT 3!).
        plains, rendered, records = await _run_case(
            label="zh-each-2seg",
            language="zh",
            foreign_text_mode="original",
            seg_mode="each",
            chunks=(f"<pc_tts>第一句话在这里</pc_tts>\n{LLM_SEGMENT_MARKER}\n<pc_tts>第二句话在这里</pc_tts>",),
        )
        self.assertEqual(plains, ["第一句话在这里", "第二句话在这里"])
        self.assertEqual(rendered, ["第一句话在这里", "第二句话在这里"])
        self.assertEqual(len(records), 2)

        # 2) zh single <pc_tts> split across 2 bubbles (rule-based) -> slices both halves cleanly, ZERO 3rd duplicate!
        plains, rendered, records = await _run_case(
            label="zh-each-split-span",
            language="zh",
            foreign_text_mode="original",
            seg_mode="each",
            llm_controlled=False,
            chunks=("<pc_tts>今天辛苦了，早点歇着吧。", "明天还要早起呢，早点睡吧。</pc_tts>"),
        )
        self.assertEqual(plains, ["今天辛苦了，早点歇着吧。", "明天还要早起呢，早点睡吧。"])
        self.assertEqual(rendered, ["今天辛苦了，早点歇着吧。", "明天还要早起呢，早点睡吧。"])
        self.assertEqual(len(records), 2)

        # 3) ja original, ja bilingual, and ja translation with Chinese inside <pc_tts> -> 1x audio ONLY!
        for label, ftm, text, expected_speech in (
            ("ja-orig", "original", "<pc_tts>分かった、あとで確認するよ</pc_tts>", "分かった、あとで確認するよ"),
            ("ja-bilingual", "bilingual", "<pc_tts>分かった、あとで確認するよ</pc_tts>", "分かった、あとで確認するよ"),
            ("ja-trans-zh", "translation", "<pc_tts>知道了，待会儿我看一下</pc_tts>", "知道了，待会儿我看一下"),
        ):
            with self.subTest(case=label):
                _, ren, recs = await _run_case(
                    label=label,
                    language="ja",
                    foreign_text_mode=ftm,
                    seg_mode="each",
                    chunks=(text,),
                )
                self.assertEqual(ren, [expected_speech])
                self.assertEqual(len(recs), 1)

        # 4) min_speech_chars gate MUST NOT be bypassed in each mode when short Bubble 0 is followed by long plain Bubble 1!
        _, ren_short, recs_short = await _run_case(
            label="zh-short-gate",
            language="zh",
            foreign_text_mode="original",
            seg_mode="each",
            min_speech_chars=6,
            chunks=(f"<pc_tts>嗯好</pc_tts>\n{LLM_SEGMENT_MARKER}\n我知道了，待会儿再看吧",),
        )
        self.assertEqual(ren_short, [])
        self.assertEqual(recs_short, [])

        # 5) Rule-based first (plain B0 + tagged B1) and last (tagged B0 + plain B1) must NOT voice wrong bubble!
        _, ren_f, recs_f = await _run_case(
            label="zh-first-b1only",
            language="zh",
            foreign_text_mode="original",
            seg_mode="first",
            llm_controlled=False,
            chunks=("今天辛苦了，早点歇着吧。", "<pc_tts>明天还要早起呢，早点睡吧。</pc_tts>"),
        )
        self.assertEqual(ren_f, [])
        self.assertEqual(recs_f, [])

        _, ren_l, recs_l = await _run_case(
            label="zh-last-b0only",
            language="zh",
            foreign_text_mode="original",
            seg_mode="last",
            llm_controlled=False,
            chunks=("<pc_tts>今天辛苦了，早点歇着吧。</pc_tts>", "明天还要早起呢，早点睡吧。"),
        )
        self.assertEqual(ren_l, [])
        self.assertEqual(recs_l, [])

        # 6) Multi-target zh: last (S1 tagged + S2 plain -> 0 recs) and each (S1 + S2 tagged -> 2 recs, NOT 3!).
        s1 = {"slot": "S1", "sender_id": "u1", "quote_msg_id": "q1", "text": "早", "recalled": False}
        s2 = {"slot": "S2", "sender_id": "u2", "quote_msg_id": "q2", "text": "在吗", "recalled": False}
        mt = {"slots": [s1, s2], "slot_map": {"S1": s1, "S2": s2}}

        _, ren_mtl, recs_mtl = await _run_case(
            label="mt-zh-last-s1only",
            language="zh",
            foreign_text_mode="original",
            seg_mode="last",
            channel="group",
            multitarget=mt,
            chunks=('<pc_reply slot="S1"><pc_tts>早上好呀，今天也要加油</pc_tts></pc_reply><pc_reply slot="S2">知道了，待会儿看</pc_reply>',),
        )
        self.assertEqual(ren_mtl, [])
        self.assertEqual(recs_mtl, [])

        _, ren_mte, recs_mte = await _run_case(
            label="mt-zh-each-both",
            language="zh",
            foreign_text_mode="original",
            seg_mode="each",
            channel="group",
            multitarget=mt,
            chunks=('<pc_reply slot="S1"><pc_tts>早上好呀，今天也要加油</pc_tts></pc_reply><pc_reply slot="S2"><pc_tts>知道了，待会儿看</pc_tts></pc_reply>',),
        )
        self.assertEqual(ren_mte, ["早上好呀，今天也要加油", "知道了，待会儿看"])
        self.assertEqual(len(recs_mte), 2)

        # 7) Single-target segment_mode="last" with trailing LLM_SEGMENT_MARKER still delivers final bubble voice!
        _, ren_trail, recs_trail = await _run_case(
            label="single-last-trailing-sep",
            language="ja",
            foreign_text_mode="translation",
            seg_mode="last",
            chunks=(
                f"<pc_tts>おはよう</pc_tts>早安\n{LLM_SEGMENT_MARKER}\n"
                f"<pc_tts>またね、気をつけて</pc_tts>回头见\n{LLM_SEGMENT_MARKER}\n",
            ),
        )
        self.assertEqual(ren_trail, ["またね、気をつけて"])
        self.assertEqual(len(recs_trail), 1)

    async def test_segment_slot_boundaries_multispan_slice_and_speech_suppressor(self):
        from astrbot_host.core_reply_followup_guard import GROUP_MULTITARGET_EXTRA
        from companion_v2.conversation.multimodal_gate import evaluate_voice_delivery_gate
        from companion_v2.execution.models import Outcome

        class _FakeEvent:
            def __init__(self):
                self._extras = {}
                self.sent: list[MessageChain] = []

            def get_extra(self, key, default=None):
                return self._extras.get(key, default)

            def set_extra(self, key, value):
                self._extras[key] = value

            async def send(self, chain):
                self.sent.append(chain)

        async def _run_case(
            *,
            label: str,
            language: str = "ja",
            foreign_text_mode: str = "translation",
            seg_mode: str = "last",
            chunks: tuple[str, ...],
            llm_controlled: bool = True,
            min_speech_chars: int = 4,
            min_segment_chars: int = 5,
            channel: str = "private",
            multitarget: dict | None = None,
            capture_dispatch: list | None = None,
        ):
            policy = VoiceReplyPolicy(
                trigger_mode="always",
                generation_mode="model_tag",
                language=language,
                foreign_text_mode=foreign_text_mode,
                segment_mode=seg_mode,
                delivery_mode="voice_and_text",
                min_speech_chars=min_speech_chars,
            )
            ev = _FakeEvent()
            if multitarget is not None:
                ev.set_extra(GROUP_MULTITARGET_EXTRA, multitarget)
            rendered: list[str] = []

            async def _auth(_current):
                return Outcome.success(True)

            async def _renderer(_ctx, text, **_kw):
                rendered.append(text)
                return {"type": "record", "data": {"file": "base64://ZmFrZQ=="}}

            async def _prep_send(prepared_arg, message, authorize_fn, idx, cnt):
                return await prepare_core_reply_voice_message(
                    ev,
                    prepared_arg,
                    message,
                    renderer=_renderer,
                    delivery=None,
                    authorize=authorize_fn,
                    segment_index=idx,
                    segment_count=cnt,
                )

            prepared = {
                "context": _make_context(f"u-b-{label}"),
                "event_id": f"ev-b-{label}",
                "event_ref": f"ref-b-{label}",
                "channel": channel,
                "text": "聊聊吧",
                "voice_reply_policy": policy,
                "segmentation_settings": {
                    "enabled": True,
                    "llm_controlled": llm_controlled,
                    "rule_mode": "words",
                    "min_segment_chars": min_segment_chars,
                    "streaming_mode": "incremental",
                },
                "streaming_mode": "incremental",
                "post_delivery_sync": True,
            }
            prepare_core_reply_event(
                ev,
                prepared,
                authorize=_auth,
                prepare_send=_prep_send,
                voice_runtime_resolver=lambda: {"renderer": _renderer, "delivery": None},
            )
            if capture_dispatch is not None:
                core_ctx = ev.get_extra(CORE_REPLY_CONTEXT_EXTRA)
                orig_dispatch = core_ctx["_dispatch_post_text_delivery"]

                def _wrapped_dispatch(*, voice_spec=None, deliver_reaction=False):
                    if voice_spec is not None:
                        capture_dispatch.append(voice_spec)
                    return orig_dispatch(voice_spec=voice_spec, deliver_reaction=deliver_reaction)

                core_ctx["_dispatch_post_text_delivery"] = _wrapped_dispatch
            activate_core_reply_delivery_guard(ev)
            prepare_core_reply_segmentation(ev)

            async def _gen():
                for piece in chunks:
                    yield MessageChain(chain=[Plain(piece)])

            await send_managed_core_stream(ev, _gen())
            plains = [c.text for msg in ev.sent for c in msg.chain if isinstance(c, Plain)]
            records = [c for msg in ev.sent for c in msg.chain if isinstance(c, Record)]
            return plains, rendered, records

        s1 = {"slot": "S1", "sender_id": "u1", "quote_msg_id": "q1", "text": "早", "recalled": False}
        s2 = {"slot": "S2", "sender_id": "u2", "quote_msg_id": "q2", "text": "在吗", "recalled": False}
        mt = {"slots": [s1, s2], "slot_map": {"S1": s1, "S2": s2}}

        # 1) Multi-span final bubble in segment_mode="last" keeps ALL spans (multi-target & trailing marker).
        plains, ren, recs = await _run_case(
            label="mt-last-multispan",
            seg_mode="last",
            channel="group",
            multitarget=mt,
            chunks=(
                '<pc_reply slot="S1">好的A</pc_reply>'
                '<pc_reply slot="S2"><pc_tts lang="ja">おはよう</pc_tts>早上好，'
                '<pc_tts lang="ja">元気？</pc_tts>还好吗</pc_reply>',
            ),
        )
        self.assertEqual(plains, ["好的A", "早上好，还好吗"])
        self.assertEqual(ren, ["おはよう\n元気？"])
        self.assertEqual(len(recs), 1)

        plains, ren, recs = await _run_case(
            label="single-last-trail-multispan",
            seg_mode="last",
            chunks=(
                f'<pc_tts lang="ja">おはよう</pc_tts>早上好，<pc_tts lang="ja">元気？</pc_tts>还好吗{LLM_SEGMENT_MARKER}',
            ),
        )
        self.assertEqual(plains, ["早上好，还好吗"])
        self.assertEqual(ren, ["おはよう\n元気？"])
        self.assertEqual(len(recs), 1)

        plains, ren, recs = await _run_case(
            label="mt-last-trans-plus-bare",
            seg_mode="last",
            channel="group",
            multitarget=mt,
            chunks=(
                '<pc_reply slot="S1">好的A</pc_reply>'
                '<pc_reply slot="S2"><pc_tts lang="ja">おはよう</pc_tts>早上好'
                '<pc_tts lang="ja">元気？</pc_tts></pc_reply>',
            ),
        )
        self.assertEqual(plains, ["好的A", "早上好"])
        self.assertEqual(ren, ["おはよう\n元気？"])
        self.assertEqual(len(recs), 1)

        # 2) Split verbatim <pc_tts> in segment_mode="last" speaks ONLY Bubble 2 (never Bubble 1 + Bubble 2).
        plains, ren, recs = await _run_case(
            label="mt-last-split-zh",
            language="zh",
            foreign_text_mode="original",
            seg_mode="last",
            llm_controlled=False,
            channel="group",
            multitarget=mt,
            chunks=('<pc_reply slot="S1"><pc_tts>第一句话说完了。第二句话也说完了。</pc_tts></pc_reply>',),
        )
        self.assertEqual(plains, ["第一句话说完了。", "第二句话也说完了。"])
        self.assertEqual(ren, ["第二句话也说完了。"])
        self.assertEqual(len(recs), 1)

        plains, ren, recs = await _run_case(
            label="single-last-trail-split-zh",
            language="zh",
            foreign_text_mode="original",
            seg_mode="last",
            llm_controlled=False,
            chunks=(f"<pc_tts>第一句话说完了。第二句话也说完了。</pc_tts>{LLM_SEGMENT_MARKER}",),
        )
        self.assertEqual(plains, ["第一句话说完了。", "第二句话也说完了。"])
        self.assertEqual(ren, ["第二句话也说完了。"])
        self.assertEqual(len(recs), 1)

        # 3) segment_mode="last" respects slot & segment boundaries (never voices earlier bubble/slot).
        plains, ren, recs = await _run_case(
            label="mt-last-s1bare-s2plain",
            seg_mode="last",
            channel="group",
            multitarget=mt,
            chunks=(
                '<pc_reply slot="S1"><pc_tts lang="ja">一番目だよ、聞いてる？</pc_tts></pc_reply>'
                '<pc_reply slot="S2">知道了，待会儿看</pc_reply>',
            ),
        )
        self.assertEqual(plains, ["知道了，待会儿看"])
        self.assertEqual(ren, [])
        self.assertEqual(recs, [])

        dispatched_s2: list = []
        plains, ren, recs = await _run_case(
            label="mt-last-s1plain-s2bare",
            seg_mode="last",
            channel="group",
            multitarget=mt,
            capture_dispatch=dispatched_s2,
            chunks=(
                '<pc_reply slot="S1">好的A收到</pc_reply>'
                '<pc_reply slot="S2"><pc_tts lang="ja">二番目だよ、まだ起きてる？</pc_tts></pc_reply>',
            ),
        )
        self.assertEqual(plains, ["好的A收到"])
        self.assertEqual(ren, ["二番目だよ、まだ起きてる？"])
        self.assertEqual(len(recs), 1)
        self.assertEqual(dispatched_s2[0].get("quote_msg_id"), "q2")

        plains, ren, recs = await _run_case(
            label="single-last-trail-seg-plain-b2",
            seg_mode="last",
            chunks=(
                f'<pc_tts lang="ja">一番目だよ、聞いてる？</pc_tts>{LLM_SEGMENT_MARKER}第二句纯中文{LLM_SEGMENT_MARKER}',
            ),
        )
        self.assertEqual(plains, ["第二句纯中文"])
        self.assertEqual(ren, [])
        self.assertEqual(recs, [])

        plains, ren, recs = await _run_case(
            label="mt-last-revisit-s1-plain",
            seg_mode="last",
            channel="group",
            multitarget=mt,
            chunks=(
                '<pc_reply slot="S1">第一句</pc_reply>'
                '<pc_reply slot="S2"><pc_tts lang="ja">二番目だよ、聞いてる？</pc_tts></pc_reply>'
                '<pc_reply slot="S1">回到第一句</pc_reply>',
            ),
        )
        self.assertEqual(plains, ["第一句", "回到第一句"])
        self.assertEqual(ren, [])
        self.assertEqual(recs, [])

        plains, ren, recs = await _run_case(
            label="single-last-sep-between-spans",
            seg_mode="last",
            chunks=(
                f'<pc_tts lang="ja">おはよう</pc_tts>早上好{LLM_SEGMENT_MARKER}'
                '<pc_tts lang="ja">二番目だよ、聞いてる？</pc_tts>',
            ),
        )
        self.assertEqual(plains, ["早上好"])
        self.assertEqual(ren, ["二番目だよ、聞いてる？"])
        self.assertEqual(len(recs), 1)

        # 4) segment_mode="first" respects slot & Bubble-0 boundaries (multi-target and 2+ rule-based bubbles).
        plains, ren, recs = await _run_case(
            label="mt-first-s1plain-s2bare",
            seg_mode="first",
            channel="group",
            multitarget=mt,
            chunks=(
                '<pc_reply slot="S1">好的A收到</pc_reply>'
                '<pc_reply slot="S2"><pc_tts lang="ja">二番目だよ、まだ起きてる？</pc_tts></pc_reply>',
            ),
        )
        self.assertEqual(plains, ["好的A收到"])
        self.assertEqual(ren, [])
        self.assertEqual(recs, [])

        dispatched_s1: list = []
        plains, ren, recs = await _run_case(
            label="mt-first-s1bare-s2plain",
            seg_mode="first",
            channel="group",
            multitarget=mt,
            capture_dispatch=dispatched_s1,
            chunks=(
                '<pc_reply slot="S1"><pc_tts lang="ja">一番目だよ、聞いてる？</pc_tts></pc_reply>'
                '<pc_reply slot="S2">好的B收到</pc_reply>',
            ),
        )
        self.assertEqual(plains, ["好的B收到"])
        self.assertEqual(ren, ["一番目だよ、聞いてる？"])
        self.assertEqual(len(recs), 1)
        self.assertEqual(dispatched_s1[0].get("quote_msg_id"), "q1")

        plains, ren, recs = await _run_case(
            label="rule-first-after-2-plain-bubbles",
            seg_mode="first",
            llm_controlled=False,
            chunks=("第一句话已经说完了。", "第二句话也说完了。", "第三句话也说完了。", "<pc_tts>遅いよ、もう帰ろう</pc_tts>"),
        )
        self.assertEqual(plains, ["第一句话已经说完了。", "第二句话也说完了。", "第三句话也说完了。"])
        self.assertEqual(ren, [])
        self.assertEqual(recs, [])

        plains, ren, recs = await _run_case(
            label="rule-first-after-plain-and-url",
            seg_mode="first",
            llm_controlled=False,
            chunks=("第一句话已经说完了。", "https://example.com", "<pc_tts>遅いよ、もう帰ろう</pc_tts>"),
        )
        self.assertEqual(plains, ["第一句话已经说完了。", "https://example.com"])
        self.assertEqual(ren, [])
        self.assertEqual(recs, [])

        # 5) Short visible bubble + traceback or fenced code inside <pc_tts> MUST be suppressed!
        tb_speech = 'Traceback (most recent call last):\n  File "app.py", line 10, in <module>\nZeroDivisionError: division by zero'
        gate_tb = evaluate_voice_delivery_gate(
            user_text="看看怎么了",
            reply_text="嗯",
            speech_text=tb_speech,
            authored_spans=True,
            policy=VoiceReplyPolicy(trigger_mode="always", generation_mode="model_tag"),
        )
        self.assertFalse(gate_tb.allow)
        self.assertEqual(gate_tb.reason, "stack_trace")

        gate_code_in_speech = evaluate_voice_delivery_gate(
            user_text="看看怎么了",
            reply_text="嗯",
            speech_text="```python\nprint(1)\n```",
            authored_spans=True,
            policy=VoiceReplyPolicy(trigger_mode="always", generation_mode="model_tag"),
        )
        self.assertFalse(gate_code_in_speech.allow)
        self.assertEqual(gate_code_in_speech.reason, "code_block")

        plains, ren, recs = await _run_case(
            label="short-vis-traceback-tts",
            seg_mode="each",
            chunks=(f"<pc_tts>{tb_speech}</pc_tts>嗯",),
        )
        self.assertEqual(plains, ["嗯"])
        self.assertEqual(ren, [])
        self.assertEqual(recs, [])

        # 6) Revisited multi-target slot (S1 -> S2 -> S1) in segment_mode="last" delivers S1's final voice!
        for case_label, lang, ftm, llm, chunks, exp_plains, exp_ren in (
            (
                "revisit-s1-trans",
                "ja",
                "translation",
                True,
                (
                    '<pc_reply slot="S1">先回一下A</pc_reply>'
                    '<pc_reply slot="S2">再回一下B</pc_reply>'
                    '<pc_reply slot="S1"><pc_tts>じゃあまたあとで話そうね</pc_tts>那待会儿再聊哦</pc_reply>',
                ),
                ["先回一下A", "再回一下B", "那待会儿再聊哦"],
                ["じゃあまたあとで話そうね"],
            ),
            (
                "revisit-s1-bare",
                "ja",
                "translation",
                True,
                (
                    '<pc_reply slot="S1">先回一下A</pc_reply>'
                    '<pc_reply slot="S2">再回一下B</pc_reply>'
                    '<pc_reply slot="S1"><pc_tts>じゃあまたあとで話そうね</pc_tts></pc_reply>',
                ),
                ["先回一下A", "再回一下B"],
                ["じゃあまたあとで話そうね"],
            ),
            (
                "revisit-s2trans-s1bare",
                "ja",
                "translation",
                True,
                (
                    '<pc_reply slot="S1">先回一下A</pc_reply>'
                    '<pc_reply slot="S2"><pc_tts>おつかれさま</pc_tts>辛苦了</pc_reply>'
                    '<pc_reply slot="S1"><pc_tts>じゃあまたあとで話そうね</pc_tts></pc_reply>',
                ),
                ["先回一下A", "辛苦了"],
                ["じゃあまたあとで話そうね"],
            ),
            (
                "revisit-s1-text-bare",
                "ja",
                "translation",
                True,
                (
                    '<pc_reply slot="S1">先回A</pc_reply>'
                    '<pc_reply slot="S2">再回B</pc_reply>'
                    '<pc_reply slot="S1">补充一句给A<pc_tts>じゃあまたあとで話そうね</pc_tts></pc_reply>',
                ),
                ["先回A", "再回B", "补充一句给A"],
                ["じゃあまたあとで話そうね"],
            ),
            (
                "revisit-s1-zh",
                "zh",
                "original",
                True,
                (
                    '<pc_reply slot="S1">先回一下A</pc_reply>'
                    '<pc_reply slot="S2">再回一下B</pc_reply>'
                    '<pc_reply slot="S1"><pc_tts>待会儿再跟你聊哦</pc_tts></pc_reply>',
                ),
                ["先回一下A", "再回一下B", "待会儿再跟你聊哦"],
                ["待会儿再跟你聊哦"],
            ),
            (
                "revisit-s1-rule",
                "ja",
                "translation",
                False,
                (
                    '<pc_reply slot="S1">先回一下A吧。</pc_reply>'
                    '<pc_reply slot="S2">再回一下B吧。</pc_reply>'
                    '<pc_reply slot="S1"><pc_tts>またあとで話そうね</pc_tts>待会儿再聊哦。</pc_reply>',
                ),
                ["先回一下A吧。", "再回一下B吧。", "待会儿再聊哦。"],
                ["またあとで話そうね"],
            ),
            (
                "revisit-s1-trailing-empty-s2",
                "ja",
                "translation",
                True,
                (
                    '<pc_reply slot="S1">先回一下A</pc_reply>'
                    '<pc_reply slot="S2">再回一下B</pc_reply>'
                    '<pc_reply slot="S1"><pc_tts>じゃあまたあとで話そうね</pc_tts>那待会儿再聊哦</pc_reply>'
                    '<pc_reply slot="S2">   </pc_reply>',
                ),
                ["先回一下A", "再回一下B", "那待会儿再聊哦"],
                ["じゃあまたあとで話そうね"],
            ),
        ):
            with self.subTest(case=case_label):
                dispatched_rev: list = []
                plains, ren, recs = await _run_case(
                    label=case_label,
                    language=lang,
                    foreign_text_mode=ftm,
                    seg_mode="last",
                    llm_controlled=llm,
                    channel="group",
                    multitarget=mt,
                    capture_dispatch=dispatched_rev,
                    chunks=chunks,
                )
                self.assertEqual(plains, exp_plains)
                self.assertEqual(ren, exp_ren)
                self.assertEqual(len(recs), 1)
                self.assertEqual(dispatched_rev[0].get("quote_msg_id"), "q1")

        # Same-slot consecutive blocks respect block sequence in both last & first modes.
        plains, ren, recs = await _run_case(
            label="same-slot-bare-then-plain-last",
            seg_mode="last",
            channel="group",
            multitarget=mt,
            chunks=(
                '<pc_reply slot="S1"><pc_tts>一番目だよ、聞いてる？</pc_tts></pc_reply>'
                '<pc_reply slot="S1">回到第一句</pc_reply>',
            ),
        )
        self.assertEqual(plains, ["回到第一句"])
        self.assertEqual(ren, [])
        self.assertEqual(recs, [])

        plains, ren, recs = await _run_case(
            label="same-slot-plain-then-bare-first",
            seg_mode="first",
            channel="group",
            multitarget=mt,
            chunks=(
                '<pc_reply slot="S1">第一句</pc_reply>'
                '<pc_reply slot="S1"><pc_tts>二番目だよ、聞いてる？</pc_tts></pc_reply>',
            ),
        )
        self.assertEqual(plains, ["第一句"])
        self.assertEqual(ren, [])
        self.assertEqual(recs, [])

        # 7) Multi-span final bubble with 2+ trailing bare spans preserves intermediate bare spans too!
        plains, ren, recs = await _run_case(
            label="mt-last-trans-plus-2bare",
            seg_mode="last",
            channel="group",
            multitarget=mt,
            chunks=(
                '<pc_reply slot="S1">好的A</pc_reply>'
                '<pc_reply slot="S2"><pc_tts>おはよう</pc_tts>早上好'
                '<pc_tts>げんき？</pc_tts><pc_tts>またね</pc_tts></pc_reply>',
            ),
        )
        self.assertEqual(plains, ["好的A", "早上好"])
        self.assertEqual(ren, ["おはよう\nげんき？\nまたね"])
        self.assertEqual(len(recs), 1)

        # 8) Fenced code inside <pc_tts> MUST be suppressed even when reply_text=="" or reply_text==speech_text!
        code_inside = "先看下这个：\n```python\nprint(1)\n```"
        gate_empty_vis = evaluate_voice_delivery_gate(
            user_text="帮我看看",
            reply_text="",
            speech_text=code_inside,
            authored_spans=True,
            policy=VoiceReplyPolicy(trigger_mode="always", generation_mode="model_tag"),
        )
        self.assertFalse(gate_empty_vis.allow)
        self.assertEqual(gate_empty_vis.reason, "code_block")

        gate_same_vis = evaluate_voice_delivery_gate(
            user_text="帮我看看",
            reply_text=code_inside,
            speech_text=code_inside,
            authored_spans=True,
            policy=VoiceReplyPolicy(trigger_mode="always", generation_mode="model_tag"),
        )
        self.assertFalse(gate_same_vis.allow)
        self.assertEqual(gate_same_vis.reason, "code_block")

        # Controls: prose inside <pc_tts> + code outside in reply_text, code in user_text, and legacy speech_text="".
        gate_outside_ok = evaluate_voice_delivery_gate(
            user_text="帮我看看",
            reply_text="```python\nprint(1)\n```\n看这里就好",
            speech_text="看这里就好",
            authored_spans=True,
            policy=VoiceReplyPolicy(trigger_mode="always", generation_mode="model_tag"),
        )
        self.assertTrue(gate_outside_ok.allow)
        self.assertEqual(gate_outside_ok.reason, "authored_prose_with_code_example")

        gate_user_code_ok = evaluate_voice_delivery_gate(
            user_text="```python\nprint(1)\n```",
            reply_text="这个写得挺清楚的",
            speech_text="这个写得挺清楚的",
            authored_spans=True,
            policy=VoiceReplyPolicy(trigger_mode="always", generation_mode="model_tag"),
        )
        self.assertTrue(gate_user_code_ok.allow)

        gate_legacy_empty_speech = evaluate_voice_delivery_gate(
            user_text="帮我看看",
            reply_text=code_inside,
            speech_text="",
            authored_spans=True,
            policy=VoiceReplyPolicy(trigger_mode="always", generation_mode="model_tag"),
        )
        self.assertTrue(gate_legacy_empty_speech.allow)

        for seg_mode in ("whole", "each", "first", "last"):
            with self.subTest(case=f"code-inside-ja-bare-{seg_mode}"):
                _, ren_jb, recs_jb = await _run_case(
                    label=f"code-ja-bare-{seg_mode}",
                    language="ja",
                    foreign_text_mode="translation",
                    seg_mode=seg_mode,
                    chunks=("<pc_tts>これを見てね：\n```python\nprint(1)\n```</pc_tts>",),
                )
                self.assertEqual(ren_jb, [])
                self.assertEqual(recs_jb, [])
            with self.subTest(case=f"code-inside-zh-orig-{seg_mode}"):
                _, ren_zo, recs_zo = await _run_case(
                    label=f"code-zh-orig-{seg_mode}",
                    language="zh",
                    foreign_text_mode="original",
                    seg_mode=seg_mode,
                    chunks=(f"<pc_tts>{code_inside}</pc_tts>",),
                )
                self.assertEqual(ren_zo, [])
                self.assertEqual(recs_zo, [])

        # 9) Inline-published bubbles preserve trailing suppressed bare foreign spans in last/first/each!
        for case_label, seg_mode, llm, ch, bundle, chunks, exp_plains, exp_ren, exp_recs in (
            (
                "inline-priv-last-1b",
                "last",
                True,
                "private",
                None,
                ("<pc_tts>おはよう</pc_tts>早上好<pc_tts>げんき？</pc_tts>",),
                ["早上好"],
                ["おはよう\nげんき？"],
                1,
            ),
            (
                "inline-priv-last-2b",
                "last",
                True,
                "private",
                None,
                (f"前面的普通文字{LLM_SEGMENT_MARKER}<pc_tts>おはよう</pc_tts>早上好<pc_tts>げんき？</pc_tts>",),
                ["前面的普通文字", "早上好"],
                ["おはよう\nげんき？"],
                1,
            ),
            (
                "inline-rule-last-2b",
                "last",
                False,
                "private",
                None,
                ("前面的普通文字说完了。", "<pc_tts>おはよう</pc_tts>早上好呀今天。<pc_tts>げんき？</pc_tts>"),
                ["前面的普通文字说完了。", "早上好呀今天。"],
                ["おはよう\nげんき？"],
                1,
            ),
            (
                "inline-priv-first",
                "first",
                True,
                "private",
                None,
                (f"<pc_tts>おはよう</pc_tts>早上好<pc_tts>げんき？</pc_tts>{LLM_SEGMENT_MARKER}后面的普通文字",),
                ["早上好", "后面的普通文字"],
                ["おはよう\nげんき？"],
                1,
            ),
            (
                "inline-mt-s1-first",
                "first",
                True,
                "group",
                mt,
                (
                    '<pc_reply slot="S1"><pc_tts>おはよう</pc_tts>早上好<pc_tts>げんき？</pc_tts></pc_reply>'
                    '<pc_reply slot="S2">好的B</pc_reply>',
                ),
                ["早上好", "好的B"],
                ["おはよう\nげんき？"],
                1,
            ),
            (
                "inline-priv-each-unified",
                "each",
                True,
                "private",
                None,
                ("<pc_tts>おはよう</pc_tts>早上好<pc_tts>げんき？</pc_tts>",),
                ["早上好"],
                ["おはよう\nげんき？"],
                1,
            ),
            # Negative guards: never steal next bubble's paired/post-marker/next-block spans!
            (
                "inline-neg-paired-next-bubble",
                "first",
                False,
                "private",
                None,
                ("<pc_tts>おはよう</pc_tts>早上好呀今天。<pc_tts>げんき？</pc_tts>你今天还好吗。",),
                ["早上好呀今天。", "你今天还好吗。"],
                ["おはよう"],
                1,
            ),
            (
                "inline-neg-post-marker",
                "first",
                True,
                "private",
                None,
                (f"<pc_tts>おはよう</pc_tts>早上好{LLM_SEGMENT_MARKER}<pc_tts>げんき？</pc_tts>",),
                ["早上好"],
                ["おはよう"],
                1,
            ),
            (
                "inline-neg-rule-next-url",
                "first",
                False,
                "private",
                None,
                ("<pc_tts>おはよう</pc_tts>早上好呀今天。<pc_tts>げんき？</pc_tts>https://example.com",),
                ["早上好呀今天。", "https://example.com"],
                ["おはよう"],
                1,
            ),
            (
                "inline-neg-sameslot-next-block",
                "first",
                True,
                "group",
                mt,
                (
                    '<pc_reply slot="S1"><pc_tts>おはよう</pc_tts>早上好</pc_reply>'
                    '<pc_reply slot="S1"><pc_tts>げんき？</pc_tts></pc_reply>',
                ),
                ["早上好"],
                ["おはよう"],
                1,
            ),
        ):
            with self.subTest(case=case_label):
                plains, ren, recs = await _run_case(
                    label=case_label,
                    seg_mode=seg_mode,
                    llm_controlled=llm,
                    channel=ch,
                    multitarget=bundle,
                    chunks=chunks,
                )
                self.assertEqual(plains, exp_plains)
                self.assertEqual(ren, exp_ren)
                self.assertEqual(len(recs), exp_recs)

        # 10) segment_mode="first" and voice-only (not sent_any_text) group same-bubble/same-slot bare spans!
        for case_label, seg_mode, ch, bundle, msc, chunks, exp_plains, exp_ren in (
            (
                "first-priv-2bare-before-sep",
                "first",
                "private",
                None,
                4,
                (f"<pc_tts>おはよう</pc_tts><pc_tts>げんき？</pc_tts>{LLM_SEGMENT_MARKER}后面的普通文字",),
                ["后面的普通文字"],
                ["おはよう\nげんき？"],
            ),
            (
                "first-mt-s1-2bare-s2-plain",
                "first",
                "group",
                mt,
                4,
                (
                    '<pc_reply slot="S1"><pc_tts>おはよう</pc_tts><pc_tts>げんき？</pc_tts></pc_reply>'
                    '<pc_reply slot="S2">好的B</pc_reply>',
                ),
                ["好的B"],
                ["おはよう\nげんき？"],
            ),
            (
                "bare-only-first-2spans",
                "first",
                "private",
                None,
                4,
                ("<pc_tts>おはよう</pc_tts><pc_tts>げんき？</pc_tts>",),
                [],
                ["おはよう\nげんき？"],
            ),
            (
                "bare-only-last-2spans-min-chars",
                "last",
                "private",
                None,
                4,
                ("<pc_tts>おはよう</pc_tts><pc_tts>げんき？</pc_tts>",),
                [],
                ["おはよう\nげんき？"],
            ),
            (
                "bare-only-mt-first-2spans",
                "first",
                "group",
                mt,
                4,
                (
                    '<pc_reply slot="S1"><pc_tts>おはよう</pc_tts><pc_tts>げんき？</pc_tts></pc_reply>'
                    '<pc_reply slot="S2"><pc_tts>またね</pc_tts><pc_tts>バイバイ</pc_tts></pc_reply>',
                ),
                [],
                ["おはよう\nげんき？"],
            ),
            (
                "bare-only-mt-last-2spans",
                "last",
                "group",
                mt,
                4,
                (
                    '<pc_reply slot="S1"><pc_tts>おはよう</pc_tts><pc_tts>げんき？</pc_tts></pc_reply>'
                    '<pc_reply slot="S2"><pc_tts>またね</pc_tts><pc_tts>バイバイ</pc_tts></pc_reply>',
                ),
                [],
                ["またね\nバイバイ"],
            ),
            (
                "bare-only-sep-first-ctrl",
                "first",
                "private",
                None,
                0,
                (f"<pc_tts>おはよう</pc_tts>{LLM_SEGMENT_MARKER}<pc_tts>げんき？</pc_tts>",),
                [],
                ["おはよう"],
            ),
            (
                "bare-only-sep-last-ctrl",
                "last",
                "private",
                None,
                0,
                (f"<pc_tts>おはよう</pc_tts>{LLM_SEGMENT_MARKER}<pc_tts>げんき？</pc_tts>",),
                [],
                ["げんき？"],
            ),
        ):
            with self.subTest(case=case_label):
                plains, ren, recs = await _run_case(
                    label=case_label,
                    seg_mode=seg_mode,
                    channel=ch,
                    multitarget=bundle,
                    min_speech_chars=msc,
                    chunks=chunks,
                )
                self.assertEqual(plains, exp_plains)
                self.assertEqual(ren, exp_ren)
                self.assertEqual(len(recs), 1)

        # 11) Default strip_trailing_bubble_comma=True preserves trailing suppressed bare spans across all 4 modes!
        for case_label, seg_mode, llm, msc, chunks, exp_plains, exp_ren in (
            (
                "comma-first",
                "first",
                True,
                4,
                (f"<pc_tts>おはよう、元気？</pc_tts>早上好，<pc_tts>またあとで話そうね</pc_tts>{LLM_SEGMENT_MARKER}后面一句",),
                ["早上好", "后面一句"],
                ["おはよう、元気？\nまたあとで話そうね"],
            ),
            (
                "comma-last",
                "last",
                True,
                4,
                (f"前面一句{LLM_SEGMENT_MARKER}<pc_tts>おはよう、元気？</pc_tts>早上好，<pc_tts>またあとで話そうね</pc_tts>",),
                ["前面一句", "早上好"],
                ["おはよう、元気？\nまたあとで話そうね"],
            ),
            (
                "comma-each-short-second",
                "each",
                True,
                4,
                ("<pc_tts>おはよう、元気？</pc_tts>早上好，<pc_tts>げんき？</pc_tts>",),
                ["早上好"],
                ["おはよう、元気？\nげんき？"],
            ),
            (
                "comma-whole",
                "whole",
                True,
                4,
                ("<pc_tts>おはよう、元気？</pc_tts>早上好，<pc_tts>またあとで話そうね</pc_tts>",),
                ["早上好"],
                ["おはよう、元気？\nまたあとで話そうね"],
            ),
            (
                "semicolon-rule-last",
                "last",
                False,
                4,
                ("<pc_tts>おはよう、元気？</pc_tts>早上好；<pc_tts>またあとで話そうね</pc_tts>",),
                ["早上好"],
                ["おはよう、元気？\nまたあとで話そうね"],
            ),
        ):
            with self.subTest(case=case_label):
                plains, ren, recs = await _run_case(
                    label=case_label,
                    seg_mode=seg_mode,
                    llm_controlled=llm,
                    min_speech_chars=msc,
                    chunks=chunks,
                )
                self.assertEqual(plains, exp_plains)
                self.assertEqual(ren, exp_ren)
                self.assertEqual(len(recs), 1)

        # 12) Forged/untagged/cross-alias zero-width <pc_tts> before live S2 NEVER hijacks onto S2/q2!
        for case_label, payload in (
            (
                "forged-s99",
                '<pc_reply slot="S99"><pc_tts lang="ja">秘密の言葉だよ、内緒ね</pc_tts></pc_reply>'
                '<pc_reply slot="S2">好的B收到</pc_reply>',
            ),
            (
                "untagged-before-s2",
                '<pc_tts lang="ja">独り言だよ、聞いてる？</pc_tts>'
                '<pc_reply slot="S2">好的B收到</pc_reply>',
            ),
            (
                "cross-alias-m3",
                '<pc_reply quote="[m3]"><pc_tts lang="ja">Cさんおはよう、元気？</pc_tts></pc_reply>'
                '<pc_reply slot="S2">好的B收到</pc_reply>',
            ),
        ):
            for seg_mode in ("each", "whole"):
                with self.subTest(case=f"{case_label}-{seg_mode}"):
                    plains, ren, recs = await _run_case(
                        label=f"nohijack-{case_label}-{seg_mode}",
                        seg_mode=seg_mode,
                        channel="group",
                        multitarget=mt,
                        chunks=(payload,),
                    )
                    self.assertEqual(plains, ["好的B收到"])
                    self.assertEqual(ren, [])
                    self.assertEqual(recs, [])

        # 13) Revisited bare voice-only multi-target turn (S1 -> S2 -> S1) preserves chronological block order!
        plains, ren, recs = await _run_case(
            label="revisit-bare-chronological-whole",
            seg_mode="whole",
            channel="group",
            multitarget=mt,
            chunks=(
                '<pc_reply slot="S1"><pc_tts>一番目だよ</pc_tts></pc_reply>'
                '<pc_reply slot="S2"><pc_tts>二番目だよ</pc_tts></pc_reply>'
                '<pc_reply slot="S1"><pc_tts>三番目だよ</pc_tts></pc_reply>',
            ),
        )
        self.assertEqual(plains, [])
        self.assertEqual(ren, ["一番目だよ\n二番目だよ\n三番目だよ"])
        self.assertEqual(len(recs), 1)


class KeepRecentReasoningTurnsTests(unittest.TestCase):
    @staticmethod
    def _sample_history() -> list[dict]:
        return [
            {"role": "user", "content": "第一句"},
            {
                "role": "assistant",
                "content": [
                    {"type": "think", "think": "第一轮思考"},
                    {"type": "text", "text": "第一轮回复"},
                ],
            },
            {"role": "user", "content": "第二句"},
            {
                "role": "assistant",
                "content": [
                    {"type": "think", "think": "第二轮工具前思考"},
                ],
                "tool_calls": [{"id": "call-1", "type": "function", "function": {"name": "lookup", "arguments": "{}"}}],
            },
            {"role": "tool", "tool_call_id": "call-1", "content": "ok"},
            {
                "role": "assistant",
                "content": [
                    {"type": "think", "think": "第二轮收尾思考"},
                    {"type": "text", "text": "第二轮回复"},
                ],
            },
            {"role": "user", "content": "第三句"},
            {
                "role": "assistant",
                "content": [
                    {"type": "think", "think": "第三轮思考"},
                    {"type": "text", "text": "第三轮回复"},
                ],
            },
            {"role": "user", "content": "当前新问题"},
        ]

    @staticmethod
    def _event():
        extras = {CORE_REPLY_CONTEXT_EXTRA: {"prepared": {"channel": "private"}}}
        return NS(get_extra=lambda k, d=None: extras.get(k, d))

    @staticmethod
    def _think_texts(messages: list[dict]) -> list[str]:
        found = []
        for msg in messages:
            content = msg.get("content")
            if isinstance(content, list):
                for part in content:
                    if isinstance(part, dict) and part.get("type") == "think":
                        found.append(part["think"])
        return found

    def test_parse_keep_recent_reasoning_turns_bounds_and_defaults(self):
        self.assertEqual(parse_keep_recent_reasoning_turns(0), 0)
        self.assertEqual(parse_keep_recent_reasoning_turns(3), 3)
        self.assertEqual(parse_keep_recent_reasoning_turns(-5), 0)
        self.assertEqual(parse_keep_recent_reasoning_turns(99), MAX_KEEP_RECENT_REASONING_TURNS)
        self.assertEqual(parse_keep_recent_reasoning_turns(True), 0)
        self.assertEqual(parse_keep_recent_reasoning_turns("2"), 0)
        self.assertEqual(parse_keep_recent_reasoning_turns(None), 0)

    def test_wire_projection_and_history_guard_respect_keep_recent_reasoning_turns(self):
        event = self._event()
        req = NS(prompt="当前新问题")

        # Default keep=0: 100% identical to trimming all 3 completed turns (4 assistant messages).
        projected0, stats0 = project_wire_messages(
            self._sample_history(), event=event, req=req, trim_historical_reasoning=True,
        )
        self.assertEqual(stats0.reasoning_trimmed, 4)
        self.assertEqual(self._think_texts(projected0), [])

        # keep=1: preserves Turn 3 reasoning, trims Turns 1 and 2 (3 assistant messages).
        projected1, stats1 = project_wire_messages(
            self._sample_history(),
            event=event,
            req=req,
            trim_historical_reasoning=True,
            keep_recent_reasoning_turns=1,
        )
        self.assertEqual(stats1.reasoning_trimmed, 3)
        self.assertEqual(self._think_texts(projected1), ["第三轮思考"])

        # keep=2: preserves Turn 2 (both tool-step & final thoughts intact!) and Turn 3; trims Turn 1.
        projected2, stats2 = project_wire_messages(
            self._sample_history(),
            event=event,
            req=req,
            trim_historical_reasoning=True,
            keep_recent_reasoning_turns=2,
        )
        self.assertEqual(stats2.reasoning_trimmed, 1)
        self.assertEqual(
            self._think_texts(projected2),
            ["第二轮工具前思考", "第二轮收尾思考", "第三轮思考"],
        )

        # Fallback repair_run_context_history and repair_request_history match wire projection semantics.
        run_ctx = NS(messages=self._sample_history())
        repair_run_context_history(
            event,
            run_ctx,
            trim_historical_reasoning=True,
            keep_recent_reasoning_turns=2,
        )
        self.assertEqual(
            self._think_texts(run_ctx.messages),
            ["第二轮工具前思考", "第二轮收尾思考", "第三轮思考"],
        )

        req_ctx = NS(prompt="当前新问题", contexts=self._sample_history(), func_tool=None)
        repair_request_history(
            event,
            req_ctx,
            trim_historical_reasoning=True,
            keep_recent_reasoning_turns=1,
        )
        self.assertEqual(self._think_texts(req_ctx.contexts), ["第三轮思考"])

    def test_keep_recent_reasoning_turns_skips_turn_continuation_user_messages(self):
        history = [
            {"role": "user", "content": "第一句"},
            {
                "role": "assistant",
                "content": [
                    {"type": "think", "think": "T1"},
                    {"type": "text", "text": "回复1"},
                ],
            },
            {"role": "user", "content": "第二句"},
            {
                "role": "assistant",
                "content": [{"type": "think", "think": "T2-step1"}],
                "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "lookup", "arguments": "{}"}}],
            },
            {"role": "tool", "tool_call_id": "c1", "content": "ok"},
            {"role": "user", "content": "[工具图片补充说明]", "_turn_continuation": True},
            {
                "role": "assistant",
                "content": [
                    {"type": "think", "think": "T2-step2"},
                    {"type": "text", "text": "回复2"},
                ],
            },
            {"role": "user", "content": "当前问题"},
        ]
        event = self._event()
        req = NS(prompt="当前问题")

        projected, stats = project_wire_messages(
            history,
            event=event,
            req=req,
            trim_historical_reasoning=True,
            keep_recent_reasoning_turns=1,
        )
        self.assertEqual(stats.reasoning_trimmed, 1)
        self.assertEqual(self._think_texts(projected), ["T2-step1", "T2-step2"])

        run_ctx = NS(messages=list(history))
        repair_run_context_history(
            event,
            run_ctx,
            trim_historical_reasoning=True,
            keep_recent_reasoning_turns=1,
        )
        self.assertEqual(self._think_texts(run_ctx.messages), ["T2-step1", "T2-step2"])

    def test_host_options_api_reads_and_validates_keep_recent_reasoning_turns(self):
        self.assertIn("keep_recent_reasoning_turns", MODEL_RUNTIME_SPECS)
        section, key, kind, low, high, default = MODEL_RUNTIME_SPECS["keep_recent_reasoning_turns"]
        self.assertIsNone(section)
        self.assertEqual((key, kind, low, high, default), ("keep_recent_reasoning_turns", "int", 0, 20, 0))
        self.assertEqual(_model_runtime_view({})["keep_recent_reasoning_turns"], 0)
        self.assertEqual(_model_runtime_view({"keep_recent_reasoning_turns": 4})["keep_recent_reasoning_turns"], 4)
        self.assertTrue(_laya_runtime_value_ok(kind, 0, low, high))
        self.assertTrue(_laya_runtime_value_ok(kind, 20, low, high))
        self.assertFalse(_laya_runtime_value_ok(kind, -1, low, high))
        self.assertFalse(_laya_runtime_value_ok(kind, 25, low, high))
        self.assertFalse(_laya_runtime_value_ok(kind, True, low, high))


if __name__ == "__main__":
    unittest.main()
