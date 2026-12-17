"""Regression suite for KV-Cache stability, AstrBot 4.30+ host compatibility,
streaming Markdown holdback, recall attachment preservation, and shutdown isolation.
"""

from __future__ import annotations

import ast
import asyncio
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
import types
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from sqlalchemy import event as sa_event
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from tests import test_astrbot_staging_host as _sdk  # noqa: F401 - ensures astrbot host path
from astrbot_host import astrbot_compat, native as native_host
from astrbot_host.astrbot_compat import (
    SessionOverridesCompat,
    active_host_runners,
    default_chat_provider_id,
    fallback_chat_provider_ids,
    find_active_runners_for_event,
    is_local_agent_runtime,
    provider_supports_modality,
)
from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA, _invoke_event_runner_abort
from astrbot_host.core_reply_context import (
    build_core_reply_prompt,
    invalidate_daily_pin_cache,
)
from astrbot_host.core_reply_extra_slimmer import DailyPinnedHoistCache
from astrbot_host.core_reply_telemetry import _request_signature
from astrbot_host.core_reply_tools import native_tool_name
from astrbot_host.host_token_usage import read_astrbot_token_usage
from astrbot_host.pricing_inventory import read_provider_stat_runtime_models
from astrbot_host.private_reply_followup import PrivateReplyFollowUps
from astrbot_host.service_balance_provider import balance_provider_choices, provider_balance_settings
from astrbot_host.stale_model_service import scan_stale_providers
from astrbot_host.video.core_understanding import select_native_video_routes
from companion_v2.conversation.foreground import ContextContribution, ContributionState
from companion_v2.conversation.markdown_stream_state import (
    LINK_INVALID,
    LINK_OPEN,
    find_link_close,
    has_unclosed_inline_or_table,
    scan_markdown_state,
)
from companion_v2.conversation.segmentation import SegmentationPolicy
from companion_v2.conversation.stream_segments import TextSegmentStream
from companion_v2.execution.models import TaskError, stamp
from companion_v2.foundation.refs import ScopeKind


REPO_ROOT = Path(__file__).resolve().parents[1]


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _stub_messages(**overrides):
    defaults = {
        "role_profile_context": None,
        "acquaintance": NS(card_contribution=lambda *_a, **_kw: None),
        "knowledge": None,
        "proactive_inspirations": None,
        "relationship_profile_context": None,
        "memory_context": None,
        "relationship_context": None,
        "life_context": None,
        "role_growth_context": None,
        "role_self_review_context": None,
        "open_items_context": None,
        "role_state_context": None,
        "expression_style_context": None,
        "group_context": NS(authorize=lambda *_a: None),
        "group_network": NS(contribution=lambda *_a, **_kw: None),
        "group_memory": NS(context=NS(capture=lambda *_a: {}, contributions=lambda *_a: ())),
    }
    defaults.update(overrides)
    return NS(**defaults)


def _private_context(key: str = "priv:u-100", role: str = "role-alpha"):
    return NS(
        scope=NS(kind=ScopeKind.PRIVATE, installation_id="inst-1", platform="qq-main", key=key),
        key=key,
        actor=NS(principal="user-100"),
        role_binding=NS(role=role),
    )


