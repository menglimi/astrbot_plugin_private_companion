"""Regression & integration tests for structured callback fast-track (Refs #1435):
structured ``life_lease.callback == true`` punctual callback registration,
ContactSchedule fast-track (exempting 1h idle_seconds and 45m closing_hold),
and mandatory guards (3m anti-collision quiet, active sleep, unanswered pause,
#1383 private contact pause agreement, and strict private-window isolation).
"""

from __future__ import annotations

import ast
import asyncio
from dataclasses import replace
from datetime import timedelta
import json
from pathlib import Path
from types import SimpleNamespace as NS
import unittest

from tests import astrbot_data_root  # noqa: F401 - isolate SDK paths before host imports.

from astrbot_host.core_reply_observations import CoreReplyObservations
from astrbot_host.core_reply_perception import build_static_contract
from companion_v2.agenda.models import AgendaTarget
from companion_v2.agenda.service import PROMISED_CALLBACK_PREFIX, is_promised_callback_memo_id
from companion_v2.conversation.flow import ConversationPolicy
from companion_v2.conversation.native_observations import NativeConversationObservations
from companion_v2.conversation.trailing_meta import extract_trailing_meta
from companion_v2.execution.models import TaskContext, TaskError, digest, encode, stamp
from companion_v2.foundation.refs import AudienceRef, ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding
from companion_v2.identity_policy.personas import ConversationRoute
from companion_v2.model_gateway.cache_diagnostics import signature_for_payload
from companion_v2.proactive.contact_pause import command as contact_pause_command
from tests.contact_schedule_support import ContactScheduleFixture
from tests.test_management_access import INSTALLATION, ROLE, SCOPE
from tests.test_proactive_post_reply_cooldown import _native_input


ROOT = Path(__file__).resolve().parents[1]


class _FakeSession:
    def __init__(self, app, clock, authorize_fn):
        self.application = app
        self.runtime = app.runtime
        self._clock = clock
        self._authorize = authorize_fn

    def now(self):
        return self._clock.now()

    def authorize(self, context):
        self._authorize(context)


