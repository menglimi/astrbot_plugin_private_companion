"""Regression tests for all three coupled private sleep fixes:

1. Master switch compliance (``role.life.enable_rest_reply_simulation``):
   When ``enable_rest_reply_simulation`` is ``False``, setting
   ``rest_sleep_action='hold_until_wake'`` MUST NOT hold private messages or
   trigger early Laya intent routing.
2. Active sleep QQ presence synchronization (``PresenceCoordinator.desired_status``):
   Starting true sleep immediately updates desired QQ wording from frozen
   pre-bedtime prose (e.g. ``睡前歇息中``) to ``睡眠中`` (``basis='sleep_execution'``),
   takes precedence over overlapping ``calendar_plan`` items until actual wake,
   and cleanly recovers on wake, sleep interruption, or post-sleep ``human_edit``.
3. Multi-host sleep-hold vs Laya turn-intent ordering (``MultiHostSession.prepare_core_reply``):
   During active true sleep with ``enable_rest_reply_simulation=True`` and
   ``rest_sleep_action='hold_until_wake'``, urgent private messages run
   ``prepare_turn_intent_bundle`` ONCE before ``private_sleep_hold_decision``
   with ``wake_urgency`` active, wake via ``laya_wake_urgent``, and never invoke
   Laya a second time later in the turn; non-urgent / disabled / failing Laya
   messages fail closed into ``rest_backlog``; normal awake turns incur zero
   extra calls.
"""

from __future__ import annotations

from datetime import timedelta
import json
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from astrbot_host.multi_session import MultiHostSession
from astrbot_host.turn_intent_router import (
    _detect_rest_or_busy_active,
    get_event_turn_intent_bundle,
    prepare_turn_intent_bundle,
)
from companion_v2.agenda.models import Schedule
from companion_v2.execution.models import encode
from companion_v2.identity_policy.models import AuthorizationTier
from companion_v2.identity_policy.repository import PersistentIdentityDirectory
from companion_v2.role_work.life import rest_gate
from companion_v2.role_work.life.configuration import (
    GROUP as LIFE_GROUP,
    LifeConfigurationOwner,
    configuration_fields as life_configuration_fields,
    target_for as life_target_for,
)
from companion_v2.role_work.life.rest_actions import (
    PRIVATE_SLEEP_HOLD_REASON,
    REST_SLEEP_ACTION_DEFER,
    REST_SLEEP_ACTION_HOLD,
    inspect_private_sleep_hold_candidate,
)
from tests.multi_host_support import MultiFixture
from tests.test_role_presence import FakePresence
from tests.test_role_state import StateFixture, calendar_data, state_data


class _SpyLayaService:
    """Minimal LayaDecisionService spy recording every classify_questions call."""

    def __init__(
        self,
        *,
        enabled: bool = True,
        mode: str = "remote",
        turn_intent_bundle_enabled: bool = True,
        wake_urgency: str = "normal",
        fail_status: str | None = None,
        raise_error: Exception | None = None,
    ) -> None:
        self._raw = {
            "enabled": enabled,
            "mode": mode,
            "turn_intent_bundle_enabled": turn_intent_bundle_enabled,
        }
        self.store = NS(raw=lambda: dict(self._raw))
        self.wake_urgency = wake_urgency
        self.fail_status = fail_status
        self.raise_error = raise_error
        self.calls: list[tuple[dict, dict]] = []
        self.traces: list[tuple[object, object]] = []

    def set_trace(self, *, event_ref=None, source=None) -> None:
        self.traces.append((event_ref, source))

    async def classify_questions(self, state, questions, *, timeout_seconds=None):
        del timeout_seconds
        parsed_state = json.loads(state) if isinstance(state, str) else dict(state)
        self.calls.append((parsed_state, dict(questions)))
        if self.raise_error is not None:
            raise self.raise_error
        if self.fail_status is not None:
            return {"status": "failed", "reason": self.fail_status}
        answers = {
            "turn_posture": {"type": "choice", "choice": "serious" if self.wake_urgency == "urgent" else "casual"},
            "media_request": {"type": "choice", "choice": "none"},
            "turn_tone": {"type": "choice", "choice": "stressed" if self.wake_urgency == "urgent" else "neutral"},
            "memory_recall_need": {"type": "choice", "choice": "light"},
        }
        if "wake_urgency" in questions:
            answers["wake_urgency"] = {"type": "choice", "choice": self.wake_urgency}
        if "voice_lang" in questions:
            answers["voice_lang"] = {"type": "choice", "choice": "auto"}
        if "sticker_pref_signal" in questions:
            answers["sticker_pref_signal"] = {"type": "choice", "choice": "none"}
        if "private_closing_intent" in questions:
            answers["private_closing_intent"] = {"type": "choice", "choice": "continue"}
        if "reply_intent" in questions:
            answers["reply_intent"] = {"type": "choice", "choice": "acknowledge"}
        if "reply_style" in questions:
            answers["reply_style"] = {"type": "choice", "choice": "natural"}
        return {"status": "ok", "mode": self._raw["mode"], "answers": answers}


