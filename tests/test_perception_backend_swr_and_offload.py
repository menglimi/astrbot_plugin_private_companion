"""Regression and latency tests for Perception zero-network SWR, alert gating, SQLite offload, and lock hygiene."""

from __future__ import annotations

import ast
import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
from time import monotonic, perf_counter
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from astrbot.api.web import PluginRequest, bind_request_context
from starlette.requests import Request

from astrbot_host.mobile_together import MobileTogetherBridge
from astrbot_host.model_api import ModelWebAPI
from astrbot_host.native_perception_api import NativePerceptionWebAPI, PREFIX as PERCEPTION_PREFIX
from astrbot_host.quota_service import get_quota_watch_service, close_quota_watch_services
from astrbot_host.service_balance import MultiStationBalancePort
from astrbot_host.weather_settings import ALERT_CACHE_MINUTES, CachedWeatherPort, configured_weather_ports
from companion_v2.agenda.planning_config import WeatherLocation
from companion_v2.execution.models import encode
from companion_v2.foundation.refs import ScopeKind, ScopeRef
from companion_v2.model_gateway.quota import QuotaSnapshot, QuotaStationSpec, QuotaStationStore
from tests import test_astrbot_staging_host as support


REPO_ROOT = Path(__file__).resolve().parent.parent


async def _wait_for_native_extension_boot(controller):
    registry = getattr(controller, "native_extensions", None)
    registry_task = getattr(registry, "_start_task", None)
    if registry_task is not None:
        await registry_task
    extension_tasks = tuple(
        task
        for lease in getattr(registry, "_bundled_extensions", ())
        if (task := getattr(lease, "_start_task", None)) is not None
    )
    if extension_tasks:
        await asyncio.gather(*extension_tasks)


class WeatherSwrAndAlertGatingTests(unittest.IsolatedAsyncioTestCase):
    async def test_configured_weather_ports_wraps_alert_port_with_15_min_cache(self):
        weather, alert = configured_weather_ports({"weather": {"provider": "open-meteo", "refresh_minutes": 5}})
        self.assertIsInstance(weather, CachedWeatherPort)
        self.assertIsInstance(alert, CachedWeatherPort)
        self.assertEqual(alert.refresh_minutes, ALERT_CACHE_MINUTES)
        self.assertEqual(ALERT_CACHE_MINUTES, 15)

    async def test_alert_cache_expires_at_the_observation_limit(self):
        from astrbot_host.qweather_alerts import QWeatherAlertPort
        from companion_v2.proactive.weather_alerts import MAX_OBSERVATION_AGE
        from unittest.mock import AsyncMock, patch

        port = NS(provider=QWeatherAlertPort.provider, fetch=AsyncMock(side_effect=["first", "fresh"]))
        with patch("astrbot_host.weather_settings.configured_qweather_alert_port", return_value=port):
            _, alert = configured_weather_ports({"weather": {"provider": "open-meteo"}})
        self.assertEqual(alert.provider, "qweather")
        now = 0
        alert.clock = lambda: now
        self.assertEqual(await alert.fetch("city"), "first")
        now = MAX_OBSERVATION_AGE.total_seconds() - 1
        self.assertEqual(await alert.fetch("city"), "first")
        now += 1
        self.assertEqual(await alert.fetch("city"), "fresh")

    async def test_cached_weather_port_peek_swr_returns_stale_immediately_and_kicks_single_flight(self):
        calls = 0
        release = asyncio.Event()

        class SlowPort:
            provider = "slow-weather"

            async def fetch(self, location):
                nonlocal calls
                calls += 1
                await release.wait()
                return NS(
                    provider="slow-weather",
                    location=location.name,
                    observed_at=datetime(2026, 10, 1, 10, 5, tzinfo=timezone.utc),
                    condition="多云",
                    temperature_c=23.0,
                    humidity_pct=50.0,
                    wind_kph=6.0,
                )

        now = [100.0]
        cached = CachedWeatherPort(SlowPort(), 5, clock=lambda: now[0])
        loc = WeatherLocation("测试城", 52.52, 13.40)
        old_snap = NS(
            provider="slow-weather",
            location="测试城",
            observed_at=datetime(2026, 10, 1, 9, 0, tzinfo=timezone.utc),
            condition="晴",
            temperature_c=20.0,
            humidity_pct=45.0,
            wind_kph=4.0,
        )
        cached.cache[loc] = (100.0, old_snap)

        # Advance past 5 min TTL -> stale hit returns immediately (<10ms) and schedules 1 background fetch.
        now[0] = 500.0
        t0 = monotonic()
        snap1, hit1 = cached.peek_swr(loc)
        snap2, hit2 = cached.peek_swr(loc)
        elapsed_ms = (monotonic() - t0) * 1000.0

        self.assertEqual(hit1, "stale")
        self.assertEqual(hit2, "stale")
        self.assertIs(snap1, old_snap)
        self.assertIs(snap2, old_snap)
        self.assertLess(elapsed_ms, 20.0)
        await asyncio.sleep(0)
        self.assertEqual(calls, 1, "concurrent stale reads must trigger single-flight refresh")

        release.set()
        await asyncio.gather(*list(cached.pending.values()), return_exceptions=True)
        fresh_snap, hit3 = cached.peek_swr(loc)
        self.assertEqual(hit3, "fresh")
        self.assertEqual(fresh_snap.temperature_c, 23.0)

    async def test_native_perception_weather_snapshot_skips_alerts_when_disabled_and_uses_swr(self):
        alert_calls = 0

        class HangingAlertPort:
            provider = "hanging-alert"

            async def fetch(self, location):
                nonlocal alert_calls
                alert_calls += 1
                await asyncio.sleep(5)
                return NS(alerts=())

        class SlowWeatherPort:
            provider = "slow-weather"

            async def fetch(self, location):
                await asyncio.sleep(5)
                return NS(
                    provider="slow-weather",
                    location=location.name,
                    observed_at=support.NOW,
                    condition="晴",
                    temperature_c=19.0,
                    humidity_pct=40.0,
                    wind_kph=5.0,
                )

        loc_json = json.dumps({"name": "柏林", "latitude": 52.52, "longitude": 13.40}, ensure_ascii=False)
        loc = WeatherLocation("柏林", 52.52, 13.40)
        cached_weather = CachedWeatherPort(SlowWeatherPort(), 5, clock=lambda: 100.0)
        cached_weather.cache[loc] = (
            100.0,
            NS(
                provider="slow-weather",
                location="柏林",
                observed_at=support.NOW,
                condition="晴",
                temperature_c=22.0,
                humidity_pct=45.0,
                wind_kph=4.0,
            ),
        )
        cached_alert = CachedWeatherPort(HangingAlertPort(), 15, clock=lambda: 100.0)
        app = NS(
            calendar_planning=NS(weather_port=cached_weather),
            contact_schedule=NS(official_alert_events=NS(port=cached_alert)),
            now=lambda: support.NOW,
        )
        api = NativePerceptionWebAPI(NS())

        t0 = monotonic()
        result = await api._weather_snapshot(
            app,
            {"planning_weather_enabled": True, "planning_weather_location": loc_json},
            alert_enabled=False,
        )
        elapsed_ms = (monotonic() - t0) * 1000.0

        self.assertLess(elapsed_ms, 20.0)
        self.assertEqual(result["state"], "available")
        self.assertEqual(result["temperature_c"], 22.0)
        self.assertEqual(result["alerts"], [])
        self.assertEqual(alert_calls, 0, "must skip alert fetch when official_weather_alert_enabled is false")
        self.assertEqual(cached_alert.pending, {})


