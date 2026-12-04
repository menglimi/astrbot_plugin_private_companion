"""Regression tests for v7.4.0 hotfixes and Issue #1002 (interrupt_open)."""

from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace as NS
import tempfile
import unittest

from astrbot.core.agent.message import Message

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_media_prompt import finalize_core_reply_media_prompt
from companion_v2.conversation.native_turns import NativeConversationTurns, latest_input
from companion_v2.conversation.voice_reply import VoiceReplyPolicy
from companion_v2.execution.models import TaskContext, stamp
from companion_v2.foundation.refs import (
    AudienceRef,
    ScopeKind,
    ScopeRef,
    SubjectKind,
    SubjectRef,
)
from companion_v2.identity_policy.models import (
    AuthenticatedHostPrincipal,
    ResolvedIdentity,
    RoleBinding,
)
from companion_v2.host.tick_offload import stage_state_maintenance
from companion_v2.role_work.combined_intervention import apply_combined_calendar_changes
from companion_v2.role_work.state.maintenance import StateMaintenance
from companion_v2.storage.runtime import StorageRuntime
from tests.test_core_reply_voice import FakeEvent


def _make_context(role_id="role-a", user_id="user-1", session_id="sess-1"):
    installation_id = "install-1"
    scope = ScopeRef(
        installation_id,
        "onebot",
        ScopeKind.PRIVATE,
        user_id,
        "bot-1",
        "acc-1",
        f"conv-{user_id}",
        session_id,
    )
    subject = SubjectRef(installation_id, SubjectKind.HUMAN, user_id)
    return TaskContext(
        ResolvedIdentity(
            AuthenticatedHostPrincipal(installation_id, "host-1", "onebot", "native-acc", "bot-1", "acc-1"),
            subject,
            "binding-1",
            2,
            7,
        ),
        RoleBinding(scope, SubjectRef(installation_id, SubjectKind.BOT, role_id), 1),
        AudienceRef(scope, (subject,)),
    )


class CombinedInterventionInterruptibilityTests(unittest.TestCase):
    def test_create_action_forwards_interruptibility_to_planning_meta(self):
        calls = []

        class FakeCalendar:
            def command(self, context, **kwargs):
                calls.append(kwargs)

        app = NS(calendar=FakeCalendar())
        job = {"slot": "morning", "sources": ("src-1",)}
        items = [
            {"action": "create", "data": {"title": "Rehearsal"}, "interruptibility": "low"},
            {"action": "create", "data": {"title": "Coffee"}},
        ]
        apply_combined_calendar_changes(app, "ctx", job, items, task_id="task-1")
        self.assertEqual(len(calls), 2)
        self.assertEqual(
            calls[0]["planning"],
            {"mode": "intervention", "slot": "morning", "interruptibility": "low"},
        )
        self.assertEqual(
            calls[1]["planning"],
            {"mode": "intervention", "slot": "morning"},
        )


class StateMaintenancePendingGuardTests(unittest.TestCase):
    def _dummy_sm(self, *, pending):
        sm = StateMaintenance.__new__(StateMaintenance)
        sm.closed = False
        sm.workers = {}
        sm.pending = pending
        sm.worker_schedules = {}
        sm._pending_reaped = []
        sm._scan_after = None
        sm.runtime = NS(
            installation_id="install-test",
            read_all=lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("should not scan schedules")),
        )
        sm.patrol = lambda: None
        return sm

    def test_advance_skips_when_pending_active(self):
        sm = self._dummy_sm(pending={"ctx-1": object()})
        # Should return early before calling runtime.read_all
        sm.advance()

    def test_stage_state_maintenance_skips_when_pending_active(self):
        sm = self._dummy_sm(pending={"ctx-1": object()})
        staged = stage_state_maintenance(sm)
        self.assertIsNotNone(staged)
        result = staged.scan()
        self.assertEqual(result, (None, False))