class PromisedCallbackRegistrationAndFastTrackTests(ContactScheduleFixture, unittest.IsolatedAsyncioTestCase):
    def _latest_row(self, app, context):
        return app.runtime.read_one(
            """SELECT f.sequence, b.* FROM conversation_flows f
               JOIN conversation_batches b ON b.batch_id = f.batch_id
               WHERE f.route_key = ?
               ORDER BY f.sequence DESC LIMIT 1""",
            (context.scope.key,),
        )

    def _target(self, context):
        return AgendaTarget(context.scope, context.role_binding.role, context.actor.subject)

    def _list_promised(self, app, context, *, state="active"):
        result = app.agenda.list_memos(
            context.actor,
            target=self._target(context),
            observed_at=self.clock.now(),
            limit=50,
            state=state,
            purpose="open_loop",
        ).unwrap()
        return tuple(memo for memo in result if is_promised_callback_memo_id(memo.memo_id))

    def _group_context(self, app, *, group_id="group-cb-1"):
        scope = replace(
            SCOPE,
            kind=ScopeKind.GROUP,
            native_scope_id=group_id,
            conversation_id="conversation-" + group_id,
            session_id="session-" + group_id,
        )
        actor = self.important
        self.personas.register_route(
            ConversationRoute(scope, group_id=group_id),
            observed_at=self.clock.now(),
        )
        role_binding = self.identity.resolve_role(scope, observed_at=self.clock.now()).unwrap()
        group_recipient = SubjectRef(INSTALLATION, SubjectKind.GROUP, group_id)
        return TaskContext(actor, role_binding, AudienceRef(scope, (group_recipient,)))

    async def test_only_structured_callback_true_on_send_returned_registers_private_open_loop(self):
        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0)))
        app = host.application
        app.contact_schedule.advance = lambda: None
        context = self.contact_context()
        session = _FakeSession(app, self.clock, lambda ctx: None)
        obs = CoreReplyObservations(session)

        # 1. Prose-only promise WITHOUT structured callback=true -> 0 callbacks registered.
        prose_only = "我去冲个澡，20分钟回来找你。"
        clean_none, meta_none = extract_trailing_meta(prose_only)
        self.assertIsNone(meta_none.life_lease)
        prepared_prose = {
            "context": context,
            "turn_id": "turn-prose-only",
            "event_id": "ev-prose-only",
            "text": "我去忙会儿",
            "trailing_meta": meta_none.to_dict(),
        }
        task = obs.output(prepared_prose, clean_none, state="send_returned")
        await task
        self.assertEqual(self._list_promised(app, context), ())

        # 2. Structured life_lease WITHOUT callback=true (or non-bool callback="true") -> 0 callbacks.
        no_cb_raw = '我先去冲个澡。<pc_meta>{"life_lease":{"activity":"冲澡","minutes":20,"callback":"true"}}</pc_meta>'
        clean_no_cb, meta_no_cb = extract_trailing_meta(no_cb_raw)
        self.assertEqual(meta_no_cb.life_lease, {"activity": "冲澡", "minutes": 20})
        prepared_no_cb = {
            "context": context,
            "turn_id": "turn-no-cb",
            "event_id": "ev-no-cb",
            "text": "去吧",
            "trailing_meta": meta_no_cb.to_dict(),
        }
        await obs.output(prepared_no_cb, clean_no_cb, state="send_returned")
        self.assertEqual(self._list_promised(app, context), ())

        # 3. Unsent draft (state="output_observed") with callback=true -> 0 callbacks.
        cb_raw = '我去冲个澡，20分钟回来找你。<pc_meta>{"life_lease":{"activity":"冲澡","minutes":20,"callback":true}}</pc_meta>'
        clean_cb, meta_cb = extract_trailing_meta(cb_raw)
        self.assertEqual(meta_cb.life_lease, {"activity": "冲澡", "minutes": 20, "callback": True})
        prepared_cb = {
            "context": context,
            "turn_id": "turn-cb-1",
            "event_id": "ev-cb-1",
            "text": "在干嘛",
            "trailing_meta": meta_cb.to_dict(),
        }
        self.clock.advance(timedelta(seconds=5))
        await obs.output(prepared_cb, clean_cb, state="output_observed")
        self.assertEqual(self._list_promised(app, context), ())

        # 4. Group chat with callback=true -> 0 callbacks (strict private-window isolation).
        group_ctx = self._group_context(app)
        prepared_group = {
            "context": group_ctx,
            "turn_id": "turn-group-cb",
            "event_id": "ev-group-cb",
            "text": "群里聊",
            "trailing_meta": meta_cb.to_dict(),
        }
        self.clock.advance(timedelta(seconds=5))
        await obs.output(prepared_group, clean_cb, state="send_returned")
        group_rows = app.runtime.read_all(
            "SELECT memo_id FROM agenda_memos WHERE memo_id >= ? AND memo_id < ?",
            (PROMISED_CALLBACK_PREFIX, "promise-cb."),
        )
        self.assertEqual(group_rows, ())
        group_direct = app.agenda.register_promised_open_loop(
            group_ctx, activity="冲澡", delay_minutes=20, observed_at=self.clock.now(), turn_id="turn-group-direct",
        )
        self.assertIsNotNone(group_direct.failure)
        self.assertEqual(group_direct.failure.code, "promised_callback_private_required")

        # 5. Private window send_returned with callback=true -> registers exactly 1 promise-cb-* open_loop.
        self.clock.advance(timedelta(seconds=5))
        registered_at = self.clock.now()
        await obs.output(prepared_cb, clean_cb, state="send_returned")
        active = self._list_promised(app, context, state="active")
        self.assertEqual(len(active), 1)
        memo = active[0]
        self.assertTrue(memo.memo_id.startswith(PROMISED_CALLBACK_PREFIX))
        self.assertEqual(memo.purpose, "open_loop")
        self.assertEqual(memo.schedule.at(0), registered_at + timedelta(minutes=20))
        self.assertEqual(memo.expires_at, registered_at + timedelta(minutes=20) + timedelta(hours=2))
        self.assertIn("冲澡", memo.title)

        # 6. Idempotent replay of the exact same turn_id returns replayed=True without duplicating.
        replay = app.agenda.register_promised_open_loop(
            context, activity="冲澡", delay_minutes=20, observed_at=registered_at, turn_id="turn-cb-1",
        ).unwrap()
        self.assertTrue(replay.replayed)
        self.assertEqual(replay.object_id, memo.memo_id)

        # 7. Newer callback=true supersedes the earlier unfollowed promise-cb-* memo.
        self.clock.advance(timedelta(minutes=2))
        cb2_raw = '先去泡杯茶，15分钟回来。<pc_meta>{"life_lease":{"activity":"泡茶","minutes":15,"callback":true}}</pc_meta>'
        clean_cb2, meta_cb2 = extract_trailing_meta(cb2_raw)
        prepared_cb2 = {
            "context": context,
            "turn_id": "turn-cb-2",
            "event_id": "ev-cb-2",
            "text": "好呀",
            "trailing_meta": meta_cb2.to_dict(),
        }
        await obs.output(prepared_cb2, clean_cb2, state="send_returned")
        active_after = self._list_promised(app, context, state="active")
        self.assertEqual(len(active_after), 1)
        self.assertIn("泡茶", active_after[0].title)
        old_memo = app.agenda.read_memo(
            context.actor, target=self._target(context), memo_id=memo.memo_id, observed_at=self.clock.now(),
        ).unwrap()
        self.assertEqual(old_memo.state, "completed")

        # 8. Releasing life_lease with {"done": true} completes pending promise-cb-* memos.
        self.clock.advance(timedelta(minutes=1))
        done_raw = '泡好回来啦！<pc_meta>{"life_lease":{"done":true}}</pc_meta>'
        clean_done, meta_done = extract_trailing_meta(done_raw)
        prepared_done = {
            "context": context,
            "turn_id": "turn-cb-done",
            "event_id": "ev-cb-done",
            "text": "等你",
            "trailing_meta": meta_done.to_dict(),
        }
        await obs.output(prepared_done, clean_done, state="send_returned")
        self.assertEqual(self._list_promised(app, context, state="active"), ())
        await obs.close()

    async def test_punctual_callback_fires_at_20m_exempting_1h_idle_and_45m_closing_hold(self):
        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0)))
        app = host.application
        app.contact_schedule.advance = lambda: None
        # Long 1-hour idle_seconds and 45m contact_followup_after_minutes.
        self.settings(app, {
            "enabled": True,
            "automatic_enabled": True,
            "idle_seconds": 3600,
            "chat.enabled": False,
            "contact_followup_after_minutes": 45,
            "proactive_closing_grace_minutes": 45,
            "proactive_closing_contacts_threshold": 2,
            "unanswered_pause_after": 4,
        }).unwrap()
        context = self.contact_context()
        batch = host.receive(self.event("cb-origin-1", text="你在忙什么呢")).unwrap()
        await self.done(app, batch)

        # Register structured 20m callback (no manual memo.create grant needed).
        receipt = app.agenda.register_promised_open_loop(
            context,
            activity="冲澡",
            delay_minutes=20,
            observed_at=self.clock.now(),
            turn_id="turn-cb-20m",
            timezone_name="Asia/Shanghai",
        ).unwrap()
        self.assertTrue(receipt.object_id.startswith(PROMISED_CALLBACK_PREFIX))

        # User sends a quick acknowledgement 30s later ("好呀等你") -> must NOT suppress the callback.
        self.clock.advance(timedelta(seconds=30))
        ack_batch = host.receive(self.event("cb-ack-1", text="好呀等你")).unwrap()
        await self.done(app, ack_batch)

        # At T+19m (1m before due): NOT due yet.
        self.clock.advance(timedelta(minutes=18, seconds=30))
        row = self._latest_row(app, context)
        self.assertIsNone(app.contact_schedule._plan(row, self.clock.now()))

        # At T+20m (still 40m short of 1-hour idle_seconds!): fast-track fires punctually.
        self.clock.advance(timedelta(minutes=1))
        plan = app.contact_schedule._plan(row, self.clock.now())
        self.assertIsNotNone(plan)
        origin = plan[4]
        self.assertIn("open_loop_event", origin)
        self.assertEqual(origin["open_loop_event"]["memo_id"], receipt.object_id)

        # Activation & full delivery succeed and pass validate_origin() despite idle_seconds=3600.
        prepared_act = app.contact_schedule._prepare_activation_sync(row, plan, self.clock.now())
        self.assertIsNotNone(prepared_act)
        await app.contact_schedule._run(prepared_act[0])
        await self.automatic_delivery(app)

        memo = app.agenda.read_memo(
            context.actor, target=self._target(context), memo_id=receipt.object_id, observed_at=self.clock.now(),
        ).unwrap()
        self.assertEqual(memo.followup_count, 1)

        # Now verify 45m closing_hold exemption (when at >= first and closing_hold is active,
        # while unanswered_paused is NOT yet triggered).
        self.settings(app, {
            "enabled": True,
            "automatic_enabled": True,
            "idle_seconds": 60,
            "chat.enabled": False,
            "contact_followup_after_minutes": 45,
            "proactive_closing_grace_minutes": 45,
            "proactive_closing_contacts_threshold": 1,
            "unanswered_pause_after": 4,
        }).unwrap()
        self.clock.advance(timedelta(minutes=5))
        # Confirm closing_hold IS active right now (1 delivered contact since last input, threshold=1, grace=45m).
        prefs = app.proactive.preferences.read(context, observed_at=self.clock.now()).unwrap()
        interaction = app.proactive.history.interaction(context, self.clock.now(), action="proactive.contact")
        last_contact = app.contact_schedule.rhythm.last_contact(context)
        self.assertIsNotNone(
            app.contact_schedule.rhythm.closing_hold(
                prefs, self.clock.now(), interaction=interaction, last_contact=last_contact,
            )
        )
        # Register a second 10m promised callback; after 10m closing_hold is STILL active (15m < 45m)!
        receipt2 = app.agenda.register_promised_open_loop(
            context,
            activity="热牛奶",
            delay_minutes=10,
            observed_at=self.clock.now(),
            turn_id="turn-cb-closing-exempt",
        ).unwrap()
        self.clock.advance(timedelta(minutes=10))
        # Double-check closing_hold is STILL active at T+15m (<45m) and ordinary contact would be blocked.
        prefs2 = app.proactive.preferences.read(context, observed_at=self.clock.now()).unwrap()
        interaction2 = app.proactive.history.interaction(context, self.clock.now(), action="proactive.contact")
        last_contact2 = app.contact_schedule.rhythm.last_contact(context)
        self.assertIsNotNone(
            app.contact_schedule.rhythm.closing_hold(
                prefs2, self.clock.now(), interaction=interaction2, last_contact=last_contact2,
            )
        )
        plan2 = app.contact_schedule._plan(self._latest_row(app, context), self.clock.now())
        self.assertIsNotNone(plan2)
        self.assertEqual(plan2[4]["open_loop_event"]["memo_id"], receipt2.object_id)

    async def test_mandatory_guards_still_block_promised_callback(self):
        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0)))
        app = host.application
        app.contact_schedule.advance = lambda: None
        self.settings(app, {
            "enabled": True,
            "automatic_enabled": True,
            "idle_seconds": 3600,
            "chat.enabled": False,
            "unanswered_pause_after": 1,
        }).unwrap()
        context = self.contact_context()
        batch = host.receive(self.event("cb-guard-origin", text="一会儿聊")).unwrap()
        await self.done(app, batch)

        receipt = app.agenda.register_promised_open_loop(
            context,
            activity="拿快递",
            delay_minutes=20,
            observed_at=self.clock.now(),
            turn_id="turn-cb-guards",
        ).unwrap()

        # --- Guard 1: 3-minute anti-collision quiet ---
        # User chats again at T+19m (1 minute before due).
        self.clock.advance(timedelta(minutes=19))
        recent_batch = host.receive(self.event("cb-recent-msg", text="顺便带瓶水")).unwrap()
        await self.done(app, recent_batch)
        self.clock.advance(timedelta(minutes=1))  # T+20m, only 1m since last message (<3m)
        row = self._latest_row(app, context)
        self.assertIsNone(app.contact_schedule._plan(row, self.clock.now()))

        # Even if idle_seconds is shortened to 60s (<3m), promised callback MUST still obey 3m quiet
        # and MUST NOT leak onto the ordinary open_loop path!
        self.settings(app, {
            "enabled": True,
            "automatic_enabled": True,
            "idle_seconds": 60,
            "chat.enabled": False,
            "unanswered_pause_after": 1,
        }).unwrap()
        short_idle_plan = app.contact_schedule._plan(row, self.clock.now())
        self.assertTrue(short_idle_plan is None or "open_loop_event" not in short_idle_plan[4])

        # Restore 1h idle_seconds and advance past 3 minutes (T+22m05s -> 3m05s quiet).
        self.settings(app, {
            "enabled": True,
            "automatic_enabled": True,
            "idle_seconds": 3600,
            "chat.enabled": False,
            "unanswered_pause_after": 1,
        }).unwrap()
        self.clock.advance(timedelta(minutes=2, seconds=5))
        valid_plan = app.contact_schedule._plan(row, self.clock.now())
        self.assertIsNotNone(valid_plan)
        valid_origin = valid_plan[4]
        self.assertEqual(valid_origin["open_loop_event"]["memo_id"], receipt.object_id)

        # Verify validate_origin passes when 3m quiet elapsed, and rejects when a fresh message breaks 3m quiet.
        app.agenda.repository.claim_open_loop_followup(receipt.object_id, at=self.clock.now())
        app.contact_schedule.validate_origin(context, valid_origin, self.clock.now())
        app.agenda.repository.release_open_loop_followup(receipt.object_id)

        # --- Guard 2: #1383 private contact pause agreement (until_message & until_time) ---
        native_orig = _native_input(context, "pause-turn-1", "别发消息了等我找你", self.clock.now())
        contact_pause_command(app, context, native_orig, action="until_message")
        self.assertIsNone(app.contact_schedule._plan(row, self.clock.now()))
        app.agenda.repository.claim_open_loop_followup(receipt.object_id, at=self.clock.now())
        with self.assertRaises(TaskError) as paused_err:
            app.contact_schedule.validate_origin(context, valid_origin, self.clock.now())
        self.assertEqual(paused_err.exception.code, "proactive_paused")
        app.agenda.repository.release_open_loop_followup(receipt.object_id)
        # Also verify action="until_time" blocks until deadline, then resumes.
        deadline = self.clock.now() + timedelta(minutes=10)
        contact_pause_command(app, context, native_orig, action="until_time", until=deadline.isoformat())
        self.assertIsNone(app.contact_schedule._plan(row, self.clock.now()))
        # Cancel agreement -> immediately unblocked.
        contact_pause_command(app, context, native_orig, action="cancel")
        self.assertIsNotNone(app.contact_schedule._plan(row, self.clock.now()))

        # --- Guard 3: Active sleep interception ---
        self.grant(context.actor, context.scope, "role.life.run")
        self.grant(context.actor, context.scope, "role.life.read")
        routine = app.life_runtime.bind(context, "原角色人格提示")
        routine.start_sleep("cb-sleep-guard", 30)
        self.assertIsNone(app.contact_schedule._plan(row, self.clock.now()))
        self.assertIsNone(app.contact_schedule._prepare_activation_sync(row, valid_plan, self.clock.now()))
        app.agenda.repository.claim_open_loop_followup(receipt.object_id, at=self.clock.now())
        with self.assertRaises(TaskError) as sleep_err:
            app.contact_schedule.validate_origin(context, valid_origin, self.clock.now())
        self.assertEqual(sleep_err.exception.code, "contact_role_sleeping")
        app.agenda.repository.release_open_loop_followup(receipt.object_id)
        # Wake up after 30 minutes -> unblocked again (still inside 2h grace window!).
        self.clock.advance(timedelta(minutes=31))
        self.assertIsNotNone(app.contact_schedule._plan(row, self.clock.now()))

        # --- Guard 4: unanswered_paused ---
        # Deliver 1 real proactive contact (without any new user input) so contacts_since_last_input == 1
        # reaches unanswered_pause_after == 1; advance 5m so 3m recent-attempt cooldown is NOT what blocks it.
        unans_opp = self.opportunity("unans-guard-opp")
        sent = await self.contact(app, unans_opp, (self.intent(unans_opp, purpose="care"),))
        self.assertTrue(sent.is_success, getattr(sent, "failure", None))
        await self.delivery_state(app, sent.unwrap().task.spec.task_id, "delivered")
        self.clock.advance(timedelta(minutes=5))
        self.assertIsNone(app.contact_schedule._plan(row, self.clock.now()))
        app.agenda.repository.claim_open_loop_followup(receipt.object_id, at=self.clock.now())
        with self.assertRaises(TaskError) as unans_err:
            app.contact_schedule.validate_origin(context, valid_origin, self.clock.now())
        self.assertEqual(unans_err.exception.code, "contact_unanswered_paused")
        app.agenda.repository.release_open_loop_followup(receipt.object_id)

    async def test_strict_private_window_isolation_for_promised_callbacks(self):
        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0)))
        app = host.application
        app.contact_schedule.advance = lambda: None
        self.settings(app, {"enabled": True, "automatic_enabled": True, "idle_seconds": 3600}).unwrap()

        ctx_a = self.contact_context()
        ctx_b = self.other_window_context()

        receipt_a = app.agenda.register_promised_open_loop(
            ctx_a, activity="吹头发", delay_minutes=15, observed_at=self.clock.now(), turn_id="turn-win-a",
        ).unwrap()
        self.assertTrue(app.contact_schedule._has_active_promised_callback(ctx_a, self.clock.now()))
        self.assertFalse(app.contact_schedule._has_active_promised_callback(ctx_b, self.clock.now()))

        # Window B cannot read Window A's promised callback memo.
        read_b = app.agenda.read_memo(
            ctx_b.actor, target=self._target(ctx_b), memo_id=receipt_a.object_id, observed_at=self.clock.now(),
        )
        self.assertIsNotNone(read_b.failure)

        # Completing callbacks in Window B does NOT touch Window A's callback.
        completed_b = app.agenda.complete_promised_open_loops(ctx_b, observed_at=self.clock.now())
        self.assertEqual(completed_b, 0)
        still_active_a = self._list_promised(app, ctx_a, state="active")
        self.assertEqual(len(still_active_a), 1)
        self.assertEqual(still_active_a[0].memo_id, receipt_a.object_id)

    def test_zero_wordlist_purity_and_zone_ab_static_hash_invariance(self):
        # 1. Production modules for callback fast-track contain zero hardcoded activity/callback wordlists.
        forbidden_tokens = ("洗澡", "冲澡", "吹头发", "回来找你", "马上回来", "等我回来", "拿快递")
        for rel in (
            "companion_v2/agenda/service.py",
            "astrbot_host/core_reply_observations.py",
            "companion_v2/proactive/scheduling.py",
        ):
            source = (ROOT / rel).read_text(encoding="utf-8")
            tree = ast.parse(source)
            literals = [
                node.value
                for node in ast.walk(tree)
                if isinstance(node, ast.Constant) and isinstance(node.value, str)
            ]
            joined = "\n".join(literals)
            for token in forbidden_tokens:
                self.assertNotIn(token, joined, f"{rel} must not contain hardcoded callback lexicon {token!r}")

        # 2. Zone A/B static contract hash is 100% invariant (contains no dynamic callback timestamps/IDs).
        c1 = build_static_contract(ScopeKind.PRIVATE)
        c2 = build_static_contract(ScopeKind.PRIVATE)
        self.assertEqual(signature_for_payload(c1, [], []), signature_for_payload(c2, [], []))
        self.assertNotIn(PROMISED_CALLBACK_PREFIX, c1)


if __name__ == "__main__":
    unittest.main()