class DailyPinnedHoistCacheKVCacheTests(unittest.TestCase):
    """Microsecond context_at must never invalidate the daily-pinned system_prompt."""

    def _make_owners(self, *, growth_title: list[str], review_note: list[str], allow_growth: list[bool]):
        growth_calls = []
        review_calls = []

        class _GrowthOwner:
            def capture(self, ctx, at, **_kw):
                if not allow_growth[0]:
                    raise TaskError("growth_permission_denied", "read permission revoked")
                return {"captured_at": stamp(at), "title": growth_title[0]}

            def contributions(self, snap, ctx, at):
                growth_calls.append(snap["captured_at"])
                info = json.dumps(
                    {"context_at": snap["captured_at"], "selection_partial": False},
                    ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                )
                item = json.dumps(
                    {"basis": "confirmed_subjective_role_growth", "title": snap["title"], "state": "active"},
                    ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                )
                return (
                    ContextContribution("role-growth-context", "role.growth", "role_growth_context",
                                        ContributionState.READY, info),
                    ContextContribution("growth:g1", "role.growth", "role_growth_skill",
                                        ContributionState.READY, item),
                )

        class _ReviewOwner:
            def capture(self, ctx, at, **_kw):
                if not review_note[0]:
                    return {"captured_at": stamp(at), "note": ""}
                return {"captured_at": stamp(at), "note": review_note[0]}

            def contributions(self, snap, ctx, at):
                if not snap["note"]:
                    return ()
                review_calls.append(snap["captured_at"])
                info = json.dumps(
                    {"context_at": snap["captured_at"], "selection_partial": False},
                    ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                )
                item = json.dumps(
                    {"basis": "accepted_self_review_guidance", "next_action": snap["note"]},
                    ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                )
                return (
                    ContextContribution("self-review-context", "role.self_review", "self_review_context",
                                        ContributionState.READY, info),
                    ContextContribution("self-review:r1", "role.self_review", "self_review_guidance",
                                        ContributionState.READY, item),
                )

        return _GrowthOwner(), _ReviewOwner(), growth_calls, review_calls

    def _app(self, growth_owner, review_owner):
        return NS(
            runtime=None,
            background_history=None,
            messages=_stub_messages(
                role_growth_context=growth_owner,
                role_self_review_context=review_owner,
            ),
            perception_settings=NS(capture=lambda *_a: {"settings": {
                "guidance": "",
                "calendar_enabled": False,
                "current_time_enabled": False,
                "calendar_timezone": "Asia/Shanghai",
                "platform_enabled": False,
                "model_route_enabled": False,
                "configured_modalities_enabled": False,
            }}),
            router=NS(profiles={}),
        )

    def test_consecutive_same_day_microsecond_turns_keep_system_prompt_sha256_identical(self):
        growth_title = ["练钢琴视奏"]
        review_note = ["多倾听少说教"]
        allow_growth = [True]
        growth_owner, review_owner, _, _ = self._make_owners(
            growth_title=growth_title, review_note=review_note, allow_growth=allow_growth,
        )
        app = self._app(growth_owner, review_owner)
        ctx = _private_context()

        t1 = datetime(2026, 12, 6, 4, 45, 10, 123456, tzinfo=timezone.utc)
        t2 = datetime(2026, 12, 6, 4, 45, 12, 987654, tzinfo=timezone.utc)
        p1 = build_core_reply_prompt(app, ctx, NS(text="你好呀", event_id="e1"), at=t1)
        p2 = build_core_reply_prompt(app, ctx, NS(text="今天在干嘛", event_id="e2"), at=t2)

        self.assertEqual(p1.stable_instruction, p2.stable_instruction)
        self.assertEqual(_sha256(p1.stable_instruction), _sha256(p2.stable_instruction))
        self.assertNotIn("context_at", p1.stable_instruction)
        self.assertNotIn("captured_at", p1.stable_instruction)
        self.assertNotIn("123456", p1.stable_instruction)
        self.assertIn("练钢琴视奏", p1.stable_instruction)
        self.assertIn("多倾听少说教", p1.stable_instruction)

        cache: DailyPinnedHoistCache = app._daily_pin_cache
        # Exactly 2 slots: (ctx.key, 'private', '2026-12-06', 'growth') and 'self_review'.
        self.assertEqual(len(cache._entries), 2)
        self.assertIn((ctx.key, "private", "2026-12-06", "growth"), cache._entries)
        self.assertIn((ctx.key, "private", "2026-12-06", "self_review"), cache._entries)

        # Explicit invalidation (e.g. manual adoption/edit) refreshes immediately.
        review_note[0] = "先共情再提问"
        p3_still_pinned = build_core_reply_prompt(app, ctx, NS(text="第三轮", event_id="e3"), at=t2 + timedelta(seconds=5))
        self.assertEqual(_sha256(p3_still_pinned.stable_instruction), _sha256(p1.stable_instruction))

        removed = invalidate_daily_pin_cache(app, context_key=ctx.key, section="self_review")
        self.assertEqual(removed, 1)
        p4_refreshed = build_core_reply_prompt(app, ctx, NS(text="第四轮", event_id="e4"), at=t2 + timedelta(seconds=10))
        self.assertIn("先共情再提问", p4_refreshed.stable_instruction)
        self.assertIn("练钢琴视奏", p4_refreshed.stable_instruction)

        # Revoking read permission or emptying material immediately evicts stale cache.
        allow_growth[0] = False
        review_note[0] = ""
        p5_revoked = build_core_reply_prompt(app, ctx, NS(text="第五轮", event_id="e5"), at=t2 + timedelta(seconds=15))
        self.assertNotIn("练钢琴视奏", p5_revoked.stable_instruction)
        self.assertNotIn("先共情再提问", p5_revoked.stable_instruction)
        self.assertEqual(len(cache._entries), 0)

    def test_separate_private_windows_sharing_role_never_share_pin_slot(self):
        ctx_a = _private_context(key="priv:window-a", role="shared-role")
        ctx_b = _private_context(key="priv:window-b", role="shared-role")

        class _WindowScopedOwner:
            def capture(self, ctx, at, **_kw):
                return {"captured_at": stamp(at), "who": ctx.key}

            def contributions(self, snap, ctx, at):
                return (
                    ContextContribution(
                        "role-growth-context", "role.growth", "role_growth_context",
                        ContributionState.READY, json.dumps({"context_at": snap["captured_at"]}),
                    ),
                    ContextContribution(
                        "growth:w", "role.growth", "role_growth_skill",
                        ContributionState.READY, json.dumps({"window": snap["who"]}),
                    ),
                )

        app = self._app(_WindowScopedOwner(), None)
        at = datetime(2026, 12, 6, 5, 0, 0, 111111, tzinfo=timezone.utc)
        pa = build_core_reply_prompt(app, ctx_a, NS(text="a", event_id="ea"), at=at)
        pb = build_core_reply_prompt(app, ctx_b, NS(text="b", event_id="eb"), at=at)
        self.assertIn("priv:window-a", pa.stable_instruction)
        self.assertNotIn("priv:window-b", pa.stable_instruction)
        self.assertIn("priv:window-b", pb.stable_instruction)
        self.assertNotIn("priv:window-a", pb.stable_instruction)


