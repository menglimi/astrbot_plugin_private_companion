"""Regression tests for private handoff watchdog, _bounded_session_lock leak race, and BUG-001 soft-rollback exit."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import logging
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch

from astrbot.core.utils.session_lock import session_lock_manager

from astrbot_host import astrbot_compat
from astrbot_host import core_reply
from astrbot_host import core_reply_perception as perception
from astrbot_host.private_turn_lifecycle import PrivateTurnLifecycle, TurnStage
from companion_v2.foundation.outcome import Outcome
from tests.test_main_core_reply import CoreReplyEvent
from tests.test_main_no_reply import ENTRY


def _make_plugin(*, runtime=None):
    plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
    target = NS(target_id="target-priv-watchdog")
    host_context = NS(agent=NS(_runtimes={"astrbot": runtime})) if runtime is not None else None
    plugin.context = host_context
    plugin.staging = NS(
        context=host_context,
        target_for_event=lambda _: target,
        authorize_core_reply=AsyncMock(return_value=Outcome.success(True)),
        session_topology=NS(reply_enabled=AsyncMock(return_value=True)),
    )
    plugin._core_followup_guard = ENTRY.CoreReplyFollowUpGuard(
        host_context=host_context,
        host_serializes_media=True,
    )
    plugin._record_no_reply = Mock()
    return plugin


class PrivateWatchdogTests(unittest.IsolatedAsyncioTestCase):
    async def test_waiting_message_behind_active_progressing_turn_does_not_false_stall_or_spam_resend(self):
        umo = "qq-main:FriendMessage:200"
        exec_lock = asyncio.Lock()
        turn1_event = CoreReplyEvent()
        turn1_event.unified_msg_origin = umo
        turn1_started = asyncio.Event()
        release_turn1 = asyncio.Event()

        class ProgressingTurn:
            def __init__(self):
                self.id = "turn-1-progressing"
                self.input = NS(event=turn1_event)
                self.elapsed_seconds = 65.0
                self.done = False
                self._events = [NS(created_at=datetime.now(timezone.utc) - timedelta(seconds=3))]
                self.request_stop = Mock()
                self.cancel = AsyncMock()

        prior_turn = ProgressingTurn()
        active_turns = {umo: prior_turn}
        runtime = NS(active_turn=lambda key: active_turns.get(key))
        plugin = _make_plugin(runtime=runtime)

        async def run_turn1():
            async with exec_lock:
                turn1_started.set()
                await release_turn1.wait()
            prior_turn.done = True
            active_turns.pop(umo, None)

        t1 = asyncio.create_task(run_turn1())
        await asyncio.wait_for(turn1_started.wait(), 1.0)

        m2 = CoreReplyEvent()
        m2.unified_msg_origin = umo
        m2.get_sender_id = lambda: "200"
        prepared = {"event_ref": "ev-m2-progress", "origin_key": "origin", "channel": "private"}
        ENTRY.prepare_core_reply_event(m2, prepared, authorize=AsyncMock())

        async def run_m2():
            await plugin._enter_core_reply_followup_guard(
                m2, prepared=prepared, event_ref=prepared["event_ref"], channel="private"
            )
            plugin._watch_core_handoff_delay(
                m2, prepared["event_ref"], timeout_seconds=0.02, hard_stall_seconds=180.0
            )
            async with exec_lock:
                m2.get_extra(ENTRY.CORE_REPLY_CONTEXT_EXTRA)["_core_request_seen"] = True

        t2 = asyncio.create_task(run_m2())
        # Let watchdog tick multiple times past timeout_seconds while Turn 1 is healthy.
        await asyncio.sleep(0.08)
        self.assertFalse(t2.done(), "Waiting M2 must not be cancelled while Turn 1 is legitimately active")
        prior_turn.request_stop.assert_not_called()
        prior_turn.cancel.assert_not_awaited()

        # Even if total elapsed > 180s, fresh recent event progress keeps Turn 1 alive.
        prior_turn.elapsed_seconds = 240.0
        prior_turn._events.append(NS(created_at=datetime.now(timezone.utc) - timedelta(seconds=2)))
        await asyncio.sleep(0.05)
        self.assertFalse(t2.done())
        prior_turn.request_stop.assert_not_called()

        release_turn1.set()
        await asyncio.wait_for(asyncio.gather(t1, t2), 1.0)
        await asyncio.sleep(0)

        plugin._record_no_reply.assert_not_called()
        self.assertEqual(m2.sent, [])
        self.assertFalse(m2.get_extra(ENTRY.CORE_REPLY_CONTEXT_EXTRA).get("_core_handoff_timeout"))

    async def test_waiting_message_behind_hard_stalled_turn_cancels_prior_turn_and_recovers(self):
        umo = "qq-main:FriendMessage:201"
        exec_lock = asyncio.Lock()
        turn1_event = CoreReplyEvent()
        turn1_event.unified_msg_origin = umo
        turn1_started = asyncio.Event()
        stop_called = asyncio.Event()

        class StalledTurn:
            def __init__(self):
                self.id = "turn-1-stalled"
                self.input = NS(event=turn1_event)
                self.elapsed_seconds = 210.0
                self.done = False
                self._events = [NS(created_at=datetime.now(timezone.utc) - timedelta(seconds=210))]
                self.task = None

            def request_stop(self):
                stop_called.set()
                if self.task is not None and not self.task.done():
                    self.task.cancel()

        prior_turn = StalledTurn()
        active_turns = {umo: prior_turn}
        runtime = NS(active_turn=lambda key: active_turns.get(key))
        plugin = _make_plugin(runtime=runtime)

        async def run_stalled_turn1():
            try:
                async with exec_lock:
                    turn1_started.set()
                    await asyncio.sleep(30.0)
            finally:
                prior_turn.done = True
                active_turns.pop(umo, None)

        t1 = asyncio.create_task(run_stalled_turn1())
        prior_turn.task = t1
        await asyncio.wait_for(turn1_started.wait(), 1.0)

        m2 = CoreReplyEvent()
        m2.unified_msg_origin = umo
        m2.get_sender_id = lambda: "201"
        prepared = {"event_ref": "ev-m2-recover", "origin_key": "origin", "channel": "private"}
        ENTRY.prepare_core_reply_event(m2, prepared, authorize=AsyncMock())

        async def run_m2():
            await plugin._enter_core_reply_followup_guard(
                m2, prepared=prepared, event_ref=prepared["event_ref"], channel="private"
            )
            plugin._watch_core_handoff_delay(
                m2, prepared["event_ref"], timeout_seconds=0.02, hard_stall_seconds=180.0
            )
            async with exec_lock:
                m2.get_extra(ENTRY.CORE_REPLY_CONTEXT_EXTRA)["_core_request_seen"] = True

        t2 = asyncio.create_task(run_m2())
        await asyncio.wait_for(stop_called.wait(), 1.0)
        await asyncio.wait_for(t2, 1.0)
        with self.assertRaises(asyncio.CancelledError):
            await t1

        self.assertTrue(m2.get_extra(ENTRY.CORE_REPLY_CONTEXT_EXTRA)["_core_request_seen"])
        self.assertFalse(exec_lock.locked())
        plugin._record_no_reply.assert_not_called()
        self.assertEqual(m2.sent, [])

    async def test_hard_stalled_turn_ignoring_graceful_stop_escalates_to_async_cancel(self):
        umo = "qq-main:FriendMessage:202"
        exec_lock = asyncio.Lock()
        turn1_event = CoreReplyEvent()
        turn1_event.unified_msg_origin = umo
        turn1_started = asyncio.Event()
        events_log: list[str] = []

        class HungStreamTurn:
            def __init__(self):
                self.id = "turn-1-hung-sse"
                self.input = NS(event=turn1_event)
                self.elapsed_seconds = 195.0
                self.done = False
                self.task = None

            def request_stop(self):
                # Simulates a hung stream that ignores cooperative _abort_signal.
                events_log.append("request_stop")

            async def cancel(self):
                events_log.append("cancel")
                if self.task is not None and not self.task.done():
                    self.task.cancel()
                    await asyncio.gather(self.task, return_exceptions=True)

        prior_turn = HungStreamTurn()
        active_turns = {umo: prior_turn}
        runtime = NS(active_turn=lambda key: active_turns.get(key))
        plugin = _make_plugin(runtime=runtime)

        async def run_hung_turn1():
            try:
                async with exec_lock:
                    turn1_started.set()
                    await asyncio.sleep(30.0)
            finally:
                prior_turn.done = True
                active_turns.pop(umo, None)

        t1 = asyncio.create_task(run_hung_turn1())
        prior_turn.task = t1
        await asyncio.wait_for(turn1_started.wait(), 1.0)

        m2 = CoreReplyEvent()
        m2.unified_msg_origin = umo
        m2.get_sender_id = lambda: "202"
        prepared = {"event_ref": "ev-m2-escalate", "origin_key": "origin", "channel": "private"}
        ENTRY.prepare_core_reply_event(m2, prepared, authorize=AsyncMock())

        async def run_m2():
            await plugin._enter_core_reply_followup_guard(
                m2, prepared=prepared, event_ref=prepared["event_ref"], channel="private"
            )
            plugin._watch_core_handoff_delay(
                m2, prepared["event_ref"], timeout_seconds=0.02, hard_stall_seconds=180.0
            )
            async with exec_lock:
                m2.get_extra(ENTRY.CORE_REPLY_CONTEXT_EXTRA)["_core_request_seen"] = True

        await asyncio.wait_for(asyncio.create_task(run_m2()), 1.5)
        self.assertEqual(events_log, ["request_stop", "cancel"])
        self.assertTrue(prior_turn.done)
        self.assertFalse(exec_lock.locked())
        plugin._record_no_reply.assert_not_called()

    async def test_genuine_handoff_stall_without_prior_turn_preserves_timeout_and_logs_lock_probe(self):
        umo = "qq-main:FriendMessage:203"
        plugin = _make_plugin(runtime=NS(active_turn=lambda _: None))

        async def run_stalled(*, hold_session_lock: bool):
            lock_cm = session_lock_manager.acquire_lock(umo) if hold_session_lock else None
            if lock_cm is not None:
                await lock_cm.__aenter__()
            try:
                event = CoreReplyEvent()
                event.unified_msg_origin = umo
                event.get_sender_id = lambda: "203"
                prepared = {
                    "event_ref": f"ev-stall-{int(hold_session_lock)}",
                    "origin_key": "origin",
                    "channel": "private",
                }
                ENTRY.prepare_core_reply_event(event, prepared, authorize=AsyncMock())

                async def worker():
                    await plugin._enter_core_reply_followup_guard(
                        event, prepared=prepared, event_ref=prepared["event_ref"], channel="private"
                    )
                    plugin._watch_core_handoff_delay(event, prepared["event_ref"], timeout_seconds=0.01)
                    await asyncio.sleep(5.0)

                with self.assertRaises(asyncio.CancelledError):
                    await asyncio.create_task(worker())
                await asyncio.sleep(0)
                if getattr(plugin, "_silent_core_notices", None):
                    await asyncio.gather(*list(plugin._silent_core_notices))
                return event
            finally:
                if lock_cm is not None:
                    await lock_cm.__aexit__(None, None, None)

        ev_no_lock = await run_stalled(hold_session_lock=False)
        self.assertEqual(plugin._record_no_reply.call_args.args[1], "core_pipeline_stalled")
        self.assertEqual(
            ev_no_lock.get_extra(ENTRY.CORE_REPLY_CONTEXT_EXTRA)["_core_handoff_timeout_detail"],
            "no_active_prior_turn",
        )
        self.assertFalse(
            ev_no_lock.get_extra(ENTRY.CORE_REPLY_CONTEXT_EXTRA)["_core_handoff_session_lock_held"]
        )
        self.assertIn("可以再发一次", ev_no_lock.sent[0].chain[0].text)

        plugin._record_no_reply.reset_mock()
        ev_with_lock = await run_stalled(hold_session_lock=True)
        self.assertEqual(plugin._record_no_reply.call_args.args[1], "core_pipeline_stalled")
        self.assertEqual(
            ev_with_lock.get_extra(ENTRY.CORE_REPLY_CONTEXT_EXTRA)["_core_handoff_timeout_detail"],
            "suspected_session_lock_wait",
        )
        self.assertTrue(
            ev_with_lock.get_extra(ENTRY.CORE_REPLY_CONTEXT_EXTRA)["_core_handoff_session_lock_held"]
        )
        self.assertIn("可以再发一次", ev_with_lock.sent[0].chain[0].text)

    async def test_active_turn_belonging_to_self_is_not_treated_as_prior_turn(self):
        umo = "qq-main:FriendMessage:204"
        event = CoreReplyEvent()
        event.unified_msg_origin = umo
        event.get_sender_id = lambda: "204"
        self_turn = NS(id="turn-self", input=NS(event=event), elapsed_seconds=10.0, done=False)
        plugin = _make_plugin(runtime=NS(active_turn=lambda key: self_turn if key == umo else None))
        prepared = {"event_ref": "ev-self-stall", "origin_key": "origin", "channel": "private"}
        ENTRY.prepare_core_reply_event(event, prepared, authorize=AsyncMock())

        async def worker():
            await plugin._enter_core_reply_followup_guard(
                event, prepared=prepared, event_ref=prepared["event_ref"], channel="private"
            )
            plugin._watch_core_handoff_delay(event, prepared["event_ref"], timeout_seconds=0.01)
            await asyncio.sleep(5.0)

        with self.assertRaises(asyncio.CancelledError):
            await asyncio.create_task(worker())
        await asyncio.sleep(0)
        self.assertEqual(plugin._record_no_reply.call_args.args[1], "core_pipeline_stalled")


class BoundedSessionLockLeakTests(unittest.IsolatedAsyncioTestCase):
    async def test_timeout_race_at_aenter_completion_still_calls_aexit_and_releases_lock(self):
        lock = asyncio.Lock()
        aexit_calls: list[tuple] = []

        class RacingLockCM:
            async def __aenter__(self):
                await lock.acquire()
                return self

            async def __aexit__(self, exc_type, exc_val, exc_tb):
                aexit_calls.append((exc_type, exc_val, exc_tb))
                lock.release()
                return False

        async def racing_wait_for(aw, timeout):
            # Simulates __aenter__() completing on the exact timeout tick:
            # inner enter_task finishes and acquires the lock, then TimeoutError raises!
            await aw
            raise TimeoutError("exact-tick timeout race")

        with (
            patch.object(perception, "_acquire_session_lock", return_value=RacingLockCM()),
            patch.object(perception.asyncio, "wait_for", side_effect=racing_wait_for),
        ):
            with self.assertRaises(TimeoutError):
                async with perception._bounded_session_lock("qq:FriendMessage:race-to", timeout=0.05):
                    self.fail("Body must not execute when acquisition raised TimeoutError")

        self.assertEqual(aexit_calls, [(None, None, None)])
        self.assertFalse(lock.locked(), "Lock must be released when __aenter__ won the exact timeout tick")

    async def test_cancellation_race_at_aenter_completion_still_calls_aexit_and_releases_lock(self):
        lock = asyncio.Lock()
        aexit_calls: list[tuple] = []

        class RacingLockCM:
            async def __aenter__(self):
                await lock.acquire()
                return self

            async def __aexit__(self, exc_type, exc_val, exc_tb):
                await asyncio.sleep(0)
                aexit_calls.append((exc_type, exc_val, exc_tb))
                lock.release()
                return False

        async def racing_wait_for(aw, timeout):
            await aw
            raise asyncio.CancelledError("exact-tick cancel race")

        with (
            patch.object(perception, "_acquire_session_lock", return_value=RacingLockCM()),
            patch.object(perception.asyncio, "wait_for", side_effect=racing_wait_for),
        ):
            with self.assertRaises(asyncio.CancelledError):
                async with perception._bounded_session_lock("qq:FriendMessage:race-cancel", timeout=0.05):
                    self.fail("Body must not execute when acquisition was cancelled")

        self.assertEqual(aexit_calls, [(None, None, None)])
        self.assertFalse(lock.locked(), "Lock must be released even when cancelled right after __aenter__")

    async def test_real_session_lock_timeout_preserves_timeout_error_and_leaves_lock_healthy(self):
        umo = "qq-main:FriendMessage:lock-health-test"
        holder_ready = asyncio.Event()
        release_holder = asyncio.Event()

        async def holder():
            async with session_lock_manager.acquire_lock(umo):
                holder_ready.set()
                await release_holder.wait()

        holder_task = asyncio.create_task(holder())
        await asyncio.wait_for(holder_ready.wait(), 1.0)
        self.assertTrue(astrbot_compat.is_host_session_lock_held(umo))

        with self.assertRaises(TimeoutError):
            async with perception._bounded_session_lock(umo, timeout=0.02):
                self.fail("Must time out while holder owns session_lock")

        release_holder.set()
        await asyncio.wait_for(holder_task, 1.0)
        self.assertFalse(astrbot_compat.is_host_session_lock_held(umo))

        # Subsequent acquisition must succeed cleanly with zero leaked lock state.
        entered = False
        async with perception._bounded_session_lock(umo, timeout=0.2):
            entered = True
            self.assertTrue(astrbot_compat.is_host_session_lock_held(umo))
        self.assertTrue(entered)
        self.assertFalse(astrbot_compat.is_host_session_lock_held(umo))


class Bug001SoftRollbackLockRecoveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_bug001_slow_llm_retry_soft_rollback_releases_session_lock_for_next_turn(self):
        """Reproduce BUG-001: slow LLM retry -> soft rollback -> next turn enters on_llm_request cleanly."""
        umo = "qq-main:FriendMessage:bug001-e2e"
        lifecycle = PrivateTurnLifecycle()
        in_retry = asyncio.Event()
        ev1 = CoreReplyEvent()
        ev1.unified_msg_origin = umo
        ev1.get_sender_id = lambda: "300"
        ev2 = CoreReplyEvent()
        ev2.unified_msg_origin = umo
        ev2.get_sender_id = lambda: "300"

        async def turn1_in_slow_openai_retry():
            async with session_lock_manager.acquire_lock(umo):
                lifecycle.begin_preparing(
                    ev1, target_key="t-bug001", event_ref="ev-turn1", entries=((ev1, "在做什么呢", None),)
                )
                lifecycle.mark_llm_pre_first_token(ev1)
                in_retry.set()
                try:
                    # Simulate a 120s APITimeoutError retry loop holding session_lock.
                    await asyncio.sleep(120.0)
                finally:
                    # Realistic brief async unwind before lock release.
                    await asyncio.sleep(0.01)

        t1 = asyncio.create_task(turn1_in_slow_openai_retry(), name="turn1-slow-retry")
        await asyncio.wait_for(in_retry.wait(), 1.0)
        self.assertTrue(astrbot_compat.is_host_session_lock_held(umo))

        payload = lifecycle.try_soft_rollback(ev2, target_key="t-bug001")
        self.assertIsNotNone(payload)
        self.assertIs(payload.aborted_owner_task, t1)

        exited = await lifecycle.wait_soft_rollback_exit(payload, timeout_seconds=1.0)
        self.assertTrue(exited)
        self.assertTrue(t1.done())
        self.assertFalse(astrbot_compat.is_host_session_lock_held(umo))

        # Pre-turn proactive history sync (_bounded_session_lock) succeeds with zero timeout.
        async with perception._bounded_session_lock(umo, timeout=0.2):
            pass

        # Next private turn enters AstrBot core and reaches on_llm_request cleanly without core_pipeline_stalled.
        plugin = _make_plugin(runtime=NS(active_turn=lambda _: None))
        prepared2 = {"event_ref": "ev-turn2", "origin_key": "origin", "channel": "private"}
        ENTRY.prepare_core_reply_event(ev2, prepared2, authorize=AsyncMock())

        async def run_turn2():
            await plugin._enter_core_reply_followup_guard(
                ev2, prepared=prepared2, event_ref=prepared2["event_ref"], channel="private"
            )
            plugin._watch_core_handoff_delay(ev2, prepared2["event_ref"], timeout_seconds=0.2)
            async with session_lock_manager.acquire_lock(umo):
                ev2.get_extra(ENTRY.CORE_REPLY_CONTEXT_EXTRA)["_core_request_seen"] = True

        await asyncio.wait_for(asyncio.create_task(run_turn2()), 1.0)
        self.assertTrue(ev2.get_extra(ENTRY.CORE_REPLY_CONTEXT_EXTRA)["_core_request_seen"])
        plugin._record_no_reply.assert_not_called()
        self.assertEqual(ev2.sent, [])
        self.assertFalse(astrbot_compat.is_host_session_lock_held(umo))

    async def test_wait_soft_rollback_exit_warns_explicitly_when_owner_task_refuses_to_exit(self):
        umo = "qq-main:FriendMessage:bug001-stuck"
        lifecycle = PrivateTurnLifecycle()
        locked = asyncio.Event()
        release = asyncio.Event()
        ev1 = CoreReplyEvent()
        ev1.unified_msg_origin = umo
        ev1.get_sender_id = lambda: "301"
        ev2 = CoreReplyEvent()
        ev2.unified_msg_origin = umo
        ev2.get_sender_id = lambda: "301"

        async def stubborn_turn1():
            async with session_lock_manager.acquire_lock(umo):
                lifecycle.begin_preparing(
                    ev1, target_key="t-stuck", event_ref="ev-stuck-1", entries=((ev1, "卡住", None),)
                )
                lifecycle.mark_llm_pre_first_token(ev1)
                locked.set()
                try:
                    await asyncio.sleep(10.0)
                except asyncio.CancelledError:
                    # Simulate a stuck cleanup path refusing to exit promptly.
                    await release.wait()

        t1 = asyncio.create_task(stubborn_turn1(), name="turn1-stubborn-lock")
        await asyncio.wait_for(locked.wait(), 1.0)

        payload = lifecycle.try_soft_rollback(ev2, target_key="t-stuck")
        self.assertIsNotNone(payload)
        try:
            with self.assertLogs("astrbot_host.private_turn_lifecycle", level=logging.WARNING) as cm:
                exited = await lifecycle.wait_soft_rollback_exit(payload, timeout_seconds=0.05)
            self.assertFalse(exited)
            joined = "\n".join(cm.output)
            self.assertIn("aborted_event_ref=ev-stuck-1", joined)
            self.assertIn("stage=llm_pre_first_token", joined)
            self.assertIn("owner_task=turn1-stubborn-lock", joined)
            self.assertIn("task_done=False", joined)
            self.assertIn("session_lock_held=true", joined)
        finally:
            release.set()
            await asyncio.wait_for(t1, 1.0)
        self.assertFalse(astrbot_compat.is_host_session_lock_held(umo))

    async def test_wait_soft_rollback_exit_cancels_detached_astrbot_430_shielded_turn(self):
        umo = "qq-main:FriendMessage:bug001-shielded"
        lifecycle = PrivateTurnLifecycle()
        bg_started = asyncio.Event()
        ev1 = CoreReplyEvent()
        ev1.unified_msg_origin = umo
        ev1.get_sender_id = lambda: "302"
        ev2 = CoreReplyEvent()
        ev2.unified_msg_origin = umo
        ev2.get_sender_id = lambda: "302"

        class ShieldedHostTurn:
            def __init__(self):
                self.id = "turn-430-shielded"
                self.input = NS(event=ev1)
                self.done = False
                self._task = None

            async def cancel(self):
                if self._task is not None and not self._task.done():
                    self._task.cancel()
                    await asyncio.gather(self._task, return_exceptions=True)

        host_turn = ShieldedHostTurn()
        active_turns = {umo: host_turn}
        host_ctx = NS(agent=NS(_runtimes={"astrbot": NS(active_turn=lambda key: active_turns.get(key))}))

        async def bg_turn_execution():
            try:
                async with session_lock_manager.acquire_lock(umo):
                    bg_started.set()
                    await asyncio.sleep(30.0)
            finally:
                host_turn.done = True
                active_turns.pop(umo, None)

        host_turn._task = asyncio.create_task(bg_turn_execution())
        await asyncio.wait_for(bg_started.wait(), 1.0)

        # Simulate AstrBot 4.30 ProcessStage owner_task awaiting asyncio.shield(turn._task):
        # owner_task cancels immediately while bg_turn_execution still holds session_lock!
        waiter_ready = asyncio.Event()

        async def owner_pipeline_task():
            lifecycle.begin_preparing(
                ev1, target_key="t-shield", event_ref="ev-shield-1", entries=((ev1, "测试", None),)
            )
            lifecycle.mark_llm_pre_first_token(ev1)
            waiter_ready.set()
            await asyncio.shield(host_turn._task)

        owner = asyncio.create_task(owner_pipeline_task(), name="process-stage-waiter")
        await asyncio.wait_for(waiter_ready.wait(), 1.0)

        payload = lifecycle.try_soft_rollback(ev2, target_key="t-shield")
        self.assertIsNotNone(payload)
        exited = await lifecycle.wait_soft_rollback_exit(
            payload, timeout_seconds=0.5, host_context=host_ctx
        )
        self.assertTrue(exited)
        self.assertTrue(host_turn.done)
        self.assertFalse(astrbot_compat.is_host_session_lock_held(umo))

    async def test_legacy_v429_non_aclosing_scheduler_soft_rollback_does_not_leak_session_lock(self):
        """Reproduce BUG-001 on AstrBot <=4.29.x where PipelineScheduler breaks without aclosing()."""
        umo = "qq-main:FriendMessage:bug001-v429-scheduler"
        lifecycle = PrivateTurnLifecycle()
        ev1 = CoreReplyEvent()
        ev1.unified_msg_origin = umo
        ev1.get_sender_id = lambda: "303"
        ev2 = CoreReplyEvent()
        ev2.unified_msg_origin = umo
        ev2.get_sender_id = lambda: "303"

        req = NS(conversation=NS(cid="conv-v429"))
        prepared1 = {"event_ref": "ev-v429-1", "origin_key": "origin", "channel": "private"}
        ENTRY.prepare_core_reply_event(ev1, prepared1, authorize=AsyncMock())
        ev1.get_extra(ENTRY.CORE_REPLY_CONTEXT_EXTRA)["_active_provider_request"] = req

        stop_signal = asyncio.Event()
        in_streaming = asyncio.Event()
        saved_history = False

        class FakeLegacyRunner:
            def __init__(self):
                self.req = req
                self.run_context = NS(context=NS(event=ev1))

            def request_stop(self):
                stop_signal.set()

        runner = FakeLegacyRunner()
        ev1.set_extra("agent_runner", runner)

        async def legacy_internal_stage():
            nonlocal saved_history
            async with session_lock_manager.acquire_lock(umo):
                yield
                # Mirrors v4.29.4 internal.py: skips _save_to_history when req.conversation is None.
                if req.conversation is not None:
                    saved_history = True

        async def legacy_scheduler_without_aclosing():
            agen = legacy_internal_stage()
            # Exact v4.29.4 scheduler.py bug: `async for` + `if event.is_stopped(): break`
            # WITHOUT `async with aclosing(agen):`!
            async for _ in agen:
                lifecycle.begin_preparing(
                    ev1, target_key="t-v429", event_ref="ev-v429-1", entries=((ev1, "在做什么呢", None),)
                )
                lifecycle.mark_llm_pre_first_token(ev1)
                in_streaming.set()
                try:
                    await stop_signal.wait()
                except asyncio.CancelledError:
                    # Mirrors v4.29.4 context_utils.py:124 catching BaseException during stop hook.
                    pass
                core_reply.suppress_recalled_turn_history(ev1, runner=runner)
                if ev1.is_stopped():
                    # If stop_event() had been called, breaking here would leak session_lock!
                    break

        with patch.object(astrbot_compat, "host_pipeline_closes_stopped_generators", return_value=False):
            t1 = asyncio.create_task(legacy_scheduler_without_aclosing(), name="v429-pipeline")
            await asyncio.wait_for(in_streaming.wait(), 1.0)
            self.assertTrue(astrbot_compat.is_host_session_lock_held(umo))

            payload = lifecycle.try_soft_rollback(ev2, target_key="t-v429")
            self.assertIsNotNone(payload)
            exited = await lifecycle.wait_soft_rollback_exit(payload, timeout_seconds=1.0)

        self.assertTrue(exited)
        self.assertTrue(t1.done())
        self.assertIsNone(req.conversation, "History suppression must still clear req.conversation")
        self.assertFalse(saved_history)
        self.assertTrue(ev1.get_extra("agent_stop_requested"))
        self.assertFalse(ev1.is_stopped(), "Must not call stop_event() mid-stream on <=4.29.x scheduler")
        self.assertFalse(
            astrbot_compat.is_host_session_lock_held(umo),
            "Legacy <=4.29.x InternalAgentSubStage must exit cleanly and release session_lock",
        )

    async def test_legacy_active_agent_runners_fallback_without_active_turn_api(self):
        """Duck-typed fallback when host only exposes follow_up._ACTIVE_AGENT_RUNNERS (<=4.29)."""
        import astrbot.core.pipeline.process_stage.follow_up as follow_up_mod

        umo = "qq-main:FriendMessage:legacy-runner-fallback"
        exec_lock = asyncio.Lock()
        turn1_event = CoreReplyEvent()
        turn1_event.unified_msg_origin = umo
        started = asyncio.Event()
        stopped = asyncio.Event()

        class LegacyRunner:
            def __init__(self):
                self.run_context = NS(context=NS(event=turn1_event), messages=[1])
                self._step_budget_used = 1
                self._state = "RUNNING"
                self._done = False
                self.task = None

            def done(self):
                return self._done

            def request_stop(self):
                stopped.set()
                if self.task is not None and not self.task.done():
                    self.task.cancel()

        legacy_runner = LegacyRunner()
        legacy_registry = {umo: legacy_runner}
        plugin = _make_plugin(runtime=None)

        async def run_legacy():
            try:
                async with exec_lock:
                    started.set()
                    await asyncio.sleep(30.0)
            finally:
                legacy_runner._done = True
                legacy_registry.pop(umo, None)

        with patch.object(follow_up_mod, "_ACTIVE_AGENT_RUNNERS", legacy_registry, create=True):
            t1 = asyncio.create_task(run_legacy())
            legacy_runner.task = t1
            await asyncio.wait_for(started.wait(), 1.0)

            m2 = CoreReplyEvent()
            m2.unified_msg_origin = umo
            m2.get_sender_id = lambda: "304"
            prepared = {"event_ref": "ev-m2-legacy", "origin_key": "origin", "channel": "private"}
            ENTRY.prepare_core_reply_event(m2, prepared, authorize=AsyncMock())

            async def run_m2():
                await plugin._enter_core_reply_followup_guard(
                    m2, prepared=prepared, event_ref=prepared["event_ref"], channel="private"
                )
                plugin._watch_core_handoff_delay(
                    m2, prepared["event_ref"], timeout_seconds=0.02, hard_stall_seconds=0.06
                )
                async with exec_lock:
                    m2.get_extra(ENTRY.CORE_REPLY_CONTEXT_EXTRA)["_core_request_seen"] = True

            t2 = asyncio.create_task(run_m2())
            await asyncio.wait_for(stopped.wait(), 1.0)
            await asyncio.wait_for(t2, 1.0)
            with self.assertRaises(asyncio.CancelledError):
                await t1

        self.assertTrue(m2.get_extra(ENTRY.CORE_REPLY_CONTEXT_EXTRA)["_core_request_seen"])
        plugin._record_no_reply.assert_not_called()


if __name__ == "__main__":
    unittest.main()
