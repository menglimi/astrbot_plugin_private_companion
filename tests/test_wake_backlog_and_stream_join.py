"""Regression suite: cross-day wake_backlog closure + SSE Plain chunk join defense."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
import logging
import threading
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from astrbot_host.core_reply_observations import CoreReplyObservations
from companion_v2.adapters.astrbot.streaming import NativeStreamAccumulator
from companion_v2.conversation.native_observations import NativeConversationObservations
from companion_v2.conversation.native_turns import NativeConversationTurns
from companion_v2.delivery.service import DeliveryReceipt, DeliveryRequest
from companion_v2.execution.models import TaskError, digest, stamp
from companion_v2.foundation.refs import (
    AudienceRef,
    ScopeKind,
    ScopeRef,
    SourceRef,
    VersionRef,
)
from companion_v2.identity_policy.models import AuthorizationTier, RoleBinding
from companion_v2.proactive.configuration import GROUP as PROACTIVE_GROUP
from companion_v2.proactive.wake_events import WakeContactEvents
from companion_v2.role_work.life import rest_gate
from companion_v2.role_work.life.configuration import (
    GROUP as LIFE_GROUP,
    LifeConfigurationOwner,
    configuration_fields as life_configuration_fields,
    target_for as life_target_for,
)
from companion_v2.role_work.life.rest_actions import (
    REST_SLEEP_ACTION_HOLD,
    private_sleep_hold_decision,
)
from companion_v2.sources.models import SourceRecord
from companion_v2.sources.repositories import SourceRepository
from companion_v2.decision.turn_intent_bundle import TurnIntentBundle
from tests.test_proactive_context_continuity_and_persona_afterglow import _RecordingMemoryPush
from tests.test_proactive_appointments_and_judge import JudgeFixture


SHANGHAI = ZoneInfo("Asia/Shanghai")


class _StubPlain:
    type = "Plain"

    def __init__(self, text: str):
        self.text = text


class _StubImage:
    type = "Image"

    def __init__(self, url: str):
        self.url = url


class _StubMessageChain:
    """Mimics AstrBot MessageChain.get_plain_text()'s space-joining over Plain components."""

    def __init__(self, chain):
        self.chain = list(chain)

    def get_plain_text(self) -> str:
        return " ".join(comp.text for comp in self.chain if isinstance(comp, _StubPlain))


class _StubLLMResponse:
    """Mimics AstrBot LLMResponse.completion_text property backed by result_chain."""

    def __init__(self, *, result_chain=None, completion_text="", is_chunk=False, id="resp-1", tools_call_name=None):
        self._completion_text = completion_text
        self.result_chain = result_chain
        self.is_chunk = is_chunk
        self.id = id
        self.usage = None
        self.raw_completion = None
        self.tools_call_name = list(tools_call_name or ())

    @property
    def completion_text(self):
        if self.result_chain:
            return self.result_chain.get_plain_text()
        return self._completion_text

    @completion_text.setter
    def completion_text(self, value):
        if self.result_chain:
            self.result_chain.chain = [c for c in self.result_chain.chain if not isinstance(c, _StubPlain)]
            self.result_chain.chain.insert(0, _StubPlain(value))
        else:
            self._completion_text = value


