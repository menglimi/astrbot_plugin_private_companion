"""Regression & contract tests for zero-wordlist time progression and sleep cleanup (Refs #1435):
zero-wordlist time progression, sleep cleanup, 15s explicit state_delta debounce,
and Zone C clock anchors without Zone A/B KV-Cache drift.
"""

from __future__ import annotations

import ast
import asyncio
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from tests import astrbot_data_root  # noqa: F401 - isolate SDK paths before host imports.

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_perception import (
    SLIM_TRAILING_META_GROUP_MINIMAL_RULE,
    SLIM_TRAILING_META_RULE,
    build_static_contract,
    inject_core_reply_perception_context,
    inject_core_reply_perception_policy,
)
from companion_v2.adapters.astrbot.native import NativeConversationInput
from companion_v2.conversation.native_observations import NativeConversationObservations
from companion_v2.conversation.reset import ConversationWindow
from companion_v2.conversation.state_context import ConversationStateContext
from companion_v2.conversation.trailing_meta import (
    TRAILING_META_STATIC_INSTRUCTION,
    extract_trailing_meta,
)
from companion_v2.execution.models import TaskContext, TaskError, digest, encode, stamp
from companion_v2.foundation.refs import AudienceRef, ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding
from companion_v2.identity_policy.personas import ConversationRoute
from companion_v2.model_gateway.cache_diagnostics import signature_for_payload
from companion_v2.proactive.scheduling import ContactSchedule
from companion_v2.role_work.state.continuity import (
    apply_life_lease,
    read_active_life_lease,
    read_private_activity_label,
)
from companion_v2.role_work.state.maintenance import (
    DIALOGUE_REFRESH_DEBOUNCE_SECONDS,
    DIALOGUE_STALE_FALLBACK_MINUTES,
    EXPLICIT_STATE_DELTA_DEBOUNCE_SECONDS,
    STATE_INTERVENTION_INSTRUCTION,
)
from companion_v2.role_work.state.ownership import role_schedule_key
from companion_v2.role_work.state.service import frame_active_sleep_state
from companion_v2.system_prompts import background_rules
from tests.test_management_access import INSTALLATION, NOW, ROLE, SCOPE
from tests.test_role_state import StateFixture, state_data
from tests.test_role_tool_loop import answered


ROOT = Path(__file__).resolve().parents[1]


def _make_private_context(user_id: str) -> TaskContext:
    scope = ScopeRef(
        INSTALLATION,
        "onebot",
        ScopeKind.PRIVATE,
        user_id,
        SCOPE.bot_id,
        SCOPE.account_id,
        f"conv-priv-{user_id}",
        f"sess-priv-{user_id}",
    )
    subject = SubjectRef(INSTALLATION, SubjectKind.HUMAN, f"sub-{user_id}")
    principal = AuthenticatedHostPrincipal(
        INSTALLATION, "host-a", "onebot", f"native-{user_id}",
        bot_id=SCOPE.bot_id, account_id=SCOPE.account_id,
    )
    resolved = ResolvedIdentity(principal, subject, f"binding-{user_id}", 1, 1)
    return TaskContext(resolved, RoleBinding(scope, ROLE, 1), AudienceRef(scope, (subject,)))


