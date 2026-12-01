"""Unit tests for PR-PC-22: hot-path validation_batch reuse and journal derivative/ancestry deduplication."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from tests import astrbot_data_root  # noqa: F401
from astrbot_host.core_reply_context import _capture_materials
from astrbot_host.qzone_life_publish import QzoneLifePublisher
from companion_v2.execution.models import TaskContext, TaskError, digest
from companion_v2.execution.service import TaskSupervisor
from companion_v2.foundation.refs import (
    AudienceRef,
    RoleOwnerRef,
    ScopeKind,
    ScopeRef,
    SubjectKind,
    SubjectRef,
)
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding
from companion_v2.role_work.growth.context import RoleGrowthContextReader
from companion_v2.role_work.growth.ledger import PersistentRoleGrowthLedger
from companion_v2.role_work.growth.management import RoleGrowthManagement
from companion_v2.role_work.journal.models import (
    JournalContext,
    JournalDraft,
    JournalKey,
    JournalKind,
    JournalOrigin,
    JournalRef,
)
from companion_v2.sources.dependencies import active_validation_batch, validation_batch
from companion_v2.storage.runtime import StorageRuntime
from tests.test_role_life_context import LifeContextFixture
from tests.test_management_access import NOW


def _make_context(inst: str = "pc22-inst") -> TaskContext:
    scope = ScopeRef(inst, "onebot", ScopeKind.PRIVATE, "u-1", "bot-1", "acc-1", "conv-1", "sess-1")
    principal = AuthenticatedHostPrincipal(inst, "host-1", "onebot", "u-1", "bot-1", "acc-1")
    actor = ResolvedIdentity(principal, SubjectRef(inst, SubjectKind.HUMAN, "human-1"), "bind-1", 1, 1)
    role = SubjectRef(inst, SubjectKind.BOT, "role-1")
    return TaskContext(actor, RoleBinding(scope, role, 1), AudienceRef(scope, (actor.subject,)))


class Pc22LifeContextBatchTests(LifeContextFixture):
    def test_life_context_candidates_batches_validation_and_avoids_double_journal_validation(self):
        # Publish 6 shared sources and 6 chained diaries (each depending on previous diary + cumulative sources).
        src_refs = [self.event(f"src-{i}").source for i in range(6)]
        prev_ref: JournalRef | None = None
        for day_idx in range(6):
            local_date = (NOW - timedelta(days=6 - day_idx)).date().isoformat()
            key = JournalKey(self.owner, JournalKind.DIARY, local_date)
            jctx = JournalContext(key, self.context.scope, "UTC")
            draft = JournalDraft(
                context=jctx,
                origin=JournalOrigin.GENERATED,
                form="diary",
                body=f"diary body day {day_idx}",
                sources=tuple(src_refs[: day_idx + 1]),
                journals=(prev_ref,) if prev_ref is not None else (),
            )
            receipt = self.journal.save(
                draft,
                operation_id=f"op-save-{day_idx}",
                expected_revision=0,
                observed_at=NOW,
            )
            prev_ref = JournalRef(key, receipt.head.revision)

        validate_calls = 0
        aud_calls = 0
        deriv_calls_with_entry = 0
        deriv_calls_total = 0
        orig_validated = self.journal._validated
        orig_validate_aud = self.journal.sources.validate_reference_for_audience
        orig_derivatives = self.journal.derivatives

        def spy_validated(*args, **kwargs):
            nonlocal validate_calls
            validate_calls += 1
            return orig_validated(*args, **kwargs)

        def spy_validate_aud(*args, **kwargs):
            nonlocal aud_calls
            aud_calls += 1
            return orig_validate_aud(*args, **kwargs)

        def spy_derivatives(*args, **kwargs):
            nonlocal deriv_calls_with_entry, deriv_calls_total
            deriv_calls_total += 1
            if kwargs.get("_validated_entry") is not None:
                deriv_calls_with_entry += 1
            return orig_derivatives(*args, **kwargs)

        with (
            patch.object(self.journal, "_validated", side_effect=spy_validated),
            patch.object(self.journal.sources, "validate_reference_for_audience", side_effect=spy_validate_aud),
            patch.object(self.journal, "derivatives", side_effect=spy_derivatives),
        ):
            candidates = self.reader.candidates(self.context, NOW)

        self.assertEqual(len(candidates.variants), 6)
        # Every journal.derivatives() call receives _validated_entry=entry (zero double validation).
        self.assertEqual(deriv_calls_total, 6)
        self.assertEqual(deriv_calls_with_entry, 6)
        # _validated called once per journal (6), NOT twice (12)!
        self.assertEqual(validate_calls, 6)
        # With audience cache + validation_batch, 6 chained diaries referencing 6 cumulative sources
        # validate each source once (6 calls) instead of O(N^2) (~56 calls without batch/cache).
        self.assertLessEqual(aud_calls, 8)

        # Verify fail-closed: revoking src-0 invalidates all chained diaries that depend on it.
        self.journal.sources.revoke(src_refs[0], expected_governance_revision=1, observed_at=NOW).unwrap()
        after_revoke = self.reader.candidates(self.context, NOW)
        self.assertEqual(after_revoke.variants, ())
        self.assertEqual(after_revoke.skipped, 6)

    def test_audience_cache_enforces_64_entry_dependency_limit_across_cached_subdags(self):
        src_ref = self.event("src-limit").source
        next_day_offset = 1

        def save_diary(label: str, journals: tuple[JournalRef, ...] = ()) -> JournalRef:
            nonlocal next_day_offset
            local_date = (NOW - timedelta(days=next_day_offset)).date().isoformat()
            next_day_offset += 1
            key = JournalKey(self.owner, JournalKind.DIARY, local_date)
            draft = JournalDraft(
                context=JournalContext(key, self.context.scope, "UTC"),
                origin=JournalOrigin.GENERATED,
                form="diary",
                body=f"diary {label}",
                sources=(src_ref,),
                journals=journals,
            )
            receipt = self.journal.save(
                draft,
                operation_id=f"op-limit-{label}-{next_day_offset}",
                expected_revision=0,
                observed_at=NOW,
            )
            return JournalRef(key, receipt.head.revision)

        def build_chain(prefix: str, length: int) -> list[JournalRef]:
            refs: list[JournalRef] = []
            prev: JournalRef | None = None
            for i in range(length):
                ref = save_diary(f"{prefix}-{i}", (prev,) if prev is not None else ())
                refs.append(ref)
                prev = ref
            return refs

        # Disjoint chains A (40 nodes) and B (40 nodes) -> Root -> [A, B] has 81 ancestors (> 64).
        chain_a = build_chain("a", 40)
        chain_b = build_chain("b", 40)
        root_ab = save_diary("root-ab", (chain_a[-1], chain_b[-1]))

        # Chain C (63 nodes) + 2 fresh leaves -> Root -> [C1, C2, Chain63] has 66 ancestors (> 64).
        chain_63 = build_chain("c63", 63)
        fresh_1 = save_diary("fresh-1")
        fresh_2 = save_diary("fresh-2")
        root_66 = save_diary("root-66", (fresh_1, fresh_2, chain_63[-1]))

        # Small child (2 ancestors) from Chain63 combined with disjoint 50-node chain -> 53 <= 64.
        chain_50 = build_chain("d50", 50)
        root_53 = save_diary("root-53", (chain_63[1], chain_50[-1]))

        # Exact boundary: 32 + 31 + 1 = 64 ancestors (<= 64).
        root_64 = save_diary("root-64", (chain_a[31], chain_b[30]))

        with self.runtime.read_snapshot(), validation_batch(self.runtime, NOW):
            # Warm cache with A (40) and B (40).
            self.journal.get_for_audience(
                chain_a[-1].key, scope=self.context.scope, recipient=self.context.actor.subject, observed_at=NOW
            )
            self.journal.get_for_audience(
                chain_b[-1].key, scope=self.context.scope, recipient=self.context.actor.subject, observed_at=NOW
            )
            # Repro A: composing two cached sub-DAGs totaling 81 (> 64) must fail closed every time.
            for _ in range(2):
                with self.assertRaises(TaskError) as err_ab:
                    self.journal.get_for_audience(
                        root_ab.key, scope=self.context.scope, recipient=self.context.actor.subject, observed_at=NOW
                    )
                self.assertEqual(err_ab.exception.code, "journal_dependency_limit")

            # Warm cache with 63-node chain; verify Repro B (66 > 64) fails closed.
            self.journal.get_for_audience(
                chain_63[-1].key, scope=self.context.scope, recipient=self.context.actor.subject, observed_at=NOW
            )
            with self.assertRaises(TaskError) as err_66:
                self.journal.get_for_audience(
                    root_66.key, scope=self.context.scope, recipient=self.context.actor.subject, observed_at=NOW
                )
            self.assertEqual(err_66.exception.code, "journal_dependency_limit")

            # Small child cached under the 63-node root must retain only its exact 2 ancestors,
            # so combining it with a 50-node chain (total 53 <= 64) must NOT falsely reject.
            entry_53 = self.journal.get_for_audience(
                root_53.key, scope=self.context.scope, recipient=self.context.actor.subject, observed_at=NOW
            )
            self.assertEqual(entry_53.reference.key, root_53.key)

            # Exact 64-node boundary across two cached sub-DAGs (32 + 31 + 1 = 64) must succeed.
            entry_64 = self.journal.get_for_audience(
                root_64.key, scope=self.context.scope, recipient=self.context.actor.subject, observed_at=NOW
            )
            self.assertEqual(entry_64.reference.key, root_64.key)


class Pc22ValidationBatchCallerTests(unittest.TestCase):
    def test_capture_materials_runs_capture_outside_validation_batch_and_allows_write_transaction(self):
        with TemporaryDirectory(prefix="pc22-capture-") as tmp, StorageRuntime.open(
            data_root=Path(tmp), installation_id="pc22-inst"
        ) as runtime:
            seen_outer_batches: list[object] = []

            class TransactionalCaptureOwner:
                def capture(self, context, at, **options):
                    seen_outer_batches.append(active_validation_batch(runtime, at))
                    # Mirrors ConversationStateContext.capture() opening a write transaction
                    # (plus its own inner validation_batch), which raises StorageOpenError if
                    # wrapped inside an outer read-only validation_batch/read_snapshot.
                    with runtime.transaction() as conn, validation_batch(runtime, at):
                        conn.execute(
                            "INSERT OR REPLACE INTO runtime_metadata VALUES (?, ?)",
                            ("pc22.capture.write_tx", "committed"),
                        )
                    return {"state": "ready", "ok": True}

                def contributions(self, snapshot, context, at):
                    seen_outer_batches.append(active_validation_batch(runtime, at))
                    return ("material-1",)

            result = _capture_materials(TransactionalCaptureOwner(), NS(), NOW, runtime=runtime)
            self.assertEqual(result, ("material-1",))
            self.assertEqual(len(seen_outer_batches), 2)
            self.assertIsNone(seen_outer_batches[0], "owner.capture must run outside read-only validation_batch")
            self.assertIsNotNone(seen_outer_batches[1], "owner.contributions must run inside validation_batch")
            row = runtime.read_one(
                "SELECT value FROM runtime_metadata WHERE key = ?",
                ("pc22.capture.write_tx",),
            )
            self.assertIsNotNone(row)
            self.assertEqual(row["value"], "committed")

    def test_growth_and_qzone_recent_diaries_run_inside_validation_batch(self):
        with TemporaryDirectory(prefix="pc22-growth-qzone-") as tmp, StorageRuntime.open(
            data_root=Path(tmp), installation_id="pc22-inst"
        ) as runtime:
            ctx = _make_context("pc22-inst")
            tasks = NS(runtime=runtime, now=lambda: NOW)
            ledger = PersistentRoleGrowthLedger(runtime, now=lambda: NOW)
            growth_reader = RoleGrowthContextReader(ledger, tasks)
            growth_batches: list[object] = []

            def spy_auth(*_args, **_kwargs):
                growth_batches.append(active_validation_batch(runtime, NOW))

            with patch.object(growth_reader, "_authorize", side_effect=spy_auth):
                growth_reader.candidates(ctx, NOW)
                growth_reader.read((), ctx, NOW)
            self.assertEqual(len(growth_batches), 2)
            self.assertTrue(all(b is not None for b in growth_batches))

            mgmt = RoleGrowthManagement(ledger)
            mgmt_batches: list[object] = []

            def spy_mgmt_auth(_operator, _context, at):
                mgmt_batches.append(active_validation_batch(runtime, at))
                return RoleOwnerRef(ctx.scope.installation_id, ctx.scope.bot_id, ctx.role_binding.role.subject_id), 1

            with patch.object(mgmt, "_authorize", side_effect=spy_mgmt_auth):
                res = mgmt.list(operator=ctx.actor, context=ctx)
            self.assertTrue(res.is_success)
            self.assertEqual(len(mgmt_batches), 1)
            self.assertIsNotNone(mgmt_batches[0])

            qzone_batches: list[object] = []

            class FakeJournal:
                def context_days(self, *_args, **_kwargs):
                    qzone_batches.append(active_validation_batch(runtime, NOW))
                    return ()

            fake_session = NS(runtime=runtime, application=NS(role_journal=FakeJournal()))
            QzoneLifePublisher._recent_diaries(fake_session, ctx, NOW, JournalKind)
            self.assertEqual(len(qzone_batches), 1)
            self.assertIsNotNone(qzone_batches[0])


if __name__ == "__main__":
    unittest.main()