class SessionOverridesCompatDualVersionTests(unittest.IsolatedAsyncioTestCase):
    """SessionOverridesCompat works bidirectionally on both AstrBot 4.29.x and 4.30+."""

    def _make_fake_sp(self):
        store: dict[tuple[str, str, str], object] = {}

        async def get_async(scope, scope_id, key, default=None):
            return deepcopy(store.get((scope, scope_id, key), default))

        async def put_async(scope, scope_id, key, value):
            store[(scope, scope_id, key)] = deepcopy(value)

        async def remove_async(scope, scope_id, key):
            store.pop((scope, scope_id, key), None)

        async def range_get_async(scope, scope_id=None, key=None):
            rows = []
            for (sc, sid, k), val in store.items():
                if sc == scope and (scope_id is None or sid == scope_id) and (key is None or k == key):
                    rows.append(NS(scope_id=sid, value={"val": deepcopy(val)}))
            return rows

        return store, NS(
            get_async=get_async,
            put_async=put_async,
            remove_async=remove_async,
            range_get_async=range_get_async,
        )

    async def test_430_config_binding_bidirectional_llm_tts_session_and_persona(self):
        umo = "qq-main:FriendMessage:200"
        store, fake_sp = self._make_fake_sp()
        ctx = NS(
            get_config=lambda umo=None: {
                "agent": {"runtime": "astrbot"},
                "platform_settings": {"id_blacklist": ["qq-main:GroupMessage:999"]},
                "provider_tts_settings": {"enable": True},
            }
        )

        # Write all 4 switches via compat layer on 4.30+
        written = await SessionOverridesCompat.write(
            umo,
            {"llm_enabled": False, "tts_enabled": False, "session_enabled": False, "persona_id": "warm"},
            context=ctx,
            sp_client=fake_sp,
            host_version="4.30.3",
        )
        self.assertEqual(written, {
            "llm_enabled": False,
            "tts_enabled": False,
            "session_enabled": False,
            "persona_id": "warm",
        })
        # Verify exact AstrBot 4.30 config_binding structure persisted in sp
        raw_binding = store[("umo", umo, SessionOverridesCompat.binding_key())]
        self.assertEqual(raw_binding["overrides"]["provider_settings.enable"], False)
        self.assertEqual(raw_binding["overrides"]["provider_tts_settings.enable"], False)
        self.assertEqual(raw_binding["overrides"]["agent.config.persona.persona_id"], "warm")
        self.assertIn(umo, raw_binding["overrides"]["platform_settings.id_blacklist"])
        self.assertIn("qq-main:GroupMessage:999", raw_binding["overrides"]["platform_settings.id_blacklist"])

        # Read back via compat & warm_all & is_tts_enabled
        read_back = await SessionOverridesCompat.read(umo, sp_client=fake_sp, host_version="4.30.3")
        self.assertEqual(read_back, written)
        warmed = await SessionOverridesCompat.warm_all(sp_client=fake_sp, host_version="4.30.3")
        self.assertEqual(warmed, [(umo, written)])
        self.assertFalse(await SessionOverridesCompat.is_tts_enabled(
            umo, context=ctx, sp_client=fake_sp, host_version="4.30.3",
        ))

        # Native host command mutates overrides directly (simulating /persona + /llm) -> plugin reads immediately
        raw_binding["overrides"]["agent.config.persona.persona_id"] = "calm"
        raw_binding["overrides"]["provider_settings.enable"] = True
        native_read = await SessionOverridesCompat.read(umo, sp_client=fake_sp, host_version="4.30.3")
        self.assertEqual(native_read["persona_id"], "calm")
        self.assertTrue(native_read["llm_enabled"])

        # Re-enable session & TTS and clear persona -> removes umo from blacklist & restores inheritance
        restored = await SessionOverridesCompat.write(
            umo,
            {"llm_enabled": True, "tts_enabled": True, "session_enabled": True, "persona_id": ""},
            context=ctx,
            sp_client=fake_sp,
            host_version="4.30.3",
        )
        self.assertNotIn("persona_id", restored)
        self.assertTrue(restored["llm_enabled"])
        self.assertTrue(restored["tts_enabled"])
        self.assertTrue(await SessionOverridesCompat.is_tts_enabled(
            umo, context=ctx, sp_client=fake_sp, host_version="4.30.3",
        ))
        self.assertNotIn("platform_settings.id_blacklist",
                         store[("umo", umo, SessionOverridesCompat.binding_key())]["overrides"])

    async def test_429_legacy_session_service_config_zero_regression(self):
        umo = "qq-main:FriendMessage:201"
        store, fake_sp = self._make_fake_sp()
        store[("umo", umo, "session_service_config")] = {"custom_name": "测试窗"}

        written = await SessionOverridesCompat.write(
            umo,
            {"llm_enabled": False, "tts_enabled": False, "session_enabled": False, "persona_id": "p1"},
            sp_client=fake_sp,
            host_version="4.29.4",
        )
        self.assertEqual(written, {
            "custom_name": "测试窗",
            "llm_enabled": False,
            "tts_enabled": False,
            "session_enabled": False,
            "persona_id": "p1",
        })
        self.assertEqual(store[("umo", umo, "session_service_config")], written)
        self.assertEqual(
            await SessionOverridesCompat.read(umo, sp_client=fake_sp, host_version="4.29.4"),
            written,
        )
        self.assertEqual(
            await SessionOverridesCompat.warm_all(sp_client=fake_sp, host_version="4.29.4"),
            [(umo, written)],
        )

    async def test_native_load_and_warm_decode_430_config_binding_seamlessly(self):
        umo = "qq-main:FriendMessage:202"
        store, fake_sp = self._make_fake_sp()
        store[("umo", umo, SessionOverridesCompat.binding_key())] = {
            "profile_id": None,
            "overrides": {
                "provider_settings.enable": False,
                "provider_tts_settings.enable": False,
                "platform_settings.id_blacklist": [umo],
                "agent.config.persona.persona_id": "star",
            },
        }
        native_host._session_settings_cache.pop(umo, None)
        native_host._session_settings_reads.pop(umo, None)
        native_host._session_settings_versions.pop(umo, None)
        try:
            with patch.object(native_host, "sp", fake_sp), \
                    patch.object(SessionOverridesCompat, "uses_config_binding", return_value=True):
                loaded = await native_host.warm_session_settings()
                self.assertEqual(loaded, 1)
                settings = await native_host.load_session_settings(umo)
                self.assertEqual(settings, {
                    "llm_enabled": False,
                    "tts_enabled": False,
                    "session_enabled": False,
                    "persona_id": "star",
                })
        finally:
            native_host._session_settings_cache.pop(umo, None)
            native_host._session_settings_reads.pop(umo, None)
            native_host._session_settings_versions.pop(umo, None)


