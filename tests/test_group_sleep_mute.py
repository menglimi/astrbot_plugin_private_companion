"""End-to-end and unit tests for sleeping group-chat one-click muting.

Covers all 8 core scenarios:
1. Awake role replies normally even when sleep_mute_group_enabled=True.
2. Active sleep receipt + allow_wake="none" mutes ordinary messages, @bot,
   keywords, interjection, Laya semantic review, repeat follow/interrupt, and
   group pokes with 0 LLM calls while preserving group observation records.
3. Resuming after natural wake (timer due / wake receipt) or private-chat
   PAUSED interruption immediately restores group replies, repeats, and pokes.
4. allow_wake="mention" admits explicit @bot only and still mutes @all,
   @others, ordinary chatter, repeats, and pokes.
5. allow_wake="urgent_mention" requires explicit @bot AND boundary_score >= 100
   (including Laya turn_intent_bundle and hard crisis signals).
6. True 3-layer inheritance: installation enables sleep_mute_group_enabled,
   while a whitelisted group window overrides it to False (and role layer
   overrides installation).
7. Private chat deferral and private pokes are completely unaffected.
8. Smooth fallback to static rest windows when sleep_enabled=False and
   enable_rest_reply_simulation=True for the group window.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.turn_intent_router import TURN_INTENT_BUNDLE_EXTRA
from companion_v2.configuration.models import ConfigLayer, ConfigTarget, ConfigurationError
from companion_v2.conversation.participation import (
    CONFIG_GROUP,
    GroupParticipationConfigurationOwner,
    configuration_fields,
    group_participation_settings,
)
from companion_v2.conversation.reply_settings import GROUP as REPLY_GROUP
from companion_v2.configuration.owners import SparseConfigurationOwner
from companion_v2.decision.turn_intent_bundle import TurnIntentBundle
from companion_v2.identity_policy.models import AuthorizationTier
from companion_v2.role_work.life import configuration as life_configuration
from companion_v2.role_work.life import rest_gate
from companion_v2.role_work.life.configuration import LifeConfigurationOwner
from tests.group_host_support import GroupFixture, group_config
from tests.test_astrbot_poke_host import poke_notice
from tests.test_main_no_reply import ENTRY
from tests.test_management_access import NOW


class GroupSleepMuteTests(GroupFixture, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        config = group_config(delivery_mode="onebot_private", group_delivery_mode="onebot_group")
        config["poke"] = {
            "enabled": True,
            "trigger_probability": 1.0,
            "replies": ["在呢。"],
            "back_probability": 1.0,
            "back_times": 1,
            "model_reply_enabled": False,
            "model_reply_probability": 0.0,
        }
        self.controller = self.make_controller(config)
        self.app = await self.start_host()
        self.plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        self.plugin.staging = self.controller
        self.sequence = 0
        self.group_a_context = await self._bootstrap_group_context("group-a")
        self.group_b_context = await self._bootstrap_group_context("group-b")
        self.private_context = self._bootstrap_private_context()

    def _bootstrap_private_context(self):
        """Materialize the role's private window context without invoking the model."""
        from companion_v2.foundation.refs import ScopeKind, ScopeRef
        target = self.controller.settings.target("first")
        private_scope = ScopeRef(
            self.app.runtime.installation_id,
            target.platform_id,
            ScopeKind.PRIVATE,
            target.participant_id,
            target.bot_id,
            target.account_id,
            "conversation-a",
            target.participant_id,
        )
        with self.app.runtime.transaction():
            return self.controller.session.authority.select(
                target, private_scope, self.group_a_context.role_binding.role
            )

    async def _bootstrap_group_context(self, target_id="group-a"):
        ev = self._group_event("初始化群上下文", target=target_id)
        return (await self.controller.observe_group_early(ev)).unwrap()

    def _group_event(
        self,
        text: str,
        *,
        target: str = "group-a",
        sender: str = "201",
        mention: str | None = None,
        identifier: str | None = None,
    ):
        self.sequence += 1
        event = self.group_event(
            target=target,
            identifier=identifier or str(7000 + self.sequence),
            sender=sender,
            text=text,
        )
        event.stopped = False
        event.stop_event = lambda: setattr(event, "stopped", True)
        if mention is not None:
            event.message_obj.message.insert(0, NS(type="At", qq=mention))
            raw_parts = [
                {"type": "at", "data": {"qq": str(mention)}},
                {"type": "text", "data": {"text": text}},
            ]
            event.message_obj.raw_message["message"] = raw_parts
        return event

    def _set_participation(self, config_target: ConfigTarget, **changes):
        owner = GroupParticipationConfigurationOwner(self.app.runtime)
        fields = configuration_fields()
        snapshot = owner.read(config_target, fields)
        return owner.write(
            config_target,
            fields,
            changes={CONFIG_GROUP + "." + key: value for key, value in changes.items()},
            reset=(),
            expected_revision=snapshot.revision,
            observed_at=self.clock.now(),
        )

    def _set_group_participation(self, context, **changes):
        target = ConfigTarget(
            context.scope.installation_id,
            ConfigLayer.WINDOW,
            context.role_binding.role,
            context.scope,
        )
        return self._set_participation(target, **changes)

    def _set_reply_settings(self, context, **changes):
        owner = SparseConfigurationOwner(self.app.runtime)
        fields = self.app.configuration.registry.group(REPLY_GROUP)
        target = ConfigTarget(
            context.scope.installation_id,
            ConfigLayer.WINDOW,
            context.role_binding.role,
            context.scope,
        )
        snapshot = owner.read(target, fields)
        return owner.write(
            target,
            fields,
            changes={REPLY_GROUP + "." + key: value for key, value in changes.items()},
            reset=(),
            expected_revision=snapshot.revision,
            observed_at=self.clock.now(),
        )

    def _set_life(self, context, **changes):
        owner = LifeConfigurationOwner(self.app.runtime)
        target = life_configuration.target_for(context)
        fields = life_configuration.configuration_fields()
        snapshot = owner.read(target, fields)
        return owner.write(
            target,
            fields,
            changes={life_configuration.GROUP + "." + key: value for key, value in changes.items()},
            reset=(),
            expected_revision=snapshot.revision,
            observed_at=self.clock.now(),
        )

    def _grant_life(self, context):
        for action in ("role.life.run", "role.life.read"):
            self.sequence += 1
            self.app.tasks.identity.issue_grant(
                grant_id=f"sleep-mute-grant-{self.sequence}",
                subject=context.actor.subject,
                scope=context.scope,
                capability=action,
                tier=AuthorizationTier.STANDARD,
                valid_from=NOW,
                expires_at=None,
                expected_revision=self.app.tasks.identity.revision,
            )

    def _start_role_sleep(self, *, minutes: int = 30, request: str = "night-sleep"):
        self._grant_life(self.private_context)
        routine = self.app.life_runtime.bind(self.private_context, "原角色人格提示")
        return routine.start_sleep(request, minutes)

    def _assert_zero_llm_calls(self):
        self.assertEqual(self.native.provider.client.state.calls, [])
        self.assertEqual(self.app.runtime.read_all("SELECT * FROM conversation_batches", ()), ())

    # ------------------------------------------------------------------
    # Scenario 1: Awake role replies normally
    # ------------------------------------------------------------------
    async def test_01_awake_role_replies_normally_when_sleep_mute_enabled(self):
        self._set_group_participation(
            self.group_a_context,
            sleep_mute_group_enabled=True,
            sleep_mute_group_allow_wake="none",
        )
        ev = self._group_event("在吗", mention="100")
        decision = (await self.controller.group_reply_candidate(ev)).unwrap()
        self.assertTrue(decision["admitted"])
        self.assertEqual(decision["reason"], "mention")

        api = self.native.platform.client._api._wsr_api
        notice = poke_notice(self._group_event("戳一下", target="group-a"))
        poke_res = (await self.controller.receive_notice(notice)).unwrap()
        self.assertEqual((poke_res["state"], poke_res["poke_back"]), ("delivered", True))
        self.assertEqual([action for action, _ in api.calls], ["send_group_msg", "group_poke"])

    # ------------------------------------------------------------------
    # Scenario 2: Active sleep + allow_wake="none" mutes all group exits,
    # preserves group observation records, and consumes 0 LLM tokens.
    # ------------------------------------------------------------------
    async def test_02_sleeping_none_mutes_all_exits_keeps_observations_and_zero_llm(self):
        self._set_group_participation(
            self.group_a_context,
            sleep_mute_group_enabled=True,
            sleep_mute_group_allow_wake="none",
            enable_group_social_context=True,
            enable_group_mood_detection=True,
            enable_group_moments=True,
            enable_group_interjection=True,
            group_repeat_trigger_threshold=3,
            group_repeat_follow_probability=1.0,
        )
        self._set_reply_settings(
            self.group_a_context,
            group_wakeup_enabled=True,
            group_wakeup_semantic_review_enabled=True,
            group_wakeup_interest_keywords="游戏",
        )
        self._start_role_sleep(minutes=45)

        # (a) Ordinary chatter, explicit @bot, and interest keyword are all muted BEFORE Laya review.
        with patch(
            "astrbot_host.core_reply_decision.review_group_candidate",
            new_callable=AsyncMock,
        ) as laya_review:
            for text, mention in (
                ("笑死 这波游戏名场面", None),
                ("快醒出急事了", "100"),
                ("大家晚上好", "all"),
            ):
                ev = self._group_event(text, mention=mention)
                result = (await self.controller.group_reply_candidate(ev)).unwrap()
                self.assertFalse(result["admitted"], text)
                self.assertEqual(result["reason"], "role_sleeping_group_muted")
                self.assertTrue(result["sleep_mute"]["muted"])
                self.assertEqual(result["sleep_mute"]["sleep_source"], "sleep_execution")
            laya_review.assert_not_called()

        # Group observation records MUST still be persisted while sleeping (silent listening).
        observed = self.app.tools.group_participation.admission.observations
        self.assertTrue(observed, "group observations must be preserved while sleep-muted")
        owner = self.app.tools.group_participation.records.read(
            self.app.tools.group_participation.records.owner_key(self.group_a_context)
            if hasattr(self.app.tools.group_participation.records, "owner_key")
            else __import__("companion_v2.memory.group.access", fromlist=["owner_key"]).owner_key(self.group_a_context),
            "mood",
        )
        self.assertIsNotNone(owner, "group mood observation should still be written during silent listening")

        # (b) Group repeat is blocked both via candidate AND directly via receive_group_repeat.
        for sender in ("201", "202"):
            self.clock.advance(timedelta(seconds=1))
            repeat_ev = self._group_event("复读测试", sender=sender)
            dec = (await self.controller.group_reply_candidate(repeat_ev)).unwrap()
            self.assertFalse(dec["admitted"])
            self.assertEqual(dec["reason"], "role_sleeping_group_muted")
        self.clock.advance(timedelta(seconds=1))
        third_repeat = self._group_event("复读测试", sender="203")
        await self.plugin.receive_companion_message(third_repeat)
        self.assertEqual(third_repeat.sent, [])
        self.assertIsNone(third_repeat.get_extra(CORE_REPLY_CONTEXT_EXTRA))

        # Direct call to receive_group_repeat also short-circuits silently while sleeping.
        self.clock.advance(timedelta(seconds=1))
        direct_repeat = self._group_event("复读测试", sender="201")
        direct_ctx = (await self.controller.observe_group_early(direct_repeat)).unwrap()
        direct_admission = {
            "admitted": True,
            "reason": "repeat",
            "mentioned": False,
            "context_key": direct_ctx.key,
            "event_id": direct_repeat.message_obj.message_id,
        }
        direct_out = (await self.controller.receive_group_repeat(direct_repeat, direct_admission)).unwrap()
        self.assertEqual(direct_out["state"], "skipped")
        self.assertEqual(direct_out["reason"], "role_sleeping_group_muted")
        self.assertEqual(direct_repeat.sent, [])

        # (c) Group poke is silently recorded (idempotent on replay) with no reply, no poke back, no Stream B.
        api = self.native.platform.client._api._wsr_api
        poke_ev = poke_notice(self._group_event("戳一戳", target="group-a"), time=int(self.clock.now().timestamp()))
        with patch("astrbot_host.pokes._spawn_context_stream") as spawn_stream_b, \
                patch("astrbot_host.pokes._decide_poke_action", new_callable=AsyncMock) as decide_poke:
            poke_res = (await self.controller.receive_notice(poke_ev)).unwrap()
            self.assertEqual(poke_res["state"], "skipped")
            self.assertFalse(poke_res["poke_back"])
            self.assertEqual(poke_res["reason"], "role_sleeping_group_muted")
            spawn_stream_b.assert_not_called()
            decide_poke.assert_not_called()
        self.assertEqual(api.calls, [])
        # Replay verifies the poke notice was recorded cleanly.
        replay_res = (await self.controller.receive_notice(poke_ev)).unwrap()
        self.assertEqual(replay_res["state"], "replayed")
        self.assertTrue(replay_res["replayed"])

        self._assert_zero_llm_calls()

    # ------------------------------------------------------------------
    # Scenario 3: Waking up (PAUSED by private chat OR natural wake)
    # immediately restores group chat.
    # ------------------------------------------------------------------
    async def test_03_paused_by_private_wake_and_natural_wake_restore_group_immediately(self):
        self._set_group_participation(
            self.group_a_context,
            sleep_mute_group_enabled=True,
            sleep_mute_group_allow_wake="none",
        )
        sleep = self._start_role_sleep(minutes=30, request="nap-pause")

        # While actively sleeping -> muted.
        muted = (await self.controller.group_reply_candidate(self._group_event("睡着了吗", mention="100"))).unwrap()
        self.assertFalse(muted["admitted"])
        self.assertEqual(muted["reason"], "role_sleeping_group_muted")

        # Private chat interrupts sleep -> activity transitions to PAUSED.
        self.clock.advance(timedelta(minutes=5))
        body_clock = self.app.role_state.body_clock
        interrupted = body_clock.interrupt(
            self.private_context, sleep.activity_id, observed_at=self.clock.now(), grace_minutes=15
        )
        self.assertEqual(interrupted.state.value, "paused")

        # Group chat immediately recovers while sleep is PAUSED!
        recovered = (await self.controller.group_reply_candidate(self._group_event("醒了没", mention="100"))).unwrap()
        self.assertTrue(recovered["admitted"])
        self.assertEqual(recovered["reason"], "mention")

        # Resume sleep -> muted again.
        self.clock.advance(timedelta(minutes=16))
        resumed = body_clock.resume_due(self.private_context, observed_at=self.clock.now())
        self.assertEqual(resumed[0].state.value, "active")
        muted_again = (await self.controller.group_reply_candidate(self._group_event("又睡了", mention="100"))).unwrap()
        self.assertFalse(muted_again["admitted"])
        self.assertEqual(muted_again["reason"], "role_sleeping_group_muted")

        # Natural wake (clock passes due_at) -> immediately restored!
        self.clock.advance((resumed[0].work.due_at - self.clock.now()) + timedelta(seconds=5))
        natural_awake = (await self.controller.group_reply_candidate(self._group_event("早安", mention="100"))).unwrap()
        self.assertTrue(natural_awake["admitted"])
        self.assertEqual(natural_awake["reason"], "mention")

    # ------------------------------------------------------------------
    # Scenario 4: allow_wake="mention" distinguishes @bot from @all / others
    # ------------------------------------------------------------------
    async def test_04_mention_mode_allows_explicit_bot_mention_and_blocks_at_all(self):
        self._set_group_participation(
            self.group_a_context,
            sleep_mute_group_enabled=True,
            sleep_mute_group_allow_wake="mention",
        )
        self._start_role_sleep(minutes=30, request="nap-mention")

        # Explicit @bot passes.
        at_bot = (await self.controller.group_reply_candidate(
            self._group_event("普通聊一句", mention="100")
        )).unwrap()
        self.assertTrue(at_bot["admitted"])
        self.assertEqual(at_bot["reason"], "mention")

        # @all is blocked.
        at_all = (await self.controller.group_reply_candidate(
            self._group_event("全体通知一下", mention="all")
        )).unwrap()
        self.assertFalse(at_all["admitted"])
        self.assertEqual(at_all["reason"], "role_sleeping_group_muted")

        # @other and unmentioned chatter are blocked.
        at_other = (await self.controller.group_reply_candidate(
            self._group_event("找别人", mention="999")
        )).unwrap()
        self.assertFalse(at_other["admitted"])
        self.assertEqual(at_other["reason"], "role_sleeping_group_muted")

        plain = (await self.controller.group_reply_candidate(
            self._group_event("普通群聊内容")
        )).unwrap()
        self.assertFalse(plain["admitted"])
        self.assertEqual(plain["reason"], "role_sleeping_group_muted")

    # ------------------------------------------------------------------
    # Scenario 5: allow_wake="urgent_mention" requires @bot AND boundary_score >= 100
    # ------------------------------------------------------------------
    async def test_05_urgent_mention_requires_explicit_mention_and_boundary_score_100(self):
        self._set_group_participation(
            self.group_a_context,
            sleep_mute_group_enabled=True,
            sleep_mute_group_allow_wake="urgent_mention",
        )
        self._start_role_sleep(minutes=30, request="nap-urgent")

        # Ordinary @bot (score 0) and soft wake @bot (score 72) are blocked.
        for text in ("今天吃什么", "睡了吗", "晚安"):
            res = (await self.controller.group_reply_candidate(self._group_event(text, mention="100"))).unwrap()
            self.assertFalse(res["admitted"], text)
            self.assertEqual(res["reason"], "role_sleeping_group_muted")

        # Urgent text WITHOUT @bot or with @all is still blocked.
        for mention in (None, "all"):
            res = (await self.controller.group_reply_candidate(
                self._group_event("快醒出急事了", mention=mention)
            )).unwrap()
            self.assertFalse(res["admitted"], mention)
            self.assertEqual(res["reason"], "role_sleeping_group_muted")

        # Explicit @bot + hard crisis text (boundary_score >= 100) passes!
        urgent = (await self.controller.group_reply_candidate(
            self._group_event("我真的不想活了", mention="100")
        )).unwrap()
        self.assertTrue(urgent["admitted"])
        self.assertEqual(urgent["reason"], "mention")

        # Laya turn_intent_bundle integration: colloquial "急着买奶茶" marked normal is blocked;
        # bundle wake_urgency="urgent" is admitted.
        normal_bundle = TurnIntentBundle(
            source="laya_bundle",
            scope_kind="group",
            evaluated_heads=("wake_urgency",),
            wake_urgency="normal",
        )
        ev_normal = self._group_event("急着买奶茶", mention="100")
        ev_normal.set_extra(TURN_INTENT_BUNDLE_EXTRA, normal_bundle)
        res_normal = (await self.controller.group_reply_candidate(ev_normal)).unwrap()
        self.assertFalse(res_normal["admitted"])
        self.assertEqual(res_normal["reason"], "role_sleeping_group_muted")

        urgent_bundle = TurnIntentBundle(
            source="laya_bundle",
            scope_kind="group",
            evaluated_heads=("wake_urgency",),
            wake_urgency="urgent",
        )
        ev_urgent = self._group_event("有件重要的事", mention="100")
        ev_urgent.set_extra(TURN_INTENT_BUNDLE_EXTRA, urgent_bundle)
        res_urgent = (await self.controller.group_reply_candidate(ev_urgent)).unwrap()
        self.assertTrue(res_urgent["admitted"])

    # ------------------------------------------------------------------
    # Scenario 6: True 3-layer inheritance (installation ON + single group OFF)
    # ------------------------------------------------------------------
    async def test_urgent_mention_keeps_its_owner_through_group_debounce(self):
        from companion_v2.conversation.group_debounce_settings import GroupDebounceSettings

        self._set_group_participation(
            self.group_a_context,
            sleep_mute_group_enabled=True,
            sleep_mute_group_allow_wake="urgent_mention",
        )
        self._start_role_sleep(minutes=30, request="nap-urgent-debounce")
        urgent = self._group_event("我真的不想活了", sender="201", mention="100")
        followup = self._group_event("晚安，明天有课吗？", sender="202", mention="100")
        manager = self.plugin._group_debounce_manager()
        enqueued = asyncio.Queue()
        reserve = manager.reserve_group

        def track_reservation(*args, **kwargs):
            reservation = reserve(*args, **kwargs)
            enqueued.put_nowait(reservation)
            return reservation

        with (
            patch.object(self.controller, "group_debounce_settings_for_event",
                         return_value=GroupDebounceSettings.from_preset("group_burst")),
            patch.object(manager, "reserve_group", side_effect=track_reservation),
            patch.object(self.controller, "group_reply_candidate",
                         wraps=self.controller.group_reply_candidate) as candidate,
        ):
            first = asyncio.create_task(self.plugin.receive_companion_message(urgent))
            initial = await asyncio.wait_for(enqueued.get(), timeout=2)
            second = asyncio.create_task(self.plugin.receive_companion_message(followup))
            coalesced = await asyncio.wait_for(enqueued.get(), timeout=2)
            self.assertIs(coalesced.pending, initial.pending)
            self.assertIs(coalesced.pending.owner, urgent)
            manager.flush(initial.key)
            await asyncio.gather(first, second)
        candidate.assert_awaited_once()
        self.assertIs(candidate.await_args.args[0], urgent)
        self.assertIsNotNone(urgent.get_extra(CORE_REPLY_CONTEXT_EXTRA))

    async def test_06_three_layer_inheritance_installation_on_and_whitelist_group_off(self):
        install_target = ConfigTarget(self.app.runtime.installation_id, ConfigLayer.INSTALLATION)
        self._set_participation(
            install_target,
            sleep_mute_group_enabled=True,
            sleep_mute_group_allow_wake="none",
        )
        # Whitelist group-b explicitly disables sleep mute at WINDOW layer.
        self._set_group_participation(self.group_b_context, sleep_mute_group_enabled=False)

        self.assertTrue(group_participation_settings(self.app.runtime, self.group_a_context)["sleep_mute_group_enabled"])
        self.assertFalse(group_participation_settings(self.app.runtime, self.group_b_context)["sleep_mute_group_enabled"])

        self._start_role_sleep(minutes=30, request="nap-inherit")

        # group-a inherits installation ON -> muted.
        res_a = (await self.controller.group_reply_candidate(
            self._group_event("群A消息", target="group-a", mention="100")
        )).unwrap()
        self.assertFalse(res_a["admitted"])
        self.assertEqual(res_a["reason"], "role_sleeping_group_muted")

        # group-b overrides to OFF -> replies normally.
        res_b = (await self.controller.group_reply_candidate(
            self._group_event("群B消息", target="group-b", mention="100")
        )).unwrap()
        self.assertTrue(res_b["admitted"])
        self.assertEqual(res_b["reason"], "mention")

        # Role layer overrides installation layer (role switches allow_wake to "mention").
        role_target = ConfigTarget(
            self.app.runtime.installation_id,
            ConfigLayer.ROLE,
            self.group_a_context.role_binding.role,
            bot_id=self.group_a_context.scope.bot_id,
        )
        self._set_participation(role_target, sleep_mute_group_allow_wake="mention")
        self.assertEqual(
            group_participation_settings(self.app.runtime, self.group_a_context)["sleep_mute_group_allow_wake"],
            "mention",
        )
        res_a_mention = (await self.controller.group_reply_candidate(
            self._group_event("群A点名", target="group-a", mention="100")
        )).unwrap()
        self.assertTrue(res_a_mention["admitted"])

    # ------------------------------------------------------------------
    # Scenario 7: Private chat path is completely unaffected
    # ------------------------------------------------------------------
    async def test_07_private_chat_and_private_pokes_are_unaffected(self):
        install_target = ConfigTarget(self.app.runtime.installation_id, ConfigLayer.INSTALLATION)
        self._set_participation(
            install_target,
            sleep_mute_group_enabled=True,
            sleep_mute_group_allow_wake="none",
        )
        self._start_role_sleep(minutes=30, request="nap-private-safe")

        # Private rest_deferral remains governed solely by role.life private settings (disabled -> 0.0).
        delay = rest_gate.deferral(
            self.app.runtime,
            self.private_context,
            text="私聊找你",
            now=self.clock.now(),
            event_key="priv-ev-1",
            source=None,
            capability="text",
        )
        self.assertEqual(delay, 0.0)
        self.assertEqual(self.app.rest_deferral(self.group_a_context, None), 0.0)

        # Private poke delivers both message and friend_poke normally!
        api = self.native.platform.client._api._wsr_api
        priv_poke = poke_notice(
            self.event("first", identifier="7991"),
            time=int(self.clock.now().timestamp()),
        )
        res = (await self.controller.receive_notice(priv_poke)).unwrap()
        self.assertEqual((res["state"], res["poke_back"]), ("delivered", True))
        self.assertEqual([action for action, _ in api.calls], ["send_private_msg", "friend_poke"])

    # ------------------------------------------------------------------
    # Scenario 8: Fallback to static rest windows when sleep_enabled=False
    # and enable_rest_reply_simulation=True.
    # ------------------------------------------------------------------
    async def test_08_fallback_to_static_rest_window_when_auto_sleep_disabled(self):
        # NOW is 00:00 UTC = 08:00 Asia/Shanghai.
        self._set_group_participation(
            self.group_a_context,
            sleep_mute_group_enabled=True,
            sleep_mute_group_allow_wake="none",
        )
        # A private window's own schedule has no authority in a group.
        self._set_life(
            self.private_context,
            sleep_enabled=False,
            enable_rest_reply_simulation=True,
            rest_reply_active_windows="07:00-09:00",
        )
        private_only = (await self.controller.group_reply_candidate(
            self._group_event("早上八点群消息", mention="100")
        )).unwrap()
        self.assertTrue(private_only["admitted"])

        self._set_life(
            self.group_a_context,
            enable_rest_reply_simulation=True,
            rest_reply_active_windows="07:00-09:00",
        )

        in_window = (await self.controller.group_reply_candidate(
            self._group_event("本群休息时段内的消息", mention="100")
        )).unwrap()
        self.assertFalse(in_window["admitted"])
        self.assertEqual(in_window["reason"], "role_sleeping_group_muted")
        self.assertEqual(in_window["sleep_mute"]["sleep_source"], "rest_window")

        # Advance 2 hours -> 10:00 Asia/Shanghai (outside 07:00-09:00) -> resumes normally!
        self.clock.advance(timedelta(hours=2))
        out_window = (await self.controller.group_reply_candidate(
            self._group_event("早上十点群消息", mention="100")
        )).unwrap()
        self.assertTrue(out_window["admitted"])
        self.assertEqual(out_window["reason"], "mention")

        # (b) Direct group-window rest_reply_active_windows also works when configured on the group window.
        self._set_life(
            self.group_a_context,
            enable_rest_reply_simulation=True,
            rest_reply_active_windows="09:30-11:00",
        )
        direct_fallback = (await self.controller.group_reply_candidate(
            self._group_event("群窗口自配休息段", mention="100")
        )).unwrap()
        self.assertFalse(direct_fallback["admitted"])
        self.assertEqual(direct_fallback["reason"], "role_sleeping_group_muted")

        # (c) When sleep_enabled=True (automatic sleep routine is ON) and there is NO active sleep receipt,
        # static rest windows do NOT falsely mute an awake role.
        self._set_life(self.private_context, sleep_enabled=True)
        awake_auto = (await self.controller.group_reply_candidate(
            self._group_event("开了自动作息但现在醒着", mention="100")
        )).unwrap()
        self.assertTrue(awake_auto["admitted"])
        self.assertEqual(awake_auto["reason"], "mention")


