"""Comprehensive tests for FK-safe execution task pruning, cooldowns, kill-switch, and recovery."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import timedelta
import json
from time import monotonic
import unittest
from unittest.mock import patch

from companion_v2.conversation.native_observations import NativeConversationObservations
from companion_v2.execution.models import (
    Lane, SupervisorLimits, TaskRegistration, TaskSpec, digest, encode, stamp,
)
from companion_v2.execution.retention import (
    DEFAULT_RETENTION_DAYS,
    prune_terminal_tasks_in_transaction,
)
from companion_v2.execution.waiting import BackgroundTaskQueue
from companion_v2.host.tick_offload import stage_state_maintenance
from companion_v2.proactive.contact_models import ContactIntent
from companion_v2.proactive.models import EvidenceSnapshot, Opportunity, Thought, ThoughtKind
from companion_v2.proactive.persona_judge import KIND as JUDGE_KIND
from companion_v2.proactive.service import (
    PRE_COMPOSE_SKIP_COOLDOWN_MINUTES,
    persona_judge_profile,
)
from companion_v2.role_work.state.maintenance import role_schedule_key
from tests.test_contact_scheduling import ContactScheduleFixture
from tests.test_execution import ExecutionFixture
from tests.test_management_access import NOW
from tests.test_proactive_appointments_and_judge import JudgeFixture, answered
from tests.test_role_state import StateFixture


def _seed_operation(connection, operation_id: str, context, created_iso: str) -> None:
    scope = context.scope
    connection.execute(
        """INSERT OR IGNORE INTO operations
           (operation_id, owner, installation_id, platform, scope_kind, native_scope_id,
            bot_id, account_id, conversation_id, session_id, lineage_id, operation_revision,
            idempotency_key, parameter_hash, state, commit_state, created_at, updated_at)
           VALUES (?, 'proactive.contact', ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, 'ph', 'completed', 'committed', ?, ?)""",
        (
            operation_id,
            scope.installation_id,
            scope.platform,
            scope.kind.value,
            scope.native_scope_id,
            scope.bot_id,
            scope.account_id,
            scope.conversation_id,
            scope.session_id,
            operation_id,
            operation_id,
            created_iso,
            created_iso,
        ),
    )


class TaskRetentionAndSupervisorTests(ExecutionFixture):
    """Dynamic FK-safe pruning, startup self-healing, submit auto-eviction, and zombie sweep."""

    def _insert_raw_terminal_task(
        self,
        connection,
        task_id: str,
        *,
        kind: str = "fixture.background",
        lane: str = "background",
        state: str = "succeeded",
        created_at,
        generation: int = 1,
        attempt_no: int = 1,
        attempt_id: str | None = None,
        with_attempt: bool = False,
        slot_held: int = 0,
    ) -> str | None:
        created_iso = stamp(created_at)
        deadline_iso = stamp(created_at + timedelta(minutes=5))
        spec = self.spec(task_id, kind=kind, not_before=created_at, deadline_at=created_at + timedelta(minutes=5))
        definition = self.registrations[0].definition
        for reg in self.registrations:
            if reg.definition.kind == kind:
                definition = reg.definition
                break
        att_id = attempt_id or (f"att-{task_id}" if with_attempt else None)
        data = {
            "spec": {
                "task_id": spec.task_id,
                "context": json.loads(encode(spec.context)),
                "kind": spec.kind,
                "request_ref": spec.request_ref,
                "idempotency_key": spec.idempotency_key,
                "not_before": stamp(spec.not_before),
                "deadline_at": stamp(spec.deadline_at),
            },
            "definition_hash": digest(definition),
            "definition": json.loads(encode(definition)),
            "scope_key": spec.context.scope.key,
            "effect": "none",
            "reason": "owner_result",
            "operation_id": None,
            "result_ref": None,
        }
        connection.execute(
            """INSERT INTO execution_tasks
               (task_id, origin_key, kind, lane, dedupe_key, request_hash, revision, state,
                generation, attempt_no, attempt_id, next_run_at, deadline_at, created_at, updated_at, record_json)
               VALUES (?, ?, ?, ?, ?, ?, 2, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                task_id,
                self.context.key,
                kind,
                lane,
                digest(["raw-dedupe", task_id]),
                digest(["raw-req", task_id]),
                state,
                generation,
                attempt_no,
                att_id,
                created_iso,
                deadline_iso,
                created_iso,
                created_iso,
                encode(data),
            ),
        )
        connection.execute(
            "INSERT INTO execution_events VALUES (?, 1, 'created', 'queued', ?)",
            (task_id, created_iso),
        )
        connection.execute(
            "INSERT INTO execution_events VALUES (?, 2, ?, 'owner_result', ?)",
            (task_id, state, created_iso),
        )
        if att_id is not None:
            attempt_doc = {
                "claimed_at": created_iso,
                "started_at": created_iso,
                "finished_at": None if slot_held else created_iso,
                "effect_started": False,
                "queue_ms": 0.0,
                "execution_ms": 1.0,
                "stopped_proof": None if slot_held else "worker_returned",
            }
            connection.execute(
                "INSERT INTO execution_attempts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    att_id,
                    task_id,
                    max(1, attempt_no),
                    generation,
                    lane,
                    kind,
                    self.context.key,
                    self.context.scope.key,
                    slot_held,
                    deadline_iso,
                    encode(attempt_doc),
                ),
            )
        return att_id

    def test_dynamic_fk_pruner_cleans_all_child_and_future_tables_with_zero_fk_violations(self):
        old_time = NOW - timedelta(days=45)
        recent_time = NOW - timedelta(hours=2)
        old_iso = stamp(old_time)

        with self.runtime.transaction() as connection:
            # Verify PRAGMA foreign_keys = ON is active on this real SQLite store.
            self.assertEqual(connection.execute("PRAGMA foreign_keys").fetchone()[0], 1)

            # Create synthetic future child tables to verify dynamic schema-driven FK discovery:
            # 1) 2-level child chain, 2) implicit-PK FK (no explicit target column), 3) 3-level self-referencing tree.
            connection.execute(
                """CREATE TABLE future_trace_spans (
                       span_id TEXT PRIMARY KEY,
                       call_id TEXT NOT NULL,
                       FOREIGN KEY(call_id) REFERENCES model_calls(call_id)
                   )"""
            )
            connection.execute(
                """CREATE TABLE future_span_tags (
                       span_id TEXT NOT NULL,
                       tag TEXT NOT NULL,
                       PRIMARY KEY (span_id, tag),
                       FOREIGN KEY(span_id) REFERENCES future_trace_spans(span_id)
                   )"""
            )
            connection.execute(
                """CREATE TABLE future_implicit_pk_notes (
                       note_id TEXT PRIMARY KEY,
                       call_id TEXT NOT NULL,
                       FOREIGN KEY(call_id) REFERENCES model_calls
                   )"""
            )
            connection.execute(
                """CREATE TABLE future_span_tree (
                       node_id TEXT PRIMARY KEY,
                       task_id TEXT,
                       parent_node_id TEXT,
                       FOREIGN KEY(task_id) REFERENCES execution_tasks(task_id),
                       FOREIGN KEY(parent_node_id) REFERENCES future_span_tree(node_id)
                   )"""
            )

            # Seed external parent rows required by FKs on child tables.
            connection.execute(
                """INSERT INTO conversation_batches
                   (batch_id, origin_key, context_json, role_instruction, state, revision, created_at, contributions_json)
                   VALUES ('batch-1', ?, ?, 'persona', 'ready', 1, ?, '{}')""",
                (self.context.key, encode(self.context), old_iso),
            )
            connection.execute(
                "INSERT INTO model_budget_accounts VALUES ('acct-old', 'hash-1', 100000, 100000, 100, 10, 0, 0)"
            )
            _seed_operation(connection, "op-1", self.context, old_iso)
            _seed_operation(connection, "op-2", self.context, old_iso)

            # 1) Prunable old task with ALL 13 v7.4.0 child tables + BOTH synthetic future child tables.
            att_doomed = self._insert_raw_terminal_task(
                connection, "doomed-full", state="succeeded", created_at=old_time, with_attempt=True,
            )
            connection.execute(
                "INSERT INTO model_requests VALUES ('doomed-full', 'req-h-1', '{}', ?)", (old_iso,),
            )
            connection.execute(
                """INSERT INTO model_calls
                   (call_id, task_id, attempt_id, position, state, provider_json,
                    reserved_tokens, reserved_cost, actual_tokens, actual_cost, receipt_ref, started_at, finished_at)
                   VALUES ('call-doomed', 'doomed-full', ?, 0, 'generated', '{}', 50, 5, 40, 4, 'r-1', ?, ?)""",
                (att_doomed, old_iso, old_iso),
            )
            # Dual-FK model_rounds: one row referencing call_id AND one row with call_id = NULL referencing task_id/attempt_id!
            connection.execute(
                "INSERT INTO model_rounds VALUES ('doomed-full', 0, ?, 'rh-0', 'final', 'call-doomed', '[]')",
                (att_doomed,),
            )
            connection.execute(
                "INSERT INTO model_rounds VALUES ('doomed-full', 1, ?, 'rh-1', 'started', NULL, '[]')",
                (att_doomed,),
            )
            connection.execute("INSERT INTO model_call_accounts VALUES ('call-doomed', 'acct-old')")
            connection.execute("INSERT INTO model_call_cache_signatures VALUES ('call-doomed', '{}')")
            connection.execute("INSERT INTO model_call_diagnostics VALUES ('call-doomed', '{}', ?)", (old_iso,))
            connection.execute("INSERT INTO model_call_failures VALUES ('call-doomed', 'provider_wait_timed_out', ?)", (old_iso,))
            connection.execute(
                "INSERT INTO conversation_reply_streams VALUES ('batch-1', 'call-doomed', 'complete', ?)",
                (old_iso,),
            )
            connection.execute(
                """INSERT INTO conversation_tool_calls
                   (task_id, tool_call_id, batch_id, sequence, model_call_id, attempt_id,
                    action, arguments_json, state, effect, operation_id, result_json, created_at, finished_at)
                   VALUES ('doomed-full', 'tc-1', 'batch-1', 1, 'call-doomed', ?,
                           'weather.read', '{}', 'succeeded', 'none', NULL, '{}', ?, ?)""",
                (att_doomed, old_iso, old_iso),
            )
            connection.execute(
                """INSERT INTO extension_tool_invocations
                   (invocation_id, parent_task_id, tool_call_id, batch_id, task_id, action,
                    descriptor_json, provider_json, arguments_json, state, effect, created_at, finished_at)
                   VALUES ('inv-non-image', 'doomed-full', 'tc-1', 'batch-1', 'child-ext-1',
                           'weather.read', '{}', '{}', '{}', 'succeeded', 'none', ?, ?)""",
                (old_iso, old_iso),
            )
            connection.execute(
                """INSERT INTO proactive_prompt_snapshots
                   (task_id, call_id, provider_id, model_name, prompt_hash, messages_json, created_at)
                   VALUES ('doomed-full', 'call-doomed', 'p1', 'm1', 'ph-1', '[]', ?)""",
                (old_iso,),
            )
            connection.execute("INSERT INTO future_trace_spans VALUES ('span-1', 'call-doomed')")
            connection.execute("INSERT INTO future_span_tags VALUES ('span-1', 'future-tag')")
            connection.execute("INSERT INTO future_implicit_pk_notes VALUES ('note-1', 'call-doomed')")
            connection.execute("INSERT INTO future_span_tree VALUES ('node-root', 'doomed-full', NULL)")
            connection.execute("INSERT INTO future_span_tree VALUES ('node-mid', NULL, 'node-root')")
            connection.execute("INSERT INTO future_span_tree VALUES ('node-leaf', NULL, 'node-mid')")

            # Business ledgers (soft-referencing doomed-full): MUST be 100% preserved!
            connection.execute(
                """INSERT INTO proactive_contacts
                   (contact_id, task_id, origin_key, record_json, body, payload_hash, operation_id, created_at)
                   VALUES ('contact-ledger', 'doomed-full', ?, ?, 'hello', 'ph', 'op-1', ?)""",
                (self.context.key, encode({"decision": "send", "purpose": "chat"}), old_iso),
            )
            connection.execute(
                """INSERT INTO background_deliveries
                   (delivery_id, owner, origin_key, request_json, payload_hash, sender_json, task_id, state, delivered_at)
                   VALUES ('deliv-done', 'proactive.contact', ?, ?, 'ph', '{}', 'doomed-full', 'delivered', ?)""",
                (self.context.key, encode({"source_ref": "contact-ledger"}), old_iso),
            )
            connection.execute(
                """INSERT INTO memory_reflections
                   (batch_id, owner_key, request_hash, context_json, manifest_json, state, receipts_json, task_id, created_at, updated_at)
                   VALUES ('ref-1', 'owner-1', 'req-h-ref', ?, '{}', 'complete', '[]', 'doomed-full', ?, ?)""",
                (encode(self.context), old_iso, old_iso),
            )

            # 2) Protected rows (all old, so ONLY protection rules keep them alive!):
            # 2a. Active task
            self._insert_raw_terminal_task(connection, "keep-active", state="running", created_at=old_time)
            # 2b. Terminal uncertain task still holding physical slot
            self._insert_raw_terminal_task(
                connection, "keep-slot-held", state="uncertain", created_at=old_time, with_attempt=True, slot_held=1,
            )
            # 2c. Terminal task with active reserved model_call
            att_res = self._insert_raw_terminal_task(
                connection, "keep-reserved-call", state="failed", created_at=old_time, with_attempt=True,
            )
            connection.execute("INSERT INTO model_requests VALUES ('keep-reserved-call', 'rh-res', '{}', ?)", (old_iso,))
            connection.execute(
                """INSERT INTO model_calls
                   (call_id, task_id, attempt_id, position, state, provider_json, reserved_tokens, reserved_cost)
                   VALUES ('call-res', 'keep-reserved-call', ?, 0, 'reserved', '{}', 100, 10)""",
                (att_res,),
            )
            # 2d. Terminal task referenced by pending background_delivery
            self._insert_raw_terminal_task(connection, "keep-pending-delivery", state="failed", created_at=old_time)
            connection.execute(
                """INSERT INTO background_deliveries
                   (delivery_id, owner, origin_key, request_json, payload_hash, sender_json, task_id, state)
                   VALUES ('deliv-pending', 'proactive.contact', ?, '{}', 'ph', '{}', 'keep-pending-delivery', 'pending')""",
                (self.context.key,),
            )
            # 2e. Terminal task referenced by judge_pending proactive_contact
            self._insert_raw_terminal_task(connection, "keep-judge-pending", state="succeeded", created_at=old_time)
            connection.execute(
                """INSERT INTO proactive_contacts
                   (contact_id, task_id, origin_key, record_json, body, payload_hash, operation_id, created_at)
                   VALUES ('contact-jp', 'keep-judge-pending', ?, ?, 'draft', 'ph2', 'op-2', ?)""",
                (self.context.key, encode({"decision": "judge_pending", "judge": {"task_id": "keep-judge-task"}}), old_iso),
            )
            self._insert_raw_terminal_task(connection, "keep-judge-task", state="cancelled", created_at=old_time)
            # 2f. Asset-backed tasks: qzone.life_image, role.daily_outfit, core-tool album receipt, image.generate invocation
            self._insert_raw_terminal_task(
                connection, "keep-qzone-img", kind="qzone.life_image", state="succeeded", created_at=old_time,
            )
            self._insert_raw_terminal_task(
                connection, "keep-daily-outfit", kind="role.daily_outfit", state="succeeded", created_at=old_time,
            )
            self._insert_raw_terminal_task(connection, "keep-core-tool-album", state="succeeded", created_at=old_time)
            connection.execute(
                "INSERT INTO runtime_metadata VALUES ('astrbot.core-tool.img-1', ?)",
                (encode({"task_id": "keep-core-tool-album", "action": "image.generate", "state": "succeeded"}),),
            )
            att_img = self._insert_raw_terminal_task(
                connection, "keep-ext-img", state="succeeded", created_at=old_time, with_attempt=True,
            )
            connection.execute("INSERT INTO model_requests VALUES ('keep-ext-img', 'rh-img', '{}', ?)", (old_iso,))
            connection.execute(
                """INSERT INTO extension_tool_invocations
                   (invocation_id, parent_task_id, tool_call_id, batch_id, task_id, action,
                    descriptor_json, provider_json, arguments_json, state, effect, created_at, finished_at)
                   VALUES ('inv-img', 'keep-ext-img', 'tc-img', 'batch-1', 'child-img',
                           'image.generate', '{}', '{}', '{}', 'succeeded', 'committed', ?, ?)""",
                (old_iso, old_iso),
            )
            # 2g. Recent terminal task within 48h billing window
            self._insert_raw_terminal_task(connection, "keep-recent", state="succeeded", created_at=recent_time)

        report = self.tasks.prune_terminal_tasks(
            retention_days=DEFAULT_RETENTION_DAYS,
            high_water_ratio=None,
            low_water_ratio=None,
            now=NOW,
        )

        self.assertEqual(report.tasks_deleted, 1)
        self.assertGreaterEqual(report.child_rows_deleted, 14)

        with self.runtime.read_snapshot() as connection:
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertEqual(connection.execute("PRAGMA quick_check").fetchone()[0], "ok")

            # Every child table for doomed-full is completely cleared.
            for table, col, val in (
                ("execution_tasks", "task_id", "doomed-full"),
                ("execution_attempts", "task_id", "doomed-full"),
                ("execution_events", "task_id", "doomed-full"),
                ("model_requests", "task_id", "doomed-full"),
                ("model_calls", "call_id", "call-doomed"),
                ("model_rounds", "task_id", "doomed-full"),
                ("model_call_accounts", "call_id", "call-doomed"),
                ("model_call_cache_signatures", "call_id", "call-doomed"),
                ("model_call_diagnostics", "call_id", "call-doomed"),
                ("model_call_failures", "call_id", "call-doomed"),
                ("conversation_reply_streams", "call_id", "call-doomed"),
                ("conversation_tool_calls", "task_id", "doomed-full"),
                ("extension_tool_invocations", "invocation_id", "inv-non-image"),
                ("proactive_prompt_snapshots", "task_id", "doomed-full"),
                ("future_trace_spans", "span_id", "span-1"),
                ("future_span_tags", "span_id", "span-1"),
                ("future_implicit_pk_notes", "note_id", "note-1"),
                ("future_span_tree", "node_id", "node-root"),
                ("future_span_tree", "node_id", "node-mid"),
                ("future_span_tree", "node_id", "node-leaf"),
            ):
                count = connection.execute(f'SELECT COUNT(*) FROM "{table}" WHERE "{col}" = ?', (val,)).fetchone()[0]
                self.assertEqual(count, 0, f"{table} still had doomed rows")

            # All business ledgers remain intact.
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM proactive_contacts WHERE contact_id = 'contact-ledger'").fetchone()[0], 1)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM background_deliveries WHERE delivery_id = 'deliv-done'").fetchone()[0], 1)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM memory_reflections WHERE batch_id = 'ref-1'").fetchone()[0], 1)

            # All protected tasks survived intact.
            remaining_ids = {
                row[0] for row in connection.execute("SELECT task_id FROM execution_tasks").fetchall()
            }
            for expected in (
                "keep-active", "keep-slot-held", "keep-reserved-call", "keep-pending-delivery",
                "keep-judge-pending", "keep-judge-task", "keep-qzone-img", "keep-daily-outfit",
                "keep-core-tool-album", "keep-ext-img", "keep-recent",
            ):
                self.assertIn(expected, remaining_ids, f"protected task {expected} was wrongly pruned")

            # Verify covering/partial indexes eliminate temp B-Tree sorting and table scans.
            plan_rows = [
                row[3]
                for row in connection.execute(
                    """EXPLAIN QUERY PLAN
                       SELECT task_id, created_at FROM execution_tasks
                       WHERE (state IN ('cancelled', 'dead_letter', 'expired', 'failed', 'succeeded', 'uncertain')) = 1
                       ORDER BY created_at ASC, task_id ASC LIMIT 10"""
                ).fetchall()
            ]
            joined_plan = " | ".join(plan_rows)
            self.assertIn("idx_execution_tasks_terminal_created", joined_plan)
            self.assertNotIn("USE TEMP B-TREE", joined_plan)
            active_plan = " | ".join(
                row[3]
                for row in connection.execute(
                    """EXPLAIN QUERY PLAN
                       SELECT COUNT(*) FROM execution_tasks
                       WHERE state IN ('created', 'admitted', 'running', 'retry_scheduled', 'cancelling')"""
                ).fetchall()
            )
            self.assertIn("idx_execution_tasks_state_created", active_plan)

    def test_startup_self_heals_saturated_store_and_allows_safe_retained_decrease(self):
        # Seed a saturated multi-chunk store (600 tasks with retained_tasks=600: 5 active + 595 old terminal).
        big_limits = SupervisorLimits(foreground_slots=2, background_slots=2, queued_per_lane=64, retained_tasks=600)
        sup1 = self.supervisor(limits=big_limits)
        sup1.start(expected_generation=1).unwrap()
        old_base = NOW - timedelta(days=20)
        with self.runtime.transaction() as connection:
            for idx in range(5):
                self._insert_raw_terminal_task(
                    connection, f"active-{idx}", state="created", created_at=NOW, generation=2, attempt_no=0,
                )
            for idx in range(595):
                self._insert_raw_terminal_task(
                    connection,
                    f"hist-{idx:04d}",
                    state=("succeeded", "failed", "cancelled", "expired", "dead_letter")[idx % 5],
                    created_at=old_base + timedelta(minutes=idx),
                    generation=2,
                )
        self.assertEqual(self.runtime.read_one("SELECT COUNT(*) FROM execution_tasks", ())[0], 600)

        # Layer A: Restarting with same retained_tasks=600 self-heals down to 60% low-water (360).
        sup2 = self.supervisor(limits=big_limits)
        self.assertEqual(sup2.start(expected_generation=2).unwrap(), 3)
        stats = sup2.storage_stats()
        self.assertEqual(stats["total"], 360)
        self.assertEqual(stats["active"], 5)
        self.assertTrue(sup2.submit(self.spec("post-heal-task")).is_success)

        # Lowering retained_tasks from 600 -> 120 safely prunes excess terminal rows instead of failing.
        smaller_limits = replace(big_limits, retained_tasks=120)
        sup3 = self.supervisor(limits=smaller_limits)
        self.assertEqual(sup3.start(expected_generation=3).unwrap(), 4)
        self.assertLessEqual(sup3.storage_stats()["total"], 120)
        self.assertEqual(sup3.storage_stats()["active"], 6)

        # Lowering retained_tasks BELOW active count (6 active -> limit 4) MUST still be rejected.
        too_small = replace(smaller_limits, retained_tasks=4)
        sup4 = self.supervisor(limits=too_small)
        self.assertEqual(sup4.start(expected_generation=4).failure.code, "supervisor_limits_changed")

    def test_submit_auto_evicts_terminal_history_but_blocks_when_active_tasks_saturate(self):
        # Fill retained_tasks=20 with 19 cancelled + 1 expired terminal tasks.
        self.submit("expired-0", deadline_at=NOW + timedelta(seconds=1))
        self.clock.advance(timedelta(seconds=2))
        self.assertIsNone(self.tasks.claim(Lane.FOREGROUND).unwrap().claim)
        for idx in range(1, self.limits.retained_tasks):
            saved = self.submit(f"term-{idx}")
            self.tasks.cancel(self.context, saved.task_id, expected_revision=saved.revision).unwrap()
        self.assertEqual(self.tasks.storage_stats()["total"], self.limits.retained_tasks)

        # Layer B: Submitting new work atomically evicts oldest terminal rows and succeeds!
        created = self.tasks.submit(self.spec("after-full")).unwrap()
        self.assertEqual(created.state, "created")
        self.assertLessEqual(self.tasks.storage_stats()["total"], self.limits.retained_tasks)

        # Now saturate a tiny retained_tasks=4 store with 4 ACTIVE tasks -> must raise task_queue_full.
        tiny_limits = SupervisorLimits(foreground_slots=2, background_slots=2, queued_per_lane=8, retained_tasks=4)
        with self.runtime.transaction() as connection:
            prune_terminal_tasks_in_transaction(connection, now=self.clock.now(), max_total=0, emergency_evict=True)
        tiny = self.supervisor(limits=tiny_limits)
        tiny.start(expected_generation=1).unwrap()
        for idx in range(3):
            tiny.submit(self.spec(f"act-fg-{idx}", kind="fixture.read")).unwrap()
        self.assertEqual(tiny.storage_stats()["active"], 4)
        with self.assertLogs("companion_v2.execution.service", level="WARNING") as captured:
            refusal = tiny.submit(self.spec("act-overflow", kind="fixture.background"))
            refusal2 = tiny.submit(self.spec("act-overflow-2", kind="fixture.background"))
        self.assertEqual(refusal.failure.code, "task_queue_full")
        self.assertEqual(refusal2.failure.code, "task_queue_full")
        # Utilization warning is rate-limited (no log spam on back-to-back attempts).
        warn_lines = [r for r in captured.records if "任务存储占用偏高" in r.getMessage()]
        self.assertEqual(len(warn_lines), 1)

    def test_waiting_recover_sweeps_unregistered_background_created_zombies_and_keeps_durable_deliveries(self):
        # Register unregistered-in-waiting kinds (memory.reflect, proactive.judge, delivery.proactive.contact).
        reflect_def = replace(self.background, kind="memory.reflect")
        judge_def = replace(self.background, kind=JUDGE_KIND)
        delivery_def = replace(self.background, kind="delivery.proactive.contact")
        regs = self.registrations + tuple(
            TaskRegistration(defn, self.validate_inputs) for defn in (reflect_def, judge_def, delivery_def)
        )
        sup1 = self.supervisor(registrations=regs)
        sup1.start(expected_generation=1).unwrap()

        sup1.submit(self.spec("fg-keep", kind="fixture.read")).unwrap()
        sup1.submit(self.spec("zombie-reflect", kind="memory.reflect")).unwrap()
        sup1.submit(self.spec("zombie-judge", kind=JUDGE_KIND)).unwrap()
        sup1.submit(
            self.spec("delivery-live", kind="delivery.proactive.contact", deadline_at=NOW + timedelta(minutes=30))
        ).unwrap()
        sup1.submit(
            self.spec("delivery-expired", kind="delivery.proactive.contact", deadline_at=NOW + timedelta(seconds=1))
        ).unwrap()
        with self.runtime.transaction() as connection:
            for delivery_id, task_id in (("d-live", "delivery-live"), ("d-exp", "delivery-expired")):
                connection.execute(
                    """INSERT INTO background_deliveries
                       (delivery_id, owner, origin_key, request_json, payload_hash, sender_json, task_id, state)
                       VALUES (?, 'proactive.contact', ?, '{}', 'ph', '{}', ?, 'pending')""",
                    (delivery_id, self.context.key, task_id),
                )

        self.clock.advance(timedelta(seconds=5))
        sup2 = self.supervisor(registrations=regs)
        sup2.start(expected_generation=2).unwrap()
        queue = BackgroundTaskQueue(sup2)  # Intentionally empty _kinds!
        swept = queue.recover(limit=32)

        self.assertEqual(set(swept), {"zombie-reflect", "zombie-judge", "delivery-expired"})
        self.assertEqual(sup2.read(self.context, "zombie-reflect").unwrap().state, "cancelled")
        self.assertEqual(sup2.read(self.context, "zombie-judge").unwrap().state, "cancelled")
        self.assertEqual(sup2.read(self.context, "delivery-expired").unwrap().state, "cancelled")
        self.assertEqual(sup2.read(self.context, "delivery-expired").unwrap().reason, "owner_expired")
        # Foreground task and unexpired durable delivery survive restart intact!
        self.assertEqual(sup2.read(self.context, "fg-keep").unwrap().state, "created")
        self.assertEqual(sup2.read(self.context, "delivery-live").unwrap().state, "created")

    def test_ten_thousand_row_bricked_db_self_heals_on_startup_with_zero_fk_violations(self):
        # Reproduce the exact 10,000-row bricked store: 9,990 terminal tasks + 10 orphaned created zombies.
        prod_limits = SupervisorLimits(foreground_slots=2, background_slots=1, queued_per_lane=64, retained_tasks=10000)
        sup1 = self.supervisor(limits=prod_limits)
        sup1.start(expected_generation=1).unwrap()
        old_base = NOW - timedelta(days=35)
        states = ("succeeded", "failed", "cancelled", "expired", "uncertain")
        task_rows = []
        event_rows = []
        attempt_rows = []
        request_rows = []
        call_rows = []
        round_rows = []
        ctx_key = self.context.key
        scope_key = self.context.scope.key
        record_json = encode({"reason": "owner_result"})

        for idx in range(9990):
            tid = f"prod-term-{idx:05d}"
            created_dt = old_base + timedelta(minutes=idx * 4)
            created_iso = stamp(created_dt)
            deadline_iso = stamp(created_dt + timedelta(minutes=5))
            state = states[idx % len(states)]
            has_model = idx < 250
            att_id = f"prod-att-{idx:05d}" if has_model else None
            task_rows.append((
                tid, ctx_key, "proactive.compose", "background",
                f"dk-{idx:05d}", f"rh-{idx:05d}", 2, state, 2, 1, att_id,
                created_iso, deadline_iso, created_iso, created_iso, record_json,
            ))
            event_rows.append((tid, 1, "created", "queued", created_iso))
            if has_model:
                attempt_rows.append((
                    att_id, tid, 1, 2, "background", "proactive.compose",
                    ctx_key, scope_key, 0, deadline_iso, "{}",
                ))
                request_rows.append((tid, f"mrh-{idx:05d}", "{}", created_iso))
                call_id = f"prod-call-{idx:05d}"
                call_rows.append((
                    call_id, tid, att_id, 0, "generated", "{}", 100, 10, 80, 8, "rcpt", created_iso, created_iso,
                ))
                round_rows.append((tid, 0, att_id, "r0", "final", call_id, "[]"))
                round_rows.append((tid, 1, att_id, "r1", "started", None, "[]"))

        for idx in range(10):
            tid = f"prod-zombie-{idx:02d}"
            created_dt = NOW - timedelta(hours=12, minutes=idx)
            deadline_dt = NOW - timedelta(hours=11, minutes=idx)
            created_iso = stamp(created_dt)
            deadline_iso = stamp(deadline_dt)
            kind = "memory.reflect" if idx % 2 == 0 else JUDGE_KIND
            z_spec = self.spec(tid, kind=kind, not_before=created_dt, deadline_at=deadline_dt)
            z_record = encode({
                "spec": {
                    "task_id": z_spec.task_id,
                    "context": json.loads(encode(z_spec.context)),
                    "kind": z_spec.kind,
                    "request_ref": z_spec.request_ref,
                    "idempotency_key": z_spec.idempotency_key,
                    "not_before": created_iso,
                    "deadline_at": deadline_iso,
                },
                "definition_hash": digest(self.background),
                "definition": json.loads(encode(self.background)),
                "scope_key": scope_key,
                "effect": "none",
                "reason": "queued",
                "operation_id": None,
                "result_ref": None,
            })
            task_rows.append((
                tid, ctx_key, kind, "background",
                f"dk-z-{idx:02d}", f"rh-z-{idx:02d}", 1, "created", 2, 0, None,
                created_iso, deadline_iso, created_iso, created_iso, z_record,
            ))
            event_rows.append((tid, 1, "created", "queued", created_iso))

        with self.runtime.transaction() as connection:
            connection.executemany(
                """INSERT INTO execution_tasks
                   (task_id, origin_key, kind, lane, dedupe_key, request_hash, revision, state,
                    generation, attempt_no, attempt_id, next_run_at, deadline_at, created_at, updated_at, record_json)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                task_rows,
            )
            connection.executemany("INSERT INTO execution_events VALUES (?, ?, ?, ?, ?)", event_rows)
            connection.executemany(
                "INSERT INTO execution_attempts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                attempt_rows,
            )
            connection.executemany("INSERT INTO model_requests VALUES (?, ?, ?, ?)", request_rows)
            connection.executemany(
                """INSERT INTO model_calls
                   (call_id, task_id, attempt_id, position, state, provider_json,
                    reserved_tokens, reserved_cost, actual_tokens, actual_cost, receipt_ref, started_at, finished_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                call_rows,
            )
            connection.executemany("INSERT INTO model_rounds VALUES (?, ?, ?, ?, ?, ?, ?)", round_rows)

        self.assertEqual(self.runtime.read_one("SELECT COUNT(*) FROM execution_tasks", ())[0], 10000)

        # Restarting supervisor automatically self-heals 10,000 -> 6,000 rows with zero FK violations!
        sup2 = self.supervisor(limits=prod_limits)
        self.assertEqual(sup2.start(expected_generation=2).unwrap(), 3)
        stats = sup2.storage_stats()
        self.assertEqual(stats["total"], 6000)
        self.assertEqual(stats["active"], 10)

        with self.runtime.read_snapshot() as connection:
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertEqual(connection.execute("PRAGMA quick_check").fetchone()[0], "ok")

        # Submitting new work succeeds immediately without manual SQL!
        admitted = sup2.submit(self.spec("after-10k-heal")).unwrap()
        self.assertEqual(admitted.state, "created")

        # BackgroundTaskQueue.recover() sweeps all 10 orphaned created zombies regardless of kind.
        swept = BackgroundTaskQueue(sup2).recover(limit=32)
        self.assertEqual(len(swept), 10)
        self.assertEqual(sup2.storage_stats()["active"], 1)

    def test_protected_terminal_rows_never_deadlock_active_submission(self):
        # Fill 100% of retained_tasks=4 with soft-protected terminal rows (judge_pending, pending delivery, asset kinds).
        small_limits = SupervisorLimits(foreground_slots=2, background_slots=2, queued_per_lane=8, retained_tasks=4)
        sup1 = self.supervisor(limits=small_limits)
        sup1.start(expected_generation=1).unwrap()
        old_time = NOW - timedelta(days=40)
        old_iso = stamp(old_time)

        with self.runtime.transaction() as connection:
            _seed_operation(connection, "op-prot-jp", self.context, old_iso)
            self._insert_raw_terminal_task(connection, "prot-jp-1", state="succeeded", created_at=old_time, generation=2)
            connection.execute(
                """INSERT INTO proactive_contacts
                   (contact_id, task_id, origin_key, record_json, body, payload_hash, operation_id, created_at)
                   VALUES ('c-prot-jp', 'prot-jp-1', ?, ?, 'draft', 'ph-p1', 'op-prot-jp', ?)""",
                (self.context.key, encode({"decision": "judge_pending", "judge": {"task_id": "judge-not-submitted-yet"}}), old_iso),
            )
            self._insert_raw_terminal_task(connection, "prot-deliv-1", state="succeeded", created_at=old_time, generation=2)
            connection.execute(
                """INSERT INTO background_deliveries
                   (delivery_id, owner, origin_key, request_json, payload_hash, sender_json, task_id, state)
                   VALUES ('d-prot-pend', 'proactive.contact', ?, '{}', 'ph-p2', '{}', 'prot-deliv-1', 'pending')""",
                (self.context.key,),
            )
            self._insert_raw_terminal_task(
                connection, "prot-qzone-1", kind="qzone.life_image", state="succeeded", created_at=old_time, generation=2,
            )
            self._insert_raw_terminal_task(
                connection, "prot-outfit-1", kind="role.daily_outfit", state="succeeded", created_at=old_time, generation=2,
            )

        self.assertEqual(sup1.storage_stats()["total"], 4)
        self.assertEqual(sup1.storage_stats()["active"], 0)

        # Even though total == retained_tasks and all 4 terminal rows are protected, active work MUST NOT deadlock!
        admitted = sup1.submit(self.spec("judge-unblock-1", kind="fixture.background")).unwrap()
        self.assertEqual(admitted.state, "created")
        self.assertEqual(sup1.storage_stats()["active"], 1)

        # Lowering retained_tasks to 2 (still >= active=1) must also be adopted cleanly at startup despite 4 protected terminal rows.
        lower_limits = replace(small_limits, retained_tasks=2)
        sup2 = self.supervisor(limits=lower_limits)
        self.assertEqual(sup2.start(expected_generation=2).unwrap(), 3)
        # Once 2 active rows saturate retained_tasks=2, a 3rd active submission IS refused with task_queue_full.
        sup2.submit(self.spec("active-fill-2", kind="fixture.read")).unwrap()
        self.assertEqual(sup2.submit(self.spec("active-over-2", kind="fixture.background")).failure.code, "task_queue_full")


class ProactiveCooldownKillSwitchAndPeriodicTests(ContactScheduleFixture, unittest.IsolatedAsyncioTestCase):
    """Verify persona_review cooldown, true proactive kill-switch, Layer C retention, and LEFT JOIN safety."""

    def _seed_contact_row(self, app, context, *, contact_id, task_id, decision, purpose, thought_id, skip_reason, created_at, extra=None):
        doc = {
            "decision": decision,
            "purpose": purpose,
            "thought_id": thought_id,
            "skip_reason": skip_reason,
            "administrator_test": False,
        }
        if extra:
            doc.update(extra)
        with app.runtime.transaction() as connection:
            op_id = "op-" + contact_id
            _seed_operation(connection, op_id, context, stamp(created_at))
            connection.execute(
                """INSERT INTO proactive_contacts
                   (contact_id, task_id, origin_key, record_json, body, payload_hash, operation_id, created_at)
                   VALUES (?, ?, ?, ?, '', 'ph', ?, ?)""",
                (contact_id, task_id, context.key, encode(doc), op_id, stamp(created_at)),
            )

    async def test_persona_review_consecutive_skip_cooldown_stops_retry_storm_before_task_submit(self):
        host, _ = await self.scheduled()
        app = host.application
        context = self.contact_context()
        # Advance well past the completed conversation turn so seeded skips follow the latest user input.
        self.clock.advance(timedelta(minutes=20))
        now = self.clock.now()
        origin = {"batch_id": "b1", "role_hash": digest("原角色人格提示")}

        # Seed 2 persona_review skips on (thought_id="conversation-check-in", purpose="chat")
        # with an unrelated meal send in between (must not break the (thought_id, purpose) streak).
        self._seed_contact_row(
            app, context,
            contact_id="c-pr-1", task_id="t-pr-1", decision="skip", purpose="chat",
            thought_id="conversation-check-in", skip_reason="persona_review",
            created_at=now - timedelta(minutes=10),
        )
        self._seed_contact_row(
            app, context,
            contact_id="c-meal-mid", task_id="t-meal-mid", decision="send", purpose="meal",
            thought_id="meal-checkin-1", skip_reason=None,
            created_at=now - timedelta(minutes=6),
        )
        self._seed_contact_row(
            app, context,
            contact_id="c-pr-2", task_id="t-pr-2", decision="skip", purpose="chat",
            thought_id="conversation-check-in", skip_reason="persona_review",
            created_at=now - timedelta(minutes=3),
        )

        # Scheduler _activate_plan MUST skip BEFORE spawning a worker or creating an execution_tasks row!
        before_tasks = app.runtime.read_one("SELECT COUNT(*) FROM execution_tasks", ())[0]
        row = app.contact_schedule.latest_conversation(context)
        opp = Opportunity("opp-storm-3", context.scope, now, now + timedelta(minutes=5))
        thought = Thought("conversation-check-in", opp, ThoughtKind.CONVERSATION, "check-in", EvidenceSnapshot(context.scope, now, ()), 1.0)
        plan = (context, opp, (ContactIntent("chat", thought),), "原角色人格提示", origin)
        available = app.contact_schedule._activate_plan(row, plan, 2, now)
        self.assertEqual(available, 2)
        self.assertEqual(app.contact_schedule._workers, {})
        self.assertEqual(app.runtime.read_one("SELECT COUNT(*) FROM execution_tasks", ())[0], before_tasks)
        diag = app.contact_schedule.diagnostic_for(context, at=now, host_state="running")
        self.assertEqual(diag["evaluation"]["reason_code"], "persona_review_skip_cooldown")
        self.assertIsNotNone(diag["evaluation"]["next_at"])

        # Even an event-triggered candidate with the SAME (thought_id, purpose) hits persona_review cooldown.
        self._seed_contact_row(
            app, context,
            contact_id="c-ev-1", task_id="t-ev-1", decision="skip", purpose="meal",
            thought_id="meal-same-thought", skip_reason="persona_review",
            created_at=now - timedelta(minutes=8),
        )
        self._seed_contact_row(
            app, context,
            contact_id="c-ev-2", task_id="t-ev-2", decision="skip", purpose="meal",
            thought_id="meal-same-thought", skip_reason="persona_review",
            created_at=now - timedelta(minutes=2),
        )
        ev_cooldown = app.proactive.skip_cooldown_state(
            context, purpose="meal", thought_id="meal-same-thought",
            automatic_origin={**origin, "meal_event": {"kind": "lunch"}}, at=now,
        )
        self.assertIsNotNone(ev_cooldown)
        self.assertEqual(ev_cooldown["gate"], "persona_review_skip_cooldown")

        # Relationship-slot voluntary skips also respect voluntary skip cooldown (no relationship_event bypass!).
        self._seed_contact_row(
            app, context,
            contact_id="c-rel-1", task_id="t-rel-1", decision="skip", purpose="care",
            thought_id="relationship-thought-a", skip_reason="model_decision",
            created_at=now - timedelta(minutes=7),
        )
        self._seed_contact_row(
            app, context,
            contact_id="c-rel-2", task_id="t-rel-2", decision="skip", purpose="care",
            thought_id="relationship-thought-b", skip_reason="model_decision",
            created_at=now - timedelta(minutes=2),
        )
        rel_cooldown = app.proactive.skip_cooldown_state(
            context, purpose="care", thought_id="relationship-thought-c",
            automatic_origin={**origin, "relationship_event": {"mode": "slot", "purposes": ["care"]}}, at=now,
        )
        self.assertIsNotNone(rel_cooldown)
        self.assertEqual(rel_cooldown["gate"], "recent_skip_cooldown")

        # Fresh user input clears persona_review cooldown immediately.
        NativeConversationObservations(app.messages).capture_together(
            context, observation_id="user-msg-clear", event_id="user-msg-clear",
            text="我回来啦", at=now + timedelta(seconds=10), kind="input",
        )
        cleared = app.proactive.skip_cooldown_state(
            context, purpose="chat", thought_id="conversation-check-in",
            automatic_origin=origin, at=now + timedelta(seconds=20),
        )
        self.assertIsNone(cleared)

        # Without user input, advancing past PRE_COMPOSE_SKIP_COOLDOWN_MINUTES expires cooldown cleanly.
        expired = app.proactive.skip_cooldown_state(
            context, purpose="meal", thought_id="meal-same-thought",
            automatic_origin={**origin, "meal_event": {"kind": "lunch"}},
            at=now + timedelta(minutes=PRE_COMPOSE_SKIP_COOLDOWN_MINUTES + 1),
        )
        self.assertIsNone(expired)

        # Timestamps stored without microseconds (e.g. legacy seconds-precision ISO) must still compare cleanly!
        sec_base = (now + timedelta(hours=4)).replace(microsecond=0)
        for idx, offset in enumerate((10, 2)):
            ts_no_us = (sec_base - timedelta(minutes=offset)).isoformat(timespec="seconds")
            cid = f"c-no-us-{idx}"
            with app.runtime.transaction() as connection:
                op_id = "op-" + cid
                _seed_operation(connection, op_id, context, ts_no_us)
                connection.execute(
                    """INSERT INTO proactive_contacts
                       (contact_id, task_id, origin_key, record_json, body, payload_hash, operation_id, created_at)
                       VALUES (?, ?, ?, ?, '', 'ph', ?, ?)""",
                    (
                        cid,
                        f"t-no-us-{idx}",
                        context.key,
                        encode({
                            "decision": "skip",
                            "purpose": "chat",
                            "thought_id": "no-microsecond-thought",
                            "skip_reason": "persona_review",
                            "administrator_test": False,
                        }),
                        op_id,
                        ts_no_us,
                    ),
                )
        no_us_cd = app.proactive.skip_cooldown_state(
            context, purpose="chat", thought_id="no-microsecond-thought",
            automatic_origin=origin,
            at=sec_base - timedelta(minutes=2) + timedelta(minutes=PRE_COMPOSE_SKIP_COOLDOWN_MINUTES),
        )
        self.assertIsNotNone(no_us_cd)
        self.assertEqual(no_us_cd["gate"], "persona_review_skip_cooldown")

    async def test_proactive_kill_switch_blocks_event_sources_inflight_workers_and_pending_judges(self):
        host, _ = await self.scheduled()
        app = host.application
        context = self.contact_context()
        self.clock.advance(timedelta(seconds=120))
        row = app.contact_schedule.latest_conversation(context)

        # Case 1: Disable master switch (enabled=False) while automatic_enabled=True.
        self.settings(app, {"enabled": False, "automatic_enabled": True}).unwrap()
        with patch.object(app.contact_schedule.meal_events, "select", side_effect=AssertionError("producer must not run")):
            self.assertIsNone(app.contact_schedule._plan(row, self.clock.now()))
        diag = app.contact_schedule.diagnostic_for(context, at=self.clock.now(), host_state="running")
        self.assertEqual(diag["evaluation"]["reason_code"], "contact_settings_disabled")

        # Mobile location origin must also be blocked immediately when enabled=False.
        with self.assertRaises(Exception) as loc_err:
            app.contact_schedule.reality_location_origin(
                context, self.clock.now(), captured_at=1000.0,
                source_id="reality-location-1", place_fingerprint="home",
            )
        self.assertEqual(loc_err.exception.code, "proactive_disabled")

        # In-flight _run() with pending event source must abort BEFORE prepare() and BEFORE contact().
        before_tasks = app.runtime.read_one("SELECT COUNT(*) FROM execution_tasks", ())[0]
        now = self.clock.now()
        opp = Opportunity("opp-inflight", context.scope, now, now + timedelta(minutes=5))
        fake_plan = (context, opp, (), "原角色人格提示", {"batch_id": row["batch_id"], "news_pending": {"id": "n1"}})
        with patch.object(app.contact_schedule.news_events, "prepare", side_effect=AssertionError("prepare must not run")):
            res = await app.contact_schedule._run(fake_plan)
        self.assertIsNone(res)
        self.assertEqual(app.runtime.read_one("SELECT COUNT(*) FROM execution_tasks", ())[0], before_tasks)

        # Direct ProactiveContacts.contact() must refuse non-admin calls BEFORE submitting any task.
        thought = Thought("t-kill", opp, ThoughtKind.CONVERSATION, "hi", EvidenceSnapshot(context.scope, now, ()), 1.0)
        direct = await app.proactive.contact(
            context, opp, (ContactIntent("chat", thought),),
            role_instruction="原角色人格提示", selection_seed="kill-1",
            automatic_origin={"batch_id": row["batch_id"], "role_hash": digest("原角色人格提示")},
        )
        self.assertEqual(direct.failure.code, "proactive_disabled")
        self.assertEqual(app.runtime.read_one("SELECT COUNT(*) FROM execution_tasks", ())[0], before_tasks)

        # Administrator diagnostic test must STILL succeed even while enabled=False.
        admin_opp = Opportunity("opp-admin-ok", context.scope, now, now + timedelta(minutes=5))
        admin_thought = Thought("t-admin-ok", admin_opp, ThoughtKind.CONVERSATION, "diag", EvidenceSnapshot(context.scope, now, ()), 1.0)
        admin_res = await app.proactive.contact(
            context, admin_opp, (ContactIntent("chat", admin_thought),),
            role_instruction="原角色人格提示", selection_seed="admin-kill-bypass",
            administrator_test=True,
        )
        self.assertTrue(admin_res.is_success, admin_res.failure)

        # Case 2: Disable automatic_enabled=False while enabled=True -> blocks automatic + pending judges!
        self.settings(app, {"enabled": True, "automatic_enabled": False}).unwrap()
        direct_auto = await app.proactive.contact(
            context, opp, (ContactIntent("chat", thought),),
            role_instruction="原角色人格提示", selection_seed="kill-2",
            automatic_origin={"batch_id": row["batch_id"], "role_hash": digest("原角色人格提示")},
        )
        self.assertEqual(direct_auto.failure.code, "contact_automatic_disabled")

        # Seed TWO queued judge_pending drafts on the same (thought_id, purpose); _prepare_judges must
        # withhold both as skip_reason="proactive_disabled" (never "persona_review") so re-enabling
        # proactive within 120 minutes does NOT trigger a false persona_review cooldown!
        judge_specs = (
            ("contact-jp-kill-1", "contact-judge-kill-1", "op-k1"),
            ("contact-jp-kill-2", "contact-judge-kill-2", "op-k2"),
        )
        with app.runtime.transaction() as connection:
            for cid, jtid, opid in judge_specs:
                _seed_operation(connection, opid, context, stamp(now))
                connection.execute(
                    """INSERT INTO proactive_contacts
                       (contact_id, task_id, origin_key, record_json, body, payload_hash, operation_id, created_at)
                       VALUES (?, ?, ?, ?, 'draft body', 'ph-k', ?, ?)""",
                    (
                        cid,
                        "task-" + cid,
                        context.key,
                        encode({
                            "decision": "judge_pending",
                            "purpose": "chat",
                            "thought_id": "kill-switch-no-pollute",
                            "administrator_test": False,
                            "automatic_origin": {"batch_id": row["batch_id"]},
                            "judge": {"state": "pending", "task_id": jtid},
                        }),
                        opid,
                        stamp(now),
                    ),
                )
        for cid, jtid, _ in judge_specs:
            app.tasks.submit(
                TaskSpec(jtid, context, JUDGE_KIND, "req-" + cid, cid, now, now + timedelta(minutes=5))
            ).unwrap()
        # Register JUDGE_KIND in router profiles for _prepare_judges to inspect it.
        from companion_v2.proactive.service import persona_judge_profile
        app.gateway.router.profiles = {**app.gateway.router.profiles, JUDGE_KIND: persona_judge_profile("primary")}
        spawn = app.contact_schedule._prepare_judges(now, 2, 0, frozenset())
        self.assertEqual(spawn, ())
        for cid, jtid, _ in judge_specs:
            judge_task_row = app.runtime.read_one("SELECT state FROM execution_tasks WHERE task_id = ?", (jtid,))
            self.assertEqual(judge_task_row["state"], "cancelled")
            contact_after = json.loads(
                app.runtime.read_one("SELECT record_json FROM proactive_contacts WHERE contact_id = ?", (cid,))["record_json"]
            )
            self.assertEqual(contact_after["decision"], "skip")
            self.assertEqual(contact_after["skip_reason"], "proactive_disabled")
            self.assertEqual(contact_after["judge"]["failure"], "proactive_disabled")

        # Re-enabling proactive immediately must NOT suffer a spurious persona_review cooldown!
        self.settings(app, {"enabled": True, "automatic_enabled": True}).unwrap()
        self.assertIsNone(
            app.proactive.skip_cooldown_state(
                context,
                purpose="chat",
                thought_id="kill-switch-no-pollute",
                automatic_origin={"batch_id": row["batch_id"]},
                at=now + timedelta(minutes=1),
            )
        )

    async def test_periodic_retention_scheduler_auto_evict_and_left_join_resilience(self):
        host, _ = await self.scheduled()
        app = host.application
        context = self.contact_context()
        old_time = self.clock.now() - timedelta(days=45)
        old_iso = stamp(old_time)

        # Insert a 45-day-old terminal task (prunable), a 20-day-old terminal task (preserved by 30d TTL floor),
        # a delivered proactive_contact referencing the 45-day-old task, and today's billing task.
        mid_time = self.clock.now() - timedelta(days=20)
        mid_iso = stamp(mid_time)
        today_iso = stamp(self.clock.now())
        today_period = self.clock.now().date().isoformat()
        acct_key = digest(["installation", [context.scope.installation_id], today_period])
        with app.runtime.transaction() as connection:
            _seed_operation(connection, "op-o", context, old_iso)
            connection.execute(
                """INSERT INTO execution_tasks
                   (task_id, origin_key, kind, lane, dedupe_key, request_hash, revision, state,
                    generation, attempt_no, attempt_id, next_run_at, deadline_at, created_at, updated_at, record_json)
                   VALUES ('old-prunable-1', ?, 'proactive.compose', 'background', 'dk-old-1', 'rh-old-1',
                           2, 'succeeded', 1, 1, NULL, ?, ?, ?, ?, ?)""",
                (context.key, old_iso, stamp(old_time + timedelta(minutes=5)), old_iso, old_iso, encode({"reason": "owner_result"})),
            )
            connection.execute(
                """INSERT INTO execution_tasks
                   (task_id, origin_key, kind, lane, dedupe_key, request_hash, revision, state,
                    generation, attempt_no, attempt_id, next_run_at, deadline_at, created_at, updated_at, record_json)
                   VALUES ('mid-20d-keep', ?, 'proactive.compose', 'background', 'dk-mid-1', 'rh-mid-1',
                           2, 'succeeded', 1, 1, NULL, ?, ?, ?, ?, ?)""",
                (context.key, mid_iso, stamp(mid_time + timedelta(minutes=5)), mid_iso, mid_iso, encode({"reason": "owner_result"})),
            )
            connection.execute(
                """INSERT INTO execution_tasks
                   (task_id, origin_key, kind, lane, dedupe_key, request_hash, revision, state,
                    generation, attempt_no, attempt_id, next_run_at, deadline_at, created_at, updated_at, record_json)
                   VALUES ('today-billing-1', ?, 'proactive.compose', 'background', 'dk-today-1', 'rh-today-1',
                           2, 'succeeded', 1, 1, 'att-today-1', ?, ?, ?, ?, ?)""",
                (context.key, today_iso, stamp(self.clock.now() + timedelta(minutes=5)), today_iso, today_iso, encode({"reason": "owner_result"})),
            )
            connection.execute(
                "INSERT INTO execution_attempts VALUES ('att-today-1', 'today-billing-1', 1, 1, 'background', 'proactive.compose', ?, ?, 0, ?, '{}')",
                (context.key, context.scope.key, stamp(self.clock.now() + timedelta(minutes=5))),
            )
            connection.execute("INSERT INTO model_requests VALUES ('today-billing-1', 'rh-today-1', '{}', ?)", (today_iso,))
            connection.execute("INSERT OR IGNORE INTO model_budget_accounts VALUES (?, 'ph-b', 100000, 100000, 0, 0, 0, 0)", (acct_key,))
            connection.execute(
                """INSERT INTO model_calls
                   (call_id, task_id, attempt_id, position, state, provider_json,
                    reserved_tokens, reserved_cost, actual_tokens, actual_cost, receipt_ref, started_at, finished_at)
                   VALUES ('call-today-1', 'today-billing-1', 'att-today-1', 0, 'generated', '{}', 200, 20, 180, 18, 'rcpt-1', ?, ?)""",
                (today_iso, today_iso),
            )
            connection.execute("INSERT INTO model_call_accounts VALUES ('call-today-1', ?)", (acct_key,))
            connection.execute(
                """INSERT INTO proactive_contacts
                   (contact_id, task_id, origin_key, record_json, body, payload_hash, operation_id, created_at)
                   VALUES ('c-old-delivered', 'old-prunable-1', ?, ?, 'hello', 'ph-o', 'op-o', ?)""",
                (context.key, encode({"decision": "send", "purpose": "chat", "administrator_test": False}), old_iso),
            )
            connection.execute(
                """INSERT INTO background_deliveries
                   (delivery_id, owner, origin_key, request_json, payload_hash, sender_json, task_id, state, delivered_at)
                   VALUES ('d-old-delivered', 'proactive.contact', ?, ?, 'ph-o', '{}', 'old-prunable-1', 'delivered', ?)""",
                (context.key, encode({"source_ref": "c-old-delivered"}), stamp(self.clock.now())),
            )

        # Layer C: periodic telemetry retention prunes the 45-day-old task while honoring the 30d TTL floor and today's billing.
        retention_result = app._run_periodic_telemetry_retention()
        self.assertGreaterEqual(retention_result["task_prune"]["tasks_deleted"], 1)
        self.assertIsNone(app.runtime.read_one("SELECT 1 FROM execution_tasks WHERE task_id = 'old-prunable-1'", ()))
        self.assertIsNotNone(app.runtime.read_one("SELECT 1 FROM execution_tasks WHERE task_id = 'mid-20d-keep'", ()))
        self.assertIsNotNone(app.runtime.read_one("SELECT 1 FROM execution_tasks WHERE task_id = 'today-billing-1'", ()))
        acct_usage = app.gateway.ledger.plugin_account_usage(acct_key)
        self.assertEqual((acct_usage["spent_tokens"], acct_usage["spent_cost"]), (180, 18))

        # ContactBudget.delivery_usage() MUST still count the delivered contact after its task was pruned (LEFT JOIN!).
        prefs = app.proactive.preferences.read(context, observed_at=self.clock.now()).unwrap()
        usage = app.proactive.budget.delivery_usage(context, prefs, self.clock.now())
        self.assertGreaterEqual(usage["session"]["delivered"], 1)

        # OutboundDelivery.settle() & recover_dispatches() handle pending/dispatched deliveries whose task was absent (LEFT JOIN!).
        with app.runtime.transaction() as connection:
            _seed_operation(connection, "op-disp-orphan", context, today_iso)
            connection.execute(
                """INSERT INTO background_deliveries
                   (delivery_id, owner, origin_key, request_json, payload_hash, sender_json, task_id, state)
                   VALUES ('d-orphan-pending', 'proactive.contact', ?, '{}', 'ph-x', '{}', 'missing-task-id', 'pending')""",
                (context.key,),
            )
            connection.execute(
                """INSERT INTO background_deliveries
                   (delivery_id, owner, origin_key, request_json, payload_hash, sender_json, task_id, state, operation_id, dispatched_at)
                   VALUES ('d-orphan-dispatched', 'proactive.contact', ?, '{}', 'ph-y', '{}', 'missing-task-id-2', 'dispatched', 'op-disp-orphan', ?)""",
                (context.key, today_iso),
            )
        settled = app.outbound.settle(limit=16)
        self.assertGreaterEqual(settled, 1)
        settled_row = app.runtime.read_one(
            "SELECT state, reason FROM background_deliveries WHERE delivery_id = 'd-orphan-pending'", ()
        )
        self.assertEqual((settled_row["state"], settled_row["reason"]), ("cancelled", "task_pruned"))
        recovered_dispatches = app.outbound.recover_dispatches(limit=16).unwrap()
        self.assertIn("d-orphan-dispatched", recovered_dispatches)
        recovered_row = app.runtime.read_one(
            "SELECT state FROM background_deliveries WHERE delivery_id = 'd-orphan-dispatched'", ()
        )
        self.assertEqual(recovered_row["state"], "unknown")

        # BudgetLedger LEFT JOIN queries (plugin_account_usage, released_usage, reservation_sources)
        # must still return full billing stats even when execution_tasks has no matching row.
        from companion_v2.model_gateway.models import RELEASE_RECEIPT_PREFIX
        orphan_acct = "acct-left-join-check"
        raw_conn = app.runtime._require_connection()
        raw_conn.execute("PRAGMA foreign_keys = OFF")
        try:
            with app.runtime.transaction() as connection:
                connection.execute("INSERT OR IGNORE INTO model_budget_accounts VALUES (?, 'ph-lj', 100000, 100000, 0, 0, 0, 0)", (orphan_acct,))
                connection.execute(
                    """INSERT INTO model_calls
                       (call_id, task_id, attempt_id, position, state, provider_json,
                        reserved_tokens, reserved_cost, actual_tokens, actual_cost, receipt_ref, started_at, finished_at)
                       VALUES ('call-orphan-spent', 'pruned-task-1', 'pruned-att-1', 0, 'generated', '{}', 300, 30, 250, 25, 'rcpt-lj', ?, ?)""",
                    (today_iso, today_iso),
                )
                connection.execute(
                    """INSERT INTO model_calls
                       (call_id, task_id, attempt_id, position, state, provider_json,
                        reserved_tokens, reserved_cost, actual_tokens, actual_cost, receipt_ref, started_at, finished_at)
                       VALUES ('call-orphan-released', 'pruned-task-2', 'pruned-att-2', 0, 'unknown', '{}', 120, 12, NULL, NULL, ?, ?, ?)""",
                    (RELEASE_RECEIPT_PREFIX + "expired", today_iso, today_iso),
                )
                connection.execute(
                    """INSERT INTO model_calls
                       (call_id, task_id, attempt_id, position, state, provider_json,
                        reserved_tokens, reserved_cost, actual_tokens, actual_cost, receipt_ref, started_at, finished_at)
                       VALUES ('call-orphan-held', 'pruned-task-3', 'pruned-att-3', 0, 'reserved', '{}', 90, 9, NULL, NULL, NULL, ?, NULL)""",
                    (today_iso,),
                )
                for cid in ("call-orphan-spent", "call-orphan-released", "call-orphan-held"):
                    connection.execute("INSERT INTO model_call_accounts VALUES (?, ?)", (cid, orphan_acct))
            lj_usage = app.gateway.ledger.plugin_account_usage(orphan_acct)
            self.assertEqual(
                (lj_usage["spent_tokens"], lj_usage["spent_cost"], lj_usage["held_tokens"], lj_usage["held_cost"]),
                (250, 25, 90, 9),
            )
            lj_released = app.gateway.ledger.released_usage(orphan_acct)
            self.assertEqual((lj_released["calls"], lj_released["tokens"], lj_released["cost_microusd"]), (1, 120, 12))
            lj_sources = app.gateway.ledger.reservation_sources(orphan_acct)
            self.assertEqual(len(lj_sources), 1)
            self.assertEqual((lj_sources[0]["kind"], lj_sources[0]["held_tokens"]), ("unknown", 90))
            with app.runtime.transaction() as connection:
                connection.execute("DELETE FROM model_call_accounts WHERE account_key = ?", (orphan_acct,))
                connection.execute("DELETE FROM model_calls WHERE call_id IN ('call-orphan-spent', 'call-orphan-released', 'call-orphan-held')")
                connection.execute("DELETE FROM model_budget_accounts WHERE account_key = ?", (orphan_acct,))
        finally:
            raw_conn.execute("PRAGMA foreign_keys = ON")

        # Layer C scheduler guard: when retained >= retained_tasks with prunable terminal rows,
        # advance() auto-evicts and stays running instead of blocking with task_storage_full!
        retained = app.runtime.read_one("SELECT COUNT(*) FROM execution_tasks", ())[0]
        self.assertGreater(retained, 0)
        new_limits = replace(app.tasks.limits, retained_tasks=retained)
        with app.runtime.transaction() as connection:
            connection.execute(
                "UPDATE task_supervisor SET limits_json = ? WHERE singleton = 1",
                (encode(new_limits),),
            )
        with patch.object(app.tasks, "limits", new_limits):
            app.contact_schedule.advance()
        diag = app.contact_schedule.diagnostic_for(context, at=self.clock.now(), host_state="running")
        self.assertNotEqual(diag["scheduler"]["reason_code"], "task_storage_full")
        self.assertLess(app.runtime.read_one("SELECT COUNT(*) FROM execution_tasks", ())[0], retained)


class TickOffloadRaceAndBootGraceTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    """Verify state scan/apply race rollback and cold-start binding grace observability."""

    async def ready(self):
        from tests.test_role_state import StateMaintenanceTests
        return await StateMaintenanceTests.ready(self)

    async def test_apply_state_rolls_back_next_at_when_concurrent_worker_appears(self):
        _, app, context, _ = await self.ready()
        sm = app.state_maintenance
        original_next_at = stamp(self.clock.now())
        schedule_key = role_schedule_key(context)
        with self.runtime.transaction() as connection:
            connection.execute(
                "UPDATE role_state_schedules SET next_at = ? WHERE context_key = ?",
                (original_next_at, schedule_key),
            )
        sm._scan_after = None
        staged = stage_state_maintenance(sm)
        self.assertIsNotNone(staged)
        self.assertEqual(staged.kind, "offload")

        scanned = staged.scan()
        self.assertIsNotNone(scanned[0])
        pushed = self.runtime.read_one(
            "SELECT next_at FROM role_state_schedules WHERE context_key = ?", (schedule_key,)
        )["next_at"]
        self.assertGreater(pushed, original_next_at)

        # Simulate a concurrent worker appearing between scan_state and apply_state.
        sm.workers[context.key] = object()
        try:
            staged.apply(scanned)
        finally:
            sm.workers.pop(context.key, None)

        restored = self.runtime.read_one(
            "SELECT next_at FROM role_state_schedules WHERE context_key = ?", (schedule_key,)
        )["next_at"]
        self.assertEqual(restored, original_next_at)

        # Simulate cancellation between scan_state and apply_state -> cleanup_state restores next_at.
        sm._scan_after = None
        staged_cancel = stage_state_maintenance(sm)
        scanned_cancel = staged_cancel.scan()
        self.assertIsNotNone(scanned_cancel[0])
        staged_cancel.cleanup()
        restored_cancel = self.runtime.read_one(
            "SELECT next_at FROM role_state_schedules WHERE context_key = ?", (schedule_key,)
        )["next_at"]
        self.assertEqual(restored_cancel, original_next_at)

    async def test_cold_start_boot_grace_defers_transient_binding_waiting_log(self):
        _, app, context, _ = await self.ready()
        sm = app.state_maintenance
        schedule_key = role_schedule_key(context)
        with self.runtime.transaction() as connection:
            connection.execute(
                "UPDATE role_state_schedules SET next_at = ?, result_json = NULL WHERE context_key = ?",
                (stamp(self.clock.now()), schedule_key),
            )
        sm.bindings.clear()
        sm._scan_after = None

        # Within the 2-second boot grace window, async staged scan defers silently without scary warning/waiting write.
        app._started_monotonic = monotonic()
        staged = stage_state_maintenance(sm)
        self.assertEqual(staged.scan(), (None, False))
        self.assertIsNone(
            self.runtime.read_one("SELECT result_json FROM role_state_schedules WHERE context_key = ?", (schedule_key,))["result_json"]
        )

        # Once past the boot grace window, missing binding is recorded normally.
        app._started_monotonic = monotonic() - 10.0
        staged_after = stage_state_maintenance(sm)
        staged_after.scan()
        waiting = json.loads(
            self.runtime.read_one("SELECT result_json FROM role_state_schedules WHERE context_key = ?", (schedule_key,))["result_json"]
        )
        self.assertEqual(waiting["code"], "state_role_context_unavailable")


class InFlightJudgeKillSwitchTests(JudgeFixture, unittest.IsolatedAsyncioTestCase):
    """Verify disabling proactive while a persona judge call is in flight blocks delivery."""

    async def test_inflight_judge_aborts_delivery_when_kill_switch_flipped_mid_flight(self):
        host = await self.judged_host()
        app = host.application

        async def disable_mid_flight(_envelope):
            self.settings(app, {"enabled": False, "automatic_enabled": False}).unwrap()
            return answered('{"decision":"send","score":95,"reason":"符合当前人格"}')

        self.judge_behavior = disable_mid_flight
        record = await self.judged(app)

        self.assertEqual(len(self.judge_calls), 1)
        self.assertEqual(record["decision"], "skip")
        self.assertEqual(record["skip_reason"], "proactive_disabled")
        self.assertEqual(record["parts"], [])
        self.assertEqual(self.deliveries(app), ())


if __name__ == "__main__":
    unittest.main()