class AstrBot430RemainingCompatTests(unittest.IsolatedAsyncioTestCase):
    """ChatRequestStat merge, active runner abort, agent config, and modality fallback."""

    async def test_host_token_usage_and_pricing_inventory_merge_chat_request_and_provider_stats(self):
        provider_stat, chat_request_stat = astrbot_compat.host_usage_models()
        if chat_request_stat is None:
            self.skipTest("ChatRequestStat unavailable on pre-4.30 AstrBot runtime")

        now = datetime(2026, 12, 6, 12, 0, tzinfo=timezone(timedelta(hours=8)))
        with TemporaryDirectory(prefix="companion-430-usage-") as tmp:
            engine = create_async_engine("sqlite+aiosqlite:///" + str(Path(tmp) / "host430.db"))
            try:
                async with engine.begin() as conn:
                    await conn.run_sync(provider_stat.__table__.create)
                    await conn.run_sync(chat_request_stat.__table__.create)
                db = NS(get_db=lambda: AsyncSession(engine, expire_on_commit=False))
                controller = NS(context=NS(get_db=lambda: db))

                async with db.get_db() as sess:
                    # Historical pre-4.30 row in ProviderStat
                    sess.add(provider_stat(
                        created_at=datetime(2026, 12, 5, 16, 10),
                        agent_type="internal", status="completed",
                        umo="u:1", provider_id="prov-legacy", provider_model="gpt-legacy",
                        token_input_other=100, token_input_cached=20, token_output=30,
                        start_time=10.0, end_time=11.0,
                    ))
                    # External row must stay excluded
                    sess.add(provider_stat(
                        created_at=datetime(2026, 12, 5, 16, 15),
                        agent_type="external", status="completed",
                        umo="u:1", provider_id="prov-ext", provider_model="ext-model",
                        token_input_other=9999, token_input_cached=0, token_output=0,
                    ))
                    # New 4.30 request-ledger rows in ChatRequestStat
                    sess.add(chat_request_stat(
                        created_at=datetime(2026, 12, 6, 1, 0),
                        provider_id="prov-430", provider_model="claude-4-sonnet",
                        umo="u:1", status="completed",
                        token_input_other=200, token_input_cached=50, token_output=100,
                        duration=2.0,
                    ))
                    sess.add(chat_request_stat(
                        created_at=datetime(2026, 12, 6, 2, 0),
                        provider_id="prov-430", provider_model="claude-4-sonnet",
                        umo="u:1", status="error",
                        token_input_other=None, token_input_cached=None, token_output=None,
                        duration=0.0,
                    ))
                    await sess.commit()

                statements = []
                sa_event.listen(engine.sync_engine, "before_cursor_execute",
                                lambda _c, _cur, stmt, *_: statements.append(stmt))

                report = await read_astrbot_token_usage(controller, now=now)
                self.assertTrue(report["available"], report)
                self.assertTrue(all(s.lstrip().upper().startswith("SELECT ") for s in statements))
                self.assertEqual(report["totals"]["calls"], 3)
                self.assertEqual(report["totals"]["tokens"], 500)
                self.assertEqual(report["totals"]["cached_input_tokens"], 70)
                self.assertEqual(report["totals"]["failures"], 1)
                self.assertEqual(report["totals"]["unconfirmed_calls"], 1)
                self.assertEqual(report["totals"]["avg_latency_ms"], 1500)
                self.assertEqual(report["recent"][0]["provider"], "prov-430")
                self.assertEqual(report["recent"][0]["state"], "discarded")
                self.assertEqual(report["recent"][1]["model"], "claude-4-sonnet")
                self.assertEqual(report["recent"][2]["model"], "gpt-legacy")

                models = await read_provider_stat_runtime_models(controller)
                self.assertEqual(models.get("prov-430"), ["claude-4-sonnet"])
                self.assertEqual(models.get("prov-legacy"), ["gpt-legacy"])
                self.assertNotIn("prov-ext", models)
            finally:
                await engine.dispose()

    async def test_host_token_usage_chat_request_only_table(self):
        _ps, chat_request_stat = astrbot_compat.host_usage_models()
        if chat_request_stat is None:
            self.skipTest("ChatRequestStat unavailable on pre-4.30 AstrBot runtime")

        now = datetime(2026, 12, 6, 12, 0, tzinfo=timezone(timedelta(hours=8)))
        with TemporaryDirectory(prefix="companion-430-reqonly-") as tmp:
            engine = create_async_engine("sqlite+aiosqlite:///" + str(Path(tmp) / "reqonly.db"))
            try:
                async with engine.begin() as conn:
                    await conn.run_sync(chat_request_stat.__table__.create)
                db = NS(get_db=lambda: AsyncSession(engine, expire_on_commit=False))
                controller = NS(context=NS(get_db=lambda: db))
                async with db.get_db() as sess:
                    sess.add(chat_request_stat(
                        created_at=datetime(2026, 12, 6, 3, 0),
                        provider_id="prov-new", provider_model="gemini-3",
                        status="completed", token_input_other=80, token_input_cached=20,
                        token_output=50, duration=0.5,
                    ))
                    await sess.commit()
                report = await read_astrbot_token_usage(controller, now=now)
                self.assertTrue(report["available"])
                self.assertEqual(report["totals"]["calls"], 1)
                self.assertEqual(report["totals"]["tokens"], 150)
                self.assertEqual(report["totals"]["avg_latency_ms"], 500)
                models = await read_provider_stat_runtime_models(controller)
                self.assertEqual(models, {"prov-new": ["gemini-3"]})
            finally:
                await engine.dispose()

    def test_active_runner_abort_works_without_legacy_active_agent_runners_symbol(self):
        umo = "qq:FriendMessage:200"

        class _HashableEvent:
            def __init__(self):
                self.unified_msg_origin = umo
                self._extras = {}

            def get_extra(self, k, d=None):
                return self._extras.get(k, d)

            def set_extra(self, k, v):
                self._extras[k] = v

        event = _HashableEvent()
        stopped = []

        class _FakeRunner:
            def __init__(self):
                self.run_context = NS(context=NS(event=event), messages=[])
                self.aborted = False

            def request_stop(self):
                self.aborted = True
                stopped.append("runner")

        runner = _FakeRunner()

        class _FakeTurn:
            def __init__(self):
                self.session = NS(_runner=runner)

            def request_stop(self):
                stopped.append("turn")

        turn = _FakeTurn()
        stop_signal = asyncio.Event()
        fake_registry = NS(
            get_background_stop_signal=lambda _e: stop_signal,
            _agent_stop_callbacks={event: {turn.request_stop}},
        )
        fake_reg_mod = types.ModuleType("astrbot.core.utils.active_event_registry")
        fake_reg_mod.active_event_registry = fake_registry
        empty_follow_up = types.ModuleType("astrbot.core.pipeline.process_stage.follow_up")

        with patch.dict(sys.modules, {
            "astrbot.core.pipeline.process_stage.follow_up": empty_follow_up,
            "astrbot.core.utils.active_event_registry": fake_reg_mod,
        }):
            self.assertIsNone(active_host_runners())
            found = find_active_runners_for_event(event)
            self.assertEqual(found, [runner])
            self.assertTrue(_invoke_event_runner_abort(event))
            self.assertTrue(stop_signal.is_set())
            self.assertIn("turn", stopped)
            self.assertIn("runner", stopped)

    def test_agent_config_430_and_429_unified_across_balance_stale_video_and_modality(self):
        cfg_430 = {
            "agent": {
                "runtime": "astrbot",
                "config": {
                    "model": {
                        "provider_id": "model-430",
                        "fallback_provider_ids": ["fb-430-a", "fb-430-b"],
                    }
                },
            }
        }
        cfg_430_ext = {"agent": {"runtime": "dify", "config": {"model": {"provider_id": "ignored"}}}}
        cfg_429 = {
            "agent_runner": {
                "runner_type": "local",
                "config": {
                    "model": {
                        "provider_id": "model-429",
                        "fallback_provider_ids": ["fb-429"],
                    }
                },
            }
        }
        self.assertTrue(is_local_agent_runtime(cfg_430))
        self.assertFalse(is_local_agent_runtime(cfg_430_ext))
        self.assertTrue(is_local_agent_runtime(cfg_429))
        self.assertEqual(default_chat_provider_id(cfg_430), "model-430")
        self.assertEqual(default_chat_provider_id(cfg_430_ext), "")
        self.assertEqual(default_chat_provider_id(cfg_429), "model-429")
        self.assertEqual(fallback_chat_provider_ids(cfg_430), ("agent.config.model.fallback_provider_ids", ["fb-430-a", "fb-430-b"]))
        self.assertEqual(fallback_chat_provider_ids(cfg_429), ("agent_runner.config.model.fallback_provider_ids", ["fb-429"]))

        # service_balance_provider on 4.30 config
        bal_ctx = NS(
            provider_manager=NS(
                provider_sources_config=[{
                    "id": "src-430", "provider_type": "chat_completion", "enable": True,
                    "api_base": "https://api.example.test/v1", "key": ["k-430"], "proxy": "",
                }],
                providers_config=[{"id": "model-430", "provider_source_id": "src-430"}],
            ),
            get_config=lambda: cfg_430,
        )
        choices = balance_provider_choices(bal_ctx)
        self.assertEqual(choices["astrbot_default_provider_id"], "src-430")
        bal = provider_balance_settings({"advanced_provider_id": ""}, bal_ctx)
        self.assertEqual(bal["advanced_api_key"], "k-430")

        # stale_model_service detects stale 4.30 agent.config.model.provider_id & fallback_provider_ids
        with TemporaryDirectory(prefix="companion-stale-430-") as tmp:
            from companion_v2.storage.runtime import StorageRuntime
            rt = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-stale-430")
            try:
                live_p = NS(id="fb-430-b", text_chat=lambda *a, **kw: None, meta=lambda: NS(id="fb-430-b"))
                stale_ctrl = NS(
                    context=NS(get_all_providers=lambda: [live_p], get_config=lambda: cfg_430),
                    config={},
                    native_extensions=None,
                    data_root=Path(tmp),
                    runtime=rt,
                    session=None,
                    last_session=None,
                )
                report = scan_stale_providers(stale_ctrl, rt)
                adv_pairs = {(a["path"], a["provider_id"]) for a in report["astrbot_advisories"]}
                self.assertIn(("agent.config.model.provider_id", "model-430"), adv_pairs)
                self.assertIn(("agent.config.model.fallback_provider_ids", "fb-430-a"), adv_pairs)
                self.assertNotIn(("agent.config.model.fallback_provider_ids", "fb-430-b"), adv_pairs)
            finally:
                rt.close()

        # video/core_understanding resolves 4.30 agent fallback_provider_ids
        vid_prov = NS(
            provider_config={"id": "fb-430-a", "type": "openai_chat_completion", "modalities": ["text", "image"]},
            model_name="gpt-4o",
            meta=lambda: NS(id="fb-430-a", model="gpt-4o"),
        )
        # The live inventory is authoritative. Put an eligible but unconfigured
        # provider first so discovery alone cannot satisfy the fallback assertion.
        other_vision = NS(
            provider_config={"id": "other", "type": "openai_chat_completion", "modalities": ["text", "image"]},
            model_name="other-vision",
        )
        vid_ctx = NS(
            get_all_providers=lambda: [other_vision, vid_prov],
            get_config=lambda umo=None: cfg_430,
        )
        ev = NS(unified_msg_origin="qq:FriendMessage:200", get_extra=lambda _k: None)
        routes = select_native_video_routes(NS(router=None), vid_ctx, NS(), ev, datetime.now(timezone.utc))
        self.assertEqual([provider for provider, _ in routes], [vid_prov, other_vision])

        # provider_supports_modality catches ImportError when old symbol removed from module
        empty_main_agent = types.ModuleType("astrbot.core.astr_main_agent")
        empty_caps = types.ModuleType("astrbot.core.provider.capabilities")
        p_img = NS(provider_config={"modalities": ["text", "image"]})
        p_txt = NS(provider_config={"modalities": ["text"]})
        p_legacy = NS(provider_config={"modalities": []})
        with patch.dict(sys.modules, {
            "astrbot.core.astr_main_agent": empty_main_agent,
            "astrbot.core.provider.capabilities": empty_caps,
        }):
            self.assertTrue(provider_supports_modality(p_img, "image"))
            self.assertFalse(provider_supports_modality(p_txt, "image"))
            self.assertTrue(provider_supports_modality(p_legacy, "image"))

        # main.py:_route_core_video_to_image_provider uses 4.30 agent fallbacks & catches ImportError
        from tests.test_main_no_reply import ENTRY
        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        p_cur = NS(provider_config={"id": "text-only", "modalities": ["text"]})
        p_vis = NS(provider_config={"id": "fb-430-a", "modalities": ["text", "image"]})
        native_ctx = NS(
            get_provider_by_id=lambda pid: p_vis if pid == "fb-430-a" else (p_cur if pid == "text-only" else None),
            get_all_providers=lambda: [p_cur, p_vis],
            get_config=lambda umo=None: cfg_430,
            get_using_provider_async=AsyncMock(return_value=p_cur),
        )
        plugin.staging = NS(context=native_ctx, session=NS(application=None))
        plugin._video_understanding_settings = lambda _app, _ctx: {
            "video_understanding_enabled": True,
            "video_understanding_quoted_enabled": True,
        }
        v_extras = {
            CORE_REPLY_CONTEXT_EXTRA: {
                "prepared": {
                    "event_ref": "vid-430-ref",
                    "context": NS(scope=NS(kind=ScopeKind.PRIVATE, key="priv:1"), key="priv:1"),
                }
            }
        }
        v_ev = NS(
            unified_msg_origin="qq:FriendMessage:200",
            message_obj=NS(message=[NS(type="Video", file="demo.mp4")]),
            get_extra=lambda k, d=None: v_extras.get(k, d),
            set_extra=lambda k, v: v_extras.__setitem__(k, v),
        )
        with patch.dict(sys.modules, {
            "astrbot.core.astr_main_agent": empty_main_agent,
            "astrbot.core.provider.capabilities": empty_caps,
        }), patch("astrbot_host.core_reply_perception.event_has_video", return_value=True), \
                patch("companion_v2.conversation.media.understanding.media_scope_enabled", return_value=True):
            asyncio.run(plugin._route_core_video_to_image_provider(v_ev))
        self.assertEqual(v_extras.get("selected_provider"), "fb-430-a")

    def test_no_direct_private_or_deprecated_host_references_outside_compat(self):
        forbidden = (
            "_ACTIVE_AGENT_RUNNERS",
            "session_service_config",
            "_provider_supports_modality",
            "SessionServiceManager",
        )
        targets = [REPO_ROOT / "main.py", *(REPO_ROOT / "astrbot_host").rglob("*.py")]
        offenders = []
        for path in targets:
            if path.name == "astrbot_compat.py":
                continue
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    for alias in node.names:
                        if alias.name in forbidden or alias.name in ("ProviderStat", "ChatRequestStat"):
                            offenders.append(f"{path.relative_to(REPO_ROOT)}:{node.lineno}:{alias.name}")
                elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                    if node.value == "session_service_config":
                        offenders.append(f"{path.relative_to(REPO_ROOT)}:{node.lineno}:{node.value}")
        self.assertEqual(offenders, [], f"Direct host compat leak(s): {offenders}")


