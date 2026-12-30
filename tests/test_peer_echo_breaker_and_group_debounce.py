"""Regression tests for PeerEchoLoopBreaker end-to-end production wiring
and live GroupDebounceStateMachine integration.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS
import unittest

from astrbot.core.message.components import At, Plain, Reply
from astrbot.core.message.message_event_result import MessageChain

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_outbound import (
    collect_host_peer_bot_ids,
    observe_group_arrival,
    observe_group_send,
    peer_echo_loop_breaker,
    prepare_core_reply_outbound_message,
)
from astrbot_host.group_debounce import GroupDebounce
from companion_v2.adapters.astrbot.native import NativeConversationInput
from companion_v2.conversation.group_admission import GroupReplyAdmission
from companion_v2.identity_policy.personas import ConversationRoute
from companion_v2.conversation.group_debounce_settings import (
    GroupDebounceSettings,
    GroupDebounceTurnContext,
    SmartNaturalGroupDebounceTimingPolicy,
)
from companion_v2.conversation.group_debounce_state import (
    DebounceMachineConfig,
    GroupDebounceStateMachine,
)
from companion_v2.conversation.group_high_intensity import (
    GroupAirGuardInput,
    HardDebtAirGuardPolicy,
    PromptHintAirGuardPolicy,
)
from companion_v2.conversation.participation import GroupParticipation
from companion_v2.conversation.peer_echo_breaker import PeerEchoLoopBreaker
from companion_v2.execution.models import TaskContext
from companion_v2.foundation.refs import AudienceRef, ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding


BASE_AT = datetime(2026, 12, 29, 12, 0, 0, tzinfo=timezone.utc)


def _group_ctx(user_id: str = "999001", group_id: str = "g-echo") -> TaskContext:
    scope = ScopeRef(
        "inst-1", "aiocqhttp", ScopeKind.GROUP, group_id,
        "bot-1", "100", f"conv-{group_id}", f"sess-{group_id}",
    )
    principal = AuthenticatedHostPrincipal("inst-1", "host", "aiocqhttp", user_id, "bot-1", "100")
    subject = SubjectRef("inst-1", SubjectKind.HUMAN, f"human-{user_id}")
    actor = ResolvedIdentity(principal, subject, f"bind-{user_id}", 1, 1)
    binding = RoleBinding(scope, SubjectRef("inst-1", SubjectKind.BOT, "role-alpha"), 1)
    return TaskContext(actor, binding, AudienceRef(scope, (subject,)))


class PeerEchoLoopBreakerTests(unittest.TestCase):
    def tearDown(self):
        peer_echo_loop_breaker().clear()

    def test_evaluate_is_strictly_read_only_and_never_mutates_backoff_state(self):
        breaker = PeerEchoLoopBreaker()
        g = "grp:pure"
        peer = "999001"
        t = 1000.0
        for r in range(5):
            breaker.observe_member_message(g, peer, now=t, addressed_bot=True, event_id=f"ev-{r}")
            t += 2.0
            breaker.observe_bot_reply(g, peer, now=t)
            t += 3.0
        st = breaker._groups[g].senders[peer]
        orig_until = st.backoff_until
        orig_level = st.backoff_level
        # Calling evaluate() repeatedly after backoff expires must NEVER advance backoff_level or backoff_until
        after_expiry = orig_until + 5.0
        d1 = breaker.evaluate(g, peer, now=after_expiry, addressed_bot=True)
        d2 = breaker.evaluate(g, peer, now=after_expiry + 1.0, addressed_bot=True)
        self.assertEqual(st.backoff_until, orig_until)
        self.assertEqual(st.backoff_level, orig_level)
        self.assertEqual(d1, d2)

    def test_end_to_end_unknown_peer_loop_through_admission_air_guard_and_outbound(self):
        runtime = NS(read_one=lambda *a, **kw: None, read_all=lambda *a, **kw: ())
        messages = NS(
            runtime=runtime,
            group_context=NS(authorize=lambda *a, **kw: None),
            tasks=NS(now=lambda: BASE_AT),
        )
        admission = GroupReplyAdmission(messages)
        participation = object.__new__(GroupParticipation)
        participation.admission = admission
        participation.closeouts = {}
        app = NS(tools=NS(group_participation=participation))

        # Single shared breaker resolved from application!
        shared = peer_echo_loop_breaker(app)
        self.assertIs(shared, admission.echo_breaker)

        peer_id = "888777"  # Unknown peer bot (not pre-registered)
        human_id = "555111"
        ctx_peer = _group_ctx(peer_id)
        ctx_human = _group_ctx(human_id)
        group_key = admission._echo_group_key(ctx_peer)

        t = BASE_AT
        # Simulate real production pipeline across 5 rapid back-and-forth rounds:
        # observe_early (admission.observe) -> candidate() -> evaluate_air_guard -> outbound -> mark_core_reply(send_returned)
        for round_idx in range(5):
            ev_id = str(1000 + round_idx)
            # 1. observe_early calls admission.observe with raw component mention of bot
            admission.observe(
                ctx_peer,
                text="你好呀",
                speaker_id=peer_id,
                speaker_name="未知机器人B",
                received_at=t,
                event_id=ev_id,
                components={"mentions": [{"target_id": "100", "is_self": True}]},
            )
            # 2. candidate() re-observes the SAME event_id idempotently (must NOT wipe rounds!)
            cand = admission.candidate(
                ctx_peer,
                text="你好呀",
                instruction="persona",
                at=t,
                settings={},
                participation={},
                event_id=ev_id,
                mentioned=True,
            )
            # 3. evaluate_air_guard queries the SAME breaker
            air = participation.evaluate_air_guard(
                ctx_peer,
                "persona",
                at=t,
                settings={"group_air_guard_enabled": True, "group_air_guard_mode": "prompt_hint"},
                reason="mention",
                addressed=True,
                closeout={},
            )
            # 4. Outbound prepares reply message using the SAME breaker & auto-derived canonical group_key
            native_inp = NativeConversationInput(
                ev_id,
                ctx_peer.actor.principal,
                ConversationRoute(ctx_peer.scope, group_id=ctx_peer.scope.native_scope_id),
                ctx_peer.audience,
                "你好呀",
                t,
                ctx_peer.role_binding.role,
                "persona",
            )
            out_prepared = {
                "channel": "group",
                "context": ctx_peer,
                "event_id": ev_id,
                "native_input": native_inp,
                "outbound_settings": {
                    "reply_quote_enabled": True,
                    "reply_quote_group_enabled": True,
                    "group_auto_quote_policy": "always",
                    "reply_mention_speaker_enabled": True,
                    "component_order": "[]",
                },
            }
            out_extras = {CORE_REPLY_CONTEXT_EXTRA: {"application": app, "prepared": out_prepared}}
            out_ev = NS(
                get_extra=lambda k, d=None, _ex=out_extras: _ex.get(k, d),
                get_sender_id=lambda: peer_id,
                message_obj=NS(sender=NS(is_bot=False)),
                platform_meta=NS(name="aiocqhttp"),
            )
            out_msg = prepare_core_reply_outbound_message(
                out_ev, out_prepared, MessageChain(chain=[Plain("嗯嗯")]), now=t,
            )

            if round_idx < 3:
                self.assertEqual(cand, "mention")
                self.assertTrue(air.allowed)
                self.assertTrue(any(isinstance(c, Reply) for c in out_msg.chain))
                self.assertTrue(any(isinstance(c, At) for c in out_msg.chain))
            elif round_idx == 3:
                # Round 3: unilateral de-escalation strips Reply & At while still allowing reply
                self.assertEqual(cand, "mention")
                self.assertTrue(air.allowed)
                self.assertFalse(any(isinstance(c, Reply) for c in out_msg.chain))
                self.assertFalse(any(isinstance(c, At) for c in out_msg.chain))
            else:
                # Round 4: backoff denies admission bypass, denies air-guard, AND strips quote/@
                self.assertEqual(cand, "")
                self.assertFalse(air.allowed)
                self.assertFalse(any(isinstance(c, Reply) for c in out_msg.chain))
                self.assertFalse(any(isinstance(c, At) for c in out_msg.chain))

            # 5. Bot reply returns -> records bot reply on unified breaker via observe_group_send
            t = t + timedelta(seconds=2)
            observe_group_send(out_ev, out_extras[CORE_REPLY_CONTEXT_EXTRA], str(9000 + round_idx), now=t)
            t = t + timedelta(seconds=3)

        # Third-party human interjection resets the loop immediately!
        admission.observe(
            ctx_human,
            text="打断一下，晚上吃什么",
            speaker_id=human_id,
            speaker_name="路人甲",
            received_at=t,
            event_id="msg-human-1",
            components={},
        )
        d_after = shared.evaluate(group_key, peer_id, now=(t + timedelta(seconds=1)).timestamp(), addressed_bot=True)
        self.assertEqual(d_after.action, "allow")
        self.assertEqual(d_after.alternating_rounds, 0)

        # Window reset clears echo_breaker cleanly via public API without AttributeError
        admission.observe(
            ctx_peer,
            text="再试一次",
            speaker_id=peer_id,
            speaker_name="未知机器人B",
            received_at=t + timedelta(seconds=2),
            event_id="ev-before-reset",
            components={"mentions": [{"target_id": "100", "is_self": True}]},
        )
        admission.reset_window(ctx_peer.scope)
        self.assertNotIn(group_key, admission.echo_breaker._groups)

    def test_production_observe_group_send_without_now_and_backoff_expiry_probe(self):
        # 1. Production call shape: observe_group_send(ev, state, mid) WITHOUT now= uses Unix epoch
        # matching admission.observe(received_at=datetime.now(UTC)) so Round 3/4 trigger reliably!
        runtime = NS(read_one=lambda *a, **kw: None, read_all=lambda *a, **kw: ())
        messages = NS(
            runtime=runtime,
            group_context=NS(authorize=lambda *a, **kw: None),
            tasks=NS(now=lambda: datetime.now(timezone.utc)),
        )
        admission = GroupReplyAdmission(messages)
        participation = object.__new__(GroupParticipation)
        participation.admission = admission
        participation.closeouts = {}
        app = NS(tools=NS(group_participation=participation))

        peer_id = "889900"
        ctx_peer = _group_ctx(peer_id, group_id="g-prod-clock")
        group_key = admission._echo_group_key(ctx_peer)
        now_dt = datetime.now(timezone.utc)

        for r in range(5):
            ev_id = f"prod-ev-{r}"
            admission.observe(
                ctx_peer,
                text="ping",
                speaker_id=peer_id,
                speaker_name="PeerBot",
                received_at=now_dt,
                event_id=ev_id,
                components={"mentions": [{"target_id": "100", "is_self": True}]},
            )
            out_prepared = {"channel": "group", "context": ctx_peer, "event_id": ev_id}
            out_state = {"application": app, "prepared": out_prepared}
            out_ev = NS(
                get_extra=lambda k, d=None: None,
                get_sender_id=lambda: peer_id,
                message_obj=NS(sender=NS(is_bot=False)),
                platform_meta=NS(name="aiocqhttp"),
            )
            # Call WITHOUT now= (exact core_reply.py:2096 signature)
            observe_group_send(out_ev, out_state, f"sent-{r}")
        st = admission.echo_breaker._groups[group_key].senders[peer_id]
        self.assertGreaterEqual(st.alternating_rounds, 4)
        self.assertGreater(st.backoff_until, 0.0)

        # 2. 30s backoff expiry inside 45s pause_reset releases into deescalate probe (no infinite lock!)
        breaker = PeerEchoLoopBreaker()
        g = "grp:expiry"
        t = 1000.0
        for r in range(5):
            breaker.observe_member_message(g, "p1", now=t, addressed_bot=True, event_id=f"e-{r}")
            t += 1.0
            breaker.observe_bot_reply(g, "p1", now=t)
            t += 1.0
        d_locked = breaker.evaluate(g, "p1", now=t, addressed_bot=True)
        self.assertEqual(d_locked.action, "backoff")
        # 35s later: backoff (30s) has expired, still < 45s pause_reset -> MUST release to probe!
        t_probe = t + 35.0
        breaker.observe_member_message(g, "p1", now=t_probe, addressed_bot=True, event_id="e-probe")
        d_probe = breaker.evaluate(g, "p1", now=t_probe, addressed_bot=True)
        self.assertEqual(d_probe.action, "deescalate")
        # 3. Three-bot ring: Bot B speaking MUST NOT reset Bot A's backoff, and Bot B also accumulates rounds!
        b3 = PeerEchoLoopBreaker()
        b3.register_peer_bot_ids(["botA", "botB"])
        g3 = "grp:3bot"
        t3 = 5000.0
        b3.observe_member_message(g3, "botA", now=t3, addressed_bot=True, event_id="a1")
        b3.observe_bot_reply(g3, "botA", now=t3 + 1.0)
        b3.observe_member_message(g3, "botA", now=t3 + 2.0, addressed_bot=True, event_id="a2")
        b3.observe_bot_reply(g3, "botA", now=t3 + 3.0)
        b3.observe_member_message(g3, "botA", now=t3 + 4.0, addressed_bot=True, event_id="a3")
        self.assertEqual(b3.evaluate(g3, "botA", now=t3 + 4.0, addressed_bot=True).action, "backoff")
        b3.observe_bot_reply(g3, "botA", now=t3 + 5.0)
        # Bot B chimes in right after -> MUST NOT clear Bot A's backoff!
        b3.observe_member_message(g3, "botB", now=t3 + 6.0, addressed_bot=True, event_id="b1")
        self.assertEqual(b3.evaluate(g3, "botA", now=t3 + 6.5, addressed_bot=True).action, "backoff")
        b3.observe_bot_reply(g3, "botB", now=t3 + 7.0)
        b3.observe_member_message(g3, "botB", now=t3 + 8.0, addressed_bot=True, event_id="b2")
        self.assertEqual(b3.evaluate(g3, "botB", now=t3 + 8.0, addressed_bot=True).action, "backoff")

    def test_human_pause_resets_counter_zero_false_positives(self):
        breaker = PeerEchoLoopBreaker()
        g = "grp:200"
        human = "777001"
        t = 2000.0
        for r in range(5):
            breaker.observe_member_message(g, human, now=t, addressed_bot=True, event_id=f"h-{r}")
            d = breaker.evaluate(g, human, now=t, addressed_bot=True)
            self.assertEqual(d.action, "allow")
            breaker.observe_bot_reply(g, human, now=t + 2.0)
            t += 52.0

    def test_known_peer_bot_auto_collection_and_outbound_quote_strip(self):
        ctx = NS(
            platform_manager=NS(
                get_insts=lambda: [
                    NS(self_id="19730001", meta=lambda: NS(id="qq_self")),
                    NS(self_id="22220002", meta=lambda: NS(id="qq_peer")),
                ]
            )
        )
        # Empty exclude_self_id MUST refuse registration to prevent self-flagging own bot!
        self.assertEqual(collect_host_peer_bot_ids(ctx, exclude_self_id=""), frozenset())

        peers = collect_host_peer_bot_ids(ctx, exclude_self_id="19730001")
        self.assertEqual(peers, frozenset({"22220002"}))

        msg = MessageChain(chain=[Plain("你好呀")])
        event = NS(
            get_extra=lambda k, d=None: None,
            get_sender_id=lambda: "22220002",
            message_obj=NS(sender=NS(is_bot=False)),
            platform_meta=NS(name="aiocqhttp"),
        )
        prepared = {
            "channel": "group",
            "group_scroll_key": "grp:300",
            "outbound_settings": {
                "reply_quote_enabled": True,
                "reply_quote_group_enabled": True,
                "reply_mention_speaker_enabled": True,
            },
            "trusted_inputs": (("123456", "22220002"),),
        }
        out = prepare_core_reply_outbound_message(event, prepared, msg)
        self.assertFalse(any(isinstance(c, Reply) for c in out.chain))
        self.assertFalse(any(isinstance(c, At) for c in out.chain))

        # Pre-existing Reply & @target_peer in output chain MUST also be stripped (keeping @third_party)!
        pre_tagged = MessageChain(chain=[Reply(id="999"), At(qq="22220002"), At(qq="555000"), Plain("你好呀")])
        out_stripped = prepare_core_reply_outbound_message(event, prepared, pre_tagged)
        self.assertFalse(any(isinstance(c, Reply) for c in out_stripped.chain))
        at_qqs = [str(getattr(c, "qq", "")) for c in out_stripped.chain if isinstance(c, At)]
        self.assertNotIn("22220002", at_qqs)
        self.assertIn("555000", at_qqs)

        # Inline [m2] targeting a peer bot resolves target_echo_sender from alias_meta!
        prepared_alias_peer = {
            "channel": "group",
            "group_scroll_key": "grp:301",
            "message_alias_map": {"m1": "1001", "m2": "1002"},
            "message_alias_meta": {
                "m1": {"sender_id": "555000", "distance_from_latest": 0},
                "m2": {"sender_id": "22220002", "distance_from_latest": 2},
            },
            "outbound_settings": {
                "reply_quote_enabled": True,
                "reply_quote_group_enabled": True,
                "group_auto_quote_policy": "always",
                "reply_mention_speaker_enabled": False,
            },
            "trusted_inputs": (("1001", "555000"),),
        }
        out_alias_peer = prepare_core_reply_outbound_message(
            event, prepared_alias_peer, MessageChain(chain=[Plain("[m2] 收到啦")]),
        )
        self.assertFalse(any(isinstance(c, Reply) for c in out_alias_peer.chain))

        # MultiHostSession host helpers: _resolve_group_auto_quote_policy defaults to smart_pushed
        # and _configured_group_peer_bot_ids reads runtime.group_peer_bot_ids cleanly!
        from astrbot_host.multi_session import MultiHostSession
        ms = object.__new__(MultiHostSession)
        ms._raw_runtime_config = lambda: {"group_peer_bot_ids": [" 22220002 ", "33330003"]}
        ms._has_effective_override = lambda _f: False
        self.assertEqual(ms._resolve_group_auto_quote_policy(None), "smart_pushed")
        self.assertEqual(ms._configured_group_peer_bot_ids(), ("22220002", "33330003"))

    def test_air_guard_blocks_bypass_when_echo_loop_backoff_true(self):
        snap = GroupAirGuardInput(
            reason="mention",
            addressed=True,
            at=BASE_AT,
            closeout={},
            echo_loop_backoff=True,
        )
        self.assertFalse(PromptHintAirGuardPolicy().evaluate(snap).allowed)
        self.assertFalse(HardDebtAirGuardPolicy().evaluate(snap).allowed)


class GroupDebounceStateMachineTests(unittest.IsolatedAsyncioTestCase):
    def test_quiet_vs_active_open_speaker_change_fast_close_and_expired_lock(self):
        sm = GroupDebounceStateMachine(DebounceMachineConfig())

        r1 = sm.on_arrival(sender_id="u1", now=100.0)
        self.assertEqual(r1.reason, "open_quiet")
        self.assertAlmostEqual(r1.wait_seconds, 2.0)

        r2 = sm.on_arrival(sender_id="u1", now=101.0)
        self.assertEqual(r2.reason, "same_speaker_extend")
        self.assertAlmostEqual(r2.deadline, 103.0)

        r3 = sm.on_arrival(sender_id="u2", now=101.5, is_pure_sticker=True)
        self.assertEqual(r3.reason, "pure_sticker_no_extend")
        self.assertAlmostEqual(r3.deadline, 103.0)

        r4 = sm.on_arrival(sender_id="u2", now=101.6)
        self.assertEqual(r4.reason, "speaker_change_fast_close")
        self.assertAlmostEqual(r4.deadline, 102.4)

        r5 = sm.on_arrival(sender_id="u1", now=102.6)
        self.assertTrue(r5.deadline_locked)
        self.assertEqual(r5.reason, "expired_deadline_locked")
        self.assertEqual(r5.wait_seconds, 0.0)
        self.assertAlmostEqual(r5.deadline, 102.4)

        sm.close_batch()
        r6 = sm.on_arrival(sender_id="u3", now=110.0)
        self.assertEqual(r6.reason, "open_active")
        self.assertAlmostEqual(r6.wait_seconds, 4.5)

    async def test_live_group_debounce_wires_state_machine_end_to_end(self):
        clock = [100.0]
        debounce = GroupDebounce(clock=lambda: clock[0])
        settings = GroupDebounceSettings.from_preset("smart_natural")
        resolved = debounce.resolve_target_policy("g-live", settings)

        def _ev(sid: str, mid: str):
            return NS(
                message_obj=NS(message_id=mid, sender=NS(user_id=sid, nickname=sid)),
                created_at=clock[0],
            )

        # Quiet open -> 2.0s settle override via GroupDebounceStateMachine
        res1 = debounce.reserve_group(
            "g-live", "u1", _ev("u1", "m1"), "第一句",
            event_id="m1",
            policy=resolved.policy,
            high_intensity=resolved.high_intensity,
            settings=resolved.settings,
        )
        self.assertIsNotNone(res1)
        self.assertAlmostEqual(res1.pending.settle_override_seconds, 2.0)

        # Different speaker arrives at 101.0 -> fast-close clamps deadline to 101.8 (< 102.0!)
        clock[0] = 101.0
        res2 = debounce.reserve_group(
            "g-live", "u2", _ev("u2", "m2"), "我也说一句",
            event_id="m2",
            policy=resolved.policy,
            high_intensity=resolved.high_intensity,
            settings=resolved.settings,
        )
        self.assertIsNotNone(res2)
        self.assertLessEqual(res2.pending.settle_deadline, 101.81)

        # After deadline expires while batch still open (102.5 >= 101.8) -> expired lock (0.0s wait)
        clock[0] = 102.5
        ev3 = _ev("u1", "m3")
        res3 = debounce.reserve_group(
            "g-live", "u1", ev3, "补一句",
            event_id="m3",
            policy=resolved.policy,
            high_intensity=resolved.high_intensity,
            settings=resolved.settings,
        )
        self.assertIsNotNone(res3)
        self.assertEqual(res3.pending.settle_override_seconds, 0.0)
        self.assertTrue(res3.pending.expired_ready)

        # Finish batch and start a fresh batch 5s later (<= 30s) -> active open (4.5s)!
        await debounce.finish(res3, ev3)
        clock[0] = 107.5
        res4 = debounce.reserve_group(
            "g-live", "u3", _ev("u3", "m4"), "新话题",
            event_id="m4",
            policy=resolved.policy,
            high_intensity=resolved.high_intensity,
            settings=resolved.settings,
        )
        self.assertIsNotNone(res4)
        self.assertAlmostEqual(res4.pending.settle_override_seconds, 4.5)
        await debounce.finish(res4, res4.pending.owner)

        # Long silence (4900s > 30s) MUST recover back to quiet open (2.0s), NOT stay locked at 4.5s!
        clock[0] = 5000.0
        ev5 = _ev("u1", "m5")
        res5 = debounce.reserve_group(
            "g-live", "u1", ev5, "安静好久了",
            event_id="m5",
            policy=resolved.policy,
            high_intensity=resolved.high_intensity,
            settings=resolved.settings,
        )
        self.assertIsNotNone(res5)
        self.assertAlmostEqual(res5.pending.settle_override_seconds, 2.0)
        self.assertAlmostEqual(res5.pending.settle_deadline, 5002.0)

        # Same-speaker continuation at 5001.5 MUST advance deadline to 5003.5 (wait=2.0s)!
        clock[0] = 5001.5
        ev6 = _ev("u1", "m6")
        res6 = debounce.reserve_group(
            "g-live", "u1", ev6, "还有补充",
            event_id="m6",
            policy=resolved.policy,
            high_intensity=resolved.high_intensity,
            settings=resolved.settings,
        )
        self.assertIsNotNone(res6)
        self.assertAlmostEqual(res6.pending.settle_deadline, 5003.5)
        self.assertAlmostEqual(res6.pending.settle_override_seconds, 2.0)
        await debounce.finish(res6, ev6)

        # Non-burst speaker isolation: Speaker B opening a bucket must not destroy Speaker A's bare-image batch!
        clock[0] = 6000.0
        nb_settings = GroupDebounceSettings(preset="smart_natural", enabled=True, burst_enabled=False)
        nb_resolved = debounce.resolve_target_policy("g-iso", nb_settings)
        res_a = debounce.reserve_group(
            "g-iso", "uA", _ev("uA", "mA1"), "",
            event_id="mA1",
            policy=nb_resolved.policy,
            high_intensity=nb_resolved.high_intensity,
            attachments=(NS(name="img1"),),
            is_bare_image=True,
            settings=nb_resolved.settings,
        )
        self.assertIsNotNone(res_a)
        clock[0] = 6001.0
        res_b = debounce.reserve_group(
            "g-iso", "uB", _ev("uB", "mB1"), "路过说一句",
            event_id="mB1",
            policy=nb_resolved.policy,
            high_intensity=nb_resolved.high_intensity,
            settings=nb_resolved.settings,
        )
        self.assertIsNotNone(res_b)
        key_a = debounce._group_key("g-iso", "uA")
        self.assertIsNotNone(debounce._debounce_machines[key_a].active_batch)

        # Pure sticker follow-up MUST NOT extend open batch deadline!
        clock[0] = 7000.0
        ev_s1 = _ev("u1", "ms1")
        res_s1 = debounce.reserve_group(
            "g-stk", "u1", ev_s1, "等一下",
            event_id="ms1",
            policy=resolved.policy,
            high_intensity=resolved.high_intensity,
            settings=resolved.settings,
        )
        orig_dl = res_s1.pending.settle_deadline
        clock[0] = 7001.5
        res_s2 = debounce.reserve_group(
            "g-stk", "u1", _ev("u1", "ms2"), "",
            event_id="ms2",
            policy=resolved.policy,
            high_intensity=resolved.high_intensity,
            is_pure_sticker=True,
            settings=resolved.settings,
        )
        self.assertAlmostEqual(res_s2.pending.settle_deadline, orig_dl)

    def test_smart_natural_timing_policy_honors_expired_deadline_lock(self):
        policy = SmartNaturalGroupDebounceTimingPolicy()
        settings = GroupDebounceSettings(preset="smart_natural", enabled=True, burst_enabled=True, burst_merge_scope="group")
        plan = policy.plan_wait(
            settings,
            GroupDebounceTurnContext(
                is_active_group=True,
                is_followup=True,
                is_same_speaker_followup=True,
                is_deadline_expired=True,
                elapsed_seconds=3.5,
            ),
        )
        self.assertEqual(plan.wait_seconds, 0.0)
        self.assertFalse(plan.extend_batch)
        self.assertEqual(plan.reason, "expired_deadline_locked")

    def test_two_stage_three_bot_ring_rollback_and_runtime_peer_ids_forwarding(self):
        # 1. Domain: stage-1 observes different peer bot without extra_peer_ids,
        # stage-2 re-observes SAME event_id with extra_peer_ids -> restores botA and trips botB!
        breaker = PeerEchoLoopBreaker()
        peers = ("botA", "botB")
        # Round 1: botA -> self -> botB -> self
        breaker.observe_member_message("g3", "botA", now=10.0, addressed_bot=True, extra_peer_ids=(), event_id="e1")
        breaker.observe_member_message("g3", "botA", now=10.0, addressed_bot=True, extra_peer_ids=peers, event_id="e1")
        breaker.observe_bot_reply("g3", "botA", now=11.0)
        # botB arrives: stage 1 (without extra_peer_ids) wrongly treats botB as human and clears botA;
        # stage 2 (same event_id with extra_peer_ids) rolls back botA and counts botB round 1!
        breaker.observe_member_message("g3", "botB", now=12.0, addressed_bot=True, extra_peer_ids=(), event_id="e2")
        breaker.observe_member_message("g3", "botB", now=12.0, addressed_bot=True, extra_peer_ids=peers, event_id="e2")
        breaker.observe_bot_reply("g3", "botB", now=13.0)
        # Round 2: botA arrives after our reply to botB (botA round 1 -> deescalate),
        # then botB arrives again (botB round 2 -> backoff),
        # then botA arrives again (botA round 2 -> backoff, AND botB stays backed off)!
        breaker.observe_member_message("g3", "botA", now=14.0, addressed_bot=True, extra_peer_ids=(), event_id="e3")
        breaker.observe_member_message("g3", "botA", now=14.0, addressed_bot=True, extra_peer_ids=peers, event_id="e3")
        breaker.observe_bot_reply("g3", "botA", now=15.0)
        breaker.observe_member_message("g3", "botB", now=16.0, addressed_bot=True, extra_peer_ids=(), event_id="e4")
        breaker.observe_member_message("g3", "botB", now=16.0, addressed_bot=True, extra_peer_ids=peers, event_id="e4")
        d_b = breaker.evaluate("g3", "botB", now=16.0, extra_peer_ids=peers)
        self.assertEqual(d_b.action, "backoff")
        breaker.observe_bot_reply("g3", "botB", now=17.0)
        breaker.observe_member_message("g3", "botA", now=18.0, addressed_bot=True, extra_peer_ids=(), event_id="e5")
        breaker.observe_member_message("g3", "botA", now=18.0, addressed_bot=True, extra_peer_ids=peers, event_id="e5")
        d_a = breaker.evaluate("g3", "botA", now=18.0, extra_peer_ids=peers)
        d_b2 = breaker.evaluate("g3", "botB", now=18.0, extra_peer_ids=peers)
        self.assertEqual(d_a.action, "backoff")
        self.assertEqual(d_b2.action, "backoff")

        # 2. Host: observe_group_arrival forwards app.config["runtime"]["group_peer_bot_ids"]
        app = NS(config={"runtime": {"group_peer_bot_ids": ["botA", "botB"]}})
        ctx = _group_ctx(user_id="botA", group_id="g-rt")
        ev_extras: dict = {}

        def _make_ev(sid: str, mid: str, wake: bool = False):
            return NS(
                unified_msg_origin="qq:GroupMessage:g-rt",
                is_at_or_wake_command=wake,
                message_obj=NS(
                    message_id=mid,
                    raw_message={"message": [{"type": "at", "data": {"qq": "bot-self"}}]},
                    message=[],
                    sender=NS(user_id=sid, nickname=sid, is_bot=False),
                ),
                get_sender_id=lambda s=sid: s,
                get_sender_name=lambda s=sid: s,
                get_self_id=lambda: "bot-self",
                get_extra=ev_extras.get,
                set_extra=ev_extras.__setitem__,
            )

        from astrbot_host.core_reply_outbound import _group_scope_key

        gkey_rt = _group_scope_key(ctx)
        observe_group_arrival(_make_ev("botA", "m1"), ctx, "m1", received_at=BASE_AT, application=app)
        br = peer_echo_loop_breaker(app)
        br.observe_bot_reply(gkey_rt, "botA", now=BASE_AT.timestamp() + 1.0)
        observe_group_arrival(
            _make_ev("botB", "m2"),
            _group_ctx(user_id="botB", group_id="g-rt"),
            "m2",
            received_at=BASE_AT + timedelta(seconds=2),
            application=app,
        )
        br.observe_bot_reply(gkey_rt, "botB", now=BASE_AT.timestamp() + 3.0)
        observe_group_arrival(
            _make_ev("botA", "m3"),
            ctx,
            "m3",
            received_at=BASE_AT + timedelta(seconds=4),
            application=app,
        )
        br.observe_bot_reply(gkey_rt, "botA", now=BASE_AT.timestamp() + 5.0)
        observe_group_arrival(
            _make_ev("botB", "m4"),
            _group_ctx(user_id="botB", group_id="g-rt"),
            "m4",
            received_at=BASE_AT + timedelta(seconds=6),
            application=app,
        )
        self.assertEqual(
            br.evaluate(gkey_rt, "botB", now=BASE_AT.timestamp() + 6.0, extra_peer_ids=("botA", "botB")).action,
            "backoff",
        )

    def test_cross_target_mK_reply_to_human_does_not_inherit_trigger_bot_is_bot_flag(self):
        ctx = _group_ctx(user_id="trigger_bot", group_id="g-cross")
        extras: dict = {}
        ev = NS(
            unified_msg_origin="qq:GroupMessage:g-cross",
            message_obj=NS(
                message_id="msg-trigger-bot",
                sender=NS(user_id="trigger_bot", nickname="OtherBot", is_bot=True),
                message=[],
            ),
            get_sender_id=lambda: "trigger_bot",
            get_sender_name=lambda: "OtherBot",
            get_extra=extras.get,
            set_extra=extras.__setitem__,
        )
        prepared = {
            "channel": "group",
            "context": ctx,
            "event_id": "msg-trigger-bot",
            "outbound_settings": {
                "reply_quote_enabled": True,
                "reply_quote_group_enabled": True,
                "group_auto_quote_policy": "always",
                "reply_mention_enabled": True,
            },
            "message_alias_map": {"m1": "msg-alice-1"},
            "message_alias_meta": {
                "m1": {"speaker_id": "human_alice", "sender_name": "爱丽丝"},
            },
        }
        extras[CORE_REPLY_CONTEXT_EXTRA] = {"prepared": prepared, "application": NS()}
        out = prepare_core_reply_outbound_message(
            ev,
            prepared,
            MessageChain(chain=[Plain("[m1] 爱丽丝说得对！"), At(qq="human_alice")]),
        )
        replies = [c for c in out.chain if isinstance(c, Reply)]
        ats = [str(c.qq) for c in out.chain if isinstance(c, At)]
        self.assertEqual(len(replies), 1)
        self.assertEqual(str(replies[0].id), "msg-alice-1")
        self.assertIn("human_alice", ats)

        # Cross-target [m2] with reply_mention_speaker_enabled=True MUST @Bob (222), NEVER trigger Alice (111)!
        prepared_mention = {
            "channel": "group",
            "context": _group_ctx(user_id="111", group_id="g-cross2"),
            "event_id": "9001",
            "outbound_settings": {
                "reply_quote_enabled": True,
                "reply_quote_group_enabled": True,
                "group_auto_quote_policy": "always",
                "reply_mention_speaker_enabled": True,
            },
            "message_alias_map": {"m2": "9002", "m3": "9003"},
            "message_alias_meta": {
                "m2": {"speaker_id": "222", "sender_name": "Bob"},
                "m3": {"speaker_id": "333", "sender_name": "PeerBot"},
            },
            "peer_bot_ids": ("333",),
        }
        ev_alice = NS(
            unified_msg_origin="qq:GroupMessage:g-cross2",
            message_obj=NS(
                message_id="9001",
                sender=NS(user_id="111", nickname="Alice", is_bot=False),
                message=[],
            ),
            get_sender_id=lambda: "111",
            get_sender_name=lambda: "Alice",
            get_extra=lambda k, d=None: {CORE_REPLY_CONTEXT_EXTRA: {"prepared": prepared_mention, "application": NS()}}.get(k, d),
            set_extra=lambda k, v: None,
        )
        out_bob = prepare_core_reply_outbound_message(
            ev_alice,
            prepared_mention,
            MessageChain(chain=[Plain("[m2] 你的链接在这里")]),
        )
        bob_replies = [str(c.id) for c in out_bob.chain if isinstance(c, Reply)]
        bob_ats = [str(c.qq) for c in out_bob.chain if isinstance(c, At)]
        self.assertEqual(bob_replies, ["9002"])
        self.assertEqual(bob_ats, ["222"])
        self.assertNotIn("111", bob_ats)

        # Cross-target [m3] to a known peer bot suppresses Reply AND @PeerBot AND MUST NOT leave stray @Alice!
        out_pbot = prepare_core_reply_outbound_message(
            ev_alice,
            prepared_mention,
            MessageChain(chain=[Plain("[m3] 收到")]),
        )
        self.assertEqual([c for c in out_pbot.chain if isinstance(c, Reply)], [])
        self.assertEqual([c for c in out_pbot.chain if isinstance(c, At)], [])

    def test_two_stage_three_bot_rollback_matches_single_stage_after_long_silence(self):
        peers = ("botA", "botB")
        b_single = PeerEchoLoopBreaker()
        b_two = PeerEchoLoopBreaker()
        # Drive both breakers into round-2 backoff for botB by t=16
        for br, two_stage in ((b_single, False), (b_two, True)):
            for sid, ts, ev_id in (
                ("botA", 10.0, "e1"),
                ("botB", 12.0, "e2"),
                ("botA", 14.0, "e3"),
                ("botB", 16.0, "e4"),
            ):
                if two_stage:
                    br.observe_member_message("g-long", sid, now=ts, addressed_bot=True, extra_peer_ids=(), event_id=ev_id)
                br.observe_member_message("g-long", sid, now=ts, addressed_bot=True, extra_peer_ids=peers, event_id=ev_id)
                if ev_id != "e4":
                    br.observe_bot_reply("g-long", sid, now=ts + 1.0)
        # 17 minutes of silence (1000s > pause_reset=45s): botA -> self -> botB
        for br, two_stage in ((b_single, False), (b_two, True)):
            if two_stage:
                br.observe_member_message("g-long", "botA", now=1001.0, addressed_bot=True, extra_peer_ids=(), event_id="e5")
            br.observe_member_message("g-long", "botA", now=1001.0, addressed_bot=True, extra_peer_ids=peers, event_id="e5")
            br.observe_bot_reply("g-long", "botA", now=1002.0)
            if two_stage:
                br.observe_member_message("g-long", "botB", now=1003.0, addressed_bot=True, extra_peer_ids=(), event_id="e6")
            br.observe_member_message("g-long", "botB", now=1003.0, addressed_bot=True, extra_peer_ids=peers, event_id="e6")
        d1 = b_single.evaluate("g-long", "botB", now=1003.0, extra_peer_ids=peers)
        d2 = b_two.evaluate("g-long", "botB", now=1003.0, extra_peer_ids=peers)
        self.assertEqual(d1.action, "deescalate")
        self.assertEqual(d2, d1)

    def test_group_admission_native_wakeup_counts_unknown_peer_bot_alternation(self):
        runtime = NS(read_one=lambda *a, **kw: None, write_one=lambda *a, **kw: None)
        messages = NS(
            runtime=runtime,
            group_context=NS(authorize=lambda *a, **kw: None),
            tasks=NS(now=lambda: BASE_AT),
        )
        admission = GroupReplyAdmission(messages)
        ctx = _group_ctx(user_id="unknown_bot", group_id="g-wake")
        gkey = admission._echo_group_key(ctx)
        t0 = BASE_AT
        for idx in range(5):
            cur = t0 + timedelta(seconds=idx * 4)
            # Observe and candidate deduplicate cleanly via message_id when event_id is None
            admission.observe(
                ctx,
                text="嘿",
                speaker_id="unknown_bot",
                speaker_name="UnknownBot",
                received_at=cur,
                event_id=None,
                message_id=f"wk-{idx}",
                components={},
            )
            cand = admission.candidate(
                ctx,
                text="嘿",
                instruction="persona",
                at=cur,
                settings={},
                participation={},
                event_id=None,
                message_id=f"wk-{idx}",
                mentioned=False,
                quoted_bot=False,
                native_wakeup=True,
            )
            if idx < 4:
                self.assertTrue(bool(cand))
                admission.echo_breaker.observe_bot_reply(gkey, "unknown_bot", now=cur.timestamp() + 1.0)
            else:
                self.assertEqual(cand, "")

    def test_three_bot_ring_botB_backoff_still_trips_botA_and_long_silence_resets_evaluate(self):
        # 1. When botB is already in backoff (so self does NOT reply to botB), botB speaking
        #    between botA turns MUST NOT mask botA's alternating loop against self!
        peers = ("botA", "botB")
        for two_stage in (False, True):
            br = PeerEchoLoopBreaker()

            def _obs(sid: str, ts: float, ev_id: str) -> None:
                if two_stage:
                    br.observe_member_message("g-ring", sid, now=ts, addressed_bot=True, extra_peer_ids=(), event_id=ev_id)
                br.observe_member_message("g-ring", sid, now=ts, addressed_bot=True, extra_peer_ids=peers, event_id=ev_id)

            # Drive botB into backoff first
            _obs("botB", 10.0, "r1")
            br.observe_bot_reply("g-ring", "botB", now=11.0)
            _obs("botB", 12.0, "r2")
            br.observe_bot_reply("g-ring", "botB", now=13.0)
            _obs("botB", 14.0, "r3")
            self.assertEqual(br.evaluate("g-ring", "botB", now=14.0, extra_peer_ids=peers).action, "backoff")

            # Now botA <-> self alternates while backed-off botB interjects with NO reply from self
            _obs("botA", 16.0, "a1")
            br.observe_bot_reply("g-ring", "botA", now=17.0)
            _obs("botB", 18.0, "b-suppressed-1")  # self does NOT reply to botB
            _obs("botA", 19.0, "a2")
            d_a2 = br.evaluate("g-ring", "botA", now=19.0, extra_peer_ids=peers)
            self.assertGreaterEqual(d_a2.alternating_rounds, 1)
            br.observe_bot_reply("g-ring", "botA", now=20.0)
            _obs("botB", 21.0, "b-suppressed-2")  # self still does NOT reply to botB
            _obs("botA", 22.0, "a3")
            d_a3 = br.evaluate("g-ring", "botA", now=22.0, extra_peer_ids=peers)
            self.assertEqual(d_a3.action, "backoff")

        # 2. Long silence (2h > pause_reset=45s) cleanly resets evaluate() & should_suppress_quote_and_mention()
        br_h = PeerEchoLoopBreaker()
        t = 1000.0
        for i in range(4):
            br_h.observe_member_message("g-sil", "human1", now=t, addressed_bot=True, event_id=f"h-{i}")
            if i < 3:
                br_h.observe_bot_reply("g-sil", "human1", now=t + 1.0)
            t += 3.0
        self.assertEqual(br_h.evaluate("g-sil", "human1", now=t, addressed_bot=True).action, "deescalate")
        self.assertTrue(br_h.should_suppress_quote_and_mention("g-sil", "human1", now=t))
        later = t + 7200.0
        d_later = br_h.evaluate("g-sil", "human1", now=later, addressed_bot=True)
        self.assertEqual(d_later.action, "allow")
        self.assertEqual(d_later.alternating_rounds, 0)
        self.assertFalse(d_later.suppress_quote_and_mention)
        self.assertFalse(br_h.should_suppress_quote_and_mention("g-sil", "human1", now=later))

        # 3. Human first message & consecutive human messages MUST update last_human_ts
        #    and clear ALL stale peer-bot chains so a subsequent peer-bot turn does not trip backoff!
        br_mix1 = PeerEchoLoopBreaker(known_peer_bot_ids=("botA", "botB"))
        br_mix1.observe_member_message("g-m1", "human1", now=10.0, addressed_bot=True, event_id="m1")
        br_mix1.observe_bot_reply("g-m1", "human1", now=11.0)
        br_mix1.observe_member_message("g-m1", "human1", now=12.0, addressed_bot=True, event_id="m2")
        br_mix1.observe_member_message("g-m1", "botA", now=13.0, addressed_bot=True, event_id="m3")
        self.assertEqual(br_mix1.evaluate("g-m1", "botA", now=13.0).alternating_rounds, 0)

        br_mix2 = PeerEchoLoopBreaker(known_peer_bot_ids=("botA", "botB"))
        br_mix2.observe_member_message("g-m2", "botA", now=10.0, addressed_bot=True, event_id="x1")
        br_mix2.observe_bot_reply("g-m2", "botA", now=11.0)
        br_mix2.observe_member_message("g-m2", "botA", now=12.0, addressed_bot=True, event_id="x2")
        br_mix2.observe_member_message("g-m2", "botB", now=13.0, addressed_bot=True, event_id="x3")
        br_mix2.observe_member_message("g-m2", "human1", now=14.0, addressed_bot=True, event_id="x4")
        br_mix2.observe_bot_reply("g-m2", "human1", now=15.0)
        br_mix2.observe_member_message("g-m2", "human1", now=16.0, addressed_bot=True, event_id="x5")
        br_mix2.observe_member_message("g-m2", "botA", now=17.0, addressed_bot=True, event_id="x6")
        d_m2 = br_mix2.evaluate("g-m2", "botA", now=17.0)
        self.assertEqual(d_m2.alternating_rounds, 0)
        self.assertTrue(d_m2.allow_bypass)


if __name__ == "__main__":
    unittest.main()
