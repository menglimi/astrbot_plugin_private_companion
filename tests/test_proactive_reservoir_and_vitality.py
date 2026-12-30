"""Unit tests for time-of-day budget reservoir and proactive vitality dashboard API."""

from __future__ import annotations

import ast
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from types import SimpleNamespace as NS
import unittest

import tests.astrbot_data_root  # noqa: F401
from astrbot.api.web import PluginRequest, bind_request_context
from starlette.requests import Request

from astrbot_host.page_api import PREFIX, PageWebAPI
from companion_v2.conversation.flow import ConversationPolicy
from companion_v2.proactive import (
    afterglow,
    budget,
    budget_reservoir,
    cadence,
    calendar_events,
    relationship_events,
    rhythm,
    vitality,
)
from companion_v2.proactive.budget_reservoir import (
    allocate_reservoir_pools,
    evaluate_reservoir,
    window_id_for_hour,
)
from companion_v2.proactive.vitality import (
    PROACTIVE_VITALITY_SCHEMA,
    build_proactive_vitality_snapshot,
)
from tests.contact_schedule_support import ContactScheduleFixture
from tests.test_role_tool_loop import answered


class BudgetReservoirPureDomainTests(unittest.TestCase):
    def test_pure_domain_proactive_modules_have_zero_astrbot_imports(self):
        pure_modules = (
            budget_reservoir,
            vitality,
            afterglow,
            budget,
            cadence,
            calendar_events,
            relationship_events,
            rhythm,
        )
        for mod in pure_modules:
            src = Path(mod.__file__).read_text(encoding="utf-8")
            tree = ast.parse(src)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertFalse(
                            alias.name.startswith(("astrbot", "astrbot_host")),
                            f"{mod.__name__} must not import {alias.name}",
                        )
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertFalse(
                        node.module.startswith(("astrbot", "astrbot_host")),
                        f"{mod.__name__} must not import from {node.module}",
                    )

    def test_pool_allocation_preserves_sum_and_protects_evening_golden_window(self):
        for limit in range(0, 25):
            pools = allocate_reservoir_pools(limit)
            self.assertEqual(sum(pools.values()), limit, f"limit={limit}")
            if limit >= 4:
                self.assertGreaterEqual(pools["morning"], 1)
                self.assertGreaterEqual(pools["afternoon"], 1)
                self.assertGreaterEqual(pools["evening"], 1)
                self.assertGreaterEqual(pools["evening"] / limit, 0.33)
        self.assertEqual(allocate_reservoir_pools(9), {"morning": 3, "afternoon": 3, "evening": 3})
        self.assertEqual(allocate_reservoir_pools(10), {"morning": 3, "afternoon": 3, "evening": 4})

    def test_morning_cap_holds_evening_quota_and_unused_morning_rolls_over(self):
        # 09:30 Asia/Shanghai == 01:30 UTC
        morning_at = datetime(2026, 9, 21, 1, 30, tzinfo=timezone.utc)
        snap_m = evaluate_reservoir(
            9, {"morning": 3, "afternoon": 0, "evening": 0},
            at=morning_at, timezone_name="Asia/Shanghai",
        )
        self.assertTrue(snap_m.enforced)
        self.assertEqual(snap_m.active_window, "morning")
        self.assertFalse(snap_m.allowed)
        self.assertEqual(snap_m.reason, "window_reservoir_held_for_later")
        self.assertEqual(snap_m.window("morning").held_for_later, 6)
        self.assertEqual(snap_m.window("morning").status, "capped")
        # Next window opens at 12:00 Asia/Shanghai == 04:00 UTC!
        self.assertEqual(snap_m.next_window_at, datetime(2026, 9, 21, 4, 0, tzinfo=timezone.utc))

        # Afternoon (14:00 Asia/Shanghai == 06:00 UTC): morning used only 1/3 -> 2 rolls into afternoon!
        afternoon_at = datetime(2026, 9, 21, 6, 0, tzinfo=timezone.utc)
        snap_a = evaluate_reservoir(
            9, {"morning": 1, "afternoon": 3, "evening": 0},
            at=afternoon_at, timezone_name="Asia/Shanghai",
        )
        self.assertTrue(snap_a.allowed)
        self.assertEqual(snap_a.window("afternoon").rollover_in, 2)
        self.assertEqual(snap_a.window("afternoon").effective_cap, 5)
        self.assertEqual(snap_a.window("afternoon").remaining, 2)
        self.assertEqual(snap_a.window("afternoon").held_for_later, 3)

        # Evening golden window (20:00 Asia/Shanghai == 12:00 UTC): all remaining unused rolls in!
        evening_at = datetime(2026, 9, 21, 12, 0, tzinfo=timezone.utc)
        snap_e = evaluate_reservoir(
            9, {"morning": 1, "afternoon": 1, "evening": 0},
            at=evening_at, timezone_name="Asia/Shanghai",
        )
        self.assertTrue(snap_e.allowed)
        self.assertEqual(snap_e.window("evening").rollover_in, 4)
        self.assertEqual(snap_e.window("evening").effective_cap, 7)
        self.assertEqual(snap_e.window("evening").remaining, 7)
        self.assertEqual(snap_e.window("evening").held_for_later, 0)

    def test_small_daily_quota_passthrough_never_starves(self):
        morning_at = datetime(2026, 9, 21, 1, 30, tzinfo=timezone.utc)
        for small_limit in (2, 3):
            snap = evaluate_reservoir(
                small_limit, {"morning": 1, "afternoon": 0, "evening": 0},
                at=morning_at, timezone_name="Asia/Shanghai",
            )
            self.assertFalse(snap.enforced)
            self.assertTrue(snap.allowed)
            self.assertEqual(snap.reason, "small_quota_passthrough")
        self.assertEqual(window_id_for_hour(8), "morning")
        self.assertEqual(window_id_for_hour(14), "afternoon")
        self.assertEqual(window_id_for_hour(20), "evening")