class StreamingMarkdownHoldbackTests(unittest.TestCase):
    """Streaming Markdown inline/table/fence/link holdback and bounded deadlock guard."""

    def _stream_chars(self, text: str, policy: SegmentationPolicy, *, step: int = 1, **kwargs) -> tuple[str, ...]:
        stream = TextSegmentStream(policy, **kwargs)
        emitted = []
        for idx in range(0, len(text), step):
            emitted.extend(stream.feed(text[idx:idx + step]))
        emitted.extend(stream.finish())
        return tuple(emitted)

    def test_five_markdown_constructs_never_tear_across_single_char_streaming(self):
        policy = SegmentationPolicy(
            enabled=True,
            streaming_mode="incremental",
            rules_enabled=True,
            llm_controlled=True,
            threshold=500,
            min_segment_chars=5,
            max_segments=8,
        )
        cases = {
            "bold": (
                "请注意：**这是重点第一句。这是重点第二句很长哦还没说完呢！** 后面还有一句普通话。",
                "**这是重点第一句。这是重点第二句很长哦还没说完呢！**",
            ),
            "italic": (
                "请注意：*这是斜体第一句！这是斜体第二句很长哦还没说完呢！* 后面还有一句普通话。",
                "*这是斜体第一句！这是斜体第二句很长哦还没说完呢！*",
            ),
            "inline_code": (
                "运行 `echo 你好。世界很大啊` 就可以了。再来一句收尾吧！",
                "`echo 你好。世界很大啊`",
            ),
            "strikethrough": (
                "本来想写~~旧方案第一句。旧方案第二句很长哦！~~后来改掉了。再补一句。",
                "~~旧方案第一句。旧方案第二句很长哦！~~",
            ),
            "table": (
                "| 项目说明。备注详情 | 状态 |\n|---|---|\n| 第一项。完成 | OK |\n\n最后补一句总结吧。",
                "| 项目说明。备注详情 | 状态 |\n|---|---|\n| 第一项。完成 | OK |",
            ),
            "nested_paren_link": (
                "点这里看[维基百科词条。说明文字](https://zh.wikipedia.org/wiki/Python_(语言))就行啦。再说一句。",
                "[维基百科词条。说明文字](https://zh.wikipedia.org/wiki/Python_(语言))",
            ),
            "nested_fence": (
                "````md\n```python\nprint('你好。世界！')\n```\n继续。````\n\n收尾一句吧！",
                "````md\n```python\nprint('你好。世界！')\n```\n继续。````",
            ),
        }
        for name, (source, atomic_span) in cases.items():
            with self.subTest(case=name):
                parts = self._stream_chars(source, policy, step=1)
                self.assertEqual("".join(parts), source)
                self.assertTrue(
                    any(atomic_span in part for part in parts),
                    f"{name} was torn across bubbles: {parts!r}",
                )

    def test_single_tilde_cute_punctuation_still_splits_normally_while_double_tilde_is_protected(self):
        policy = SegmentationPolicy(
            enabled=True,
            streaming_mode="incremental",
            rules_enabled=True,
            llm_controlled=False,
            threshold=500,
            min_segment_chars=5,
            max_segments=8,
        )
        cute = "今天天气真好呀~咱们晚点一起去散步吧！"
        cute_parts = self._stream_chars(cute, policy, step=1)
        self.assertEqual(len(cute_parts), 2)
        self.assertEqual("".join(cute_parts), cute)

        strike = "本来想说~~其实这里有第一句。还有第二句！~~后来算了。"
        self.assertEqual(len(policy.parts(strike)), 1)
        strike_parts = self._stream_chars(strike, policy, step=1)
        self.assertTrue(any("~~其实这里有第一句。还有第二句！~~" in p for p in strike_parts))

    def test_unclosed_malformed_markdown_degrades_after_holdback_cap_without_deadlock(self):
        policy = SegmentationPolicy(
            enabled=True,
            streaming_mode="incremental",
            rules_enabled=True,
            llm_controlled=False,
            threshold=2000,
            min_segment_chars=5,
            max_segments=6,
        )
        malformed = "开头**忘记闭合的粗体。" + "这是一句很长的后续普通正文。" * 15
        stream = TextSegmentStream(policy, max_inline_holdback_chars=64)
        flushed_mid_stream = []
        for idx in range(0, len(malformed), 8):
            flushed_mid_stream.extend(stream.feed(malformed[idx:idx + 8]))
        tail = stream.finish()
        self.assertGreater(len(flushed_mid_stream), 0, "Malformed unclosed inline deadlocked until finish()")
        self.assertEqual("".join((*flushed_mid_stream, *tail)), malformed)

    def test_find_link_close_three_state_and_linear_anti_redos_performance(self):
        # Balanced nested parens
        url = "(https://zh.wikipedia.org/wiki/Python_(语言))"
        self.assertEqual(find_link_close(url, 0), len(url) - 1)
        # Open stream tail
        self.assertEqual(find_link_close("(https://example.com/a_(b", 0), LINK_OPEN)
        # Invalid whitespace/non-title releases immediately
        self.assertEqual(find_link_close("(https://example.com broken stuff)", 0), LINK_INVALID)

        # Table header holdback before |---| arrives
        partial_header = "| 列一。 | 列二 |"
        self.assertTrue(has_unclosed_inline_or_table(partial_header, 5))
        # Quoted fence closes when '>' depth drops
        quoted_closed = "> ```py\n> code()\n普通正文。"
        self.assertIsNone(scan_markdown_state(quoted_closed).open_fence)

        # 100k adversarial input must scan linearly with zero ReDoS
        adversarial = ("*" * 40000) + "[label](" + ("(" * 5000) + ("a" * 55000)
        started = time.perf_counter()
        state = scan_markdown_state(adversarial)
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        self.assertIsNotNone(state)
        self.assertLess(elapsed_ms, 500.0, f"Linear scan too slow: {elapsed_ms:.1f}ms")