class PromptAndTrailingMetaContractTests(unittest.TestCase):
    def test_prompts_and_private_slim_trailing_meta_contract(self):
        self.assertNotEqual(SLIM_TRAILING_META_RULE, TRAILING_META_STATIC_INSTRUCTION)
        for token in (
            'state_delta:{"needs_maintain":bool,"mood_shift":"…","activity":"…","location":"…"}',
            'life_lease:{"activity":"…","minutes":5..240,"callback":bool}',
            '"callback":true',
            '{"done":true}',
        ):
            self.assertIn(token, SLIM_TRAILING_META_RULE)

        # Private chat always receives full verbatim SLIM_TRAILING_META_RULE, even in minimal mode.
        priv_contract, _, _ = build_static_contract(
            ScopeKind.PRIVATE,
            {"minimal_persona_mode": True, "trailing_meta": True},
        )
        self.assertIn(SLIM_TRAILING_META_RULE, priv_contract)

        # Group minimal mode stays compact using group-minimal variant while preserving full SLIM in default mode.
        grp_minimal, _, _ = build_static_contract(
            ScopeKind.GROUP,
            {"minimal_persona_mode": True, "trailing_meta": True},
        )
        self.assertIn(SLIM_TRAILING_META_GROUP_MINIMAL_RULE, grp_minimal)

        self.assertLessEqual(len(background_rules.STATE_MAINTENANCE_GUIDANCE), 1100)
        for anchor in (
            "state_age_minutes",
            "recent_turn_clock",
            "active_life_lease",
            "settled_routine_receipts",
            "review_after_minutes",
            "[用户发言]",
            "recent_assistant_replies",
            "now_schedule.current",
        ):
            self.assertIn(anchor, background_rules.STATE_MAINTENANCE_GUIDANCE)
        self.assertIn("review_after_minutes", background_rules.STATE_MAINTENANCE_FORMAT)
        self.assertIn("review_after_minutes", STATE_INTERVENTION_INSTRUCTION)
        self.assertIn("绝不按消息条数快进", STATE_INTERVENTION_INSTRUCTION)

    def test_state_delta_normalizes_busy_location_and_mood_aliases_smoothly(self):
        # Backward-compatible dict when location/busy are omitted.
        _, meta_basic = extract_trailing_meta(
            '还好<pc_meta>{"state_delta":{"needs_maintain":true,"mood_shift":"平静","activity":"看书"}}</pc_meta>'
        )
        self.assertEqual(
            meta_basic.state_delta,
            {"needs_maintain": True, "mood_shift": "平静", "activity": "看书"},
        )

        # busy -> activity, place -> location, mood -> mood_shift.
        _, meta_alias = extract_trailing_meta(
            '去忙一下<pc_meta>{"state_delta":{"needs_maintain":true,"mood":"微甜","busy":"煮面条","place":"厨房"}}</pc_meta>'
        )
        self.assertEqual(
            meta_alias.state_delta,
            {"needs_maintain": True, "mood_shift": "微甜", "activity": "煮面条", "location": "厨房"},
        )

        # room alias -> location, and distinct busy preserved alongside activity.
        _, meta_both = extract_trailing_meta(
            '嗯<pc_meta>{"state_delta":{"needs_maintain":true,"activity":"练琴","busy":"专注排练","room":"琴房"}}</pc_meta>'
        )
        self.assertEqual(
            meta_both.state_delta,
            {
                "needs_maintain": True,
                "mood_shift": "",
                "activity": "练琴",
                "location": "琴房",
                "busy": "专注排练",
            },
        )

        # location-only delta is preserved instead of dropped.
        _, meta_loc = extract_trailing_meta(
            '出门啦<pc_meta>{"state_delta":{"location":"楼下街道"}}</pc_meta>'
        )
        self.assertEqual(
            meta_loc.state_delta,
            {"needs_maintain": None, "mood_shift": "", "activity": "", "location": "楼下街道"},
        )

    def test_life_lease_preserves_strict_boolean_callback(self):
        _, meta_cb = extract_trailing_meta(
            '我去冲个澡20分钟回来找你<pc_meta>{"life_lease":{"activity":"冲澡","minutes":20,"callback":true}}</pc_meta>'
        )
        self.assertEqual(meta_cb.life_lease, {"activity": "冲澡", "minutes": 20, "callback": True})

        # False or non-boolean callback is never promoted to True.
        for raw in (
            '忙会儿<pc_meta>{"life_lease":{"activity":"冲澡","minutes":20,"callback":false}}</pc_meta>',
            '忙会儿<pc_meta>{"life_lease":{"activity":"冲澡","minutes":20,"callback":"true"}}</pc_meta>',
            '忙会儿<pc_meta>{"life_lease":{"activity":"冲澡","minutes":20}}</pc_meta>',
        ):
            _, meta = extract_trailing_meta(raw)
            self.assertEqual(meta.life_lease, {"activity": "冲澡", "minutes": 20})

    def test_frame_active_sleep_state_filters_pre_bedtime_sleep_and_busy_conditions_structurally(self):
        started_at = "2026-12-03T16:00:00+00:00"
        planned_wake_at = "2026-12-04T00:00:00+00:00"
        updated_before = "2026-12-03T15:40:00+00:00"
        observed_at = datetime(2026, 12, 3, 21, 0, tzinfo=timezone.utc)

        raw_state = {
            "state": "ready",
            "revision": 7,
            "updated_at": updated_before,
            "values": {
                "energy": 45,
                "sleep": "有点困了",
                "busy": "刚收拾完书桌",
                "presence": "收拾书桌",
                "location": "卧室",
                "conditions": [
                    {"kind": "sleep", "text": "totally arbitrary phrasing xyz", "expires_at": None},
                    {"kind": "busy", "text": "another arbitrary phrasing abc", "expires_at": None},
                    {"kind": "health", "text": "嗓子稍微有点干", "expires_at": None},
                    {"kind": "mood", "text": "心里踏实", "expires_at": None},
                ],
            },
        }
        raw_sleep = {
            "state": "sleeping",
            "kind": "night",
            "started_at": started_at,
            "planned_wake_at": planned_wake_at,
        }
        framed_state, framed_sleep = frame_active_sleep_state(raw_state, raw_sleep, at=observed_at)
        self.assertTrue(framed_sleep["pre_bedtime_state_stale"])
        remaining_kinds = [item["kind"] for item in framed_state["values"]["conditions"]]
        self.assertEqual(remaining_kinds, ["health", "mood"])

        # Fresh state updated AFTER sleep started preserves sleep/busy conditions untouched.
        fresh_state = {**raw_state, "updated_at": "2026-12-03T18:00:00+00:00"}
        framed_fresh, _ = frame_active_sleep_state(fresh_state, raw_sleep, at=observed_at)
        self.assertEqual(
            [item["kind"] for item in framed_fresh["values"]["conditions"]],
            ["sleep", "busy", "health", "mood"],
        )


