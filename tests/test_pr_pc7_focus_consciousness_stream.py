"""Tests for PR-PC7: Role-scoped rolling consciousness stream with strict L3 privacy wall."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS
import json
import pathlib
import tempfile
import unittest

from companion_v2.conversation.awareness_context import (
    ConversationAwarenessContext,
    FOCUS_STREAM_INSTRUCTION,
)
from companion_v2.execution.models import TaskContext, digest
from companion_v2.sources.models import SourceRecord
from companion_v2.sources.repositories import SourceRepository
from companion_v2.foundation.refs import (
    AudienceRef,
    ScopeKind,
    ScopeRef,
    SourceRef,
    VersionRef,
    SubjectKind,
    SubjectRef,
)
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding
from companion_v2.role_work.awareness.focus_stream import (
    FOCUS_STREAM_MAX_ENTRIES,
    FOCUS_STREAM_MAX_PROMPT_CHARS,
    FOCUS_STREAM_MAX_SUMMARY_CHARS,
    FocusStreamEntry,
    FocusStreamStore,
    project_focus_stream,
    prune_focus_entries,
    render_focus_stream_json,
)
from companion_v2.role_work.awareness.service import RoleAwareness
from companion_v2.storage.runtime import StorageRuntime


NOW = datetime(2026, 12, 12, 14, 0, 0, tzinfo=timezone.utc)


def _ctx(*, kind: ScopeKind, native_scope_id: str, user_id: str, role_id: str = "role-setsuna") -> TaskContext:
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


class FocusStreamDomainTests(unittest.TestCase):
    def test_ttl_30m_cap_8_entries_and_80_char_bounds(self):
        private_ctx = _ctx(kind=ScopeKind.PRIVATE, native_scope_id="user-1", user_id="10001")
        entries = []
        # 1 expired entry (35 minutes ago)
        entries.append(
            FocusStreamEntry.from_context(
                private_ctx,
                at=NOW - timedelta(minutes=35),
                summary="过期条目不应保留",
                visibility="public",
            )
        )
        # 10 fresh entries within 30m
        for idx in range(10):
            entries.append(
                FocusStreamEntry.from_context(
                    private_ctx,
                    at=NOW - timedelta(minutes=20 - idx),
                    summary=f"近期瞬间#{idx}：" + ("长" * 120),
                    active_mood="轻松愉快",
                    unresolved_hook="未完话头：" + ("续" * 120),
                    visibility="public",
                )
            )
        pruned = prune_focus_entries(entries, at=NOW)
        self.assertEqual(len(pruned), FOCUS_STREAM_MAX_ENTRIES)
        self.assertTrue(all("过期条目" not in item.summary for item in pruned))
        self.assertTrue(all(len(item.summary) <= FOCUS_STREAM_MAX_SUMMARY_CHARS for item in pruned))
        self.assertTrue(all(len(item.unresolved_hook) <= FOCUS_STREAM_MAX_SUMMARY_CHARS for item in pruned))
        # Keeps the 8 newest (#2..#9)
        self.assertTrue(pruned[0].summary.startswith("近期瞬间#2"))
        self.assertTrue(pruned[-1].summary.startswith("近期瞬间#9"))

    def test_s13_cross_window_continuity_and_strict_l3_privacy_wall(self):
        group_a = _ctx(kind=ScopeKind.GROUP, native_scope_id="group-A", user_id="10001")
        group_b = _ctx(kind=ScopeKind.GROUP, native_scope_id="group-B", user_id="20002")
        private_a = _ctx(kind=ScopeKind.PRIVATE, native_scope_id="user-1", user_id="10001")
        private_b = _ctx(kind=ScopeKind.PRIVATE, native_scope_id="user-2", user_id="20002")

        entries = [
            FocusStreamEntry.from_context(
                private_a,
                at=NOW - timedelta(minutes=8),
                summary="PRIVATE_SECRET_A_MEDICAL_NOTE",
                active_mood="关切",
                unresolved_hook="SECRET_HOOK_A_FOLLOWUP",
                visibility="private_pair",
            ),
            FocusStreamEntry.from_context(
                group_a,
                at=NOW - timedelta(minutes=5),
                summary="在群里聊新专辑曲目很开心",
                active_mood="兴致不错",
                unresolved_hook="等会发完整歌单",
                visibility="group_public",
            ),
            FocusStreamEntry.from_context(
                private_a,
                at=NOW - timedelta(minutes=2),
                summary="刚泡好一杯热红茶",
                active_mood="悠闲",
                visibility="public",
            ),
        ]

        # Private A may see only role state and their own private moment, never the group reply.
        json_pa = render_focus_stream_json(private_a, entries, at=NOW)
        self.assertTrue(json_pa)
        self.assertLessEqual(len(json_pa), FOCUS_STREAM_MAX_PROMPT_CHARS)
        self.assertNotIn("新专辑曲目", json_pa)
        self.assertNotIn("完整歌单", json_pa)
        self.assertIn("PRIVATE_SECRET_A", json_pa)
        self.assertNotIn("group-A", json_pa)  # internal group ID never exposed

        # 2. Public Group A: ZERO leak of private_pair! Keeps public & same-group group_public only.
        json_ga = render_focus_stream_json(group_a, entries, at=NOW)
        self.assertTrue(json_ga)
        self.assertLessEqual(len(json_ga), FOCUS_STREAM_MAX_PROMPT_CHARS)
        self.assertNotIn("PRIVATE_SECRET_A", json_ga)
        self.assertNotIn("SECRET_HOOK_A", json_ga)
        self.assertIn("热红茶", json_ga)
        self.assertIn("新专辑曲目", json_ga)

        # 3. Public Group B: ZERO leak of private_pair AND ZERO cross-group leak from Group A!
        json_gb = render_focus_stream_json(group_b, entries, at=NOW)
        self.assertTrue(json_gb)
        self.assertNotIn("PRIVATE_SECRET_A", json_gb)
        self.assertNotIn("SECRET_HOOK_A", json_gb)
        self.assertNotIn("新专辑曲目", json_gb)
        self.assertIn("热红茶", json_gb)

        # 4. Private Partner B: ZERO leak of Partner A's private_pair!
        json_pb = render_focus_stream_json(private_b, entries, at=NOW)
        self.assertTrue(json_pb)
        self.assertNotIn("PRIVATE_SECRET_A", json_pb)
        self.assertNotIn("SECRET_HOOK_A", json_pb)
        self.assertNotIn("新专辑曲目", json_pb)
        self.assertIn("热红茶", json_pb)

        # 5. Group target with ONLY private_pair entries projects None (empty)!
        only_private = [entries[0]]
        self.assertIsNone(project_focus_stream(group_a, only_private, at=NOW))
        self.assertEqual(render_focus_stream_json(group_a, only_private, at=NOW), "")


class FocusStreamPersistenceAndAwarenessTests(unittest.TestCase):
    def service(self, runtime):
        self.switches = {"person.acquaintance_enabled": True, "person.cross_window_awareness_enabled": True}
        self.recalled = set()
        settings = NS(read=lambda _: dict(self.switches))
        return RoleAwareness(
            runtime, acquaintance=NS(settings=settings),
            source_validator=SourceRepository(runtime),
            recalled=lambda scope, event, sender: event in self.recalled,
        )

    def test_store_roundtrip_role_awareness_and_context_contribution(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=pathlib.Path(tmp), installation_id="inst-1")
            try:
                awareness = self.service(runtime)
                ctx_service = ConversationAwarenessContext(awareness)
                group_a = _ctx(kind=ScopeKind.GROUP, native_scope_id="group-A", user_id="10001")
                private_a = _ctx(kind=ScopeKind.PRIVATE, native_scope_id="user-1", user_id="10001")

                for ctx, summary, age in ((private_a, "私聊悄悄话绝对保密", 6), (group_a, "刚和群友讨论完周末排练时间", 3)):
                    when = NOW - timedelta(minutes=age)
                    key = f"source-{age}"
                    ref = SourceRef(key, "conversation.native_assistant", ctx.scope, VersionRef(key, 1), when)
                    record = SourceRecord(ref, ctx.audience, digest(summary), summary)
                    awareness.source_validator.publish(record, observed_at=when).unwrap()
                    awareness.record_focus_moment(ctx, at=when, summary=summary, source=ref,
                                                  content_hash=record.content_hash, trigger_id=f"event-{age}")

                stored = FocusStreamStore(runtime).read_entries(private_a, at=NOW)
                self.assertEqual(len(stored), 2)

                # Group A contribution strictly strips private_pair!
                contrib_group = ctx_service.focus_stream_contribution(group_a, NOW)
                self.assertIsNotNone(contrib_group)
                self.assertLessEqual(len(contrib_group.payload), FOCUS_STREAM_MAX_PROMPT_CHARS)
                self.assertNotIn("悄悄话", contrib_group.payload)
                self.assertIn("周末排练", contrib_group.payload)

                # Private A gets only its own reply. Switches and source status are rechecked on read.
                contrib_priv = ctx_service.focus_stream_contribution(private_a, NOW)
                self.assertIsNotNone(contrib_priv)
                self.assertLessEqual(len(contrib_priv.payload), FOCUS_STREAM_MAX_PROMPT_CHARS)
                parsed = json.loads(contrib_priv.payload)
                self.assertIn("focus", parsed)
                self.assertGreaterEqual(len(parsed["focus"]), 1)
                self.assertIn("绝不把私密场合细节带入公开群聊", FOCUS_STREAM_INSTRUCTION)
                self.assertNotIn("<role_focus_stream", FOCUS_STREAM_INSTRUCTION)
                self.assertNotIn("排练", contrib_priv.payload)
                for switch in self.switches:
                    self.switches[switch] = False
                    self.assertIsNone(ctx_service.focus_stream_contribution(private_a, NOW, entries=stored))
                    self.switches[switch] = True
                self.recalled.add("event-6")
                self.assertIsNone(ctx_service.focus_stream_contribution(private_a, NOW))
                awareness.source_validator.revoke(ref, expected_governance_revision=1, observed_at=NOW).unwrap()
                self.assertIsNone(ctx_service.focus_stream_contribution(group_a, NOW))
                switched = replace(group_a, role_binding=replace(group_a.role_binding, revision=2))
                self.assertIsNone(ctx_service.focus_stream_contribution(switched, NOW))
            finally:
                runtime.close()

    def test_fix5_live_settled_turns_populate_focus_stream_with_l3_privacy_wall(self):
        from types import SimpleNamespace as NS
        from astrbot_host.core_reply_context import build_core_reply_prompt
        from astrbot_host.core_reply_observations import CoreReplyObservations
        from companion_v2.foundation.outcome import Outcome

        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=pathlib.Path(tmp), installation_id="inst-1")
            try:
                awareness = self.service(runtime)
                ctx_service = ConversationAwarenessContext(awareness)
                group_a = _ctx(kind=ScopeKind.GROUP, native_scope_id="group-A", user_id="10001")
                group_b = _ctx(kind=ScopeKind.GROUP, native_scope_id="group-B", user_id="20002")
                private_a = _ctx(kind=ScopeKind.PRIVATE, native_scope_id="user-1", user_id="10001")

                tasks = NS(
                    now=lambda: NOW,
                    check_context_access=lambda *a, **kw: Outcome.success(True),
                )
                messages = NS(
                    runtime=runtime,
                    tasks=tasks,
                    cross_window=awareness,
                    cross_window_context=ctx_service,
                    trailing_meta_active=False,
                )

                # Create a synchronous-submit CoreReplyObservations wrapper mimicking live host turn settlement.
                clock = [NOW - timedelta(minutes=6)]
                app = NS(
                    runtime=runtime,
                    tasks=tasks,
                    messages=messages,
                    state_maintenance=None,
                )
                session = NS(
                    runtime=runtime,
                    application=app,
                    now=lambda: clock[0],
                    authorize=lambda _ctx: None,
                )
                obs_host = CoreReplyObservations(session)
                # Run submitted work synchronously for deterministic E2E assertion.
                obs_host._schedule = lambda fn, **kw: (fn(), None)[1]

                # 1. Live settled PRIVATE reply writes visibility="private_pair" via record_focus_moment!
                priv_prepared = {
                    "context": private_a,
                    "turn_id": "turn-priv-1",
                    "event_id": "ev-priv-1",
                    "text": "医生让我下周复查",
                    "laya_turn_bundle": NS(user_affect="worried"),
                    "trailing_meta_enabled": False,
                }
                obs_host.output(
                    priv_prepared,
                    "PRIVATE_CLINIC_SECRET_CHECKUP 下周我陪你一起去复查，记得按时吃药呀？",
                    state="send_returned",
                )

                # 2. Live settled GROUP reply writes visibility="group_public" via record_focus_moment!
                clock[0] = NOW - timedelta(minutes=2)
                grp_prepared = {
                    "context": group_a,
                    "turn_id": "turn-grp-1",
                    "event_id": "ev-grp-1",
                    "text": "周末排练几号开始",
                    "laya_turn_bundle": NS(user_affect="excited"),
                    "trailing_meta_enabled": False,
                }
                obs_host.output(
                    grp_prepared,
                    "周末下午两点琴房排练，我带新编的谱子过去！",
                    state="send_returned",
                )

                # Verify SQLite focus stream genuinely populated with exact visibilities!
                entries = FocusStreamStore(runtime).read_entries(private_a, at=NOW)
                self.assertEqual(len(entries), 2)
                by_vis = {e.visibility: e for e in entries}
                self.assertIn("private_pair", by_vis)
                self.assertIn("group_public", by_vis)
                self.assertEqual(by_vis["private_pair"].active_mood, "")
                self.assertIn("复查", by_vis["private_pair"].unresolved_hook)

                # 3. A private turn sees neither the group reply nor the user affect as role state.
                priv_contrib = ctx_service.focus_stream_contribution(private_a, NOW)
                self.assertIsNotNone(priv_contrib)
                self.assertLessEqual(len(priv_contrib.payload), FOCUS_STREAM_MAX_PROMPT_CHARS)
                self.assertNotIn("琴房排练", priv_contrib.payload)
                self.assertIn("PRIVATE_CLINIC_SECRET", priv_contrib.payload)
                self.assertNotIn("group-A", priv_contrib.payload)

                # 4. Public Group A enforces strict L3 privacy wall: 0% leak of private_pair secret!
                grp_a_contrib = ctx_service.focus_stream_contribution(group_a, NOW)
                self.assertIsNotNone(grp_a_contrib)
                self.assertNotIn("PRIVATE_CLINIC_SECRET", grp_a_contrib.payload)
                self.assertIn("琴房排练", grp_a_contrib.payload)

                # 5. Public Group B sees NEITHER private_pair NOR Group A's group_public!
                grp_b_contrib = ctx_service.focus_stream_contribution(group_b, NOW)
                self.assertIsNone(grp_b_contrib)

                # Check the actual dynamic prompt, including a stale prefetch.
                def render(ctx):
                    prompt = build_core_reply_prompt(app, ctx, NS(text="你好", at=NOW), at=NOW,
                                                     focus_stream_entries=entries)
                    return prompt.instruction

                self.assertIn("PRIVATE_CLINIC_SECRET", render(private_a))
                self.assertNotIn("琴房排练", render(private_a))
                self.assertNotIn("PRIVATE_CLINIC_SECRET", render(group_a))
                self.switches["person.cross_window_awareness_enabled"] = False
                self.assertNotIn("PRIVATE_CLINIC_SECRET", render(private_a))
                self.switches["person.cross_window_awareness_enabled"] = True
                from companion_v2.conversation.reset import ConversationWindow, reset_window

                reset_window(runtime, ConversationWindow.from_scope(private_a.scope), reset_id="reset-1", at=NOW)
                self.assertNotIn("PRIVATE_CLINIC_SECRET", render(private_a))
            finally:
                runtime.close()


if __name__ == "__main__":
    unittest.main()