from tests.group_host_support import GroupFixture, group_config


class GroupToolsHashMentionForceAndImageProtectTests(GroupFixture, unittest.IsolatedAsyncioTestCase):
    """Group tools_hash stays invariant across mention_force_reply and image protection."""

    async def test_group_tools_hash_invariant_across_four_dynamic_scenarios(self):
        from tests.test_main_no_reply import ENTRY
        from companion_v2.conversation.participation import (
            CONFIG_GROUP as PART_GROUP,
            GroupParticipationConfigurationOwner,
            configuration_fields as part_fields,
        )
        from companion_v2.conversation.reply_settings import ReplyConfigurationOwner, configuration_fields, target_for
        part_target_for = target_for
        from companion_v2.decision.contract import CONFIGURABLE_DECISION_FIELDS
        from companion_v2.decision.service import LayaDecisionService
        from companion_v2.decision.store import LayaSettingsStore
        from astrbot_host.core_reply_tools import close_core_reply_tools
        from astrbot_host.laya_client import LayaDecisionClient

        self.controller = self.make_controller(group_config(group_delivery_mode="onebot_group"))
        app = await self.start_host()
        self.addAsyncCleanup(close_core_reply_tools, app)
        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        plugin.staging = self.controller

        enabled = [False]
        prediction = [None]

        def resolver(context):
            store = LayaSettingsStore(
                self.root / "decision-cfg",
                context.scope.native_scope_id,
                context.role_binding.role.subject_id,
            )
            store.update(store.raw()["revision"], {
                "enabled": enabled[0],
                "decision_fields": dict.fromkeys(CONFIGURABLE_DECISION_FIELDS, True),
            })
            return LayaDecisionService(
                store, runtime=app.runtime, origin_key=context.key, client_factory=LayaDecisionClient,
            )

        app.attach_laya_decision(resolver)

        def predict(_state, _questions):
            if isinstance(prediction[0], Exception):
                raise prediction[0]
            return prediction[0]

        with patch("astrbot_host.laya_client._cuda_available", return_value=True), \
                patch("astrbot_host.laya_client._local_predict", side_effect=predict):
            gctx = (await self.controller.observe_group_early(
                self.group_event(identifier="setup-g"))).unwrap()

            # Enable question wakeup + mention_force_reply_enabled=True
            common = self.controller.settings.common
            rfields = configuration_fields(common.segmentation, common.streaming, common.policy.part_gap_seconds)
            rowner, rtarget = ReplyConfigurationOwner(app.runtime), target_for(gctx)
            rowner.write(
                rtarget, rfields,
                changes={
                    "conversation.presentation.group_wakeup_question_enabled": True,
                    "conversation.presentation.group_tool_profile": "lean",
                },
                reset=(), expected_revision=rowner.read(rtarget, rfields).revision,
                observed_at=self.clock.now(),
            )
            powner, ptarget, pfields = (
                GroupParticipationConfigurationOwner(app.runtime),
                part_target_for(gctx),
                part_fields(),
            )
            powner.write(
                ptarget, pfields,
                changes={PART_GROUP + ".mention_force_reply_enabled": True},
                reset=(), expected_revision=powner.read(ptarget, pfields).revision,
                observed_at=self.clock.now(),
            )

            async def run_turn(ident, text, *, mention=False):
                ev = self.group_event(identifier=ident, text=text, sender="200")
                ev.is_wake = ev.is_at_or_wake_command = False
                if mention:
                    ev.message_obj.message.insert(0, NS(type="At", qq="100"))
                await plugin.receive_companion_message(ev)
                obs = self.controller.session.core_reply_observations
                while obs._pending:
                    await asyncio.gather(*tuple(obs._pending), return_exceptions=False)
                req = NS(
                    model="test-model", system_prompt="固定设定。",
                    prompt=text, contexts=[], func_tool=None, extra_user_content_parts=[],
                )
                await plugin.prepare_companion_core_request(ev, req)
                self.clock.advance(timedelta(minutes=2))
                return req

            # Scenario A: Laya OFF + mention_force_reply_enabled=True -> @mention vs non-@ MUST keep same tools_hash!
            enabled[0] = False
            req_at = await run_turn("m-1", "帮我看看这个", mention=True)
            req_non_at = await run_turn("m-2", "谁知道这个问题怎么修？", mention=False)
            sig_at, sig_non = _request_signature(req_at), _request_signature(req_non_at)
            self.assertEqual(sig_at["tools_hash"], sig_non["tools_hash"])
            self.assertEqual(sig_at["system_hash"], sig_non["system_hash"])
            choose_name = native_tool_name("group.participation.choose")
            self.assertIn(choose_name, [t.name for t in req_at.func_tool.tools])
            self.assertIn(choose_name, [t.name for t in req_non_at.func_tool.tools])

            # Scenario B: Laya ON -> @mention, non-@ reply, explicit_image_request_protected, Laya timeout
            # ALL 4 MUST have 100% identical tools_hash AND system_hash!
            enabled[0] = True
            def _laya(act):
                return {
                    "answers": {"action": {"type": "choice", "choice": act}},
                    "model": "m", "usage": {"input_tokens": 5, "output_tokens": 3},
                }
            prediction[0] = _laya("reply")
            r1 = await run_turn("l-1", "帮我看看", mention=True)
            r2 = await run_turn("l-2", "谁知道怎么修这个报错？", mention=False)
            prediction[0] = _laya("silent")
            r3 = await run_turn("l-3", "画一张海边日落的图给我看看？", mention=False)
            prediction[0] = TimeoutError("laya timeout")
            r4 = await run_turn("l-4", "谁知道这个报错怎么修？", mention=False)

            sigs = [_request_signature(r) for r in (r1, r2, r3, r4)]
            self.assertEqual(len({s["tools_hash"] for s in sigs}), 1)
            self.assertEqual(len({s["system_hash"] for s in sigs}), 1)
            for r in (r1, r2, r3, r4):
                self.assertNotIn(choose_name, [t.name for t in r.func_tool.tools])