class SleepLeaseCleanupAndAmbientEventBlockingTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    async def test_start_sleep_atomically_clears_life_lease_and_blocks_all_seven_ambient_events(self):
        host, app, context, manager = self.setup_state()
        self.configure(manager, enabled=True)
        self.grant(context.actor, context.scope, "role.life.run")
        self.grant(context.actor, context.scope, "role.life.read")
        await self.start(host)

        # 1. Seed active life_lease in private window.
        apply_life_lease(self.runtime, context, {"activity": "热牛奶听黑胶", "minutes": 40}, at=self.clock.now())
        active = read_active_life_lease(self.runtime, context, now=self.clock.now() + timedelta(minutes=2))
        self.assertIsNotNone(active)
        self.assertEqual(read_private_activity_label(self.runtime, context, active), "热牛奶听黑胶")

        # 2. Starting sleep clears both role-level lease and private window label atomically.
        routine = app.life_runtime.bind(context, "原角色人格提示")
        sleep = routine.start_sleep("a2-sleep-clear-lease", 480, sleep_kind="night")
        self.assertIsNotNone(sleep)
        self.assertIsNone(read_active_life_lease(self.runtime, context, now=self.clock.now() + timedelta(minutes=2)))
        self.assertEqual(read_private_activity_label(self.runtime, context, active), "")

        # 3. _start_sleep also clears life_lease atomically in a transaction.
        self.clock.advance(timedelta(hours=9))
        await routine._wake_shared_due()
        apply_life_lease(self.runtime, context, {"activity": "午间看书", "minutes": 30}, at=self.clock.now())
        self.assertIsNotNone(read_active_life_lease(self.runtime, context, now=self.clock.now() + timedelta(minutes=1)))
        routine._start_sleep("a2-nap-clear-lease", 30, label="短暂午休", sleep_kind="nap")
        self.assertIsNone(read_active_life_lease(self.runtime, context, now=self.clock.now() + timedelta(minutes=1)))

        # 4. All 7 newly added non-urgent events are 100% held during active sleep!
        seven_new_events = (
            "weather_pending",
            "weather_change_pending",
            "news_pending",
            "balance_pending",
            "growth_event",
            "activity_event",
            "screen_event",
        )
        check_at = self.clock.now() + timedelta(minutes=5)
        for event_key in seven_new_events:
            with self.subTest(event_key=event_key):
                self.assertIn(event_key, ContactSchedule._AMBIENT_SLEEP_EVENTS)
                hold_until = app.contact_schedule._sleep_hold(
                    context, {"batch_id": "b-1", event_key: {"id": "e-1"}}, check_at,
                )
                self.assertIsNotNone(hold_until, f"{event_key} must be held during active sleep")
                self.assertGreater(hold_until, check_at)

        # Urgent/commitment calendar event (not role_plan_finished) and insomnia_night stay exempt.
        self.assertIsNone(
            app.contact_schedule._sleep_hold(
                context,
                {"batch_id": "b-1", "calendar_event": {"phase": "commitment_due"}},
                check_at,
            )
        )
        self.assertIsNone(
            app.contact_schedule._sleep_hold(
                context,
                {"batch_id": "b-1", "greeting_event": {"kind": "insomnia_night"}},
                check_at,
            )
        )