class ReservoirAndVitalityE2ETests(ContactScheduleFixture, unittest.IsolatedAsyncioTestCase):
    async def test_reservoir_caps_morning_voluntary_slots_while_afterglow_and_evening_20_stay_alive(self):
        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0)))
        app = host.application
        app.contact_schedule.advance = lambda: None
        # Default clock starts at 2026-09-21 00:00 UTC == 08:00 Asia/Shanghai (morning!).
        self.settings(app, {
            "enabled": True,
            "automatic_enabled": True,
            "idle_seconds": 60,
            "interval_seconds": 3600,
            "max_contacts_24h": 4,  # morning=1, afternoon=1, evening=2
            "dedup_enabled": False,
            "proactive_closing_grace_minutes": 0,
        }).unwrap()
        batch = host.receive(self.event("res-seed", text="早呀")).unwrap()
        await self.done(app, batch)
        context = self.context(app, batch)

        # 08:01 Asia/Shanghai: 1st morning contact delivers cleanly (uses morning pool 1/1).
        self.clock.advance(timedelta(seconds=65))
        row = app.contact_schedule.latest_conversation(context)
        plan1 = app.contact_schedule._plan(row, self.clock.now())
        self.assertIsNotNone(plan1)
        await app.contact_schedule._run(plan1)
        await self.automatic_delivery(app, count=1)

        # 09:25 Asia/Shanghai (+84m, past 81m unanswered=1 cooldown, inside 09:22..09:27 slot):
        # cooldown elapsed, so morning reservoir (1/1) explicitly holds slot for afternoon/evening!
        self.clock.advance(timedelta(minutes=84))
        plan_blocked = app.contact_schedule._plan(row, self.clock.now())
        self.assertIsNone(plan_blocked)
        diag = app.contact_schedule.diagnostic_for(context, at=self.clock.now())
        self.assertEqual(diag["evaluation"]["reason_code"], "time_window_reservoir_reserved")

        # Emotional two-stage afterglow STILL bypasses morning reservoir cap!
        anchor_at = self.clock.now()
        s1 = app.proactive.record_foreground_afterglow(
            context, anchor_id="afterglow-anchor", anchor_at=anchor_at,
            signal="playful_tension", anchor_excerpt="刚才话还没说完呢",
        )
        self.assertIsNotNone(s1)
        s1_open = datetime.fromisoformat(s1.opened_at)
        self.clock.advance(s1_open - self.clock.now() + timedelta(seconds=5))
        plan_ag = app.contact_schedule._plan(row, self.clock.now())
        self.assertIsNotNone(plan_ag)
        self.assertEqual(plan_ag[4]["followup_event"]["afterglow_stage"], 1)
        # Clear afterglow so we can verify evening 20:00 voluntary slot cleanly!
        afterglow.AfterglowStateStore(app.runtime).clear(context.key)

        # Advance to 20:00 Asia/Shanghai (12:00 UTC) -> evening golden window has 3 remaining (1 afternoon rollover + 2 evening)!
        evening_20 = datetime(2026, 9, 21, 12, 0, 10, tzinfo=timezone.utc)
        self.clock.advance(evening_20 - self.clock.now())
        prefs = self.preferences(app, context)
        allowed_e, snap_e = app.proactive.budget.reservoir_allows(context, prefs, self.clock.now())
        self.assertTrue(allowed_e)
        self.assertEqual(snap_e.active_window, "evening")
        self.assertEqual(snap_e.window("evening").remaining, 3)
        plan_evening = app.contact_schedule._plan(row, self.clock.now())
        if plan_evening is None:
            # Align to the exact next evening slot boundary if unanswered slowdown shifted the grid.
            ev_diag = app.contact_schedule.diagnostic_for(context, at=self.clock.now())
            self.assertEqual(ev_diag["evaluation"]["reason_code"], "outside_contact_slot")
            next_slot = datetime.fromisoformat(ev_diag["evaluation"]["next_at"])
            self.clock.advance(next_slot - self.clock.now() + timedelta(seconds=10))
            plan_evening = app.contact_schedule._plan(row, self.clock.now())
        self.assertIsNotNone(plan_evening)

    async def test_vitality_snapshot_and_page_api_endpoint_contract_and_auth(self):
        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0)))
        app = host.application
        app.contact_schedule.advance = lambda: None
        self.settings(app, {
            "enabled": True,
            "automatic_enabled": True,
            "idle_seconds": 60,
            "interval_seconds": 3600,
            "max_contacts_24h": 9,
            "dedup_enabled": False,
            "voice_action_enabled": True,
            "voice_action_cooldown_minutes": 0,
        }).unwrap()
        batch = host.receive(self.event("vit-seed", text="刚到家")).unwrap()
        await self.done(app, batch)
        context = self.context(app, batch)

        async def _short_voice(_env):
            return answered(json.dumps({
                "decision": "send",
                "text": "喂，别装死。",
                "voice_intent": True,
            }, ensure_ascii=False))

        self.model_behavior = _short_voice
        self.clock.advance(timedelta(seconds=65))
        row = app.contact_schedule.latest_conversation(context)
        plan = app.contact_schedule._plan(row, self.clock.now())
        await app.contact_schedule._run(plan)
        await self.automatic_delivery(app, count=1)

        # Register an active Stage-1 afterglow and read vitality snapshot 2m later.
        app.proactive.record_foreground_afterglow(
            context, anchor_id=batch, anchor_at=self.clock.now(),
            signal="playful_tension", anchor_excerpt="喂，别装死。",
        )
        self.clock.advance(timedelta(minutes=2))
        prefs = self.preferences(app, context)
        snap = build_proactive_vitality_snapshot(
            app.runtime,
            context,
            prefs,
            at=self.clock.now(),
            budget=app.proactive.budget,
            rhythm=app.contact_schedule.rhythm,
            history=app.background_history,
            schedule=app.contact_schedule,
        )
        self.assertEqual(snap["schema"], PROACTIVE_VITALITY_SCHEMA)
        self.assertTrue(snap["connected"])
        self.assertEqual(snap["budget_reservoir"]["daily_limit"], 9)
        self.assertEqual(snap["budget_reservoir"]["daily_used"], 1)
        self.assertEqual(len(snap["budget_reservoir"]["windows"]), 3)
        self.assertTrue(snap["cooldown"]["active"])
        self.assertEqual(snap["cooldown"]["reason"], "post_contact_cooldown")
        self.assertGreater(snap["cooldown"]["remaining_seconds"], 0)
        self.assertEqual(snap["afterglow"]["stage"], 1)
        self.assertEqual(snap["afterglow"]["signal"], "playful_tension")
        self.assertTrue(snap["afterglow"]["has_anchor_excerpt"])
        self.assertGreater(snap["afterglow"]["anchor_excerpt_chars"], 0)
        self.assertNotIn("anchor_excerpt", snap["afterglow"])
        self.assertEqual(snap["health_metrics"]["sent_count"], 1)
        self.assertEqual(snap["health_metrics"]["short_fragment_ratio"], 1.0)
        self.assertEqual(snap["health_metrics"]["voice_attach_rate"], 1.0)
        self.assertEqual(len(snap["recent_events"]), 1)
        ev0 = snap["recent_events"][0]
        self.assertEqual(ev0["decision"], "send")
        self.assertTrue(ev0["has_voice"])
        # Strictly zero raw message body leakage in recent_events!
        self.assertNotIn("body", ev0)
        self.assertNotIn("text", ev0)

        # User sends a new message -> cooldown AND superseded afterglow immediately clear in vitality snapshot!
        reply_batch = host.receive(self.event("vit-reply", text="没装死啦")).unwrap()
        await self.done(app, reply_batch)
        snap_after = build_proactive_vitality_snapshot(
            app.runtime, context, self.preferences(app, context), at=self.clock.now(),
            budget=app.proactive.budget, rhythm=app.contact_schedule.rhythm,
            history=app.background_history, schedule=app.contact_schedule,
        )
        self.assertFalse(snap_after["cooldown"]["active"])
        self.assertEqual(snap_after["cooldown"]["remaining_seconds"], 0)
        self.assertFalse(snap_after["afterglow"]["active"])
        self.assertEqual(snap_after["afterglow"]["stage"], 0)

        # Verify PageWebAPI minimal route mount, Dashboard auth guard, and live HTTP handler!
        controller = NS(
            _terminated=False,
            _multi_host=False,
            runtime=app.runtime,
            session=NS(application=app, profile=NS(target=context)),
            last_session=None,
            now=self.clock.now,
        )
        page_api = PageWebAPI(controller)
        routes = {(path, tuple(methods)): handler for path, handler, methods, _ in page_api.routes()}
        self.assertIn((PREFIX + "/page/proactive-vitality", ("GET",)), routes)

        async def _call(username="administrator", query=""):
            async def _recv():
                return {"type": "http.request", "body": b""}
            raw_req = Request(
                {
                    "type": "http", "scheme": "http", "server": ("testserver", 80),
                    "path": "/api/v1/plugins/extensions" + PREFIX + "/page/proactive-vitality",
                    "method": "GET", "query_string": query.encode("ascii"), "headers": [],
                },
                _recv,
            )
            req = PluginRequest(raw_req, username=username, plugin_name="astrbot_plugin_private_companion")
            with bind_request_context(req):
                return await page_api.proactive_vitality()

        def _decode(resp):
            return resp if isinstance(resp, dict) else json.loads(resp.body)

        # Non-dashboard / API-key identity rejected cleanly.
        denied = _decode(await _call(username="api_key:bad"))
        self.assertEqual(denied["status"], "error")
        self.assertEqual(denied["message"], "dashboard_identity_required")

        # Unknown query parameter or out-of-range limit rejected cleanly.
        bad_q = _decode(await _call(query="unknown=1"))
        self.assertEqual(bad_q["status"], "error")
        self.assertEqual(bad_q["message"], "page_request_invalid")
        for bad_lim in ("limit=0", "limit=-5", "limit=999", "limit=abc"):
            bad_lim_resp = _decode(await _call(query=bad_lim))
            self.assertEqual(bad_lim_resp["status"], "error", bad_lim)
            self.assertEqual(bad_lim_resp["message"], "page_request_invalid", bad_lim)

        # Mismatched target_id / role_id returns target_not_found instead of leaking another session.
        miss_resp = _decode(await _call(query="target_id=nonexistent-target-xyz"))
        self.assertEqual(miss_resp["status"], "ok")
        self.assertFalse(miss_resp["data"]["connected"])
        self.assertEqual(miss_resp["data"]["reason"], "target_not_found")

        # Authenticated dashboard request returns live vitality snapshot with Cache-Control: no-store!
        ok_http = await _call(query="limit=5")
        self.assertEqual(ok_http.headers["cache-control"], "no-store")
        ok_resp = _decode(ok_http)
        self.assertEqual(ok_resp["status"], "ok")
        self.assertEqual(ok_resp["data"]["schema"], PROACTIVE_VITALITY_SCHEMA)
        self.assertTrue(ok_resp["data"]["connected"])
        self.assertEqual(ok_resp["data"]["budget_reservoir"]["daily_limit"], 9)
        data = ok_resp["data"]
        self.assertEqual(data["window_days"] * 24, data["health_metrics"]["window_hours"])
        self.assertEqual(len(data["period_reservoirs"]), 3)
        for slot, window in zip(data["period_reservoirs"], data["budget_reservoir"]["windows"]):
            self.assertEqual(slot["remaining"], window["remaining"])
            self.assertEqual(slot["capacity"], window["effective_cap"])
        wrong_bot = _decode(await _call(query="bot_id=unrelated-bot"))
        self.assertEqual(wrong_bot["data"]["reason"], "target_not_found")

        # Uninitialized host degrades gracefully instead of raising!
        uninit_api = PageWebAPI(NS(_terminated=False, runtime=None, session=None, last_session=None, now=self.clock.now))
        async def _recv_empty():
            return {"type": "http.request", "body": b""}
        raw_req2 = Request(
            {"type": "http", "scheme": "http", "server": ("testserver", 80),
             "path": PREFIX + "/page/proactive-vitality", "method": "GET", "query_string": b"", "headers": []},
            _recv_empty,
        )
        with bind_request_context(PluginRequest(raw_req2, username="administrator", plugin_name="astrbot_plugin_private_companion")):
            uninit_http = await uninit_api.proactive_vitality()
        self.assertEqual(uninit_http.headers["cache-control"], "no-store")
        uninit_resp = _decode(uninit_http)
        self.assertEqual(uninit_resp["status"], "ok")
        self.assertFalse(uninit_resp["data"]["connected"])
        self.assertEqual(uninit_resp["data"]["reason"], "staging_not_initialized")


if __name__ == "__main__":
    unittest.main()