class JapaneseMediaPromptExampleTests(unittest.TestCase):
    def test_japanese_translation_voice_and_reaction_example_restored_stably(self):
        from astrbot_host.core_reply_reaction_delivery import inject_core_reaction_instruction

        policy = VoiceReplyPolicy(
            generation_mode="model_tag",
            language="ja",
            foreign_text_mode="translation",
        )
        event = FakeEvent()
        event.set_extra(
            CORE_REPLY_CONTEXT_EXTRA,
            {
                "prepared": {
                    "event_ref": "priv-1",
                    "context": NS(),
                    "configured_voice_reply_policy": policy,
                    "voice_reply_policy": policy,
                },
            },
        )
        # Reaction disabled: system prompt stays clean without <pc_reaction_expression>
        semantic_off = NS(reaction_capable=lambda _ctx: True, reaction_available=lambda _ctx, _t: False)
        req_off = NS(system_prompt="人设")
        inject_core_reaction_instruction(event, req_off, semantic_off, "turn-off")
        note_off = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)["_turn_notes"]["reactions"]
        self.assertNotIn("<pc_reaction_expression>", note_off)
        run_off = NS(messages=[Message(role="system", content=req_off.system_prompt)])
        finalize_core_reply_media_prompt(event, run_off)
        sys_off = run_off.messages[0].content
        self.assertNotIn("<pc_reaction_expression>", sys_off)

        # Reaction enabled: combined Japanese <pc_tts> + <pc_reaction_expression> example rides per-turn note,
        # while the system prompt stays byte-identical (zero KV-cache invalidation).
        semantic_on = NS(reaction_capable=lambda _ctx: True, reaction_available=lambda _ctx, _t: True)
        req_on = NS(system_prompt="人设")
        inject_core_reaction_instruction(event, req_on, semantic_on, "turn-on")
        note_on = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)["_turn_notes"]["reactions"]
        self.assertIn("<pc_tts>おやすみ。ゆっくり休んでね。</pc_tts>", note_on)
        self.assertIn("<pc_reaction_expression>", note_on)
        run_on = NS(messages=[Message(role="system", content=req_on.system_prompt)])
        finalize_core_reply_media_prompt(event, run_on)
        self.assertEqual(run_on.messages[0].content, sys_off)


class NativeTurnsInterruptOpenTests(unittest.TestCase):
    def test_interrupt_open_marks_sent_turns_completed_and_unsent_failed(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp) / "v2", installation_id="install-1")
            try:
                turns = NativeConversationTurns(runtime)
                ctx = _make_context()
                t0 = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
                t1 = datetime(2026, 12, 1, 10, 1, tzinfo=timezone.utc)
                t2 = datetime(2026, 12, 1, 10, 2, tzinfo=timezone.utc)
                t3 = datetime(2026, 12, 1, 10, 5, tzinfo=timezone.utc)

                # Turn 1: running AND already sent a message before crash/restart
                turns.admit(
                    ctx,
                    NS(at=t0, instruction="role prompt"),
                    "turn-sent",
                    NS(source_id="obs-sent"),
                )
                turns.mark(
                    {"context": ctx, "turn_id": "turn-sent", "instruction": "role prompt", "native_input": NS(at=t0)},
                    "running",
                    at=t0,
                )
                turns.sent("turn-sent", t1, observation_id="send-obs-1")

                # Turn 2: running with NO sent message
                turns.admit(
                    ctx,
                    NS(at=t2, instruction="role prompt"),
                    "turn-unsent",
                    NS(source_id="obs-unsent"),
                )
                turns.mark(
                    {"context": ctx, "turn_id": "turn-unsent", "instruction": "role prompt", "native_input": NS(at=t2)},
                    "running",
                    at=t2,
                )

                # Turn 3: prepared with NO sent message
                turns.admit(
                    ctx,
                    NS(at=t2, instruction="role prompt"),
                    "turn-prepared",
                    NS(source_id="obs-prep"),
                )

                closed_count = turns.interrupt_open(at=t3)
                self.assertEqual(closed_count, 3)

                row_sent = runtime.read_one(
                    "SELECT generation_state, phase_at, last_sent_at FROM conversation_native_turns WHERE turn_id = ?",
                    ("turn-sent",),
                )
                self.assertEqual(row_sent["generation_state"], "completed")
                self.assertEqual(row_sent["phase_at"], stamp(t3))
                self.assertEqual(row_sent["last_sent_at"], stamp(t1))

                row_unsent = runtime.read_one(
                    "SELECT generation_state, phase_at, last_sent_at FROM conversation_native_turns WHERE turn_id = ?",
                    ("turn-unsent",),
                )
                self.assertEqual(row_unsent["generation_state"], "failed")
                self.assertEqual(row_unsent["phase_at"], stamp(t3))
                self.assertIsNone(row_unsent["last_sent_at"])

                row_prep = runtime.read_one(
                    "SELECT generation_state FROM conversation_native_turns WHERE turn_id = ?",
                    ("turn-prepared",),
                )
                self.assertEqual(row_prep["generation_state"], "failed")

                # Sent turn remains anchored for latest_input()
                anchored = latest_input(runtime, ctx.key)
                self.assertIsNotNone(anchored)
                self.assertEqual(anchored["turn_id"], "turn-sent")

                # Idempotent second call closes 0 rows
                self.assertEqual(turns.interrupt_open(at=t3), 0)
            finally:
                runtime.close()


if __name__ == "__main__":
    unittest.main()