def _seed_wake_backlog_contact(app, ctx, *, parts, now, action="wake_backlog", with_morning_event=True):
    """Insert a valid proactive_contacts row and queue its first delivery part."""
    contact_id = "contact-wake-" + digest([ctx.key, stamp(now), parts])
    opened_at = now
    expires_at = now + timedelta(hours=2)
    body = "".join(parts)
    from companion_v2.delivery.media import manifest_hash
    from companion_v2.foundation.refs import OperationRef
    from companion_v2.storage.models import OperationState

    prefs = app.proactive.preferences.read(ctx, observed_at=now).unwrap()
    part_docs = [{"text": text, "payload_hash": manifest_hash(text, ())} for text in parts]
    automatic_origin = None
    if with_morning_event:
        if app.contact_schedule.wake_events is None:
            app.contact_schedule.wake_events = WakeContactEvents(app.proactive, app.role_state)
        batch_row = app.runtime.read_one(
            "SELECT batch_id FROM conversation_batches WHERE origin_key = ? ORDER BY rowid DESC LIMIT 1",
            (ctx.key,),
        )
        base_origin, _, _ = app.contact_schedule._origin(ctx, batch_row["batch_id"], now)
        zone = ZoneInfo(prefs.values["quiet_timezone"])
        automatic_origin = {
            **base_origin,
            "morning_event": {
                "kind": "morning",
                "action": action,
                "episode_key": "wake-backlog:test",
                "local_date": now.astimezone(zone).date().isoformat(),
                "window_start": stamp(opened_at),
                "window_end": stamp(expires_at),
                "confidence": 1.0,
                "source": "rest_backlog",
                "samples": 1,
            },
        }
    data = {
        "decision": "send",
        "purpose": "greeting",
        "preference_token": prefs.snapshot.resolution_token,
        "opened_at": stamp(opened_at),
        "expires_at": stamp(expires_at),
        "sources": [],
        "source_hashes": [],
        "parts": part_docs,
        "segmentation_settings": {"part_gap_mode": "fixed", "part_gap_ms": 0},
        **({"automatic_origin": automatic_origin} if automatic_origin is not None else {"administrator_test": True}),
    }
    operation = OperationRef("save-" + contact_id, PROACTIVE_GROUP, ctx.scope, VersionRef(contact_id, 1), contact_id)
    with app.runtime.transaction() as conn:
        app.proactive.operations.reserve(operation, parameter_hash=digest([contact_id, body]), observed_at=now).unwrap()
        conn.execute(
            """INSERT INTO proactive_contacts
               (contact_id, task_id, origin_key, record_json, body, payload_hash, operation_id, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                contact_id,
                "task-" + contact_id,
                ctx.key,
                json.dumps(data, ensure_ascii=False),
                body,
                manifest_hash(body, ()),
                operation.operation_id,
                stamp(now),
            ),
        )
        app.proactive.operations.transition(
            operation.operation_id,
            expected_state=OperationState.ACCEPTED,
            next_state=OperationState.COMPLETED,
            observed_at=now,
        ).unwrap()
    req0 = DeliveryRequest(
        PROACTIVE_GROUP,
        contact_id,
        ctx,
        contact_id,
        part_docs[0]["payload_hash"],
        opened_at,
        expires_at,
        sequence=0,
        part_count=len(part_docs),
    )
    app.outbound.queue(req0).unwrap()
    return contact_id, req0, part_docs


class WakeBacklogAndDeliveryRaceTests(JudgeFixture, unittest.IsolatedAsyncioTestCase):
    def _configure_sleep_hold(self, ctx, *, enable_sim=True, action=REST_SLEEP_ACTION_HOLD):
        owner = LifeConfigurationOwner(self.runtime.configuration_store)
        fields = life_configuration_fields()
        target = life_target_for(ctx)
        snap = owner.read(target, fields)
        owner.write(
            target,
            fields,
            changes={
                f"{LIFE_GROUP}.enable_rest_reply_simulation": enable_sim,
                f"{LIFE_GROUP}.rest_sleep_action": action,
            },
            reset=(),
            expected_revision=snap.revision,
            observed_at=self.clock.now(),
        )
        self.identity.issue_grant(
            grant_id="grant-life-wake-" + digest([ctx.key, stamp(self.clock.now())]),
            subject=ctx.actor.subject,
            scope=ctx.scope,
            capability="role.life.run",
            tier=AuthorizationTier.STANDARD,
            valid_from=self.clock.now() - timedelta(minutes=1),
            expected_revision=self.identity.revision,
        )

    def _publish_source(self, ctx, identifier: str, text: str, at: datetime) -> SourceRef:
        ref = SourceRef(
            identifier,
            "role.life.rest_backlog",
            ctx.scope,
            VersionRef(identifier, 1),
            at,
        )
        SourceRepository(self.runtime).publish(
            SourceRecord(ref, ctx.audience, digest(text), text),
            observed_at=at,
        )
        return ref

    async def test_on_delivered_runs_after_commit_and_wal_reader_sees_delivered(self):
        """Transaction MUST commit before on_delivered fires so WAL readers never see stale rows."""
        host, _ = await self.scheduled()
        app = host.application
        ctx = self.contact_context()
        now = self.clock.now()
        _contact_id, req0, _ = _seed_wake_backlog_contact(
            app, ctx, parts=["醒啦，看到你的消息了"], now=now, with_morning_event=False,
        )

        # Dispatch req0 so it moves to 'dispatched' with a valid operation_id.
        from companion_v2.execution.runner import TaskRun

        task_row = app.runtime.read_one(
            "SELECT task_id FROM background_deliveries WHERE delivery_id = ?",
            (req0.delivery_id,),
        )
        claim = app.tasks.claim_task(ctx, task_row["task_id"]).unwrap().claim
        task_rec = app.tasks.begin(claim).unwrap()
        run = TaskRun(app.tasks, claim, task_rec)
        envelope = app.outbound._dispatch(run)

        observed_in_callback = {}
        orig_on_delivered = app.outbound.on_delivered

        def _probe_on_delivered(delivery_id):
            observed_in_callback["write_depth"] = app.runtime._write_depth
            # Read from a brand-new worker thread to force a WAL reader pool connection!
            reader_state = {}

            def _read_on_other_thread():
                row = app.runtime.read_one(
                    "SELECT state, delivered_at FROM background_deliveries WHERE delivery_id = ?",
                    (delivery_id,),
                )
                reader_state["state"] = row["state"] if row else None
                reader_state["delivered_at"] = row["delivered_at"] if row else None

            t = threading.Thread(target=_read_on_other_thread)
            t.start()
            t.join(timeout=5)
            observed_in_callback["other_thread_state"] = reader_state.get("state")
            observed_in_callback["other_thread_delivered_at"] = reader_state.get("delivered_at")
            if orig_on_delivered is not None:
                orig_on_delivered(delivery_id)

        app.outbound.on_delivered = _probe_on_delivered
        receipt = DeliveryReceipt(
            part_id=envelope.part_id,
            operation_id=envelope.operation_id,
            origin_key=ctx.key,
            payload_hash=envelope.payload_hash,
            status="delivered",
            delivered_at=now,
            sender=app.outbound.sender.binding,
            platform_ref="plat-wal-1",
            receipt_ref="rcpt-wal-1",
        )
        await asyncio.to_thread(app.outbound._complete_receipt_and_result, receipt)

        self.assertEqual(observed_in_callback["write_depth"], 0)
        self.assertEqual(observed_in_callback["other_thread_state"], "delivered")
        self.assertIsNotNone(observed_in_callback["other_thread_delivered_at"])
        await app.close()

    async def test_cross_thread_spawn_returns_handle_no_sync_fallback_and_memory_pushed(self):
        """Worker-thread _mark_contact_sent schedules async post-hooks cleanly with 0 sync fallback & 100% memory push."""
        sink = _RecordingMemoryPush()
        host, _ = await self.scheduled(memory_push=sink)
        app = host.application
        ctx = self.contact_context()
        self._configure_sleep_hold(ctx)
        routine = app.life_runtime.bind(ctx, "原角色设定")
        sleep_act = routine.start_sleep("night-race", 480, sleep_kind="night")
        hold_at = self.clock.now() + timedelta(minutes=20)
        decision = private_sleep_hold_decision(
            self.runtime, ctx, now=hold_at, text="晚上记得喝温水", event_id="ev-race-1",
        )
        self.assertTrue(decision["held"])
        wake_at = hold_at + timedelta(hours=7)
        self.clock.advance(wake_at - self.clock.now())
        routine.wake(sleep_act.activity_id, expected_revision=sleep_act.revision, operation_id="wake-race")
        self.assertEqual(len(rest_gate.pending(self.runtime, ctx, now=wake_at)), 1)

        contact_id, req0, _ = _seed_wake_backlog_contact(
            app, ctx, parts=["刚醒看到你说喝温水啦"], now=wake_at,
        )
        from companion_v2.execution.runner import TaskRun

        task_row = app.runtime.read_one(
            "SELECT task_id FROM background_deliveries WHERE delivery_id = ?",
            (req0.delivery_id,),
        )
        claim = app.tasks.claim_task(ctx, task_row["task_id"]).unwrap().claim
        task_rec = app.tasks.begin(claim).unwrap()
        run = TaskRun(app.tasks, claim, task_rec)
        envelope = app.outbound._dispatch(run)
        receipt = DeliveryReceipt(
            part_id=envelope.part_id,
            operation_id=envelope.operation_id,
            origin_key=ctx.key,
            payload_hash=envelope.payload_hash,
            status="delivered",
            delivered_at=wake_at,
            sender=app.outbound.sender.binding,
            platform_ref="plat-race-1",
            receipt_ref="rcpt-race-1",
        )

        # Ensure app._driver exposes the active test event loop (just like production HostDriver).
        running_loop = asyncio.get_running_loop()
        orig_driver = app._driver
        app._driver = NS(get_loop=lambda: running_loop)
        sync_fallback_calls = []
        try:
            with patch.object(
                app, "_run_live_delivery_post_hooks_sync",
                side_effect=lambda did: sync_fallback_calls.append(did),
            ):
                await asyncio.to_thread(app.outbound._complete_receipt_and_result, receipt)
                # Synchronous consumption already cleared rest_backlog inside delivery_confirmed!
                self.assertEqual(rest_gate.pending(self.runtime, ctx, now=wake_at), ())
                # Cross-thread scheduling returned a non-None Handle -> zero duplicate sync fallback!
                self.assertEqual(sync_fallback_calls, [])
                # Wait for scheduled async post-delivery hooks to push memory & persist memory_pushed_at.
                for _ in range(100):
                    row = app.runtime.read_one(
                        "SELECT record_json FROM proactive_contacts WHERE contact_id = ?",
                        (contact_id,),
                    )
                    if json.loads(row["record_json"]).get("memory_pushed_at"):
                        break
                    await asyncio.sleep(0.02)
        finally:
            app._driver = orig_driver

        saved = json.loads(
            app.runtime.read_one(
                "SELECT record_json FROM proactive_contacts WHERE contact_id = ?",
                (contact_id,),
            )["record_json"]
        )
        self.assertIsNotNone(saved.get("memory_pushed_at"))
        self.assertEqual(len(sink.records), 1)
        await app.close()

    async def test_multipart_wake_backlog_consumes_on_final_part_and_logs_warning_on_error(self):
        """Multi-part wake_backlog keeps backlog alive until final part (or mid-burst stop) and logs warning on error."""
        host, _ = await self.scheduled()
        app = host.application
        ctx = self.contact_context()
        self._configure_sleep_hold(ctx)
        routine = app.life_runtime.bind(ctx, "原角色设定")
        sleep_act = routine.start_sleep("night-multi", 480, sleep_kind="night")
        hold_at = self.clock.now() + timedelta(minutes=15)
        private_sleep_hold_decision(self.runtime, ctx, now=hold_at, text="早安留言", event_id="ev-multi-1")
        wake_at = hold_at + timedelta(hours=7)
        self.clock.advance(wake_at - self.clock.now())
        routine.wake(sleep_act.activity_id, expected_revision=sleep_act.revision, operation_id="wake-multi")

        contact_id, req0, part_docs = _seed_wake_backlog_contact(
            app, ctx, parts=["刚睡醒呀", "看到你昨晚发的留言了"], now=wake_at,
        )
        # Mark part 0 delivered directly, then call delivery_confirmed(part 0):
        # backlog stays present so part 1 passes wake_events.validate, and part 1 gets queued!
        with app.runtime.transaction() as conn:
            conn.execute(
                "UPDATE background_deliveries SET state = 'delivered', delivered_at = ? WHERE delivery_id = ?",
                (stamp(wake_at), req0.delivery_id),
            )
        queued_next = app.proactive.delivery_confirmed(req0.delivery_id)
        self.assertTrue(queued_next)
        self.assertEqual(len(rest_gate.pending(self.runtime, ctx, now=wake_at)), 1)

        # Deliver part 1 (final part): delivery_confirmed synchronously consumes rest_backlog!
        req1 = app.proactive._part_request(
            contact_id,
            ctx,
            json.loads(app.runtime.read_one(
                "SELECT record_json FROM proactive_contacts WHERE contact_id = ?", (contact_id,)
            )["record_json"]),
            1,
            wake_at,
        )
        with app.runtime.transaction() as conn:
            conn.execute(
                "UPDATE background_deliveries SET state = 'delivered', delivered_at = ? WHERE delivery_id = ?",
                (stamp(wake_at), req1.delivery_id),
            )

        # Verify warning is logged (never silently swallowed) if rest_gate.consume raises!
        with (
            patch.object(rest_gate, "consume", side_effect=RuntimeError("simulated sqlite failure")),
            self.assertLogs("companion_v2.proactive.service", level=logging.WARNING) as logs,
        ):
            app.proactive.delivery_confirmed(req1.delivery_id)
        self.assertTrue(any("wake backlog consume failed" in line for line in logs.output))

        # Normal delivery_confirmed on final part clears backlog cleanly.
        app.proactive.delivery_confirmed(req1.delivery_id)
        self.assertEqual(rest_gate.pending(self.runtime, ctx, now=wake_at), ())
        await app.close()

    async def test_wake_now_and_realtime_private_reply_clear_rest_backlog(self):
        """Near-morning wake_now, explicit private wakeup, and real-time private reply all clear rest_backlog."""
        host, _ = await self.scheduled()
        app = host.application
        ctx = self.contact_context()
        self._configure_sleep_hold(ctx)
        routine = app.life_runtime.bind(ctx, "原角色设定")

        # 1. Near-morning wake_now (within 60m of planned_wake_at -> COMPLETED/'awake') clears backlog cleanly!
        sleep1 = routine.start_sleep("night-wakenow", 480, sleep_kind="night")
        hold_at = self.clock.now() + timedelta(minutes=30)
        self.clock.advance(timedelta(minutes=30))
        private_sleep_hold_decision(self.runtime, ctx, now=hold_at, text="明早一起吃早饭", event_id="ev-wn-1")
        self.assertEqual(len(rest_gate.pending(self.runtime, ctx, now=hold_at)), 1)

        near_wake = sleep1.work.due_at - timedelta(minutes=30)
        self.clock.advance(near_wake - self.clock.now())
        urgent = TurnIntentBundle(
            source="laya_bundle", evaluated_heads=frozenset({"wake_urgency"}), wake_urgency="urgent",
        )
        wake_decision = private_sleep_hold_decision(
            self.runtime, ctx, now=near_wake, text="起床啦快看下消息", event_id="ev-wn-2",
            turn_intent_bundle=urgent,
        )
        self.assertEqual(wake_decision["outcome"], "wake_now")
        # rest_gate.save must not resurrect the cleared backlog!
        self.assertEqual(rest_gate.pending(self.runtime, ctx, now=near_wake), ())
        routine.wake(sleep1.activity_id, expected_revision=sleep1.revision, operation_id="wake-after-wakenow")

        # 2. Group-context reply does NOT clear private rest_backlog; private real-time reply DOES!
        self.clock.advance(timedelta(hours=16))
        sleep2 = routine.start_sleep("night-reply-clear", 480, sleep_kind="night")
        hold2_at = self.clock.now() + timedelta(minutes=20)
        self.clock.advance(timedelta(minutes=20))
        private_sleep_hold_decision(self.runtime, ctx, now=hold2_at, text="醒来回我一下", event_id="ev-rc-1")
        self.assertEqual(len(rest_gate.pending(self.runtime, ctx, now=hold2_at)), 1)

        near_wake2 = sleep2.work.due_at - timedelta(minutes=25)
        self.clock.advance(near_wake2 - self.clock.now())
        routine.wake(sleep2.activity_id, expected_revision=sleep2.revision, operation_id="wake-reply-clear")
        self.assertEqual(len(rest_gate.pending(self.runtime, ctx, now=near_wake2)), 1)
        group_scope = ScopeRef(
            ctx.scope.installation_id, ctx.scope.platform, ScopeKind.GROUP, "grp-1",
            ctx.scope.bot_id, ctx.scope.account_id, "conv-g1", "sess-g1",
        )
        group_ctx = type(ctx)(
            ctx.actor, RoleBinding(group_scope, ctx.role_binding.role, 1),
            AudienceRef(group_scope, (ctx.actor.subject,)),
        )
        session = NS(
            runtime=app.runtime,
            application=app,
            now=lambda: near_wake2,
            authorize=lambda _ctx: None,
        )
        obs = CoreReplyObservations(session)
        fut_group = obs.output(
            {
                "context": group_ctx,
                "turn_id": "core-reply:group-1",
                "event_id": "ev-grp-1",
                "instruction": "原角色设定",
                "text": "群里早安",
                "trailing_meta_enabled": True,
            },
            "群里早呀",
            state="send_returned",
        )
        await fut_group
        self.assertEqual(len(rest_gate.pending(self.runtime, ctx, now=near_wake2)), 1)

        # Now a real-time private reply completes via CoreReplyObservations -> clears rest_backlog
        # EVEN IF local time is inside 23:00-08:30!
        prepared = {
            "context": ctx,
            "turn_id": "core-reply:realtime-1",
            "event_id": "ev-rt-1",
            "instruction": "原角色设定",
            "text": "早上好呀",
            "trailing_meta_enabled": True,
        }
        fut = obs.output(prepared, "早呀，刚睡醒正在看你消息呢", state="send_returned")
        await fut
        self.assertEqual(rest_gate.pending(self.runtime, ctx, now=near_wake2), ())
        await app.close()

    async def test_wake_events_supersedes_and_clears_backlog_after_realtime_private_chat(self):
        """Real-time private chat after rest backlog suppresses wake_backlog & auto-clears."""
        host, _ = await self.scheduled()
        app = host.application
        ctx = self.contact_context()
        self._configure_sleep_hold(ctx)
        routine = app.life_runtime.bind(ctx, "原角色设定")

        sleep_act = routine.start_sleep("night-0851-repro", 480, sleep_kind="night")
        hold_at = self.clock.now() + timedelta(minutes=30)
        self.clock.advance(timedelta(minutes=30))
        private_sleep_hold_decision(self.runtime, ctx, now=hold_at, text="07:45 发的消息", event_id="ev-0745")
        hold2_at = hold_at + timedelta(minutes=4)
        self.clock.advance(timedelta(minutes=4))
        private_sleep_hold_decision(self.runtime, ctx, now=hold2_at, text="07:49 发的消息", event_id="ev-0749")

        wake_at = hold2_at + timedelta(minutes=39)
        self.clock.advance(wake_at - self.clock.now())
        routine.wake(sleep_act.activity_id, expected_revision=sleep_act.revision, operation_id="wake-0828")

        # User already chatted in real-time private turns after 07:49 (e.g. completed native turn at 08:08)!
        chat_at = hold2_at + timedelta(minutes=19)
        turns = NativeConversationTurns(self.runtime)
        prepared = {
            "context": ctx,
            "turn_id": "core-reply:chat-0808",
            "instruction": "原角色设定",
            "native_input": NS(at=chat_at),
        }
        turns.mark(prepared, "completed", at=chat_at)
        turns.sent("core-reply:chat-0808", chat_at)

        check_at = wake_at + timedelta(minutes=23)
        self.clock.advance(check_at - self.clock.now())
        self.settings(app, {"morning_chain_enabled": False}).unwrap()
        prefs = app.proactive.preferences.read(ctx, observed_at=check_at).unwrap()
        wake_events = app.contact_schedule.wake_events or WakeContactEvents(app.proactive, app.role_state)

        # select() sees real-time private chat > latest backlog timestamp -> returns None & auto-clears backlog!
        candidate = wake_events.select(ctx, prefs, check_at)
        self.assertIsNone(candidate)
        self.assertEqual(rest_gate.pending(self.runtime, ctx, now=check_at), ())

        # Also verify validate() directly catches both last_input_at and last_reply_at supersession & auto-clears!
        for field in ("last_input_at", "last_reply_at"):
            src = self._publish_source(ctx, f"src-val-{field}", "测试积压", hold2_at)
            rest_gate.save(
                self.runtime,
                ctx,
                {
                    **rest_gate.empty_document(),
                    "backlog": [
                        rest_gate.backlog_entry(
                            now=hold2_at, reason="private_sleep_hold", source=src, sleep=sleep_act.activity_id,
                        )
                    ],
                },
            )
            marker = {
                "kind": "morning",
                "action": "wake_backlog",
                "episode_key": "wake-backlog:test",
                "local_date": check_at.astimezone(ZoneInfo(prefs.values["quiet_timezone"])).date().isoformat(),
                "window_start": stamp(check_at),
                "window_end": stamp(check_at + timedelta(hours=2)),
                "confidence": 1.0,
                "source": "rest_backlog",
                "samples": 1,
            }
            with self.assertRaises(TaskError) as err:
                wake_events.validate(ctx, marker, check_at, interaction={field: stamp(chat_at)})
            self.assertEqual(err.exception.code, "contact_morning_superseded")
            self.assertEqual(rest_gate.pending(self.runtime, ctx, now=check_at), ())
        await app.close()

    async def test_rest_gate_18h_ttl_cross_session_pruning_and_db_self_heal(self):
        """pending() & append_backlog() enforce 18h TTL + sleep-session binding and self-heal stale DB entries."""
        host, _ = await self.scheduled()
        app = host.application
        ctx = self.contact_context()
        self._configure_sleep_hold(ctx)
        routine = app.life_runtime.bind(ctx, "原角色设定")

        # Create 3 historical sleep sessions matching 12-14, 12-15, 12-17.
        sleep_day1 = routine.start_sleep("sleep-day1", 480, sleep_kind="night")
        t_day1 = self.clock.now() + timedelta(minutes=10)
        self.clock.advance(timedelta(hours=8))
        routine.wake(sleep_day1.activity_id, expected_revision=sleep_day1.revision, operation_id="wake-d1")

        self.clock.advance(timedelta(hours=16))
        sleep_day2 = routine.start_sleep("sleep-day2", 480, sleep_kind="night")
        t_day2 = self.clock.now() + timedelta(minutes=10)
        self.clock.advance(timedelta(hours=8))
        routine.wake(sleep_day2.activity_id, expected_revision=sleep_day2.revision, operation_id="wake-d2")

        self.clock.advance(timedelta(hours=40))
        sleep_day4 = routine.start_sleep("sleep-day4", 480, sleep_kind="night")
        t_day4_1 = self.clock.now() + timedelta(hours=6)
        t_day4_2 = t_day4_1 + timedelta(minutes=4)
        self.clock.advance(timedelta(hours=8))
        routine.wake(sleep_day4.activity_id, expected_revision=sleep_day4.revision, operation_id="wake-d4")
        now_morning = self.clock.now() + timedelta(minutes=23)

        # Seed all 4 stuck backlog entries directly into runtime_metadata (simulating pre-fix production SQLite).
        stuck_doc = {
            **rest_gate.empty_document(),
            "backlog": [
                rest_gate.backlog_entry(now=t_day1, reason="private_sleep_hold", sleep=sleep_day1.activity_id),
                rest_gate.backlog_entry(now=t_day2, reason="private_sleep_hold", sleep=sleep_day2.activity_id),
                rest_gate.backlog_entry(now=t_day4_1, reason="private_sleep_hold", sleep=sleep_day4.activity_id),
                rest_gate.backlog_entry(now=t_day4_2, reason="private_sleep_hold", sleep=sleep_day4.activity_id),
            ],
        }
        rest_gate.save(self.runtime, ctx, stuck_doc)
        self.assertEqual(len(rest_gate.document(self.runtime, ctx)["backlog"]), 4)

        # Read-path self-healing: pending() drops day1 & day2 AND persists the cleaned list to SQLite!
        kept = rest_gate.pending(self.runtime, ctx, now=now_morning)
        self.assertEqual(len(kept), 2)
        self.assertEqual([e["sleep"] for e in kept], [sleep_day4.activity_id, sleep_day4.activity_id])
        self.assertEqual(len(rest_gate.document(self.runtime, ctx)["backlog"]), 2)

        # Even within 18h: starting a newer afternoon nap drops night-sleep entries on both pending() and append_backlog()!
        self.clock.advance(timedelta(hours=4))
        nap = routine.start_sleep("sleep-nap-same-day", 60, sleep_kind="nap")
        nap_now = self.clock.now() + timedelta(minutes=5)
        self.assertEqual(rest_gate.pending(self.runtime, ctx, now=nap_now), ())
        self.assertEqual(len(rest_gate.document(self.runtime, ctx)["backlog"]), 0)

        # append_backlog() also strips >18h and old-session entries from raw state before appending.
        settings = rest_gate.read_settings(self.runtime, ctx)
        dirty_state = {
            **rest_gate.empty_document(),
            "backlog": [
                rest_gate.backlog_entry(now=nap_now - timedelta(hours=19), reason="old_ttl", sleep=nap.activity_id),
                rest_gate.backlog_entry(now=nap_now - timedelta(hours=2), reason="old_sleep", sleep=sleep_day4.activity_id),
                rest_gate.backlog_entry(now=nap_now - timedelta(minutes=2), reason="same_nap", sleep=nap.activity_id),
            ],
        }
        updated = rest_gate.append_backlog(
            dirty_state,
            now=nap_now,
            settings=settings,
            entry=rest_gate.backlog_entry(now=nap_now, reason="new_nap", sleep=nap.activity_id),
        )
        self.assertEqual([e["reason"] for e in updated["backlog"]], ["same_nap", "new_nap"])

        # After 18h+1m, even same-session entries expire and self-heal to empty!
        rest_gate.save(self.runtime, ctx, updated)
        expired_at = nap_now + rest_gate.BACKLOG_TTL + timedelta(minutes=1)
        self.assertEqual(rest_gate.pending(self.runtime, ctx, now=expired_at), ())
        self.assertEqual(rest_gate.document(self.runtime, ctx)["backlog"], [])
        await app.close()

    def test_backlog_prompt_includes_mm_dd_date_when_cross_day(self):
        """Cross-day backlog entries MUST render MM-DD HH:MM while same-day entries stay HH:MM."""
        now_cst = datetime(2026, 12, 17, 8, 51, tzinfo=SHANGHAI)
        entries = [
            {"at": datetime(2026, 12, 14, 2, 16, tzinfo=SHANGHAI).astimezone(timezone.utc).isoformat()},
            {"at": datetime(2026, 12, 16, 23, 45, tzinfo=SHANGHAI).astimezone(timezone.utc).isoformat()},
            {"at": datetime(2026, 12, 17, 7, 45, tzinfo=SHANGHAI).astimezone(timezone.utc).isoformat()},
        ]
        prompt = rest_gate.backlog_prompt(
            entries,
            ["三天前凌晨消息", "昨晚睡前消息", "今晨消息"],
            timezone="Asia/Shanghai",
            max_messages=4,
            now=now_cst.astimezone(timezone.utc),
        )
        self.assertIn("1. 12-14 02:16｜三天前凌晨消息", prompt)
        self.assertIn("2. 12-16 23:45｜昨晚睡前消息", prompt)
        self.assertIn("3. 07:45｜今晨消息", prompt)
        self.assertNotIn("1. 02:16｜", prompt)

        # Even without explicit now=, multi-day entries anchor to the newest entry's date.
        prompt_no_now = rest_gate.backlog_prompt(
            entries,
            ["三天前凌晨消息", "昨晚睡前消息", "今晨消息"],
            timezone="Asia/Shanghai",
            max_messages=4,
        )
        self.assertIn("1. 12-14 02:16｜三天前凌晨消息", prompt_no_now)
        self.assertIn("3. 07:45｜今晨消息", prompt_no_now)


class NativeStreamPlainJoinDefenseTests(unittest.IsolatedAsyncioTestCase):
    async def test_coalesces_consecutive_plain_components_zero_injected_spaces(self):
        """Reproduces legacy Core Gemini SSE bug: multiple Plain chunks joined with ' ' by get_plain_text()."""
        chunks = ["今天早上醒来", "发现窗外", "下起了小雨，", "空气特别清新。"]

        class _LegacyGeminiStream:
            async def _query_stream(self, _payload, _tools, request_max_retries=1):
                for part in chunks:
                    yield _StubLLMResponse(
                        result_chain=_StubMessageChain([_StubPlain(part)]),
                        is_chunk=True,
                        id="gem-1",
                    )
                # Legacy buggy Core appends one Plain per SSE chunk into final.result_chain!
                yield _StubLLMResponse(
                    result_chain=_StubMessageChain([_StubPlain(part) for part in chunks]),
                    is_chunk=False,
                    id="gem-1",
                )

        # Confirm the stub really reproduces the bug before NativeStreamAccumulator normalizes it.
        buggy = _StubLLMResponse(result_chain=_StubMessageChain([_StubPlain(part) for part in chunks]))
        self.assertEqual(buggy.completion_text, "今天早上醒来 发现窗外 下起了小雨， 空气特别清新。")

        received_deltas = []

        async def _on_content(delta):
            received_deltas.append(delta)

        acc = NativeStreamAccumulator(on_content=_on_content)
        final = await acc.query(_LegacyGeminiStream(), {}, None)

        expected = "".join(chunks)
        self.assertEqual(final.completion_text, expected)
        self.assertEqual(len(final.result_chain.chain), 1)
        self.assertEqual(final.result_chain.chain[0].text, expected)
        self.assertEqual("".join(received_deltas), expected)

    async def test_coalesces_json_split_across_plain_chunks_without_breaking_schema(self):
        """JSON keys/enums split across Gemini SSE chunks must remain valid JSON with zero injected spaces."""
        json_chunks = ['{"mo', 'od":{"int', 'ensity":"mi', 'ld","label":"安', '静"}}']

        class _JsonStream:
            async def _query_stream(self, _payload, _tools, request_max_retries=1):
                for part in json_chunks:
                    yield _StubLLMResponse(
                        result_chain=_StubMessageChain([_StubPlain(part)]),
                        is_chunk=True,
                        id="gem-json",
                    )
                yield _StubLLMResponse(
                    result_chain=_StubMessageChain([_StubPlain(part) for part in json_chunks]),
                    is_chunk=False,
                    id="gem-json",
                )

        acc = NativeStreamAccumulator()
        final = await acc.query(_JsonStream(), {}, None)
        parsed = json.loads(final.completion_text)
        self.assertEqual(parsed, {"mood": {"intensity": "mild", "label": "安静"}})

    async def test_preserves_non_plain_component_order_while_coalescing_adjacent_plain(self):
        """Mixed [Plain, Plain, Image, Plain, Plain] coalesces adjacent Plains without moving Image."""
        class _MixedChainStream:
            async def _query_stream(self, _payload, _tools, request_max_retries=1):
                yield _StubLLMResponse(
                    result_chain=_StubMessageChain([
                        _StubPlain("你"),
                        _StubPlain("好"),
                        _StubImage("https://example.invalid/pic.png"),
                        _StubPlain("世"),
                        _StubPlain("界"),
                    ]),
                    is_chunk=False,
                    id="gem-mixed",
                )

        acc = NativeStreamAccumulator()
        final = await acc.query(_MixedChainStream(), {}, None)
        chain = final.result_chain.chain
        self.assertEqual(len(chain), 3)
        self.assertIsInstance(chain[0], _StubPlain)
        self.assertEqual(chain[0].text, "你好")
        self.assertIsInstance(chain[1], _StubImage)
        self.assertIsInstance(chain[2], _StubPlain)
        self.assertEqual(chain[2].text, "世界")
        self.assertEqual(final.completion_text, "你好 世界")

    async def test_normalizes_plain_attribute_stub_and_chainless_space_joined_final(self):
        """Handles both SimpleNamespace final with stale completion_text and chainless space-joined final."""
        parts = ["早安", "今天", "见"]

        class _StaticAttrStream:
            async def _query_stream(self, _payload, _tools, request_max_retries=1):
                for p in parts:
                    yield NS(is_chunk=True, id="s1", completion_text=p)
                chain = _StubMessageChain([_StubPlain(p) for p in parts])
                yield NS(
                    is_chunk=False,
                    id="s1",
                    result_chain=chain,
                    completion_text=chain.get_plain_text(),
                    tools_call_name=[],
                )

        final1 = await NativeStreamAccumulator().query(_StaticAttrStream(), {}, None)
        self.assertEqual(final1.completion_text, "早安今天见")
        self.assertEqual(len(final1.result_chain.chain), 1)

        class _ChainlessJoinedStream:
            async def _query_stream(self, _payload, _tools, request_max_retries=1):
                for p in parts:
                    yield NS(is_chunk=True, id="s2", completion_text=p)
                yield NS(
                    is_chunk=False,
                    id="s2",
                    result_chain=None,
                    completion_text=" ".join(parts),
                    tools_call_name=[],
                )

        final2 = await NativeStreamAccumulator().query(_ChainlessJoinedStream(), {}, None)
        self.assertEqual(final2.completion_text, "早安今天见")


if __name__ == "__main__":
    unittest.main()
