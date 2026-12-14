"""AstrBot 4.30 host compatibility and shutdown isolation (ported from upstream 33f5f468).

Trimmed from upstream tests/test_kv_cache_astrbot_430_and_stream_markdown.py: the
KV-cache hoist, streaming Markdown, group tools-hash and recall-attachment cases
cover code this fork did not take and are omitted.
"""

from __future__ import annotations

import ast
import asyncio
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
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
from astrbot_host.host_token_usage import read_astrbot_token_usage
from astrbot_host.pricing_inventory import read_provider_stat_runtime_models
from astrbot_host.service_balance_provider import balance_provider_choices, provider_balance_settings
from astrbot_host.stale_model_service import scan_stale_providers
from astrbot_host.video.core_understanding import select_native_video_routes
from companion_v2.foundation.refs import ScopeKind


REPO_ROOT = Path(__file__).resolve().parents[1]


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
            # Upstream also asserts the set-valued stop callback ("turn") fires; that
            # needs upstream 52315755, which this fork has not taken.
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
        vid_ctx = NS(
            get_provider_by_id=lambda pid: vid_prov if pid == "fb-430-a" else None,
            get_all_providers=lambda: [],
            get_config=lambda umo=None: cfg_430,
        )
        ev = NS(unified_msg_origin="qq:FriendMessage:200", get_extra=lambda _k: None)
        routes = select_native_video_routes(NS(router=None), vid_ctx, NS(), ev, datetime.now(timezone.utc))
        self.assertEqual(len(routes), 1)
        self.assertIs(routes[0][0], vid_prov)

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


class TerminateIsolationTests(unittest.IsolatedAsyncioTestCase):
    """terminate() isolates each cleanup step so StorageRuntime still closes."""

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