class RecallAttachmentsAndTerminateIsolationTests(unittest.IsolatedAsyncioTestCase):
    """Recall trimming preserves surviving image attachments; terminate isolates faults."""

    def test_recall_trimming_drops_recalled_text_and_preserves_surviving_image_attachment(self):
        from tests.test_main_no_reply import ENTRY

        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        plugin.staging = NS()
        followups = PrivateReplyFollowUps()
        plugin._private_followup = followups

        recalled_ids = {"msg-text-a"}
        plugin._is_event_id_recalled_silenced = lambda _prep, eid: str(eid) in recalled_ids

        def _make_ev(mid, text, *, image_url=None):
            extras = {}
            parts = []
            if text:
                parts.append(NS(type="Plain", text=text))
            if image_url:
                parts.append(NS(type="Image", url=image_url, file=image_url))
            return NS(
                unified_msg_origin="qq:FriendMessage:200",
                message_str=text,
                created_at=datetime(2026, 12, 6, 6, 0, tzinfo=timezone.utc),
                message_obj=NS(message_id=mid, message=parts),
                get_extra=lambda k, d=None: extras.get(k, d),
                set_extra=lambda k, v: extras.__setitem__(k, v),
            )

        ev_text = _make_ev("msg-text-a", "发错的文字A", image_url="https://img.example/recalled.png")
        ev_img = _make_ev("msg-img-b", "", image_url="https://img.example/surviving.png")

        prepared = {"event_id": "msg-text-a", "event_ref": "ref-1", "text": "发错的文字A"}
        ev_text.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": prepared})

        active = followups.start("target-1", ev_text, "ref-1", ((ev_text, "发错的文字A", ev_text.created_at),))
        self.assertIsNotNone(active)
        # Image-only follow-up must be accepted by fold()
        self.assertIsNotNone(followups.fold("target-1", ev_img, ""))

        req = NS(
            prompt="发错的文字A",
            retrieval_query="发错的文字A",
            image_urls=["https://img.example/recalled.png"],
        )
        plugin._apply_private_follow_ups_to_request(ev_text, req)

        self.assertNotIn("发错的文字A", req.prompt)
        self.assertEqual(req.prompt, " ")
        self.assertEqual(req.image_urls, ["https://img.example/surviving.png"])
        self.assertEqual(prepared["recalled_event_ids"], ("msg-text-a",))
        self.assertEqual(prepared["surviving_event_ids"], ("msg-img-b",))

    async def test_terminate_isolates_earlier_failures_and_still_closes_storage_runtime(self):
        from tests.test_main_no_reply import ENTRY
        from companion_v2.storage.runtime import StorageRuntime

        with TemporaryDirectory(prefix="companion-term-iso-") as tmp:
            storage = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-term-iso")
            staging_terminated = []

            async def _terminate_staging():
                storage.close()
                staging_terminated.append(True)
                plugin.staging.runtime = None

            plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
            plugin._dsh_tasks = NS(close=AsyncMock(side_effect=RuntimeError("dsh exploded")))
            plugin._silent_core_notices = ()
            plugin.extension_api = NS(close_memory_providers=MagicMock(side_effect=RuntimeError("mem exploded")))
            plugin._private_debounce = NS(close=AsyncMock(side_effect=RuntimeError("debounce exploded")))
            plugin._group_debounce = NS(close=AsyncMock(side_effect=RuntimeError("group debounce exploded")))
            plugin._core_followup_guard = NS(close=MagicMock(side_effect=RuntimeError("guard exploded")))
            plugin._session_settings_warm_task = None
            plugin._qzone_credential_watch = NS(close=AsyncMock(side_effect=RuntimeError("qzone watch exploded")))
            plugin._qzone_life_publisher = NS(close=AsyncMock(side_effect=RuntimeError("qzone pub exploded")))
            plugin._video_fusion_service = NS(close=MagicMock(side_effect=RuntimeError("video exploded")))
            plugin._host_start_task = None
            plugin._automatic_backup = NS(close=AsyncMock(side_effect=RuntimeError("backup exploded")))
            plugin._retire_context_reset_marker = MagicMock(side_effect=RuntimeError("reset marker exploded"))
            plugin._imports_retired = True  # avoid touching live test module import graph
            plugin.staging = NS(
                runtime=storage,
                terminate=_terminate_staging,
                _setup_api=NS(aclose=AsyncMock(side_effect=RuntimeError("setup exploded"))),
            )

            with patch(
                "astrbot_host.qq_pre_reply_reaction.cancel_all_pre_reply_reactions",
                AsyncMock(side_effect=RuntimeError("pre-reply exploded")),
            ):
                await plugin.terminate()

            self.assertEqual(staging_terminated, [True])
            self.assertIsNone(plugin.staging.runtime)
            # StorageRuntime must be genuinely closed (reads raise RuntimeError).
            with self.assertRaises(Exception):
                storage.read_one("SELECT 1")


if __name__ == "__main__":
    unittest.main()
