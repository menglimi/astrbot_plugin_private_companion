"""End-to-end tests ensuring style_context.contributions() never writes inside read_snapshot()."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import logging
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from companion_v2.conversation.foreground import PromptMaterial, SealedForegroundContext
from companion_v2.conversation.style_context import ConversationExpressionStyleContext
from companion_v2.execution.models import digest, stamp
from companion_v2.expression import feedback, style_rotation
from companion_v2.foundation.refs import AudienceRef, RoleOwnerRef, SubjectKind, SubjectRef
from companion_v2.proactive.service import ProactiveContacts
from companion_v2.sources.dependencies import validation_batch
from companion_v2.storage.runtime import StorageRuntime
from tests.test_management_access import INSTALLATION, ROLE, SCOPE


NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)


class _WarningCapture(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.WARNING)
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


class StyleSnapshotDeferredStagingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="companion-v2-style-snapshot-")
        self.addCleanup(self.temporary.cleanup)
        self.runtime = StorageRuntime.open(
            data_root=Path(self.temporary.name) / "data",
            installation_id=INSTALLATION,
        )
        self.addCleanup(self.runtime.close)
        self.owner = RoleOwnerRef(SCOPE.installation_id, SCOPE.bot_id, ROLE.subject_id)
        self.owner_key = digest(self.owner)
        self.scope_key = digest(SCOPE)
        user_subject = SubjectRef(INSTALLATION, SubjectKind.HUMAN, "user-a")
        self.context = SimpleNamespace(
            key="ctx:" + self.scope_key,
            scope=SCOPE,
            actor=SimpleNamespace(subject=user_subject),
            audience=AudienceRef(SCOPE, (user_subject,)),
            role_binding=SimpleNamespace(role=ROLE),
        )
        catalog = SimpleNamespace(runtime=self.runtime, role_owner=lambda _context: self.owner)
        self.style_context = ConversationExpressionStyleContext(catalog)
        self.signal_id = "expression-run:snapshot-test:signal:0"
        self._write_adopted_shared_rule(self.signal_id, run_id="expression-run:snapshot-test")

    def _write_adopted_shared_rule(self, signal_id: str, *, run_id: str) -> None:
        sample_json = json.dumps(
            {
                "source_kind": "shared_pack",
                "opened_at": stamp(NOW - timedelta(hours=1)),
                "closed_at": stamp(NOW - timedelta(minutes=10)),
                "handles": [],
                "characters": 0,
            },
            ensure_ascii=False,
        )
        with self.runtime.transaction() as connection:
            connection.execute(
                """INSERT INTO expression_style_runs
                (run_id, owner_key, scope_key, sample_json, material_hash, summary, state, created_at, decided_at)
                VALUES (?, ?, ?, ?, 'sample-hash', '快照测试规则', 'decided', ?, ?)""",
                (run_id, self.owner_key, self.scope_key, sample_json, stamp(NOW), stamp(NOW)),
            )
            connection.execute(
                """INSERT INTO expression_style_signals
                (signal_id, run_id, owner_key, scope_key, dimension, observation, proposal, confidence,
                 evidence_json, state, created_at, decided_at, decided_by, decision_key, ordinal)
                VALUES (?, ?, ?, ?, 'diction', '问候语短促轻松', '用自然轻松的短句开头', 0.85,
                        '[]', 'adopted', ?, ?, 'operator', 'adopted', 0)""",
                (signal_id, run_id, self.owner_key, self.scope_key, stamp(NOW), stamp(NOW)),
            )

    def _capture_snapshot(self) -> dict:
        with patch(
            "companion_v2.expression.configuration.application_subject_allowed_for_context",
            return_value=True,
        ):
            snapshot = self.style_context.capture(self.context, NOW)
        self.assertEqual(snapshot["state"], "ready", snapshot)
        self.assertEqual([ref["signal_id"] for ref in snapshot["references"]], [self.signal_id])
        return snapshot

    def test_contributions_inside_read_snapshot_performs_zero_writes_and_stages_after_exit(self) -> None:
        snapshot = self._capture_snapshot()
        batch_id = "snapshot-deferred-batch-1"
        staged_ids: list[str] = []

        style_logger = logging.getLogger("companion_v2.conversation.style_context")
        capture = _WarningCapture()
        style_logger.addHandler(capture)
        self.addCleanup(style_logger.removeHandler, capture)

        # Even when legacy callers pass batch_id inside runtime.read_snapshot()
        # or validation_batch(), contributions() must remain strictly read-only.
        with self.runtime.read_snapshot():
            with validation_batch(self.runtime, NOW):
                materials = self.style_context.contributions(
                    snapshot,
                    self.context,
                    NOW,
                    batch_id=batch_id,
                    on_injection=staged_ids.extend,
                )

        self.assertEqual(capture.records, [], "no StorageOpenError warning may be logged inside read_snapshot()")
        rule_items = [item for item in materials if item.purpose == "expression_style_rule"]
        self.assertEqual(len(rule_items), 1)
        self.assertEqual(staged_ids, [self.signal_id])

        # Verify nothing was written to runtime_metadata during the read snapshot.
        self.assertIsNone(
            self.runtime.read_one(
                "SELECT value FROM runtime_metadata WHERE key = ?",
                (feedback.injection_key(batch_id),),
            )
        )

        # Outer caller exits read_snapshot() and performs staging + delivery accounting.
        self.style_context.stage_injection(
            self.context,
            batch_id=batch_id,
            signal_ids=staged_ids,
            at=NOW,
        )
        staged_row = self.runtime.read_one(
            "SELECT value FROM runtime_metadata WHERE key = ?",
            (feedback.injection_key(batch_id),),
        )
        self.assertIsNotNone(staged_row)
        self.assertEqual(json.loads(staged_row["value"])["signal_ids"], [self.signal_id])

        with self.runtime.transaction() as connection:
            self.style_context.confirm_delivery(
                connection,
                batch_id=batch_id,
                context=self.context,
                delivered_at=NOW + timedelta(seconds=2),
            )
        self.assertEqual(style_rotation.usage(self.runtime, self.owner_key, self.scope_key)[self.signal_id][0], 1)

        with self.runtime.transaction() as connection:
            consumed = self.style_context.consume_feedback(
                connection,
                context=self.context,
                text="别这么说",
                received_at=NOW + timedelta(seconds=5),
            )
        self.assertEqual(consumed["signal"], "negative")
        self.assertEqual(consumed["updated_rules"], 1)

    def test_stage_request_stages_valid_rules_and_skips_non_json_payloads(self) -> None:
        snapshot = self._capture_snapshot()
        with self.runtime.read_snapshot():
            materials = self.style_context.contributions(
                snapshot,
                self.context,
                NOW,
                batch_id="legacy-ignored-batch",
            )
        self.assertIsNone(
            self.runtime.read_one(
                "SELECT value FROM runtime_metadata WHERE key = ?",
                (feedback.injection_key("legacy-ignored-batch"),),
            )
        )
        prompt_materials = tuple(
            PromptMaterial(item.owner, item.purpose, item.payload) for item in materials
        ) + (
            PromptMaterial("role.expression", "expression_style_rule", "非 JSON 占位文案"),
        )
        request = SimpleNamespace(context=SealedForegroundContext(prompt_materials, (), ()))
        self.style_context.stage_request(request, self.context, batch_id="request-stage-batch", at=NOW)
        staged_row = self.runtime.read_one(
            "SELECT value FROM runtime_metadata WHERE key = ?",
            (feedback.injection_key("request-stage-batch"),),
        )
        self.assertIsNotNone(staged_row)
        self.assertEqual(json.loads(staged_row["value"])["signal_ids"], [self.signal_id])

    def test_proactive_expression_materials_is_read_only_inside_read_snapshot(self) -> None:
        snapshot = self._capture_snapshot()
        service = ProactiveContacts.__new__(ProactiveContacts)
        service.runtime = self.runtime
        service.expression_context = self.style_context
        service.tasks = SimpleNamespace(now=lambda: NOW)
        job = SimpleNamespace(
            expression_style=snapshot,
            context=self.context,
            administrator_test=False,
        )

        style_logger = logging.getLogger("companion_v2.conversation.style_context")
        capture = _WarningCapture()
        style_logger.addHandler(capture)
        self.addCleanup(style_logger.removeHandler, capture)

        collected: list[str] = []
        with self.runtime.read_snapshot():
            materials = service._expression_materials(
                job,
                "contact-snapshot-1",
                on_injection=collected.extend,
            )

        self.assertEqual(capture.records, [])
        self.assertEqual(collected, [self.signal_id])
        self.assertEqual(len([m for m in materials if m.purpose == "expression_style_rule"]), 1)
        self.assertIsNone(
            self.runtime.read_one(
                "SELECT value FROM runtime_metadata WHERE key = ?",
                (feedback.injection_key("contact-snapshot-1"),),
            )
        )


if __name__ == "__main__":
    unittest.main()