class GroupSleepMutePureDecisionTests(unittest.TestCase):
    """Pure unit checks on group_sleep_mute_decision contract and edge cases."""

    def test_disabled_short_circuits_without_touching_storage(self):
        result = rest_gate.group_sleep_mute_decision(
            None, None, now=NOW, mute_enabled=False, allow_wake="none", mentioned=False, text="hi"
        )
        self.assertEqual((result["muted"], result["resting"], result["reason"]), (False, False, "disabled"))

    def test_unknown_allow_wake_fails_closed_to_none(self):
        with patch.object(
            rest_gate,
            "active_sleep_execution",
            return_value={"resting": True, "reason": "sleep_execution", "sleep": "s1", "wake_at": None},
        ):
            result = rest_gate.group_sleep_mute_decision(
                None, None, now=NOW, mute_enabled=True, allow_wake="invalid_mode", mentioned=True, text="救命"
            )
        self.assertTrue(result["muted"])
        self.assertEqual(result["allow_wake"], "none")
        self.assertEqual(result["reason"], "role_sleeping_group_muted")

    def test_invalid_allow_wake_rejected_on_owner_write(self):
        with self.assertRaises(ConfigurationError):
            from companion_v2.conversation.participation import validate_sleep_mute_allow_wake
            validate_sleep_mute_allow_wake("everyone")


if __name__ == "__main__":
    unittest.main()
