"""Tests for PR-PC2: group view rhythm (talk_value^2, debt, silent-view, wait),
unified [HH:MM][mN][nickname] transcript, and distance-weighted probabilistic quoting."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest

from astrbot.core.message.components import Plain, Reply
from astrbot.core.message.message_event_result import MessageChain

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_outbound import (
    GROUP_INBOUND_MONOTONIC_EXTRA,
    GROUP_INBOUND_SEQ_EXTRA,
    group_scroll_distance_tracker,
    prepare_core_reply_outbound_message,
    resolve_multitarget_route,
)
from companion_v2.adapters.astrbot.native import NativeConversationInput
from companion_v2.conversation.group_admission import GroupReplyAdmission
from companion_v2.conversation.group_view_rhythm import (
    GROUP_TALK_VALUE_PRESETS,
    GroupRhythmLedger,
    GroupWaitWatchScheduler,
    build_unified_group_transcript,
    distance_quote_multiplier,
    predict_next_silence_seconds,
    probabilistic_quote_probability,
    regular_turn_budget,
    resolve_short_message_alias,
    resolve_talk_value,
    view_probability,
)
from companion_v2.conversation.outbound_plan import REPLY_QUOTE_POLICIES, resolve_reply_quote_policy
from companion_v2.foundation.refs import ScopeKind, ScopeRef, SubjectKind, SubjectRef


NOW = datetime(2026, 12, 12, 14, 25, tzinfo=timezone.utc)


def _group_context(group_id: str = "g100", member_id: str = "u201"):
    scope = ScopeRef("inst", "onebot", ScopeKind.GROUP, group_id, "bot1", "100", group_id, member_id)
    role = SubjectRef("inst", SubjectKind.BOT, "role1")
    return SimpleNamespace(
        key=f"ctx:{group_id}:{member_id}",
        scope=scope,
        role_binding=SimpleNamespace(role=role, revision=1),
        actor=SimpleNamespace(principal=SimpleNamespace(native_account_id=member_id)),
    )


class _StubEvent:
    def __init__(self, umo="onebot:GroupMessage:g100"):
        self.unified_msg_origin = umo
        self._extras = {}

    def get_extra(self, key, default=None):
        return self._extras.get(key, default)

    def set_extra(self, key, value):
        self._extras[key] = value


class GroupViewRhythmPureDomainTests(unittest.IsolatedAsyncioTestCase):
    def test_talk_value_presets_quadratic_view_probability_and_budget(self):
        self.assertEqual(resolve_talk_value("off"), 0.0)
        self.assertEqual(resolve_talk_value("quiet"), 0.15)
        self.assertEqual(resolve_talk_value("normal"), 0.35)
        self.assertEqual(resolve_talk_value("active"), 0.60)
        self.assertEqual(GROUP_TALK_VALUE_PRESETS["active"], 0.60)

        self.assertAlmostEqual(view_probability(0.6), 0.36, places=5)
        self.assertAlmostEqual(view_probability(0.5), 0.25, places=5)
        self.assertAlmostEqual(view_probability(0.15), 0.0225, places=5)
        self.assertEqual(regular_turn_budget(0.0), 0)
        self.assertEqual(regular_turn_budget(0.49), 8)
        self.assertEqual(regular_turn_budget(0.50), 8)
        self.assertEqual(regular_turn_budget(0.60), 10)
        self.assertEqual(regular_turn_budget(1.0), 16)

    def test_s01_natural_view_distribution_tracks_talk_value_squared(self):
        ledger = GroupRhythmLedger()
        hits = 0
        trials = 1000
        for idx in range(trials):
            dec = ledger.evaluate_natural_view("g1", talk_value=0.6, event_id=f"ev-{idx}")
            if dec.admit:
                hits += 1
        rate = hits / trials
        self.assertGreater(rate, 0.30)
        self.assertLess(rate, 0.42)

    def test_s02_overbudget_debt_repayment_and_forced_mention_preserves_debt(self):
        ledger = GroupRhythmLedger()
        # talk_value=0.1 -> budget = ceil(1.6) = 2
        self.assertEqual(regular_turn_budget(0.1), 2)
        ledger.record_bot_turn("g1", talk_value=0.1)
        ledger.record_bot_turn("g1", talk_value=0.1)
        self.assertEqual(ledger.state_snapshot("g1")["debt"], 0)
        # Exceeding budget accrues debt
        ledger.record_bot_turn("g1", talk_value=0.1)
        ledger.record_bot_turn("g1", talk_value=0.1)
        self.assertEqual(ledger.state_snapshot("g1")["debt"], 2)

        # Forced @Bot ALWAYS admits AND preserves debt == 2
        forced_dec = ledger.evaluate_natural_view("g1", talk_value=0.1, event_id="mention-1", forced=True)
        self.assertTrue(forced_dec.admit)
        self.assertEqual(forced_dec.reason, "forced")
        self.assertEqual(forced_dec.debt_remaining, 2)
        ledger.record_bot_turn("g1", talk_value=0.1, forced=True)
        self.assertEqual(ledger.state_snapshot("g1")["debt"], 2)

        # Missed draw does NOT repay debt; drawn hit consumes 1 debt and skips
        repaid = 0
        for idx in range(50):
            dec = ledger.evaluate_natural_view("g1", talk_value=1.0, event_id=f"repay-{idx}")
            if dec.debt_consumed:
                self.assertFalse(dec.admit)
                self.assertEqual(dec.reason, "debt_repaid")
                repaid += 1
            elif dec.admit:
                break
        self.assertEqual(repaid, 2)
        self.assertEqual(ledger.state_snapshot("g1")["debt"], 0)

    def test_s03_silent_view_prediction_fires_once_without_loop_and_blocks_under_debt(self):
        ledger = GroupRhythmLedger()
        # 4 rapid external messages spaced 10s apart -> predicted = clamp(10 * 1.5, 15, 300) = 15s
        for idx in range(4):
            ledger.observe_external_message("g1", timestamp=1000.0 + idx * 10.0)
        predicted = predict_next_silence_seconds([10.0, 10.0, 10.0])
        self.assertEqual(predicted, 15.0)
        self.assertEqual(ledger.predicted_silence_seconds("g1"), 15.0)

        # Before predicted silence window -> does not fire
        early = ledger.check_silent_view("g1", now_ts=1035.0, talk_value=1.0)
        self.assertFalse(early.admit)
        self.assertEqual(early.reason, "not_silent_yet")

        # After predicted silence (last_external_at=1030, +20s = 1050) -> triggers once
        first = ledger.check_silent_view("g1", now_ts=1050.0, talk_value=1.0)
        self.assertTrue(first.admit)
        self.assertEqual(first.reason, "silent_view")

        # Repeated poll during same silence -> blocked (zero spam loop!)
        second = ledger.check_silent_view("g1", now_ts=1080.0, talk_value=1.0)
        self.assertFalse(second.admit)
        self.assertEqual(second.reason, "already_checked")

        # Debt blocks silent_view even after new chatter + quiet
        ledger.observe_external_message("g1", timestamp=1100.0)
        for _ in range(4):
            ledger.record_bot_turn("g1", talk_value=0.1)
        self.assertGreater(ledger.state_snapshot("g1")["debt"], 0)
        blocked = ledger.check_silent_view("g1", now_ts=1200.0, talk_value=1.0)
        self.assertFalse(blocked.admit)
        self.assertEqual(blocked.reason, "debt_blocked")
        ledger.observe_external_message("g1", timestamp=5000.0)
        fresh = ledger.state_snapshot("g1")
        self.assertEqual((fresh["active_turns"], fresh["debt"], fresh["interval_count"]), (0, 0, 0))

    async def test_wait_watch_scheduler_early_cancel_and_exhaustion(self):
        ledger = GroupRhythmLedger()
        sched = GroupWaitWatchScheduler(ledger)
        fired = []

        async def on_due(gkey, watch):
            fired.append((gkey, watch.consecutive_waits))

        try:
            # Schedule wait, then cancel early on new message
            w1 = sched.schedule("g1", now_ts=100.0, wait_seconds=3.0, on_due=on_due)
            self.assertTrue(w1.active)
            self.assertEqual(w1.consecutive_waits, 1)
            sched.on_new_message("g1", timestamp=101.0)
            self.assertEqual(ledger.state_snapshot("g1")["consecutive_waits"], 0)
            await asyncio.sleep(0.02)
            self.assertEqual(fired, [])

            # Consecutive wait cap prevents infinite waiting
            for step in range(3):
                ws = ledger.register_wait("g2", now_ts=200.0 + step * 15.0, wait_seconds=12.0, max_consecutive_waits=3)
                self.assertTrue(ws.active)
            exhausted = ledger.register_wait("g2", now_ts=260.0, wait_seconds=12.0, max_consecutive_waits=3)
            self.assertFalse(exhausted.active)
            self.assertTrue(exhausted.exhausted)
        finally:
            await sched.close()


class GroupAdmissionNaturalViewTests(unittest.TestCase):
    def _make_admission(self):
        runtime = SimpleNamespace(
            read_one=lambda *a, **kw: None,
            read_all=lambda *a, **kw: (),
        )
        messages = SimpleNamespace(
            runtime=runtime,
            group_context=SimpleNamespace(authorize=lambda *a, **kw: None),
            tasks=SimpleNamespace(now=lambda: NOW),
        )
        return GroupReplyAdmission(messages)

    def test_candidate_admits_natural_view_with_laya_and_protects_without_laya(self):
        admission = self._make_admission()
        ctx = _group_context()
        participation = {
            "enable_group_repeat_follow": False,
            "enable_group_interjection": False,
            "enable_group_behavior_imitation": False,
        }
        # No @, no question, no keywords -> talk_value=1.0 admits natural_view when Laya pre-gate active
        reason = admission.candidate(
            ctx,
            text="今天晚风挺舒服的",
            instruction="persona",
            at=NOW,
            settings={"group_talk_value": 1.0},
            participation=participation,
            event_id="ev-natural-1",
            conservative_without_laya=False,
        )
        self.assertEqual(reason, "natural_view")

        # Without Laya pre-gate (conservative_without_laya=True), natural_view stays safely off by default
        reason_no_laya = admission.candidate(
            ctx,
            text="今天晚风挺舒服的",
            instruction="persona",
            at=NOW,
            settings={"group_talk_value": 1.0},
            participation=participation,
            event_id="ev-natural-2",
            conservative_without_laya=True,
        )
        self.assertEqual(reason_no_laya, "")


class UnifiedTranscriptAndProbabilisticQuotingTests(unittest.TestCase):
    def test_s04_unified_transcript_short_aliases_and_probabilistic_quoting(self):
        member_items = [
            {
                "speaker_id": "100001",
                "text": "今晚排练几点开始",
                "received_at": (NOW - timedelta(minutes=6)).isoformat(),
                "event_id": "9000000000000000001",
            },
            {
                "speaker_id": "100002",
                "text": "我带了新谱子",
                "received_at": (NOW - timedelta(minutes=5)).isoformat(),
                "event_id": "9000000000000000002",
            },
        ]
        for idx in range(6):
            member_items.append({
                "speaker_id": f"1000{idx + 3}",
                "text": f"插楼闲聊 {idx}",
                "received_at": (NOW - timedelta(minutes=4) + timedelta(seconds=idx * 20)).isoformat(),
                "event_id": f"900000000000000001{idx}",
            })
        bot_turns = [
            {
                "text": "我马上就到琴房",
                "returned_at": (NOW - timedelta(minutes=4, seconds=30)).isoformat(),
                "platform_ids": ["8888888"],
            }
        ]
        transcript = build_unified_group_transcript(
            member_items,
            bot_turns=bot_turns,
            display_names={"100001": "春希", "100002": "雪菜"},
            timezone_name="Asia/Shanghai",
        )
        # Unified lines carry [HH:MM][mN][nickname] and interleaved [我], zero bare [speaker_id=...]
        self.assertTrue(any("[m1][春希(*0001)] 今晚排练几点开始" in line for line in transcript.lines))
        self.assertTrue(any("[m2][雪菜(*0002)] 我带了新谱子" in line for line in transcript.lines))
        self.assertTrue(any("][我] 我马上就到琴房" in line for line in transcript.lines))
        self.assertFalse(any("[speaker_id=" in line for line in transcript.lines))

        # Immutable alias whitelist maps m2 accurately and rejects fabricated aliases
        self.assertEqual(resolve_short_message_alias("m2", transcript.alias_to_message_id), "9000000000000000002")
        self.assertEqual(resolve_short_message_alias("[m2]", transcript.alias_to_message_id), "9000000000000000002")
        self.assertEqual(resolve_short_message_alias("m999", transcript.alias_to_message_id), "")
        self.assertEqual(resolve_short_message_alias("9000000000000000002", transcript.alias_to_message_id), "")

        # Distance multiplier & probabilistic quoting contrast: adjacent restrained vs 6-floor scroll high
        self.assertEqual(distance_quote_multiplier(0), 0.5)
        self.assertEqual(distance_quote_multiplier(2), 1.0)
        self.assertEqual(distance_quote_multiplier(4), 1.1)
        self.assertEqual(distance_quote_multiplier(6), 1.5)
        p_near = probabilistic_quote_probability(reply_chars=18, prev_was_self=False, elapsed_seconds=1.5, target_distance=0)
        p_far = probabilistic_quote_probability(reply_chars=18, prev_was_self=False, elapsed_seconds=15.0, target_distance=6)
        self.assertLess(p_near, 0.20)
        self.assertGreater(p_far, 0.80)

        # Outbound integration: replying to [m2] scrolled 6+ floors back attaches Reply(id=9000000000000000002)
        tracker = group_scroll_distance_tracker()
        tracker.clear()
        ev = _StubEvent()
        ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"outbound_first_text_segment": 0})
        ev.set_extra(GROUP_INBOUND_SEQ_EXTRA, tracker.observe_message(ev.unified_msg_origin))
        ev.set_extra(GROUP_INBOUND_MONOTONIC_EXTRA, 100.0)
        captured = NativeConversationInput(
            "9000000000000000015",
            SimpleNamespace(native_account_id="10008"),
            None, None, "trigger", None, None, "",
        )
        far_quotes = 0
        near_quotes = 0
        for trial in range(100):
            prepared_far = {
                "channel": "group",
                "event_id": "9000000000000000015",
                "native_input": captured,
                "outbound_settings": {"group_auto_quote_policy": "probabilistic"},
                "message_alias_map": dict(transcript.alias_to_message_id),
                "message_alias_meta": dict(transcript.alias_to_meta),
                "quote_alias": "m2",
                "elapsed_seconds": 15.0,
                "quote_seed_key": f"far-{trial}",
            }
            out_far = prepare_core_reply_outbound_message(ev, prepared_far, MessageChain(chain=[Plain("那份谱子待会给我看看")]))
            if any(isinstance(c, Reply) and c.id == "9000000000000000002" for c in out_far.chain):
                far_quotes += 1

            prepared_near = {
                "channel": "group",
                "event_id": "9000000000000000015",
                "native_input": captured,
                "outbound_settings": {"group_auto_quote_policy": "probabilistic"},
                "elapsed_seconds": 1.0,
                "scrolled_count": 0,
                "quote_seed_key": f"near-{trial}",
            }
            out_near = prepare_core_reply_outbound_message(ev, prepared_near, MessageChain(chain=[Plain("好的马上")]))
            if any(isinstance(c, Reply) for c in out_near.chain):
                near_quotes += 1

        self.assertGreater(far_quotes, 70)
        self.assertLess(near_quotes, 25)
        self.assertIn("probabilistic", REPLY_QUOTE_POLICIES)
        self.assertIsNotNone(resolve_reply_quote_policy("probabilistic"))

        # Multi-target route also resolves whitelisted mN alias safely
        bundle = {
            "slots": [{"slot": "s1", "sender_id": "100002", "quote_msg_id": "9000000000000000002", "display_name": "雪菜"}],
            "slot_map": {"s1": {"slot": "s1", "sender_id": "100002", "quote_msg_id": "9000000000000000002", "display_name": "雪菜"}},
            "message_alias_map": dict(transcript.alias_to_message_id),
        }
        routed = resolve_multitarget_route(bundle, {"quote": "m2"})
        self.assertTrue(routed["valid"])
        self.assertEqual(routed["quote_msg_id"], "9000000000000000002")
        forged = resolve_multitarget_route(bundle, {"quote": "m999"})
        self.assertFalse(forged["valid"])


class LiveHostWiringFix1Fix2Tests(unittest.IsolatedAsyncioTestCase):
    """End-to-end live-host wiring tests for FIX-1 (rhythm/wait/silent_view/schema) and FIX-2 (alias_map/[我])."""

    def test_fix1_schema_and_reply_settings_expose_group_talk_value_and_auto_quote_policy(self):
        import json
        import pathlib
        from companion_v2.conversation.reply_settings import (
            GROUP,
            GROUP_RHYTHM_DEFAULTS,
            configuration_fields,
            group_rhythm_settings,
        )
        from companion_v2.conversation.segmentation import SegmentationPolicy

        schema_path = pathlib.Path(__file__).resolve().parents[1] / "_conf_schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        runtime_items = schema["runtime"]["items"]
        self.assertIn("group_talk_value", runtime_items)
        self.assertEqual(runtime_items["group_talk_value"]["default"], 0.0)
        self.assertIn("group_auto_quote_policy", runtime_items)
        self.assertEqual(runtime_items["group_auto_quote_policy"]["default"], "auto")
        self.assertIn("probabilistic", runtime_items["group_auto_quote_policy"]["options"])

        # reply_settings defaults keep #39 least-surprise values and validate presets cleanly.
        self.assertEqual(GROUP_RHYTHM_DEFAULTS["group_talk_value"], 0.0)
        self.assertEqual(GROUP_RHYTHM_DEFAULTS["group_auto_quote_policy"], "auto")
        self.assertAlmostEqual(group_rhythm_settings({"group_talk_value": "normal"})["group_talk_value"], 0.35)
        self.assertAlmostEqual(group_rhythm_settings({"group_talk_value": "active"})["group_talk_value"], 0.60)
        self.assertEqual(
            group_rhythm_settings({"group_auto_quote_policy": "probabilistic"})["group_auto_quote_policy"],
            "probabilistic",
        )
        fields = {item.field_id: item for item in configuration_fields(SegmentationPolicy(), False, 0.0)}
        self.assertIn(GROUP + ".group_talk_value", fields)
        self.assertEqual(fields[GROUP + ".group_talk_value"].default, 0.0)
        self.assertIn(GROUP + ".group_auto_quote_policy", fields)
        self.assertEqual(fields[GROUP + ".group_auto_quote_policy"].default, "auto")

    async def test_fix1_live_bot_turn_debt_and_fix2_bot_transcript_rendering(self):
        import pathlib
        import tempfile
        from astrbot_host.core_reply_tracking import (
            mark_core_reply_inflight,
            prepare_core_reply_tracking,
        )
        from companion_v2.conversation.native_participation import native_participation_turn
        from companion_v2.conversation.participation import GroupParticipation
        from companion_v2.storage.runtime import StorageRuntime
        from companion_v2.execution.models import TaskContext
        from companion_v2.foundation.refs import AudienceRef
        from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding

        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=pathlib.Path(tmp), installation_id="inst")
            try:
                scope = ScopeRef("inst", "onebot", ScopeKind.GROUP, "g200", "bot1", "100", "g200", "u201")
                principal = AuthenticatedHostPrincipal("inst", "host", "onebot", "u201", "bot1", "100")
                subject = SubjectRef("inst", SubjectKind.HUMAN, "human-u201")
                actor = ResolvedIdentity(principal, subject, "bind-u201", 1, 1)
                binding = RoleBinding(scope, SubjectRef("inst", SubjectKind.BOT, "role1"), 1)
                ctx = TaskContext(actor, binding, AudienceRef(scope, (subject,)))

                messages = SimpleNamespace(
                    runtime=runtime,
                    group_context=SimpleNamespace(authorize=lambda *a, **kw: None),
                    tasks=SimpleNamespace(now=lambda: NOW),
                    timezone_name="Asia/Shanghai",
                )
                admission = GroupReplyAdmission(messages)
                admission.observe(ctx, text="今晚练什么曲子", speaker_id="u201", received_at=NOW - timedelta(minutes=2), event_id="msg-1")

                # Deliver 3 autonomous replies under talk_value=0.1 (budget=2) via live tracking wrapper.
                for idx in range(3):
                    ev = _StubEvent("onebot:GroupMessage:g200")
                    ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"delivery_guard_active": True})
                    ev.get_result = lambda: SimpleNamespace(
                        result_content_type=SimpleNamespace(name="LLM_RESULT"),
                        is_llm_result=lambda: True,
                    )
                    sent_payloads = []

                    async def _orig_send(msg, _store=sent_payloads):
                        _store.append(msg)
                        return {"message_id": f"bot-msg-{idx}"}

                    ev.send = _orig_send
                    prepared = {
                        "context": ctx,
                        "event_id": f"ev-auto-{idx}",
                        "instruction": "persona",
                        "group_talk_value": 0.1,
                    }
                    prepare_core_reply_tracking(
                        ev,
                        prepared,
                        admission=admission,
                        now=lambda _i=idx: NOW - timedelta(seconds=60 - _i * 10),
                        reason="natural_view",
                        mentioned=False,
                    )
                    mark_core_reply_inflight(ev)
                    await ev.send(MessageChain(chain=[Plain(f"我准备弹第 {idx + 1} 首")]))

                # Over-budget autonomous turns accrued real rhythm debt in live ledger!
                rkey = admission._rhythm_key(ctx)
                snap = admission.rhythm.state_snapshot(rkey)
                self.assertEqual(snap["active_turns"], 3)
                self.assertEqual(snap["debt"], 1)

                # Forced @Bot mention preserves existing debt untouched!
                ev_m = _StubEvent("onebot:GroupMessage:g200")
                ev_m.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"delivery_guard_active": True})
                ev_m.get_result = lambda: SimpleNamespace(
                    result_content_type=SimpleNamespace(name="LLM_RESULT"),
                    is_llm_result=lambda: True,
                )

                async def _orig_send_m(msg):
                    return {"message_id": "bot-msg-mention"}

                ev_m.send = _orig_send_m
                prepare_core_reply_tracking(
                    ev_m,
                    {"context": ctx, "event_id": "ev-mention-1", "instruction": "persona", "group_talk_value": 0.1},
                    admission=admission,
                    now=lambda: NOW - timedelta(seconds=5),
                    reason="mention",
                    mentioned=True,
                )
                mark_core_reply_inflight(ev_m)
                await ev_m.send(MessageChain(chain=[Plain("在的，马上来")]))
                self.assertEqual(admission.rhythm.state_snapshot(rkey)["debt"], 1)

                # FIX-2: recent_bot_messages returns real sent text and renders [我] in unified transcript!
                bot_msgs = admission.recent_bot_messages(ctx, "persona", at=NOW)
                self.assertGreaterEqual(len(bot_msgs), 1)
                self.assertTrue(any("在的，马上来" in m.get("text", "") for m in bot_msgs))

                participation = SimpleNamespace(
                    runtime=runtime,
                    admission=admission,
                    records=SimpleNamespace(read=lambda *a, **kw: None, write=lambda *a, **kw: None, recent=lambda *a, **kw: ()),
                    messages=messages,
                    _interjection_policy=lambda vals, s: GroupParticipation._interjection_policy(
                        vals, s
                    ),
                    behavior=SimpleNamespace(
                        instruction=lambda *a, **kw: "",
                        prompt_data=lambda *a, **kw: {},
                    ),
                )
                native_in = NativeConversationInput(
                    "ev-next",
                    principal,
                    None,
                    None,
                    "persona",
                    NOW,
                    None,
                    "太好了",
                )
                turn = native_participation_turn(
                    participation,
                    ctx,
                    native_in,
                    {},
                    display_names={"u201": "春希"},
                    bot_messages=bot_msgs,
                    timezone_name="Asia/Shanghai",
                )
                self.assertTrue(any("[我]" in line and "在的，马上来" in line for line in turn["compact_facts"]["group_transcript"]))
                self.assertIn("m1", turn["message_alias_map"])
            finally:
                runtime.close()

    async def test_fix1_laya_wait_schedules_real_watch_timer_and_silent_view_fires_once(self):
        from astrbot_host.core_reply_decision import prepare_core_reply_decision
        from astrbot_host.group_debounce import GroupRhythmRuntime

        clock = [NOW]
        runtime = SimpleNamespace(read_one=lambda *a, **kw: None, read_all=lambda *a, **kw: ())
        messages = SimpleNamespace(
            runtime=runtime,
            group_context=SimpleNamespace(authorize=lambda *a, **kw: None),
            tasks=SimpleNamespace(now=lambda: clock[0]),
        )
        admission = GroupReplyAdmission(messages)
        wakes = []

        async def on_wake(ctx, decision, *, reason, event=None, prepared=None, watch=None):
            wakes.append((reason, decision.admit, decision.reason))

        rhythm_rt = GroupRhythmRuntime(admission, now=lambda: clock[0], on_wake=on_wake)
        ctx = _group_context("g300", "u301")
        ev = _StubEvent("onebot:GroupMessage:g300")
        ev.message_str = "等一下我补充一句"

        try:
            # 1. Live prepare_core_reply_decision with Laya action=='wait' schedules a real watch timer!
            class _WaitLayaService:
                async def decide(self, facts):
                    return {
                        "status": "ok",
                        "decision": {"action": "wait"},
                        "enabled_fields": {"action": True},
                    }

            app = SimpleNamespace(
                laya_decision_resolver=lambda _ctx: _WaitLayaService(),
                group_rhythm_runtime=rhythm_rt,
            )
            prepared = {
                "channel": "group",
                "context": ctx,
                "event_id": "ev-wait-1",
                "turn_id": "turn-wait-1",
                "event_ref": "ref-wait-1",
                "text": "等一下我补充一句",
                "group_talk_value": 0.6,
                "group_rhythm_runtime": rhythm_rt,
                "native_input": SimpleNamespace(at=NOW, text="等一下我补充一句", images=()),
                "group_trigger": {"mentioned": False, "has_image": False},
                "group_admission": {
                    "reason": "natural_view",
                    "mentioned": False,
                    "semantic_review": {
                        "status": "ok",
                        "decision": {"action": "wait"},
                        "enabled_fields": {"action": True},
                    },
                },
            }
            dec = await prepare_core_reply_decision(ev, prepared, application=app, now=lambda: clock[0])
            self.assertTrue(dec["suppress_reply"])
            self.assertTrue(dec["wait_scheduled"])
            self.assertTrue(dec["wait_watch"]["active"])
            self.assertTrue(rhythm_rt.has_pending_wait(ctx))

            # Preemption on incoming external message cancels active wait immediately!
            rhythm_rt.preempt_on_message(ctx, timestamp=(NOW + timedelta(seconds=1)).timestamp())
            self.assertFalse(rhythm_rt.has_pending_wait(ctx))

            # Wait expiry is a single local check even at 0% passive participation.
            rhythm_rt.schedule_wait(ctx, now_ts=clock[0].timestamp(), wait_seconds=3, talk_value=0.0,
                                    event=ev, prepared=prepared)
            clock[0] += timedelta(seconds=4)
            await asyncio.sleep(3.05)
            self.assertEqual(wakes, [("wait_recheck", False, "wait_expired")])
            self.assertFalse(rhythm_rt.has_pending_wait(ctx))
            self.assertIsNone(admission.rhythm.state_snapshot(admission._rhythm_key(ctx))["wait_until"])

            # 2. Live silent_view scheduling fires once after predicted silence interval!
            # Seed external intervals strictly after the previous preemption timestamp.
            base = NOW + timedelta(seconds=10)
            for i in range(4):
                admission.observe(
                    ctx,
                    text=f"消息{i}",
                    speaker_id="u301",
                    received_at=base + timedelta(seconds=i * 0.02),
                    event_id=f"s-msg-{i}",
                )
            clock[0] = base + timedelta(seconds=0.20)
            predicted = rhythm_rt.schedule_silent_view(
                ctx,
                talk_value=1.0,
                event=ev,
                min_seconds=0.02,
                max_seconds=0.05,
            )
            self.assertIsNotNone(predicted)
            self.assertTrue(rhythm_rt.has_pending_silent(ctx))
            await asyncio.sleep(0.08)
            self.assertFalse(rhythm_rt.has_pending_silent(ctx))
            self.assertTrue(any(item[0] == "silent_view" and item[1] is True for item in wakes), wakes)
        finally:
            await rhythm_rt.close()


if __name__ == "__main__":
    unittest.main()