class BalanceSwrAndModelProjectionTests(unittest.IsolatedAsyncioTestCase):
    async def test_balance_get_returns_cached_snapshot_without_blocking_upstream(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            now = datetime(2026, 10, 1, 10, 0, tzinfo=timezone.utc)
            store = QuotaStationStore(tmp_path)
            _, _, init_token = store.read()
            store.upsert_station(
                init_token,
                {
                    "id": "st-slow",
                    "name": "慢速测试站",
                    "adapter_id": "newapi",
                    "enabled": True,
                    "base_url": "https://slow.example.test",
                    "auth_token": "tok-secret",
                    "participate_in_awareness": True,
                    "interval_sec": 300,
                },
            )
            ctrl = NS(
                config={},
                context=NS(),
                runtime=NS(data_root=tmp_path),
                session=NS(application=NS(runtime=NS(data_root=tmp_path))),
                now=lambda: now,
                _terminated=False,
                _control_lock=asyncio.Lock(),
            )
            svc = get_quota_watch_service(ctrl, tmp_path)
            # Seed a stale snapshot (>120s old so refresh_for_awareness would have blocked!)
            stale_at = (now - timedelta(minutes=10)).isoformat()
            svc.snapshot_cache.put_many(
                [
                    QuotaSnapshot(
                        station_id="st-slow",
                        ok=True,
                        remaining=42.5,
                        total=100.0,
                        used=57.5,
                        display_type="CNY",
                        symbol="¥",
                        checked_at=stale_at,
                    )
                ],
                updated_at=stale_at,
            )

            probe_started = asyncio.Event()

            async def slow_refresh_all(*_args, **_kwargs):
                probe_started.set()
                await asyncio.sleep(5)
                return svc.snapshot_cache.all()[0]

            api = ModelWebAPI(ctrl)

            async def fake_auth(allow_query_keys=()):
                return (ctrl.session, NS(), NS(), None)

            native_req = Request({"type": "http", "method": "GET", "path": "/astrbot_plugin_private_companion/model/balance", "headers": [], "query_string": b""})
            with (
                patch.object(api, "_run_authorized_read", side_effect=fake_auth),
                patch.object(svc, "refresh_all", side_effect=slow_refresh_all),
                patch("astrbot_host.model_api.request", PluginRequest(native_req, username="admin")),
            ):
                t0 = monotonic()
                res = await api.balance()
                elapsed_ms = (monotonic() - t0) * 1000.0

            self.assertEqual(res["status"], "ok", res)
            self.assertTrue(res["data"]["available"])
            self.assertEqual(Decimal(str(res["data"]["amount"])), Decimal("42.50"))
            self.assertTrue(res["data"]["background_refresh_scheduled"])
            self.assertLess(elapsed_ms, 100.0, f"GET /model/balance blocked for {elapsed_ms:.1f}ms")
            await close_quota_watch_services(ctrl)


class MainThreadOffloadAndQueryPlanTests(unittest.IsolatedAsyncioTestCase):
    async def test_perception_read_apis_offload_sync_sqlite_off_main_thread(self):
        temporary = tempfile.TemporaryDirectory(prefix="companion-offload-")
        self.addCleanup(temporary.cleanup)
        tmp = temporary.name
        native = support.WebContext()
        types = support.NativeAdapterTypes("4.27.2", support.FakeEvent, support.FakeProvider, NS, NS, support.FakeReverseApi)
        controller = support.AstrBotStagingController(
            native, support.host_config(), Path(tmp), native_types=types, now=lambda: support.NOW
        )
        self.addAsyncCleanup(controller.terminate)
        controller.register_routes()
        (await controller.initialize_profile()).unwrap()
        (await controller.start()).unwrap()
        # Do not let native service boot overlap the cold HTTP measurement.
        await _wait_for_native_extension_boot(controller)
        routes = {(p, m[0]): h for p, h, m, _ in native.registered_web_apis}

        loop_tid = threading.get_ident()
        seen_threads = {}

        async def call_get(route):
            req = Request({"type": "http", "method": "GET", "path": route, "headers": [], "query_string": b""})
            with bind_request_context(PluginRequest(req, username="admin")):
                return await routes[(route, "GET")]()

        # 1. GET /extensions runs _snapshot off event loop thread
        from astrbot_host.native_extension_api import NativeExtensionWebAPI, PREFIX as EXT_PREFIX

        orig_ext_snap = NativeExtensionWebAPI._snapshot

        @staticmethod
        def track_ext(registry, name, service):
            seen_threads["extensions"] = threading.get_ident()
            return orig_ext_snap(registry, name, service)

        with patch.object(NativeExtensionWebAPI, "_snapshot", track_ext):
            res_ext = await call_get(EXT_PREFIX)
        self.assertEqual(res_ext["status"], "ok", res_ext)
        self.assertNotEqual(seen_threads.get("extensions"), loop_tid)

        # 2. GET /host-options/balance runs _view off event loop thread
        from astrbot_host.host_options_api import HostOptionsWebAPI, PREFIX as HOST_PREFIX

        orig_host_view = HostOptionsWebAPI._view

        def track_host(self_api):
            seen_threads["host_options"] = threading.get_ident()
            return orig_host_view(self_api)

        with patch.object(HostOptionsWebAPI, "_view", track_host):
            res_host = await call_get(HOST_PREFIX + "/balance")
        self.assertEqual(res_host["status"], "ok", res_host)
        self.assertNotEqual(seen_threads.get("host_options"), loop_tid)

        # 3. GET /screen-access and /screen-access/last-observation run off event loop thread
        from astrbot_host.screen_access_api import PREFIX as SCREEN_PREFIX
        from companion_v2.capabilities.screen_access import ScreenAccess
        from companion_v2.screen.review import ScreenObservationReview

        orig_screen_status = ScreenAccess.status

        def track_screen(self_s, *args, **kwargs):
            seen_threads["screen_access"] = threading.get_ident()
            return orig_screen_status(self_s, *args, **kwargs)

        orig_obs_latest = ScreenObservationReview.latest

        def track_obs(self_o, *args, **kwargs):
            seen_threads["screen_obs"] = threading.get_ident()
            return orig_obs_latest(self_o, *args, **kwargs)

        with (
            patch.object(ScreenAccess, "status", track_screen),
            patch.object(ScreenObservationReview, "latest", track_obs),
        ):
            res_screen = await call_get(SCREEN_PREFIX)
            res_obs = await call_get(SCREEN_PREFIX + "/last-observation")
        self.assertEqual(res_screen["status"], "ok", res_screen)
        self.assertEqual(res_obs["status"], "ok", res_obs)
        self.assertNotEqual(seen_threads.get("screen_access"), loop_tid)
        self.assertNotEqual(seen_threads.get("screen_obs"), loop_tid)

        # 4. GET /model embeds voice_projection & image_projection
        res_model = await call_get("/astrbot_plugin_private_companion/model")
        self.assertEqual(res_model["status"], "ok", res_model)
        self.assertIn("voice_projection", res_model["data"])
        self.assertIn("image_projection", res_model["data"])

    def test_mobile_together_uses_indexed_range_query_not_like_full_scan(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.execute("CREATE TABLE runtime_metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        s1 = ScopeRef("inst", "qq", ScopeKind.PRIVATE, "u1", "bot-1", "a", "conv-1", "sess-1")
        s2 = ScopeRef("inst", "qq", ScopeKind.PRIVATE, "u2", "bot-1", "a", "conv-2", "sess-2")
        conn.executemany(
            "INSERT INTO runtime_metadata VALUES (?, ?)",
            [
                ("host.multi.active:p1", encode(s1)),
                ("host.multi.active:p2", encode(s2)),
                ("host.multi.active;unrelated", "{}"),
                ("other.key", "{}"),
            ],
        )

        queries = []

        class StubRuntime:
            def read_all(self, sql, params=()):
                queries.append((sql, params))
                return conn.execute(sql, params).fetchall()

        bridge = MobileTogetherBridge(
            NS(
                _multi_host=True,
                settings=NS(targets=()),
                runtime=StubRuntime(),
                session=NS(),
            )
        )
        with (
            patch.object(bridge, "_running_session", return_value=NS()),
            patch.object(bridge, "_target_context", side_effect=lambda uid: uid),
        ):
            result = bridge.pairing_candidates()

        self.assertEqual(result, ("u1", "u2"))
        self.assertEqual(len(queries), 1)
        sql, params = queries[0]
        self.assertNotIn("LIKE", sql.upper())
        self.assertEqual(params, ("host.multi.active:", "host.multi.active;"))
        plan = " ".join(str(r["detail"]) for r in conn.execute("EXPLAIN QUERY PLAN " + sql, params).fetchall())
        self.assertIn("SEARCH", plan.upper())
        self.assertNotIn("SCAN", plan.upper())

    def test_proactive_service_runs_duplicate_reason_outside_write_transaction(self):
        # Static AST verification that _commit_generated_contact_sync and _commit_judged_contact_sync
        # perform _duplicate_reason before entering self.runtime.transaction().
        source = (REPO_ROOT / "companion_v2" / "proactive" / "service.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        checked = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name in (
                "_commit_generated_contact_sync",
                "_commit_judged_contact_sync",
            ):
                inside_txn_dups = []
                outside_txn_dups = []
                for stmt in node.body:
                    is_txn = (
                        isinstance(stmt, ast.With)
                        and any(
                            isinstance(item.context_expr, ast.Call)
                            and isinstance(item.context_expr.func, ast.Attribute)
                            and item.context_expr.func.attr == "transaction"
                            for item in stmt.items
                        )
                    )
                    for sub in ast.walk(stmt):
                        if isinstance(sub, ast.Attribute) and sub.attr == "_duplicate_reason":
                            (inside_txn_dups if is_txn else outside_txn_dups).append(sub.lineno)
                checked[node.name] = (outside_txn_dups, inside_txn_dups)
        self.assertEqual(set(checked), {"_commit_generated_contact_sync", "_commit_judged_contact_sync"})
        for name, (outside, inside) in checked.items():
            self.assertGreater(len(outside), 0, f"{name} must check _duplicate_reason before transaction()")
            self.assertEqual(inside, [], f"{name} must never invoke _duplicate_reason inside transaction()")

    def test_companion_v2_ast_purity_allows_required_lazy_host_adapters(self):
        checked_dirs = ("role_work", "conversation", "agenda", "references", "host", "proactive", "model_gateway", "capabilities", "execution", "screen", "together", "decision", "delivery")
        allowed_lazy_adapters = {
            "astrbot_host.core_reply_perception",
            "astrbot_host.native_extensions.image_native.types",
        }
        violations = []
        for sub in checked_dirs:
            sub_dir = REPO_ROOT / "companion_v2" / sub
            if not sub_dir.exists():
                continue
            for py_file in sorted(sub_dir.rglob("*.py")):
                tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        for alias in node.names:
                            top = alias.name.split(".")[0]
                            if top in ("astrbot", "astrbot_host") and alias.name not in allowed_lazy_adapters:
                                violations.append(f"{py_file.relative_to(REPO_ROOT)}:{node.lineno}: import {alias.name}")
                    elif isinstance(node, ast.ImportFrom) and node.module:
                        top = node.module.split(".")[0]
                        if top in ("astrbot", "astrbot_host") and node.module not in allowed_lazy_adapters:
                            violations.append(f"{py_file.relative_to(REPO_ROOT)}:{node.lineno}: from {node.module}")
        self.assertEqual(violations, [], f"companion_v2 host import violations: {violations}")


class DashboardSummaryBFFTests(unittest.IsolatedAsyncioTestCase):
    async def test_dashboard_summary_aggregates_all_sections_fast_zero_network_and_caches(self):
        temporary = tempfile.TemporaryDirectory(prefix="companion-bff-summary-")
        self.addCleanup(temporary.cleanup)
        tmp = temporary.name
        native = support.WebContext()
        types = support.NativeAdapterTypes(
            "4.27.2", support.FakeEvent, support.FakeProvider, NS, NS, support.FakeReverseApi
        )
        controller = support.AstrBotStagingController(
            native, support.host_config(), Path(tmp), native_types=types, now=lambda: support.NOW
        )
        self.addAsyncCleanup(controller.terminate)
        controller.register_routes()
        (await controller.initialize_profile()).unwrap()
        (await controller.start()).unwrap()
        # Do not let native service boot overlap the cold HTTP measurement.
        await _wait_for_native_extension_boot(controller)
        routes = {(p, m[0]): h for p, h, m, _ in native.registered_web_apis}

        summary_route = PERCEPTION_PREFIX + "/dashboard-summary"
        self.assertIn((summary_route, "GET"), routes)

        async def call_get(route, query_string="", username="admin"):
            req = Request({
                "type": "http",
                "method": "GET",
                "path": route,
                "headers": [],
                "query_string": query_string.encode("utf-8"),
            })
            with bind_request_context(PluginRequest(req, username=username)):
                return await routes[(route, "GET")]()

        # Verify weather port and semantic thumbnail decoder are NEVER awaited/invoked over network/PIL.
        network_calls = 0

        class BlockingWeatherPort:
            provider = "blocking-weather"

            async def fetch(self, _location):
                nonlocal network_calls
                network_calls += 1
                await asyncio.sleep(5)
                raise AssertionError("dashboard-summary must never await external weather fetch")

        app = controller.session.application
        if getattr(app, "calendar_planning", None) is not None:
            app.calendar_planning.weather_port = BlockingWeatherPort()

        from astrbot_host.semantic_api import SemanticWebAPI

        from companion_v2.conversation import native_reply_diagnostics

        with (patch.object(SemanticWebAPI, "reaction_thumbnail", side_effect=AssertionError("must not decode PIL thumbnails")),
              patch.object(native_reply_diagnostics, "recent",
                           side_effect=AssertionError("summary must only read voice settings")) as recent):
            t0 = perf_counter()
            cold = await call_get(summary_route)
            cold_ms = (perf_counter() - t0) * 1000.0

            t1 = perf_counter()
            warm = await call_get(summary_route)
            warm_ms = (perf_counter() - t1) * 1000.0
            recent.assert_not_called()

        self.assertEqual(cold["status"], "ok", cold)
        self.assertEqual(warm["status"], "ok", warm)
        self.assertEqual(network_calls, 0, "dashboard-summary must perform zero external network calls")
        # The first window request can bind a dashboard identity and scan window diagnostics.
        # The compact role benchmark below retains the tighter cold-read budget.
        self.assertLess(cold_ms, 300.0, f"cold window dashboard-summary took {cold_ms:.1f}ms")
        self.assertLess(warm_ms, 30.0, f"warm cached dashboard-summary took {warm_ms:.1f}ms")

        data = cold["data"]
        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(data["errors"], {})
        for key in (
            "native_perception",
            "runtime",
            "model",
            "extensions",
            "huawei_health",
            "materials",
            "balance_config",
            "balance_status",
            "recalls",
        ):
            self.assertIn(key, data, f"missing summary section: {key}")
            self.assertIsNotNone(data[key], f"summary section {key} must be populated")
        self.assertIn("voice_projection", data["model"])
        self.assertIn("image_projection", data["model"])
        self.assertIn("calendar", data["runtime"])
        self.assertIn("weather", data["runtime"])
        self.assertIn("service_balance", data["balance_config"])

        # Unauthorized callers must be rejected even when cache is warm.
        unauth = await call_get(summary_route, username="")
        self.assertEqual(unauth["status"], "error")
        self.assertEqual(unauth["message"], "dashboard_identity_required")

        # Fast SQL semantic summary endpoint (?summary=1) must also skip PIL thumbnail decoding.
        sem_route = "/astrbot_plugin_private_companion/semantic"
        with patch.object(SemanticWebAPI, "reaction_thumbnail", side_effect=AssertionError("summary=1 must not decode thumbnails")):
            t2 = monotonic()
            sem_res = await call_get(sem_route, query_string="global=1&summary=1")
            sem_ms = (monotonic() - t2) * 1000.0
        self.assertEqual(sem_res["status"], "ok", sem_res)
        self.assertLess(sem_ms, 50.0, f"GET /semantic?summary=1 took {sem_ms:.1f}ms")

        # Explicit ?refresh=1 bypasses cache cleanly.
        refreshed = await call_get(summary_route, query_string="refresh=1")
        self.assertEqual(refreshed["status"], "ok", refreshed)
        self.assertEqual(refreshed["data"]["schema_version"], 1)

    async def test_dashboard_summary_compact_payload_bound_skips_heavy_probes_and_emits_utf8_etag(self):
        temporary = tempfile.TemporaryDirectory(prefix="companion-bff-compact-")
        self.addCleanup(temporary.cleanup)
        tmp = temporary.name
        native = support.WebContext()
        types = support.NativeAdapterTypes(
            "4.27.2", support.FakeEvent, support.FakeProvider, NS, NS, support.FakeReverseApi
        )
        controller = support.AstrBotStagingController(
            native, support.host_config(), Path(tmp), native_types=types, now=lambda: support.NOW
        )
        self.addAsyncCleanup(controller.terminate)
        controller.register_routes()
        (await controller.initialize_profile()).unwrap()
        (await controller.start()).unwrap()
        await _wait_for_native_extension_boot(controller)
        routes = {(p, m[0]): h for p, h, m, _ in native.registered_web_apis}

        session = controller.session
        app = session.application
        context = session.profile.target
        from astrbot_host.management_identity import dashboard_operator
        from astrbot_host.perception_summary_cache import invalidate_perception_cache
        from companion_v2.proactive.management import ContactManagement
        from companion_v2.role_work.state.management import StateManagement

        operator = dashboard_operator(controller.runtime, "admin", at=controller.now())
        cs = ContactManagement(app, context).status(operator).unwrap()["settings"]
        news_events = app.contact_schedule.news_events
        port = news_events._source(NS(values=cs), context)
        fp = news_events.source_fingerprint(port)
        # Seed 10 realistic articles each with ~9 KB full_text (~90 KB total raw text)
        seeded_items = [
            {
                "title": f"科技前沿日报第{i}条",
                "summary": f"第{i}条精炼新闻摘要，便于总览快速浏览。",
                "full_text": f"正文段落{i}：" + ("这是完整的深度长文内容，不应当出现在总览首包里。" * 120),
                "url": f"https://news.example.test/item-{i}",
                "published_at": support.NOW.isoformat(),
                "source": "测试新闻源",
                "category": "科技",
            }
            for i in range(10)
        ]
        seeded_doc = {
            "source_fingerprint": fp,
            "last_attempt_at": support.NOW.isoformat(),
            "last_checked_at": support.NOW.isoformat(),
            "last_success_at": support.NOW.isoformat(),
            "failure": None,
            "item_count": len(seeded_items),
            "items": seeded_items,
            "candidate": False,
        }
        with app.runtime.transaction() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO runtime_metadata(key, value) VALUES (?, ?)",
                ("proactive.news.status:" + context.key, json.dumps(seeded_doc, ensure_ascii=False)),
            )
            if port is not None:
                conn.execute(
                    "INSERT OR REPLACE INTO runtime_metadata(key, value) VALUES (?, ?)",
                    (news_events._feed_cache_key(port), json.dumps(seeded_doc, ensure_ascii=False)),
                )
        invalidate_perception_cache(controller)

        summary_route = PERCEPTION_PREFIX + "/dashboard-summary"

        async def call_asgi(route, query_string="", if_none_match=""):
            headers = [(b"if-none-match", if_none_match.encode("utf-8"))] if if_none_match else []
            req = Request({
                "type": "http",
                "method": "GET",
                "path": route,
                "headers": headers,
                "query_string": query_string.encode("utf-8"),
                "app": object(),
            })
            with bind_request_context(PluginRequest(req, username="admin")):
                return await routes[(route, "GET")]()

        # Verify dashboard-summary never calls heavy StateManagement.status() (write-txn grant sync + calendar inventory)
        with patch.object(
            StateManagement, "status", side_effect=AssertionError("dashboard-summary must not call StateManagement.status()")
        ):
            t0 = perf_counter()
            cold_resp = await call_asgi(summary_route, "scope=role&layer=role")
            cold_ms = (perf_counter() - t0) * 1000.0

            t1 = perf_counter()
            warm_resp = await call_asgi(summary_route, "scope=role&layer=role")
            warm_ms = (perf_counter() - t1) * 1000.0

            etag = cold_resp.headers.get("etag") or cold_resp.headers.get("ETag")
            not_mod = await call_asgi(summary_route, "scope=role&layer=role", if_none_match=etag)

        self.assertEqual(cold_resp.status_code, 200)
        self.assertEqual(warm_resp.status_code, 200)
        self.assertEqual(not_mod.status_code, 304)
        self.assertLess(cold_ms, 150.0, f"cold compact dashboard-summary took {cold_ms:.1f}ms (target <150ms)")
        self.assertLess(warm_ms, 15.0, f"warm cached dashboard-summary took {warm_ms:.1f}ms (target <15ms)")

        wire_bytes = cold_resp.body
        # Must emit raw UTF-8 JSON (no \uXXXX inflation) and stay well under 45 KB even with 90 KB news full_text seeded!
        self.assertNotIn(b"\\u", wire_bytes[:4096], "ASGI response must emit UTF-8 JSON without ensure_ascii inflation")
        self.assertLess(len(wire_bytes), 45_000, f"compact dashboard-summary wire size {len(wire_bytes)}B exceeds 45KB bound")

        parsed = json.loads(wire_bytes.decode("utf-8"))
        data = parsed["data"]
        self.assertEqual(data["errors"], {})

        # Model overview must strip giant prompt_sections / prompt_layers / default_prompt
        self.assertGreater(len(data["model"]["tasks"]), 0)
        for task in data["model"]["tasks"]:
            self.assertNotIn("prompt_sections", task)
            self.assertNotIn("prompt_layers", task)
            self.assertNotIn("default_prompt", task)
            self.assertIn("provider", task["fields"])

        # News diagnostic & materials in summary must strip 90 KB full_text and mark has_full_text=True
        diag_items = data["native_perception"]["news"]["diagnostic"]["items"]
        self.assertEqual(len(diag_items), 10)
        self.assertNotIn("full_text", diag_items[0])
        self.assertTrue(diag_items[0].get("has_full_text"))

        self.assertTrue(data["materials"].get("compact"))
        mat_news = [it for it in data["materials"]["items"] if it.get("url")]
        if mat_news:
            self.assertNotIn("full_text", mat_news[0])
            self.assertTrue(mat_news[0].get("has_full_text"))

        # Reality extension overview must strip 15 KB config schema
        reality_ext = data["extensions"].get("extensions", {}).get("reality", {})
        if reality_ext:
            self.assertNotIn("schema", reality_ext)

        # Full /perception-native/materials and /perception-native still preserve full_text for detail drawers!
        full_mat_resp = await call_asgi(PERCEPTION_PREFIX + "/materials")
        full_mat = full_mat_resp if isinstance(full_mat_resp, dict) else json.loads(full_mat_resp.body.decode("utf-8"))
        full_mat_news = [it for it in full_mat["data"]["items"] if it.get("url")]
        if full_mat_news:
            self.assertIn("full_text", full_mat_news[0])

        full_native_resp = await call_asgi(PERCEPTION_PREFIX)
        full_native = full_native_resp if isinstance(full_native_resp, dict) else json.loads(full_native_resp.body.decode("utf-8"))
        self.assertIn("full_text", full_native["data"]["news"]["diagnostic"]["items"][0])

    async def test_dashboard_summary_route_priority_epoch_auth_cache_fail_closed_and_prewarm(self):
        temporary = tempfile.TemporaryDirectory(prefix="companion-bff-r4-")
        self.addCleanup(temporary.cleanup)
        tmp = temporary.name
        native = support.WebContext()
        types = support.NativeAdapterTypes(
            "4.27.2", support.FakeEvent, support.FakeProvider, NS, NS, support.FakeReverseApi
        )
        controller = support.AstrBotStagingController(
            native, support.host_config(), Path(tmp), native_types=types, now=lambda: support.NOW
        )
        self.addAsyncCleanup(controller.terminate)
        controller.register_routes()
        (await controller.initialize_profile()).unwrap()
        (await controller.start()).unwrap()
        await asyncio.sleep(0.1)

        # 1. dashboard-summary must be registered at index 0 so linear route matchers never thrash re._cache.
        summary_route = PERCEPTION_PREFIX + "/dashboard-summary"
        registered_paths = [p for p, _, _, _ in native.registered_web_apis]
        self.assertEqual(registered_paths[0], summary_route)
        routes = {(p, m[0]): h for p, h, m, _ in native.registered_web_apis}

        async def call_asgi(route, query_string="", username="admin"):
            req = Request({
                "type": "http",
                "method": "GET",
                "path": route,
                "headers": [],
                "query_string": query_string.encode("utf-8"),
                "app": object(),
            })
            with bind_request_context(PluginRequest(req, username=username)):
                return await routes[(route, "GET")]()

        # 2. Non-blocking prewarm primes the dashboard-summary cache so the very first HTTP GET is a fast warm hit.
        from astrbot_host.management_identity import dashboard_operator
        from astrbot_host.perception_summary_cache import invalidate_perception_cache
        from companion_v2.identity_policy.models import AuthorizationTier
        from companion_v2.identity_policy.object_access import ObjectAccessPolicy

        op = dashboard_operator(controller.runtime, "admin", at=controller.now())
        invalidate_perception_cache(controller)
        task = NativePerceptionWebAPI.schedule_prewarm(controller, username="admin", delay_seconds=0.0)
        self.assertIsNotNone(task)
        await task

        # First HTTP GET after prewarm must hit the pre-warmed summary cache without rebuilding and finish <15ms.
        with patch.object(
            NativePerceptionWebAPI,
            "_build_dashboard_summary",
            side_effect=AssertionError("first GET after prewarm must hit pre-warmed cache"),
        ):
            t_first = perf_counter()
            first_resp = await call_asgi(summary_route, "scope=window&layer=window")
            first_ms = (perf_counter() - t_first) * 1000.0
        self.assertEqual(first_resp.status_code, 200)
        self.assertLess(first_ms, 15.0, f"first GET after prewarm took {first_ms:.2f}ms")

        with patch("astrbot_host.native_perception_api.dashboard_operator", side_effect=AssertionError("warm hit must use epoch-guarded auth cache")):
            t0 = perf_counter()
            warm_resp = await call_asgi(summary_route, "scope=window&layer=window")
            warm_ms = (perf_counter() - t0) * 1000.0
        self.assertEqual(warm_resp.status_code, 200)
        self.assertLess(warm_ms, 10.0, f"warm dashboard-summary with epoch auth cache took {warm_ms:.2f}ms")

        # 3. Fail-closed: downgrading the operator tier immediately bumps _table_write_epochs and rejects cached access!
        policy = ObjectAccessPolicy(controller.runtime)
        policy.set_tier(op.subject, AuthorizationTier.STANDARD, expected_revision=policy.revision, observed_at=controller.now())
        denied = await call_asgi(summary_route, "scope=window&layer=window")
        self.assertIsInstance(denied, dict)
        self.assertEqual(denied["status"], "error")
        self.assertEqual(denied["message"], "core_access_required")

        # 4. Pending delayed prewarm task is cancelled cleanly on terminate() with zero leaked tasks.
        pending = NativePerceptionWebAPI.schedule_prewarm(controller, username="admin", delay_seconds=30.0)
        self.assertIsNotNone(pending)
        await controller.terminate()
        self.assertTrue(pending.done())

    async def test_dashboard_summary_isolates_cache_slots_across_operators_and_policy_epochs(self):
        temporary = tempfile.TemporaryDirectory(prefix="companion-bff-rbac-")
        self.addCleanup(temporary.cleanup)
        tmp = temporary.name
        native = support.WebContext()
        types = support.NativeAdapterTypes(
            "4.27.2", support.FakeEvent, support.FakeProvider, NS, NS, support.FakeReverseApi
        )
        controller = support.AstrBotStagingController(
            native, support.host_config(), Path(tmp), native_types=types, now=lambda: support.NOW
        )
        self.addAsyncCleanup(controller.terminate)
        controller.register_routes()
        (await controller.initialize_profile()).unwrap()
        (await controller.start()).unwrap()
        await asyncio.sleep(0.1)
        routes = {(p, m[0]): h for p, h, m, _ in native.registered_web_apis}
        summary_route = PERCEPTION_PREFIX + "/dashboard-summary"

        async def call_asgi(query_string="scope=window&layer=window", username="admin_a"):
            req = Request({
                "type": "http",
                "method": "GET",
                "path": summary_route,
                "headers": [],
                "query_string": query_string.encode("utf-8"),
                "app": object(),
            })
            with bind_request_context(PluginRequest(req, username=username)):
                return await routes[(summary_route, "GET")]()

        from astrbot_host.management_identity import dashboard_operator
        from astrbot_host.perception_summary_cache import (
            auth_policy_epoch,
            build_dashboard_summary_key,
            bump_auth_policy_epoch,
            invalidate_perception_cache,
        )
        from companion_v2.configuration.models import ConfigLayer
        from companion_v2.identity_policy.models import AuthorizationTier
        from companion_v2.identity_policy.object_access import ObjectAccessPolicy
        from companion_v2.identity_policy.repository import PersistentIdentityDirectory

        op_a = dashboard_operator(controller.runtime, "admin_a", at=controller.now())
        op_b = dashboard_operator(controller.runtime, "admin_b", at=controller.now())
        op_low = dashboard_operator(controller.runtime, "operator_low", at=controller.now())
        policy = ObjectAccessPolicy(controller.runtime)
        policy.set_tier(
            op_low.subject, AuthorizationTier.STANDARD,
            expected_revision=policy.revision, observed_at=controller.now(),
        )
        invalidate_perception_cache(controller)

        # 1. Verify canonical summary_key strictly differentiates binding_id, role/tier, and policy epoch.
        context = controller.session.profile.target
        key_a = build_dashboard_summary_key(
            controller.runtime, controller, context, "window", ConfigLayer.WINDOW, op_a, tier="core"
        )
        key_b = build_dashboard_summary_key(
            controller.runtime, controller, context, "window", ConfigLayer.WINDOW, op_b, tier="core"
        )
        key_a_std = build_dashboard_summary_key(
            controller.runtime, controller, context, "window", ConfigLayer.WINDOW, op_a, tier="standard"
        )
        self.assertIsNotNone(key_a)
        self.assertIsNotNone(key_b)
        self.assertNotEqual(key_a, key_b, "distinct operators must never share a summary cache slot")
        self.assertNotEqual(key_a, key_a_std, "distinct operator tiers/roles must never share a cache slot")
        self.assertIsNone(
            build_dashboard_summary_key(
                controller.runtime, controller, context, "window", ConfigLayer.WINDOW, None, tier="core"
            ),
            "missing operator identity must fail closed as uncacheable",
        )

        # 2. Live HTTP check: warming admin_a must NEVER let admin_b or operator_low hit admin_a's slot.
        built_for = []
        orig_build = NativePerceptionWebAPI._build_dashboard_summary

        async def track_build(self_api, *args, **kwargs):
            built_for.append(kwargs["operator"].binding_id)
            return await orig_build(self_api, *args, **kwargs)

        with patch.object(NativePerceptionWebAPI, "_build_dashboard_summary", track_build):
            resp_a1 = await call_asgi(username="admin_a")
            self.assertEqual(resp_a1.status_code, 200)
            self.assertEqual(built_for, [op_a.binding_id])

            # Same operator hits warm cache without rebuilding.
            resp_a2 = await call_asgi(username="admin_a")
            self.assertEqual(resp_a2.status_code, 200)
            self.assertEqual(built_for, [op_a.binding_id])

            # Second operator (even CORE) must compute into its own isolated cache slot.
            resp_b1 = await call_asgi(username="admin_b")
            self.assertEqual(resp_b1.status_code, 200)
            self.assertEqual(built_for, [op_a.binding_id, op_b.binding_id])

            # Low-privilege operator must be rejected fail-closed even while A & B caches are warm.
            denied_low = await call_asgi(username="operator_low")
            self.assertIsInstance(denied_low, dict)
            self.assertEqual(denied_low["status"], "error")
            self.assertEqual(denied_low["message"], "core_access_required")
            self.assertEqual(len(built_for), 2)

            # Bumping controller policy epoch immediately invalidates A's slot and changes summary_key.
            key_a_before_bump = build_dashboard_summary_key(
                controller.runtime, controller, context, "window", ConfigLayer.WINDOW, op_a, tier="core"
            )
            bump_auth_policy_epoch(controller)
            key_a_after_bump = build_dashboard_summary_key(
                controller.runtime, controller, context, "window", ConfigLayer.WINDOW, op_a, tier="core"
            )
            self.assertNotEqual(key_a_before_bump, key_a_after_bump)
            resp_a3 = await call_asgi(username="admin_a")
            self.assertEqual(resp_a3.status_code, 200)
            self.assertEqual(len(built_for), 3, "policy epoch bump must immediately invalidate cached summary")

        # 3. Revoking admin_b's identity binding bumps SQLite auth_policy_epoch and denies cached reads immediately.
        epoch_before_revoke = auth_policy_epoch(controller.runtime)
        identities = PersistentIdentityDirectory(controller.runtime)
        identities.revoke_binding(
            op_b.binding_id,
            revoked_at=controller.now(),
            expected_revision=identities.revision,
        )
        epoch_after_revoke = auth_policy_epoch(controller.runtime)
        self.assertNotEqual(epoch_before_revoke, epoch_after_revoke)
        denied_revoked = await call_asgi(username="admin_b")
        self.assertIsInstance(denied_revoked, dict)
        self.assertEqual(denied_revoked["status"], "error")
        self.assertEqual(denied_revoked["message"], "binding_revoked")

        # 4. Prewarm for admin_a only warms admin_a; admin_c (new CORE admin) must not hit admin_a's prewarmed slot.
        op_c = dashboard_operator(controller.runtime, "admin_c", at=controller.now())
        invalidate_perception_cache(controller)
        pw_task = NativePerceptionWebAPI.schedule_prewarm(controller, username="admin_a", delay_seconds=0.0)
        self.assertIsNotNone(pw_task)
        await pw_task

        built_after_pw = []

        async def track_after_pw(self_api, *args, **kwargs):
            built_after_pw.append(kwargs["operator"].binding_id)
            return await orig_build(self_api, *args, **kwargs)

        with patch.object(NativePerceptionWebAPI, "_build_dashboard_summary", track_after_pw):
            hit_a = await call_asgi(username="admin_a")
            self.assertEqual(hit_a.status_code, 200)
            self.assertEqual(built_after_pw, [], "admin_a should hit its own prewarmed slot")
            miss_c = await call_asgi(username="admin_c")
            self.assertEqual(miss_c.status_code, 200)
            self.assertEqual(built_after_pw, [op_c.binding_id], "admin_c must not reuse admin_a's prewarmed slot")

    async def test_dashboard_summary_prewarm_cancelled_and_drained_cleanly_on_terminate_zero_orphans(self):
        temporary = tempfile.TemporaryDirectory(prefix="companion-bff-shutdown-")
        self.addCleanup(temporary.cleanup)
        tmp = temporary.name
        native = support.WebContext()
        types = support.NativeAdapterTypes(
            "4.27.2", support.FakeEvent, support.FakeProvider, NS, NS, support.FakeReverseApi
        )
        controller = support.AstrBotStagingController(
            native, support.host_config(), Path(tmp), native_types=types, now=lambda: support.NOW
        )
        controller.register_routes()
        (await controller.initialize_profile()).unwrap()
        (await controller.start()).unwrap()
        await asyncio.sleep(0.1)

        from astrbot_host.management_identity import dashboard_operator
        from astrbot_host.perception_summary_cache import active_prewarm_tasks, invalidate_perception_cache

        dashboard_operator(controller.runtime, "admin_a", at=controller.now())
        dashboard_operator(controller.runtime, "admin_b", at=controller.now())
        invalidate_perception_cache(controller)

        loop = asyncio.get_running_loop()
        loop_exceptions = []
        orig_handler = loop.get_exception_handler()
        loop.set_exception_handler(lambda _lp, ctx: loop_exceptions.append(ctx))
        self.addCleanup(loop.set_exception_handler, orig_handler)

        # Simulate an active in-flight worker thread inside prewarm when terminate() fires.
        worker_entered = threading.Event()
        worker_exited = threading.Event()
        runtime_closed_after_worker_exit = []

        orig_resolve = NativePerceptionWebAPI._resolve_existing_dashboard_operator_with_tier

        def slow_resolve(runtime, username, observed_at):
            worker_entered.set()
            # Keep the worker briefly occupied inside the prewarm thread to verify clean drain before DB close.
            threading.Event().wait(0.08)
            try:
                return orig_resolve(runtime, username, observed_at)
            finally:
                worker_exited.set()

        orig_rt_close = controller.runtime.close

        def tracked_close():
            runtime_closed_after_worker_exit.append(worker_exited.is_set())
            return orig_rt_close()

        with (
            patch.object(NativePerceptionWebAPI, "_resolve_existing_dashboard_operator_with_tier", staticmethod(slow_resolve)),
            patch.object(controller.runtime, "close", tracked_close),
        ):
            t_active = NativePerceptionWebAPI.schedule_prewarm(controller, username="admin_a", delay_seconds=0.0)
            t_delayed = NativePerceptionWebAPI.schedule_prewarm(controller, username="admin_b", delay_seconds=30.0)
            self.assertIsNotNone(t_active)
            self.assertIsNotNone(t_delayed)
            self.assertEqual(len(active_prewarm_tasks(controller)), 2)

            # Wait until the active prewarm task actually enters its worker thread.
            entered = await asyncio.to_thread(worker_entered.wait, 2.0)
            self.assertTrue(entered, "prewarm worker thread should start before terminate()")

            await controller.terminate()

        self.assertTrue(t_active.done(), "in-flight prewarm task must be done after terminate()")
        self.assertTrue(t_delayed.done(), "delayed prewarm task must be cancelled and done after terminate()")
        self.assertEqual(active_prewarm_tasks(controller), (), "managed prewarm task set must be empty after terminate()")
        self.assertTrue(worker_exited.is_set(), "prewarm worker thread must be fully drained during terminate()")
        if runtime_closed_after_worker_exit:
            self.assertTrue(
                all(runtime_closed_after_worker_exit),
                "SQLite runtime must close only AFTER active prewarm worker threads have exited",
            )
        # Scheduling after terminate must refuse and spawn 0 tasks.
        self.assertIsNone(NativePerceptionWebAPI.schedule_prewarm(controller, username="admin_a", delay_seconds=0.0))
        self.assertEqual(active_prewarm_tasks(controller), ())

        # Yield once to surface any delayed unretrieved task exceptions.
        await asyncio.sleep(0.02)
        self.assertEqual(loop_exceptions, [], f"unexpected orphan task exceptions on terminate: {loop_exceptions}")

    async def test_dashboard_summary_concurrent_single_flight_sub_ms_warm_hit_and_payload_slimming(self):
        temporary = tempfile.TemporaryDirectory(prefix="companion-bff-sf-")
        self.addCleanup(temporary.cleanup)
        tmp = temporary.name
        native = support.WebContext()
        types = support.NativeAdapterTypes(
            "4.27.2", support.FakeEvent, support.FakeProvider, NS, NS, support.FakeReverseApi
        )
        controller = support.AstrBotStagingController(
            native, support.host_config(), Path(tmp), native_types=types, now=lambda: support.NOW
        )
        self.addAsyncCleanup(controller.terminate)
        controller.register_routes()
        (await controller.initialize_profile()).unwrap()
        (await controller.start()).unwrap()
        await asyncio.sleep(0.1)
        routes = {(p, m[0]): h for p, h, m, _ in native.registered_web_apis}
        summary_route = PERCEPTION_PREFIX + "/dashboard-summary"

        from astrbot_host.management_identity import dashboard_operator
        from astrbot_host.perception_summary_cache import invalidate_perception_cache
        from companion_v2.proactive.management import ContactManagement

        # Seed heavy news articles (~90 KB full_text) to verify dramatic payload slimming vs full endpoints.
        session = controller.session
        app = session.application
        context = session.profile.target
        op_a = dashboard_operator(controller.runtime, "admin_a", at=controller.now())
        op_b = dashboard_operator(controller.runtime, "admin_b", at=controller.now())
        cs = ContactManagement(app, context).status(op_a).unwrap()["settings"]
        news_events = app.contact_schedule.news_events
        port = news_events._source(NS(values=cs), context)
        fp = news_events.source_fingerprint(port)
        seeded_items = [
            {
                "title": f"日报主题{i}",
                "summary": f"第{i}条精炼摘要。",
                "full_text": f"长文{i}：" + ("这是仅在详情抽屉按需读取的正文内容。" * 140),
                "url": f"https://news.example.test/sf-{i}",
                "published_at": support.NOW.isoformat(),
                "source": "测试源",
                "category": "综合",
            }
            for i in range(10)
        ]
        seeded_doc = {
            "source_fingerprint": fp,
            "last_attempt_at": support.NOW.isoformat(),
            "last_checked_at": support.NOW.isoformat(),
            "last_success_at": support.NOW.isoformat(),
            "failure": None,
            "item_count": len(seeded_items),
            "items": seeded_items,
            "candidate": False,
        }
        with app.runtime.transaction() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO runtime_metadata(key, value) VALUES (?, ?)",
                ("proactive.news.status:" + context.key, json.dumps(seeded_doc, ensure_ascii=False)),
            )
            if port is not None:
                conn.execute(
                    "INSERT OR REPLACE INTO runtime_metadata(key, value) VALUES (?, ?)",
                    (news_events._feed_cache_key(port), json.dumps(seeded_doc, ensure_ascii=False)),
                )

        async def call_asgi(route, query_string="scope=window&layer=window", username="admin_a"):
            req = Request({
                "type": "http",
                "method": "GET",
                "path": route,
                "headers": [],
                "query_string": query_string.encode("utf-8"),
                "app": object(),
            })
            with bind_request_context(PluginRequest(req, username=username)):
                return await routes[(route, "GET")]()

        # 1. Pre-warm auth cache for admin_a & admin_b, then clear summary cache so 6 concurrent calls race cold.
        await call_asgi(summary_route, username="admin_a")
        await call_asgi(summary_route, username="admin_b")
        invalidate_perception_cache(controller, "dashboard_summary")

        build_calls = []
        entered_a = asyncio.Event()
        release_a = asyncio.Event()
        orig_build = NativePerceptionWebAPI._build_dashboard_summary

        async def gated_build(self_api, *args, **kwargs):
            bid = kwargs["operator"].binding_id
            build_calls.append(bid)
            if bid == op_a.binding_id and not entered_a.is_set():
                entered_a.set()
                await release_a.wait()
            return await orig_build(self_api, *args, **kwargs)

        with patch.object(NativePerceptionWebAPI, "_build_dashboard_summary", gated_build):
            tasks = [asyncio.create_task(call_asgi(summary_route, username="admin_a")) for _ in range(6)]
            await asyncio.wait_for(entered_a.wait(), timeout=5.0)
            await asyncio.sleep(0.02)
            release_a.set()
            responses = await asyncio.gather(*tasks)

        self.assertEqual(len(responses), 6)
        self.assertEqual(
            build_calls,
            [op_a.binding_id],
            f"6 concurrent identical requests must single-flight into 1 backend compute, got {len(build_calls)}",
        )
        etags = {r.headers.get("etag") or r.headers.get("ETag") for r in responses}
        self.assertEqual(len(etags), 1)
        for resp in responses:
            self.assertEqual(resp.status_code, 200)

        # 2. Concurrent requests from DIFFERENT operators must NOT coalesce across operators.
        invalidate_perception_cache(controller, "dashboard_summary")
        build_calls.clear()
        entered_pair = {op_a.binding_id: asyncio.Event(), op_b.binding_id: asyncio.Event()}
        release_pair = asyncio.Event()

        async def gated_pair_build(self_api, *args, **kwargs):
            bid = kwargs["operator"].binding_id
            build_calls.append(bid)
            ev = entered_pair.get(bid)
            if ev is not None and not ev.is_set():
                ev.set()
                await release_pair.wait()
            return await orig_build(self_api, *args, **kwargs)

        with patch.object(NativePerceptionWebAPI, "_build_dashboard_summary", gated_pair_build):
            pair_tasks = [
                asyncio.create_task(call_asgi(summary_route, username="admin_a")),
                asyncio.create_task(call_asgi(summary_route, username="admin_a")),
                asyncio.create_task(call_asgi(summary_route, username="admin_b")),
                asyncio.create_task(call_asgi(summary_route, username="admin_b")),
            ]
            await asyncio.wait_for(
                asyncio.gather(entered_pair[op_a.binding_id].wait(), entered_pair[op_b.binding_id].wait()),
                timeout=5.0,
            )
            release_pair.set()
            pair_resps = await asyncio.gather(*pair_tasks)

        self.assertTrue(all(r.status_code == 200 for r in pair_resps))
        self.assertEqual(
            sorted(build_calls),
            sorted([op_a.binding_id, op_b.binding_id]),
            "single-flight must coalesce within each operator but isolate across operators",
        )

        # 3. Hot in-memory cache hit must complete in <1ms (median over 20 warm calls).
        timings_ms = []
        for _ in range(20):
            t0 = perf_counter()
            warm_resp = await call_asgi(summary_route, username="admin_a")
            timings_ms.append((perf_counter() - t0) * 1000.0)
            self.assertEqual(warm_resp.status_code, 200)
        timings_ms.sort()
        median_ms = timings_ms[len(timings_ms) // 2]
        self.assertLess(median_ms, 1.0, f"median warm BFF cache hit was {median_ms:.3f}ms (target <1.0ms)")

        # 4. Payload slimming: compact BFF wire payload must be dramatically smaller than full individual endpoints.
        bff_bytes = len(responses[0].body)
        full_native = await call_asgi(PERCEPTION_PREFIX, query_string="", username="admin_a")
        full_materials = await call_asgi(PERCEPTION_PREFIX + "/materials", query_string="", username="admin_a")
        full_model = await call_asgi("/astrbot_plugin_private_companion/model", query_string="", username="admin_a")

        def _payload_size(resp):
            if hasattr(resp, "body"):
                self.assertEqual(resp.status_code, 200)
                return len(resp.body)
            self.assertEqual(resp.get("status"), "ok", resp)
            return len(json.dumps(resp, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))

        legacy_combined_bytes = _payload_size(full_native) + _payload_size(full_materials) + _payload_size(full_model)
        self.assertLess(bff_bytes, 45_000, f"BFF payload {bff_bytes}B exceeds 45KB bound")
        self.assertLess(
            bff_bytes,
            legacy_combined_bytes * 0.4,
            f"BFF payload ({bff_bytes}B) did not significantly slim legacy endpoints ({legacy_combined_bytes}B)",
        )


if __name__ == "__main__":
    unittest.main()