class PrivateSleepHoldTurnIntentOrderTests(MultiFixture, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.app = await self.start_host()
        self.session = self.controller.session
        self.context = self.session.authority.context("first", "role-a")
        self.identity = PersistentIdentityDirectory(self.app.runtime)
        self._life_owner = LifeConfigurationOwner(self.app.runtime)
        self._life_fields = life_configuration_fields()
        self._life_target = life_target_for(self.context)

    def _set_life_settings(self, **changes):
        snap = self._life_owner.read(self._life_target, self._life_fields)
        self._life_owner.write(
            self._life_target,
            self._life_fields,
            changes={f"{LIFE_GROUP}.{key}": value for key, value in changes.items()},
            reset=(),
            expected_revision=snap.revision,
            observed_at=self.clock.now(),
        )

    def _start_active_sleep(self, name: str = "night-sleep-order", duration_minutes: int = 480):
        self.identity.issue_grant(
            grant_id=f"grant-life-{name}",
            subject=self.context.actor.subject,
            scope=self.context.scope,
            capability="role.life.run",
            tier=AuthorizationTier.STANDARD,
            valid_from=self.clock.now() - timedelta(minutes=1),
            expected_revision=self.identity.revision,
        )
        routine = self.app.life_runtime.bind(
            self.context,
            self.native.persona_records["original"]["prompt"],
        )
        sleep_act = routine.start_sleep(name, duration_minutes, sleep_kind="night")
        self.clock.advance(timedelta(minutes=30))
        return sleep_act

    async def test_master_switch_off_never_holds_private_messages_or_runs_early_laya(self):
        # Master switch enable_rest_reply_simulation stays False even though
        # rest_sleep_action='hold_until_wake' was written (e.g. by experience preset).
        self._set_life_settings(
            enable_rest_reply_simulation=False,
            rest_sleep_action=REST_SLEEP_ACTION_HOLD,
        )
        self._start_active_sleep("night-master-off")

        spy = _SpyLayaService(wake_urgency="normal")
        self.app.laya_decision_resolver = lambda _ctx: spy

        with (
            patch.object(
                MultiHostSession,
                "_prepare_private_sleep_hold_turn_bundle",
                side_effect=AssertionError("master switch OFF must never invoke early sleep-hold bundle"),
            ),
            patch(
                "companion_v2.role_work.life.rest_actions.private_sleep_hold_decision",
                side_effect=AssertionError("master switch OFF must short-circuit on read-only precheck"),
            ),
        ):
            event = self.event(identifier="ev-master-off-1", text="如果还没睡熟的话，给我讲个小故事吧")
            result = await self.controller.prepare_core_reply(event)

        self.assertTrue(result.is_success, result.failure)
        self.assertEqual(rest_gate.pending(self.app.runtime, self.context), ())
        self.assertEqual(len(spy.calls), 1)
        self.assertNotIn("wake_urgency", spy.calls[0][1])

    async def test_multihost_sleep_hold_urgent_message_wakes_and_calls_laya_once(self):
        self._set_life_settings(
            enable_rest_reply_simulation=True,
            rest_sleep_action=REST_SLEEP_ACTION_HOLD,
        )
        self._start_active_sleep("night-urgent-wake")

        spy = _SpyLayaService(wake_urgency="urgent")
        self.app.laya_decision_resolver = lambda _ctx: spy

        event = self.event(identifier="ev-sleep-urgent-1", text="出急事了快醒醒帮我看一下")
        result = await self.controller.prepare_core_reply(event)

        self.assertTrue(result.is_success, result.failure)
        prepared = result.unwrap()

        # Laya ran ONCE before private_sleep_hold_decision and was NOT called a second time.
        self.assertEqual(len(spy.calls), 1, "Laya must be invoked exactly once on wake-through turns")
        _state, asked_questions = spy.calls[0]
        self.assertIn("wake_urgency", asked_questions)

        bundle = prepared["laya_turn_bundle"]
        self.assertIsNotNone(bundle)
        self.assertTrue(bundle.is_laya_bundle)
        self.assertTrue(bundle.has_head("wake_urgency"))
        self.assertEqual(bundle.wake_urgency, "urgent")
        self.assertIs(get_event_turn_intent_bundle(event), bundle)
        self.assertEqual(prepared.get("_laya_bundle_outcome"), "ok")

        # Urgent wake marked awake grace and did NOT push into rest_backlog.
        self.assertEqual(rest_gate.pending(self.app.runtime, self.context), ())
        grace = rest_gate.awake_grace(rest_gate.document(self.app.runtime, self.context), now=self.clock.now())
        self.assertTrue(grace["active"])

    async def test_multihost_sleep_hold_non_urgent_holds_into_rest_backlog(self):
        self._set_life_settings(
            enable_rest_reply_simulation=True,
            rest_sleep_action=REST_SLEEP_ACTION_HOLD,
        )
        self._start_active_sleep("night-normal-hold")

        # 1. wake_urgency == "normal" -> held cleanly in rest_backlog
        spy_normal = _SpyLayaService(wake_urgency="normal")
        self.app.laya_decision_resolver = lambda _ctx: spy_normal

        event_normal = self.event(identifier="ev-sleep-normal-1", text="睡了吗，明天一起吃午饭吧")
        result_normal = await self.controller.prepare_core_reply(event_normal)

        self.assertFalse(result_normal.is_success)
        self.assertEqual(result_normal.failure.code, PRIVATE_SLEEP_HOLD_REASON)
        self.assertEqual(len(spy_normal.calls), 1)
        self.assertIn("wake_urgency", spy_normal.calls[0][1])
        self.assertEqual(len(rest_gate.pending(self.app.runtime, self.context)), 1)

        # 2. wake_urgency == "quiet_respect" -> also held cleanly in rest_backlog
        self.clock.advance(timedelta(minutes=2))
        spy_quiet = _SpyLayaService(wake_urgency="quiet_respect")
        self.app.laya_decision_resolver = lambda _ctx: spy_quiet

        event_quiet = self.event(identifier="ev-sleep-quiet-1", text="你继续睡吧不用管我")
        result_quiet = await self.controller.prepare_core_reply(event_quiet)

        self.assertFalse(result_quiet.is_success)
        self.assertEqual(result_quiet.failure.code, PRIVATE_SLEEP_HOLD_REASON)
        self.assertEqual(len(spy_quiet.calls), 1)
        self.assertEqual(len(rest_gate.pending(self.app.runtime, self.context)), 2)

    async def test_multihost_sleep_hold_fails_closed_when_laya_disabled_or_unavailable(self):
        self._set_life_settings(
            enable_rest_reply_simulation=True,
            rest_sleep_action=REST_SLEEP_ACTION_HOLD,
        )
        self._start_active_sleep("night-fail-closed")

        # 1. Laya disabled -> fails closed into rest_backlog with 0 Laya calls
        disabled_spy = _SpyLayaService(enabled=False, wake_urgency="urgent")
        self.app.laya_decision_resolver = lambda _ctx: disabled_spy

        res_disabled = await self.controller.prepare_core_reply(
            self.event(identifier="ev-sleep-laya-off", text="出急事了快醒醒")
        )
        self.assertFalse(res_disabled.is_success)
        self.assertEqual(res_disabled.failure.code, PRIVATE_SLEEP_HOLD_REASON)
        self.assertEqual(len(disabled_spy.calls), 0)
        self.assertEqual(len(rest_gate.pending(self.app.runtime, self.context)), 1)

        # 2. Laya transport failure -> fails closed into rest_backlog without raising
        self.clock.advance(timedelta(minutes=2))
        failing_spy = _SpyLayaService(raise_error=RuntimeError("laya unavailable"))
        self.app.laya_decision_resolver = lambda _ctx: failing_spy

        res_failed = await self.controller.prepare_core_reply(
            self.event(identifier="ev-sleep-laya-err", text="有事找你")
        )
        self.assertFalse(res_failed.is_success)
        self.assertEqual(res_failed.failure.code, PRIVATE_SLEEP_HOLD_REASON)
        self.assertEqual(len(failing_spy.calls), 1)
        self.assertEqual(len(rest_gate.pending(self.app.runtime, self.context)), 2)

        # 3. Hard crisis signal STILL wakes immediately even when Laya is disabled (0 Laya calls)
        self.clock.advance(timedelta(minutes=2))
        self.app.laya_decision_resolver = lambda _ctx: disabled_spy

        res_crisis = await self.controller.prepare_core_reply(
            self.event(identifier="ev-sleep-hard-crisis", text="我真的不想活了想自杀")
        )
        self.assertTrue(res_crisis.is_success, res_crisis.failure)
        self.assertEqual(len(disabled_spy.calls), 0)

    async def test_multihost_normal_awake_turn_has_zero_extra_calls(self):
        # Advance from 08:00 CST (inside default 23:00-08:30 rest window) to 10:00 CST daytime awake.
        self.clock.advance(timedelta(hours=2))
        configs = (
            (False, REST_SLEEP_ACTION_DEFER),
            (True, REST_SLEEP_ACTION_DEFER),
            (True, REST_SLEEP_ACTION_HOLD),
        )
        for idx, (sim_enabled, action) in enumerate(configs, start=1):
            self._set_life_settings(
                enable_rest_reply_simulation=sim_enabled,
                rest_sleep_action=action,
            )
            spy = _SpyLayaService(wake_urgency="normal")
            self.app.laya_decision_resolver = lambda _ctx, _s=spy: _s

            with (
                patch.object(
                    MultiHostSession,
                    "_prepare_private_sleep_hold_turn_bundle",
                    side_effect=AssertionError("awake turn must never invoke early sleep-hold bundle"),
                ),
                patch(
                    "companion_v2.role_work.life.rest_actions.private_sleep_hold_decision",
                    side_effect=AssertionError("awake turn must not re-run private_sleep_hold_decision"),
                ),
            ):
                event = self.event(identifier=f"ev-awake-{idx}", text="今天天气不错呀")
                result = await self.controller.prepare_core_reply(event)

            self.assertTrue(result.is_success, result.failure)
            prepared = result.unwrap()
            self.assertEqual(len(spy.calls), 1)
            self.assertNotIn("wake_urgency", spy.calls[0][1])
            self.assertIsNotNone(prepared["laya_turn_bundle"])

    async def test_event_cache_idempotency_and_hold_until_wake_rest_detection(self):
        # 1. Master switch OFF -> neither _detect_rest_or_busy_active nor candidate probe activates.
        self._set_life_settings(
            enable_rest_reply_simulation=False,
            rest_sleep_action=REST_SLEEP_ACTION_HOLD,
        )
        self._start_active_sleep("night-detect-flag")
        self.assertFalse(_detect_rest_or_busy_active(self.app, self.context, at=self.clock.now()))
        off_probe = inspect_private_sleep_hold_candidate(
            self.app.runtime, self.context, now=self.clock.now(), text="出急事了",
        )
        self.assertFalse(off_probe["candidate"])
        self.assertFalse(off_probe["needs_intent"])
        self.assertEqual(off_probe["decision"]["reason"], "rest_reply_simulation_disabled")

        # 2. Master switch ON while actively sleeping -> both detect active sleep hold!
        self._set_life_settings(
            enable_rest_reply_simulation=True,
            rest_sleep_action=REST_SLEEP_ACTION_HOLD,
        )
        self.assertTrue(_detect_rest_or_busy_active(self.app, self.context, at=self.clock.now()))
        sleep_probe = inspect_private_sleep_hold_candidate(
            self.app.runtime, self.context, now=self.clock.now(), text="出急事了",
        )
        self.assertTrue(sleep_probe["candidate"])
        self.assertTrue(sleep_probe["needs_intent"])
        self.assertIsNone(sleep_probe["decision"])

        # 3. Event-level idempotency: a second prepare_turn_intent_bundle call on the same
        #    event with a fresh prepared dict reuses the attached Laya bundle with 0 extra calls.
        spy = _SpyLayaService(wake_urgency="urgent")
        extras: dict[str, object] = {}
        fake_event = NS(
            message_str="有急事请看下",
            set_extra=lambda k, v: extras.__setitem__(k, v),
            get_extra=lambda k, default=None: extras.get(k, default),
        )
        carrier1: dict[str, object] = {"channel": "private", "turn_id": "t-idem-1", "text": "有急事请看下"}
        bundle1 = await prepare_turn_intent_bundle(
            event=fake_event,
            application=self.app,
            context=self.context,
            prepared=carrier1,
            scope_kind="private",
            user_text="有急事请看下",
            at=self.clock.now(),
            service=spy,
        )
        self.assertIsNotNone(bundle1)
        self.assertEqual(len(spy.calls), 1)
        self.assertIn("wake_urgency", spy.calls[0][1])
        self.assertEqual(bundle1.wake_urgency, "urgent")

        carrier2: dict[str, object] = {"channel": "private", "turn_id": "t-idem-1", "text": "有急事请看下"}
        bundle2 = await prepare_turn_intent_bundle(
            event=fake_event,
            application=self.app,
            context=self.context,
            prepared=carrier2,
            scope_kind="private",
            user_text="有急事请看下",
            at=self.clock.now(),
            service=spy,
        )
        self.assertIs(bundle2, bundle1)
        self.assertEqual(len(spy.calls), 1, "Event-cached Laya bundle must prevent duplicate Laya calls")
        self.assertIs(carrier2.get("laya_turn_bundle"), bundle1)
        self.assertEqual(carrier2.get("_laya_bundle_outcome"), "ok")


class ActiveSleepPresenceTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    def _grant_life_run(self, context, grant_id: str):
        self.identity.issue_grant(
            grant_id=grant_id,
            subject=context.actor.subject,
            scope=context.scope,
            capability="role.life.run",
            tier=AuthorizationTier.STANDARD,
            valid_from=self.clock.now() - timedelta(minutes=1),
            expected_revision=self.identity.revision,
        )

    async def test_active_sleep_overrides_stale_pre_bedtime_wording_and_overlapping_calendar_plan(self):
        port = FakePresence()
        host, app, context, manager = self.setup_state(presence_port=port)
        self.configure(manager, enabled=True, presence_enabled=True, calendar_enabled=True)
        app.role_state.write(
            context,
            data=state_data(presence="睡前歇息中", sleep="有些困了", sleep_level="sleepy", energy=28),
            expected_revision=0,
            operation_key="pre-bedtime-state",
        )
        await self.start(host)
        app.presence.bind(context)
        await self.until(lambda: bool(port.statuses))
        self.assertEqual([wording for _, wording in port.statuses], ["睡前歇息中"])

        # Advance 20 minutes and enter true sleep (role_state_records remains frozen at "睡前歇息中").
        self.advance(app, 20 * 60)
        self._grant_life_run(context, "grant-life-presence-sleep")
        routine = app.life_runtime.bind(context, "原角色设定")
        sleep_act = routine.start_sleep("night-presence-sync", 480, sleep_kind="night")

        # Immediately transitions desired status from stale "睡前歇息中" -> "睡眠中"!
        status_asleep = app.presence.desired_status(context)
        self.assertEqual(status_asleep["desired"]["wording"], "睡眠中")
        self.assertEqual(status_asleep["desired"]["basis"], "sleep_execution")
        self.assertIsNone(status_asleep["reason"])
        await app.presence._sync_status()
        await app.presence._sync_status()  # Deduplicated on repeated ticks
        self.assertEqual([wording for _, wording in port.statuses], ["睡前歇息中", "睡眠中"])

        # Overlapping calendar plan before planned_wake_at MUST NOT prematurely overwrite "睡眠中"!
        self.advance(app, 475 * 60)  # 5 minutes before planned wake
        overlap_plan = calendar_data(
            schedule=json.loads(encode(Schedule(self.clock.now(), "Asia/Shanghai"))),
            duration_minutes=45,
            title="吃早餐",
            presence="吃早餐中",
        )
        self.event_command(app, context, identifier="breakfast-overlap", key="breakfast-overlap", data=overlap_plan)
        status_overlap = app.presence.desired_status(context)
        self.assertEqual(status_overlap["desired"]["wording"], "睡眠中")
        self.assertEqual(status_overlap["desired"]["basis"], "sleep_execution")
        await app.presence._sync_status()
        self.assertEqual([wording for _, wording in port.statuses], ["睡前歇息中", "睡眠中"])

        # Waking up cleanly hands presence back to the active calendar plan ("吃早餐中").
        self.advance(app, 5 * 60)
        routine.wake(sleep_act.activity_id, expected_revision=sleep_act.revision, operation_id="wake-presence-sync")
        status_awake = app.presence.desired_status(context)
        self.assertEqual(status_awake["desired"]["wording"], "吃早餐中")
        self.assertEqual(status_awake["desired"]["basis"], "calendar_plan")
        await app.presence._sync_status()
        self.assertEqual([wording for _, wording in port.statuses], ["睡前歇息中", "睡眠中", "吃早餐中"])

    async def test_active_sleep_presence_releases_on_interrupt_and_respects_post_sleep_human_edit(self):
        port = FakePresence()
        host, app, context, manager = self.setup_state(presence_port=port)
        self.configure(manager, enabled=True, presence_enabled=True)
        app.role_state.write(
            context,
            data=state_data(presence="睡前歇息中", sleep_level="sleepy", energy=30),
            expected_revision=0,
            operation_key="pre-bedtime-interrupt",
        )
        await self.start(host)
        app.presence.bind(context)
        await self.until(lambda: bool(port.statuses))

        self.advance(app, 10 * 60)
        self._grant_life_run(context, "grant-life-presence-interrupt")
        routine = app.life_runtime.bind(context, "原角色设定")
        sleep_act = routine.start_sleep("night-presence-interrupt", 480, sleep_kind="night")
        self.assertEqual(app.presence.desired_status(context)["desired"]["wording"], "睡眠中")

        # Post-sleep explicit operator calibration (human_edit) is respected.
        self.advance(app, 5 * 60)
        app.role_state.write(
            context,
            data=state_data(presence="小憩调休中"),
            expected_revision=1,
            operation_key="operator-override-sleep",
            operator=self.core,
            reason="human_edit",
        )
        self.assertEqual(app.presence.desired_status(context)["desired"]["wording"], "小憩调休中")
        self.assertEqual(app.presence.desired_status(context)["desired"]["basis"], "role_simulation")

        # Interrupting sleep transitions state to "interrupted" and releases active sleep override.
        self.advance(app, 5 * 60)
        app.role_state.body_clock.interrupt(
            context,
            sleep_act.activity_id,
            observed_at=self.clock.now(),
            grace_minutes=30,
        )
        app.role_state.write(
            context,
            data=state_data(presence="刚被吵醒"),
            expected_revision=2,
            operation_key="post-interrupt-awake",
        )
        status_interrupted = app.presence.desired_status(context)
        self.assertEqual(status_interrupted["desired"]["wording"], "刚被吵醒")
        self.assertEqual(status_interrupted["desired"]["basis"], "role_simulation")


if __name__ == "__main__":
    unittest.main()
