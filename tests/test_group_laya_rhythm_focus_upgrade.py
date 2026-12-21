"""Regression tests for PR-1: Laya 18-message group context, native group history
TaskError resilience, silent_view + wait_recheck wiring, FocusStream cross-speaker
same-group sharing, [mN] cross-speaker quoting, and 3-person group profile cards."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
import pathlib
import tempfile
from types import SimpleNamespace
import unittest

from astrbot.core.message.components import Plain, Reply
from astrbot.core.message.message_event_result import MessageChain

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_decision import _recent_group_bot_messages
from astrbot_host.core_reply_outbound import (
    prepare_core_reply_outbound_message,
    resolve_multitarget_route,
)
from astrbot_host.group_debounce import GroupRhythmRuntime
from astrbot_host.group_roster import render_active_group_people_cards
from companion_v2.adapters.astrbot.native import NativeConversationInput
from companion_v2.conversation.awareness_context import ConversationAwarenessContext
from companion_v2.conversation.group_admission import GroupReplyAdmission
from companion_v2.conversation.group_view_rhythm import ViewDecision
from companion_v2.conversation.native_history import group_body, group_rows
from companion_v2.decision.prompt import build_state, render_model_state
from companion_v2.decision.turn_intent_bundle import render_turn_intent_state
from companion_v2.execution.models import TaskContext, TaskError, digest, encode, stamp
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import (
    AudienceRef,
    ScopeKind,
    ScopeRef,
    SourceRef,
    SubjectKind,
    SubjectRef,
    VersionRef,
)
from companion_v2.identity_policy.models import (
    AuthenticatedHostPrincipal,
    ResolvedIdentity,
    RoleBinding,
)
from companion_v2.role_work.awareness.focus_stream import (
    FocusStreamEntry,
    render_focus_stream_json,
)
from companion_v2.role_work.awareness.service import RoleAwareness
from companion_v2.sources.models import SourceRecord
from companion_v2.sources.repositories import SourceRepository
from companion_v2.storage.runtime import StorageRuntime


NOW = datetime(2026, 12, 20, 14, 0, 0, tzinfo=timezone.utc)


def _ctx(*, kind: ScopeKind, native_scope_id: str, user_id: str, role_id: str = "role-kazusa") -> TaskContext:
    scope = ScopeRef(
        "inst-1",
        "onebot",
        kind,
        native_scope_id,
        "bot-1",
        "acc-1",
        f"conv-{native_scope_id}",
        f"sess-{native_scope_id}",
    )
    principal = AuthenticatedHostPrincipal("inst-1", "host", "onebot", user_id, "bot-1", "acc-1")
    subject = SubjectRef("inst-1", SubjectKind.HUMAN, f"human-{user_id}")
    actor = ResolvedIdentity(principal, subject, f"bind-{user_id}", 1, 1)
    binding = RoleBinding(scope, SubjectRef("inst-1", SubjectKind.BOT, role_id), 1)
    return TaskContext(actor, binding, AudienceRef(scope, (subject,)))


class _StubEvent:
    def __init__(self, umo="onebot:GroupMessage:g100"):
        self.unified_msg_origin = umo
        self._extras = {}

    def get_extra(self, key, default=None):
        return self._extras.get(key, default)

    def set_extra(self, key, value):
        self._extras[key] = value


class LayaExpandedGroupContextTests(unittest.TestCase):
    def test_laya_keeps_18_messages_with_real_nicknames_and_bot_turns(self):
        msgs = [
            {
                "speaker_id": f"u{idx}",
                "display_name": f"群友{idx}",
                "text": f"讨论第 {idx} 句",
                "received_at": (NOW - timedelta(minutes=20 - idx)).isoformat(),
            }
            for idx in range(18)
        ]
        bot_msgs = [
            {
                "text": f"我刚刚回应第 {idx} 句",
                "returned_at": (NOW - timedelta(minutes=15 - idx * 2)).isoformat(),
            }
            for idx in range(5)
        ]
        facts = {
            "scope_kind": "group",
            "user_text": "那今天晚上还练琴吗",
            "speaker_id": "u17",
            "speaker_display_name": "群友17",
            "recent_group_messages": msgs,
            "recent_group_bot_messages": bot_msgs,
        }
        bundle_doc = json.loads(render_turn_intent_state(facts, {"turn_posture": {}}))
        self.assertEqual(len(bundle_doc["facts"]["recent_group_messages"]), 18)
        self.assertEqual(bundle_doc["facts"]["recent_group_messages"][0]["display_name"], "群友0")
        self.assertEqual(len(bundle_doc["facts"]["recent_group_bot_messages"]), 5)

        rendered = json.loads(render_model_state(build_state(facts)))["facts"]
        past = rendered["past_group_context"]
        self.assertEqual(len(past), 18)
        speakers = [item["speaker"] for item in past]
        self.assertIn("群友17(当前发言者)", speakers)
        self.assertIn("群友16", speakers)
        self.assertIn("机器人", speakers)
        self.assertNotIn("其他群成员", speakers)


class RhythmWaitAndSilentViewWiringTests(unittest.IsolatedAsyncioTestCase):
    async def test_wait_due_calls_check_wait_due_when_talk_value_positive(self):
        clock = [NOW]
        runtime = SimpleNamespace(read_one=lambda *a, **kw: None, read_all=lambda *a, **kw: ())
        messages = SimpleNamespace(
            runtime=runtime,
            group_context=SimpleNamespace(authorize=lambda *a, **kw: None),
            tasks=SimpleNamespace(now=lambda: clock[0]),
        )
        admission = GroupReplyAdmission(messages)
        ctx = _ctx(kind=ScopeKind.GROUP, native_scope_id="g500", user_id="10001")
        seen = []

        async def on_wake(c, dec, *, reason, event=None, prepared=None, watch=None):
            seen.append((reason, dec.admit, dec.reason))

        rhythm_rt = GroupRhythmRuntime(admission, now=lambda: clock[0], on_wake=on_wake)
        try:
            rhythm_rt.schedule_wait(
                ctx,
                now_ts=clock[0].timestamp(),
                wait_seconds=3.0,
                talk_value=1.0,
                prepared={"event_id": "ev-wait-positive"},
            )
            clock[0] += timedelta(seconds=4)
            await asyncio.sleep(3.08)
            self.assertEqual(seen, [("wait_recheck", True, "wait_recheck")])
        finally:
            await rhythm_rt.close()

    def test_silent_view_wake_pulse_consumed_once_in_candidate(self):
        runtime = SimpleNamespace(read_one=lambda *a, **kw: None, read_all=lambda *a, **kw: ())
        messages = SimpleNamespace(
            runtime=runtime,
            group_context=SimpleNamespace(authorize=lambda *a, **kw: None),
            tasks=SimpleNamespace(now=lambda: NOW),
        )
        admission = GroupReplyAdmission(messages)
        ctx = _ctx(kind=ScopeKind.GROUP, native_scope_id="g501", user_id="10001")
        self.assertTrue(admission.note_rhythm_wake(ctx, reason="silent_view", at=NOW))
        part = {
            "enable_group_repeat_follow": False,
            "enable_group_interjection": False,
            "enable_group_behavior_imitation": False,
        }
        first = admission.candidate(
            ctx,
            text="大家还在吗",
            instruction="persona",
            at=NOW + timedelta(seconds=5),
            settings={"group_talk_value": 0.15},
            participation=part,
            event_id="ev-s-1",
            conservative_without_laya=False,
        )
        self.assertEqual(first, "silent_view")
        # Consumed on first use so it never loops.
        self.assertIsNone(admission.peek_rhythm_wake(ctx, at=NOW + timedelta(seconds=6)))


class FocusStreamSameGroupSharingTests(unittest.TestCase):
    def test_same_group_cross_speaker_focus_shared_with_strict_l3_privacy_wall(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=pathlib.Path(tmp), installation_id="inst-1")
            try:
                switches = {"person.acquaintance_enabled": True, "person.cross_window_awareness_enabled": True}
                recalled = set()
                awareness = RoleAwareness(
                    runtime,
                    acquaintance=NS(settings=NS(read=lambda _: dict(switches))),
                    source_validator=SourceRepository(runtime),
                    recalled=lambda scope, event, sender: (event, sender) in recalled,
                )
                ctx_svc = ConversationAwarenessContext(awareness)

                ga_user1 = _ctx(kind=ScopeKind.GROUP, native_scope_id="group-A", user_id="10001")
                ga_user2 = _ctx(kind=ScopeKind.GROUP, native_scope_id="group-A", user_id="20002")
                gb_user2 = _ctx(kind=ScopeKind.GROUP, native_scope_id="group-B", user_id="20002")
                priv_user1 = _ctx(kind=ScopeKind.PRIVATE, native_scope_id="user-1", user_id="10001")

                # Record private secret + group_public moment by user1 in group-A
                for ctx, summary, trig, age in (
                    (priv_user1, "私密体检报告绝不外泄", "ev-priv", 5),
                    (ga_user1, "刚才和春希聊到周末合奏曲目", "ev-grp1", 2),
                ):
                    when = NOW - timedelta(minutes=age)
                    ref = SourceRef(f"src-{trig}", "conversation.native_assistant", ctx.scope, VersionRef(f"src-{trig}", 1), when)
                    record = SourceRecord(ref, ctx.audience, digest(summary), summary)
                    awareness.source_validator.publish(record, observed_at=when).unwrap()
                    awareness.record_focus_moment(
                        ctx,
                        at=when,
                        summary=summary,
                        source=ref,
                        content_hash=record.content_hash,
                        trigger_id=trig,
                    )

                # A label alone cannot widen the source audience.
                self.assertIsNone(ctx_svc.focus_stream_contribution(ga_user2, NOW))
                from companion_v2.conversation.native_observations import NativeConversationObservations
                tasks = NS(now=lambda: NOW, check_context_access=lambda *a, **kw: Outcome.success(True))
                messages = NS(runtime=runtime, tasks=tasks, cross_window=awareness)
                NativeConversationObservations(messages).capture_output(
                    ga_user1, turn_id="turn-1", event_id="ev-grp1", text="周末合奏曲目要不要一起选？",
                    at=NOW - timedelta(minutes=1), state="send_returned",
                )

                contrib_ga2 = ctx_svc.focus_stream_contribution(ga_user2, NOW)
                self.assertIsNotNone(contrib_ga2)
                self.assertIn("周末合奏曲目", contrib_ga2.payload)
                self.assertNotIn("体检报告", contrib_ga2.payload)

                # Group B MUST NEVER see group-A's focus moment or private secret!
                self.assertIsNone(ctx_svc.focus_stream_contribution(gb_user2, NOW))

                # Recalling user1's original trigger removes it for user2 as well!
                recalled.add(("ev-grp1", "10001"))
                self.assertIsNone(ctx_svc.focus_stream_contribution(ga_user2, NOW))
            finally:
                runtime.close()


class CrossSpeakerAliasAndPeopleCardsTests(unittest.TestCase):
    def test_cross_speaker_mn_alias_in_route_and_leading_prefix(self):
        alias_map = {"m1": "9001", "m2": "9002"}
        alias_meta = {
            "m1": {"speaker_id": "u_alice", "distance_from_latest": 5},
            "m2": {"speaker_id": "u_bob", "distance_from_latest": 2},
        }
        bundle = {
            "slots": [{"slot": "s1", "sender_id": "u_charlie", "quote_msg_id": "9009"}],
            "slot_map": {"s1": {"slot": "s1", "sender_id": "u_charlie", "quote_msg_id": "9009"}},
            "message_alias_map": alias_map,
            "message_alias_meta": alias_meta,
        }
        # Cross-speaker [m1] not in triggering slots still resolves via immutable whitelist
        routed = resolve_multitarget_route(bundle, {"quote": "[m1]"})
        self.assertTrue(routed["valid"])
        self.assertEqual(routed["quote_msg_id"], "9001")
        self.assertEqual(routed["sender_id"], "u_alice")

        # Forged alias still fails cleanly
        self.assertFalse(resolve_multitarget_route(bundle, {"quote": "m99"})["valid"])

        # Leading [m1] in group reply strips prefix cleanly and attaches Reply(id="9001")
        ev = _StubEvent()
        ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"outbound_first_text_segment": 0})
        captured = NativeConversationInput(
            "9009",
            SimpleNamespace(native_account_id="u_charlie"),
            None, None, "persona", None, None, "",
        )
        prepared = {
            "channel": "group",
            "event_id": "9009",
            "native_input": captured,
            "outbound_settings": {"group_auto_quote_policy": "never"},
            "message_alias_map": alias_map,
            "message_alias_meta": alias_meta,
        }
        out = prepare_core_reply_outbound_message(
            ev, prepared, MessageChain(chain=[Plain("[m1] 那个主意听起来不错")]),
        )
        replies = [c for c in out.chain if isinstance(c, Reply)]
        plains = [c.text for c in out.chain if isinstance(c, Plain)]
        self.assertEqual([r.id for r in replies], ["9001"])
        self.assertEqual("".join(plains), "那个主意听起来不错")

        # Explicit leading [m1] MUST beat default triggering-speaker plan.quote even when reply_quote_enabled=True!
        prepared_with_quote = {
            "channel": "group",
            "event_id": "9009",
            "native_input": captured,
            "outbound_settings": {
                "reply_quote_enabled": True,
                "reply_quote_group_enabled": True,
                "reply_quote_policy": "classic",
                "group_auto_quote_policy": "always",
            },
            "message_alias_map": alias_map,
            "message_alias_meta": alias_meta,
        }
        out_override = prepare_core_reply_outbound_message(
            ev, prepared_with_quote, MessageChain(chain=[Plain("[m1] 顺着你刚才说的补充一句")]),
        )
        replies_override = [c for c in out_override.chain if isinstance(c, Reply)]
        self.assertEqual([r.id for r in replies_override], ["9001"])
        self.assertEqual("".join(c.text for c in out_override.chain if isinstance(c, Plain)), "顺着你刚才说的补充一句")

        # Recalled inline [m2] MUST NOT attach Reply(id="9002"), while stripping raw protocol tag cleanly
        recalled_meta = {
            "m1": {"speaker_id": "u_alice", "distance_from_latest": 5},
            "m2": {"speaker_id": "u_bob", "distance_from_latest": 2, "recalled": True},
        }
        prepared_recalled = {
            "channel": "group",
            "event_id": "9009",
            "native_input": captured,
            "outbound_settings": {"group_auto_quote_policy": "never"},
            "message_alias_map": alias_map,
            "message_alias_meta": recalled_meta,
        }
        out_recalled = prepare_core_reply_outbound_message(
            ev, prepared_recalled, MessageChain(chain=[Plain("[m2] 刚才那句我也看到了")]),
        )
        self.assertEqual([c for c in out_recalled.chain if isinstance(c, Reply)], [])
        self.assertEqual("".join(c.text for c in out_recalled.chain if isinstance(c, Plain)), "刚才那句我也看到了")

        # Bare "[m2]" bubble (no body text left after stripping) MUST NOT produce empty Plain("") + Reply
        out_bare = prepare_core_reply_outbound_message(
            ev, prepared, MessageChain(chain=[Plain("[m2]   ")]),
        )
        self.assertEqual([c for c in out_bare.chain if isinstance(c, Reply)], [])
        self.assertEqual("".join(c.text for c in out_bare.chain if isinstance(c, Plain)).strip(), "[m2]")

    def test_active_group_people_cards_caps_at_3_and_deduplicates_primary_for_mc(self):
        clues = {
            "10001": {"admin_nickname": "春希", "group_active_days": 20, "group_msg_count": 120},
            "10002": {"group_card": "雪菜", "group_active_days": 15, "group_msg_count": 80, "known_names": ["小雪"]},
            "10003": {"platform_nickname": "冬马", "group_active_days": 10, "group_msg_count": 40},
            "10004": {"platform_nickname": "武也", "group_active_days": 5, "group_msg_count": 10},
        }
        full = render_active_group_people_cards(
            ["10001", "10002", "10003", "10004"],
            clues=clues,
            roles_by_uid={"10001": "当前发言", "10002": "被引用", "10003": "被@"},
            max_people=3,
        )
        self.assertIn("春希", full)
        self.assertIn("雪菜", full)
        self.assertIn("冬马", full)
        self.assertNotIn("武也", full)

        # Dual-install mode skipping primary speaker keeps referenced/mentioned targets only
        dual = render_active_group_people_cards(
            ["10001", "10002", "10003"],
            clues=clues,
            roles_by_uid={"10001": "当前发言", "10002": "被引用", "10003": "被@"},
            skip_uids={"10001"},
            max_people=3,
        )
        self.assertNotIn("春希", dual)
        self.assertIn("雪菜", dual)
        self.assertIn("冬马", dual)


class NativeGroupHistoryResilienceTests(unittest.TestCase):
    def test_recent_group_bot_messages_survives_single_bad_row(self):
        ctx = _ctx(kind=ScopeKind.GROUP, native_scope_id="g700", user_id="10001")
        rows_data = [
            {"observation_id": "obs-2", "event_id": "ev-2", "kind": "assistant"},
            {"observation_id": "obs-bad", "event_id": "ev-bad", "kind": "assistant"},
            {"observation_id": "obs-1", "event_id": "ev-1", "kind": "assistant"},
        ]
        import companion_v2.conversation.native_history as nh

        orig_group_rows = nh.group_rows
        orig_group_body = nh.group_body
        try:
            nh.group_rows = lambda *a, **kw: rows_data

            def fake_group_body(_messages, row, _context, _at):
                if row["observation_id"] == "obs-bad":
                    raise TaskError("native_history_changed", "clock skew")
                return {"role": "assistant", "text": f"reply-{row['observation_id']}", "delivered_at": stamp(NOW)}

            nh.group_body = fake_group_body
            app = SimpleNamespace(
                messages=SimpleNamespace(
                    runtime=object(),
                    tasks=SimpleNamespace(authorize_context=lambda *a, **kw: Outcome.success(True)),
                )
            )
            got = _recent_group_bot_messages(app, ctx, "ev-cur", NOW)
            self.assertEqual([item["text"] for item in got], ["reply-obs-1", "reply-obs-2"])
        finally:
            nh.group_rows = orig_group_rows
            nh.group_body = orig_group_body


# Convenience alias used in FocusStream test
NS = SimpleNamespace


if __name__ == "__main__":
    unittest.main()