class ExplicitStateDeltaDebounceAndZoneCClockTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    async def _ready(self):
        host, app, context, manager = self.setup_state()
        self.configure(manager, enabled=True, mood_enabled=False, cycle_enabled=False)
        app.state_maintenance.bind(context, "原角色人格提示")
        with self.runtime.transaction() as connection:
            connection.execute(
                "UPDATE role_state_schedules SET next_at = ?",
                (stamp(NOW + timedelta(hours=6)),),
            )
        await self.start(host)
        return host, app, context, manager

    async def test_explicit_trailing_state_delta_triggers_at_15s_while_ordinary_stays_240s(self):
        _, app, context, _ = await self._ready()
        schedule_key = role_schedule_key(context)
        self.model_behavior = lambda env: asyncio.sleep(
            0, result=answered(encode(state_data(location="客厅", busy="泡茶中", energy=82)))
        )

        # Seed initial state.
        r1 = await app.state_maintenance.run(context, "原角色人格提示", "seed-15s")
        self.assertEqual(r1["state"], "succeeded", r1)

        with self.runtime.transaction() as connection:
            connection.execute(
                "UPDATE role_state_schedules SET next_at = ? WHERE context_key = ?",
                (stamp(self.clock.now() + timedelta(hours=4)), schedule_key),
            )

        # Simulate fresh user input + same-turn explicit trailing_meta.state_delta.
        self.clock.advance(timedelta(minutes=2))
        app.state_maintenance.note_input(context, "evt-shift-1")
        marked = app.state_maintenance.mark_dialogue_stale(
            context,
            text="我去客厅泡杯茶",
            source="dialogue",
            at=self.clock.now(),
            state_delta={"needs_maintain": True, "mood_shift": "惬意", "activity": "泡茶", "location": "客厅"},
        )
        self.assertTrue(marked)
        self.assertEqual(EXPLICIT_STATE_DELTA_DEBOUNCE_SECONDS, 15)
        expected_due = stamp(self.clock.now() + timedelta(seconds=15))
        row = self.runtime.read_one("SELECT next_at FROM role_state_schedules WHERE context_key = ?", (schedule_key,))
        self.assertEqual(row["next_at"], expected_due)

        # At +10s (<15s), advance() does NOT fire yet.
        self.clock.advance(timedelta(seconds=10))
        app.state_maintenance.advance()
        self.assertEqual(len(self.called), 1)

        # At +15s, advance() fires immediately (bypasses 240s ordinary debounce!).
        self.clock.advance(timedelta(seconds=5))
        app.state_maintenance.advance()
        await self.until(lambda: len(self.called) == 2)
        basis = json.loads(
            next(m.payload for m in self.called[-1].original.context.materials if m.purpose == "maintenance_basis")
        )
        self.assertEqual(basis.get("dialogue_state_delta", {}).get("location"), "客厅")

        # Ordinary non-explicit dialogue fallback (after 15m) STILL uses 240s debounce, NOT 15s!
        self.clock.advance(timedelta(minutes=DIALOGUE_STALE_FALLBACK_MINUTES + 1))
        with self.runtime.transaction() as connection:
            connection.execute(
                "UPDATE role_state_schedules SET next_at = ? WHERE context_key = ?",
                (stamp(self.clock.now() + timedelta(hours=4)), schedule_key),
            )
        app.state_maintenance.note_input(context, "evt-ordinary-1")
        marked_ord = app.state_maintenance.mark_dialogue_stale(
            context, text="今天聊得挺开心的", source="dialogue", at=self.clock.now(),
        )
        self.assertTrue(marked_ord)
        row_ord = self.runtime.read_one("SELECT next_at FROM role_state_schedules WHERE context_key = ?", (schedule_key,))
        self.assertEqual(
            row_ord["next_at"],
            stamp(self.clock.now() + timedelta(seconds=DIALOGUE_REFRESH_DEBOUNCE_SECONDS)),
        )
        self.clock.advance(timedelta(seconds=20))
        app.state_maintenance.advance()
        self.assertEqual(len(self.called), 2)

    async def test_maintenance_and_foreground_zone_c_inject_clock_anchors_without_zone_ab_drift(self):
        _, app, context, _ = await self._ready()
        observations = NativeConversationObservations(app.messages)
        self.model_behavior = lambda env: asyncio.sleep(
            0, result=answered(encode(state_data(location="书房", presence="看书中", energy=80)))
        )

        # Seed revision 1 at NOW.
        r1 = await app.state_maintenance.run(context, "原角色人格提示", "clock-r1")
        self.assertEqual(r1["state"], "succeeded", r1)

        # Create 6 turns strictly inside `context` (only last 4 should appear in recent_turn_clock).
        for idx in range(6):
            self.clock.advance(timedelta(minutes=2))
            if idx % 2 == 0:
                native_in = NativeConversationInput(
                    f"clk-in-{idx}",
                    context.actor.principal,
                    ConversationRoute(SCOPE, user=context.actor.subject),
                    context.audience,
                    f"第{idx}轮消息",
                    self.clock.now(),
                    context.role_binding.role,
                    "原角色人格提示",
                )
                observations.capture_input(context, native_in, turn_id=f"turn-clk-{idx}")
            else:
                observations.capture_output(
                    context,
                    turn_id=f"turn-clk-{idx - 1}",
                    event_id=f"clk-out-{idx}",
                    text=f"第{idx}轮回复",
                    at=self.clock.now(),
                    state="send_returned",
                )

        # Also create an observation in a DIFFERENT private window to verify zero cross-window leakage.
        other_scope = replace(
            context.scope,
            native_scope_id="other-window-clock",
            conversation_id="conv-other-clock",
            session_id="sess-other-clock",
        )
        self.personas.register_route(ConversationRoute(other_scope, user=context.actor.subject), observed_at=self.clock.now())
        other_ctx = TaskContext(
            context.actor,
            self.identity.resolve_role(other_scope, observed_at=self.clock.now()).unwrap(),
            AudienceRef(other_scope, (context.actor.subject,)),
        )
        for cap in ("text", "role.state.read", "role.state.maintain"):
            self.grant(other_ctx.actor, other_ctx.scope, cap)

        # Advance 3 more minutes -> total 15 minutes since revision 1!
        self.clock.advance(timedelta(minutes=3))
        r2 = await app.state_maintenance.run(context, "原角色人格提示", "clock-r2")
        self.assertEqual(r2["state"], "succeeded", r2)
        env2 = self.called[-1].original
        basis_raw_2 = next(m.payload for m in env2.context.materials if m.purpose == "maintenance_basis")
        basis_2 = json.loads(basis_raw_2)
        self.assertEqual(basis_2["state_age_minutes"], 15)
        self.assertEqual(len(basis_2["recent_turn_clock"]), 4)
        self.assertEqual([c["minutes_ago"] for c in basis_2["recent_turn_clock"]], [9, 7, 5, 3])
        self.assertEqual(basis_2["recent_turn_clock"][1]["gap_from_prev_minutes"], 2)
        # KV-Cache ordering preserved: recent_dialogue & recent_assistant_replies remain last 2 keys!
        self.assertEqual(list(basis_2.keys())[-2:], ["recent_dialogue", "recent_assistant_replies"])

        # Foreground ConversationStateContext Zone C carries state_age_minutes + 4-turn clock;
        # other window does NOT inherit this window's clock; historical replay is byte-identical.
        consumer = ConversationStateContext(app.role_state, app.calendar)
        self.clock.advance(timedelta(minutes=4))
        capture_at = self.clock.now()
        snap = consumer.capture(context, capture_at)
        self.assertIsNotNone(snap)
        contribs = consumer.contributions(snap, context, capture_at)
        role_payload = json.loads(next(c.payload for c in contribs if c.purpose == "role_state"))
        self.assertEqual(role_payload["state_age_minutes"], 4)
        self.assertEqual(len(role_payload["recent_turn_clock"]), 4)
        self.assertEqual([c["minutes_ago"] for c in role_payload["recent_turn_clock"]], [13, 11, 9, 7])
        # Replay later is byte-identical.
        later = capture_at + timedelta(minutes=10)
        self.assertEqual(consumer.contributions(snap, context, later, historical=True), contribs)

        # Other window gets NO recent_turn_clock from `context` (strict window isolation).
        other_snap = consumer.capture(other_ctx, capture_at)
        other_contribs = consumer.contributions(other_snap, other_ctx, capture_at)
        other_payload = json.loads(next(c.payload for c in other_contribs if c.purpose == "role_state"))
        self.assertNotIn("recent_turn_clock", other_payload)

        # Zone A/B system_prompt hash stays 100% identical across turns when Zone C clock ticks!
        hashes = []
        for idx, offset in enumerate((1, 5, 19)):
            ctx_kv = _make_private_context("kv-clock-user")
            prepared = {
                "context": ctx_kv,
                "turn_id": f"kv-clk-turn-{idx}",
                "native_input": NS(text=f"聊天第{idx}轮"),
                "prompt_context_blocks": (
                    {
                        "title": "角色状态",
                        "instruction": "",
                        "materials": [{
                            "kind": "role_state",
                            "content": json.dumps({
                                "state_age_minutes": offset,
                                "recent_turn_clock": [{"speaker": "user", "local_time": "20:00", "minutes_ago": offset}],
                            }, ensure_ascii=False),
                        }],
                    },
                ),
            }
            state = {"prepared": prepared}
            event = NS(get_extra=lambda key, s=state: s if key == CORE_REPLY_CONTEXT_EXTRA else None)
            req = NS(
                prompt=f"聊天第{idx}轮",
                system_prompt="固定角色人设。",
                extra_user_content_parts=[],
                contexts=[],
            )
            inject_core_reply_perception_policy(event, req)
            await inject_core_reply_perception_context(event, req, application=NS(messages=None))
            self.assertNotIn("state_age_minutes", req.system_prompt)
            self.assertNotIn("recent_turn_clock", req.system_prompt)
            sig = signature_for_payload(
                "test-model",
                [{"role": "system", "content": req.system_prompt}, {"role": "user", "content": req.prompt}],
                [],
            )
            hashes.append(sig.system_hash)
        self.assertEqual(len(set(hashes)), 1, "Zone A/B system_hash must never drift from Zone C clock anchors")

        # Window reset clears old observations from foreground recent_turn_clock.
        with self.runtime.transaction() as connection:
            connection.execute(
                "INSERT INTO runtime_metadata(key, value) VALUES (?, ?)",
                (
                    ConversationWindow.from_scope(context.scope).key,
                    encode({"version": 1, "batch_sequence": 0, "background_sequence": 0, "reset_at": stamp(self.clock.now())}),
                ),
            )
        self.clock.advance(timedelta(seconds=5))
        reset_snap = consumer.capture(context, self.clock.now())
        reset_contribs = consumer.contributions(reset_snap, context, self.clock.now())
        reset_payload = json.loads(next(c.payload for c in reset_contribs if c.purpose == "role_state"))
        self.assertNotIn("recent_turn_clock", reset_payload)

    def test_zero_wordlist_and_pure_domain_ast_guard(self):
        forbidden_tokens = (
            "钻被窝", "温牛奶", "热牛奶",
            "_infer_overlay_location_enums", "_CN_MINUTES_MAP",
            "extract_promised_callback_directive", "has_proactive_activity_shift",
            "FOREGROUND_OVERLAY_PREFIX",
        )
        audited = (
            ROOT / "companion_v2" / "role_work" / "life" / "runtime.py",
            ROOT / "companion_v2" / "role_work" / "state" / "service.py",
            ROOT / "companion_v2" / "role_work" / "state" / "maintenance.py",
            ROOT / "companion_v2" / "role_work" / "state" / "continuity.py",
            ROOT / "companion_v2" / "conversation" / "trailing_meta.py",
            ROOT / "companion_v2" / "conversation" / "state_context.py",
            ROOT / "companion_v2" / "proactive" / "scheduling.py",
            ROOT / "companion_v2" / "system_prompts" / "background_rules.py",
        )
        # Ensure frame_active_sleep_state in service.py has zero sleep-phrase wordlists.
        service_source = (ROOT / "companion_v2" / "role_work" / "state" / "service.py").read_text(encoding="utf-8")
        self.assertNotIn("睡前", service_source)
        for path in audited:
            source = path.read_text(encoding="utf-8")
            for bad in forbidden_tokens:
                self.assertNotIn(bad, source, f"{path.name} must not contain legacy wordlist/symbol {bad!r}")
            tree = ast.parse(source, filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertFalse(alias.name.startswith(("astrbot", "astrbot_host")))
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertFalse(node.module.startswith(("astrbot", "astrbot_host")))


if __name__ == "__main__":
    unittest.main()
