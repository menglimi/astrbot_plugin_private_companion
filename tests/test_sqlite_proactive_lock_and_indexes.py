"""Regression tests for proactive admission lock avoidance and SQLite hotpath indexes."""

from __future__ import annotations

import ast
from dataclasses import replace
from datetime import timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest

from companion_v2.execution.models import TaskContext, digest, encode, stamp
from companion_v2.foundation.refs import AudienceRef, ScopeKind, SubjectKind, SubjectRef
from companion_v2.role_work.life.body_clock import RoleBodyClock
from companion_v2.storage.native_conversation_schema import ensure_native_conversation_schema
from companion_v2.storage.native_dedup import (
    clear_dedup_caches,
    dedup_native_storage,
    ensure_dedup_tables,
    has_unhashed_context_rows,
    matching_context_hashes,
    store_context_json,
)
from companion_v2.storage.runtime import StorageRuntime
from tests.proactive_support import ContactFixture
from tests.test_management_access import NOW, SCOPE


def _plan(runtime: StorageRuntime, sql: str, params: tuple = ()) -> str:
    return "\n".join(str(row["detail"]) for row in runtime.read_all("EXPLAIN QUERY PLAN " + sql, params))


class ProactiveAdmissionLockTests(ContactFixture, unittest.IsolatedAsyncioTestCase):
    async def test_history_capture_runs_outside_exclusive_write_transaction(self):
        app = await self.enabled()
        observed_write_depths: list[int] = []
        original_capture = app.background_history.capture

        def tracked_capture(*args, **kwargs):
            observed_write_depths.append(app.runtime._write_depth)
            return original_capture(*args, **kwargs)

        app.background_history.capture = tracked_capture
        outcome = await self.contact(app)
        self.assertTrue(outcome.is_success, outcome.failure)
        self.assertEqual(observed_write_depths, [0])

    async def test_intervening_write_between_capture_and_tx_still_verifies_continuity(self):
        app = await self.enabled()
        capture_depths: list[int] = []
        read_calls: list[int] = []
        original_capture = app.background_history.capture
        original_read = app.background_history.read

        def capture_with_concurrent_write(*args, **kwargs):
            capture_depths.append(app.runtime._write_depth)
            snapshot = original_capture(*args, **kwargs)
            # Simulate another thread acquiring a write transaction while
            # preflight history capture is running (would deadlock if capture
            # still held StorageRuntime._lock).
            writer_errors: list[BaseException] = []

            def concurrent_writer():
                try:
                    with app.runtime.transaction() as conn:
                        conn.execute(
                            "INSERT OR REPLACE INTO runtime_metadata(key, value) VALUES (?, ?)",
                            ("test.intervening_write", "1"),
                        )
                except BaseException as exc:  # pragma: no cover - asserted empty below
                    writer_errors.append(exc)

            worker = threading.Thread(target=concurrent_writer, daemon=True)
            worker.start()
            worker.join(timeout=5.0)
            self.assertFalse(worker.is_alive(), "concurrent writer blocked during history.capture")
            self.assertEqual(writer_errors, [])
            return snapshot

        def tracked_read(*args, **kwargs):
            read_calls.append(app.runtime._write_depth)
            return original_read(*args, **kwargs)

        app.background_history.capture = capture_with_concurrent_write
        app.background_history.read = tracked_read
        outcome = await self.contact(app)
        self.assertTrue(outcome.is_success, outcome.failure)
        self.assertEqual(capture_depths, [0])
        # Because a write happened after preflight capture, continuity re-validated inside the tx.
        self.assertGreaterEqual(len(read_calls), 1)


class SqliteIndexesAndQueryOptimizationTests(ContactFixture, unittest.IsolatedAsyncioTestCase):
    async def test_rhythm_last_sent_at_queries_use_covering_index_and_auto_migrate(self):
        with TemporaryDirectory(prefix="companion-rhythm-idx-") as tmp:
            root = Path(tmp)
            runtime = StorageRuntime.open(data_root=root, installation_id="idx-test")
            try:
                ensure_native_conversation_schema(runtime)
                plan_max = _plan(
                    runtime,
                    "SELECT MAX(last_sent_at) AS at FROM conversation_native_turns WHERE context_key = ?",
                    ("ctx-1",),
                )
                self.assertIn("idx_native_turns_context_last_sent", plan_max)
                self.assertIn("COVERING INDEX", plan_max)
                self.assertNotIn("SCAN conversation_native_turns", plan_max)

                plan_range = _plan(
                    runtime,
                    """SELECT MAX(last_sent_at) AS at FROM conversation_native_turns
                       WHERE context_key = ? AND last_sent_at > ? AND last_sent_at <= ?""",
                    ("ctx-1", "2026-12-04T00:00:00+00:00", "2026-12-05T00:00:00+00:00"),
                )
                self.assertIn("idx_native_turns_context_last_sent", plan_range)
                self.assertIn("COVERING INDEX", plan_range)
                self.assertNotIn("SCAN conversation_native_turns", plan_range)

                # Simulate opening a pre-existing database lacking the new index.
                with runtime.transaction() as conn:
                    conn.execute("DROP INDEX idx_native_turns_context_last_sent")
            finally:
                runtime.close()

            reopened = StorageRuntime.open(data_root=root, installation_id="idx-test")
            try:
                indexes = {
                    row["name"]
                    for row in reopened.read_all("PRAGMA index_list(conversation_native_turns)", ())
                }
                self.assertIn("idx_native_turns_context_last_sent", indexes)
            finally:
                reopened.close()

    async def test_native_dedup_covering_indexes_and_epoch_cache(self):
        clear_dedup_caches()
        host = self.host()
        runtime = host.application.runtime
        ensure_native_conversation_schema(runtime)
        context = self.contact_context()
        raw_ctx = encode(context)

        with runtime.transaction() as conn:
            ensure_dedup_tables(conn)
            _, ctx_hash = store_context_json(
                conn,
                raw_ctx,
                context_key=context.key,
                created_at=stamp(NOW),
            )

        scope_family_where = """json_extract(context_json, '$.role_binding.scope.installation_id') = ?
            AND json_extract(context_json, '$.role_binding.scope.platform') = ?
            AND json_extract(context_json, '$.role_binding.scope.bot_id') = ?
            AND json_extract(context_json, '$.role_binding.scope.account_id') = ?
            AND json_extract(context_json, '$.role_binding.scope.native_scope_id') = ?
            AND json_extract(context_json, '$.audience.scope.kind') = 'private'"""
        scope_params = (
            context.scope.installation_id,
            context.scope.platform,
            context.scope.bot_id,
            context.scope.account_id,
            context.scope.native_scope_id,
        )
        plan_family = _plan(
            runtime,
            f"SELECT context_hash FROM conversation_contexts WHERE {scope_family_where}",
            scope_params,
        )
        self.assertIn("idx_conversation_contexts_scope_family", plan_family)
        self.assertNotIn("SCAN conversation_contexts", plan_family)

        account_link_where = """json_extract(context_json, '$.actor.subject.subject_id') = ?
            AND json_extract(context_json, '$.audience.scope.platform') = ?
            AND json_extract(context_json, '$.audience.scope.bot_id') = ?
            AND json_extract(context_json, '$.audience.scope.account_id') = ?
            AND json_extract(context_json, '$.audience.scope.native_scope_id') = ?
            AND json_extract(context_json, '$.role_binding.role.subject_id') = ?"""
        account_link_params = (
            context.actor.subject.subject_id,
            context.scope.platform,
            context.scope.bot_id,
            context.scope.account_id,
            context.scope.native_scope_id,
            context.role_binding.role.subject_id,
        )
        plan_link = _plan(
            runtime,
            f"SELECT context_hash FROM conversation_contexts WHERE {account_link_where}",
            account_link_params,
        )
        self.assertIn("idx_conversation_contexts_account_link", plan_link)
        self.assertNotIn("SCAN conversation_contexts", plan_link)

        # Verify epoch-keyed caching avoids repeated SQLite reads until conversation_contexts changes.
        read_all_calls = 0
        original_read_all = runtime.read_all

        def counting_read_all(sql, params=()):
            nonlocal read_all_calls
            if "FROM conversation_contexts" in sql:
                read_all_calls += 1
            return original_read_all(sql, params)

        runtime.read_all = counting_read_all
        try:
            first = matching_context_hashes(runtime, scope_family_where, scope_params)
            second = matching_context_hashes(runtime, scope_family_where, scope_params)
            self.assertEqual(first, (ctx_hash,))
            self.assertEqual(second, (ctx_hash,))
            self.assertEqual(read_all_calls, 1)

            # Uncommitted write rolled back inside a transaction must never poison the cache.
            other_scope = replace(
                context.scope,
                conversation_id="conv-rolled-back",
                session_id="sess-rolled-back",
            )
            other_context = replace(
                context,
                role_binding=replace(context.role_binding, scope=other_scope),
                audience=AudienceRef(other_scope, (context.actor.subject,)),
            )
            try:
                with runtime.transaction() as conn:
                    _, rolled_hash = store_context_json(
                        conn,
                        encode(other_context),
                        context_key=other_context.key,
                        created_at=stamp(NOW),
                    )
                    inside = matching_context_hashes(runtime, scope_family_where, scope_params)
                    self.assertIn(rolled_hash, inside)
                    raise RuntimeError("force rollback")
            except RuntimeError:
                pass
            after_rollback = matching_context_hashes(runtime, scope_family_where, scope_params)
            self.assertEqual(after_rollback, (ctx_hash,))

            # Committed write invalidates the epoch cache cleanly.
            with runtime.transaction() as conn:
                _, committed_hash = store_context_json(
                    conn,
                    encode(other_context),
                    context_key=other_context.key,
                    created_at=stamp(NOW),
                )
            after_commit = matching_context_hashes(runtime, scope_family_where, scope_params)
            self.assertEqual(set(after_commit), {ctx_hash, committed_hash})
        finally:
            runtime.read_all = original_read_all

    async def test_body_clock_workload_uses_indexed_paths_and_counts_mixed_rows_accurately(self):
        clear_dedup_caches()
        host = self.host()
        app = host.application
        runtime = app.runtime
        ensure_native_conversation_schema(runtime)
        context = self.contact_context()
        raw_ctx = encode(context)
        role_binding_json = json.dumps(
            json.loads(raw_ctx)["role_binding"],
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        )

        other_role_ctx = replace(
            context,
            role_binding=replace(
                context.role_binding,
                role=SubjectRef(context.scope.installation_id, SubjectKind.BOT, "other-role"),
            ),
        )
        group_scope = replace(context.scope, kind=ScopeKind.GROUP)
        group_ctx = replace(
            context,
            role_binding=replace(context.role_binding, scope=group_scope),
            audience=AudienceRef(group_scope, (context.actor.subject,)),
        )

        with runtime.transaction() as conn:
            ensure_dedup_tables(conn)
            ref_ctx, ctx_hash = store_context_json(
                conn, raw_ctx, context_key=context.key, created_at=stamp(NOW)
            )
            other_ref, other_hash = store_context_json(
                conn, encode(other_role_ctx), context_key=other_role_ctx.key, created_at=stamp(NOW)
            )
            group_ref, group_hash = store_context_json(
                conn, encode(group_ctx), context_key=group_ctx.key, created_at=stamp(NOW)
            )
            # 1) Recent hashed private input (counts)
            conn.execute(
                """INSERT INTO conversation_native_observations
                   (observation_id, context_key, memory_owner, conversation_owner, turn_id, event_id,
                    kind, delivery_state, context_json, source_json, content_hash, observed_at,
                    effective_at, scope_kind, role_binding_key, context_hash)
                   VALUES (?, ?, ?, ?, ?, ?, 'input', 'input_observed', ?, '{}', 'h1', ?, ?, 'private', ?, ?)""",
                (
                    "obs-hashed-1", context.key, "m1", "c1", "t1", "e1",
                    ref_ctx, stamp(NOW - timedelta(hours=2)), stamp(NOW - timedelta(hours=2)),
                    role_binding_json, ctx_hash,
                ),
            )
            # 2) Recent legacy unhashed private input (counts once, never double-counted)
            conn.execute(
                """INSERT INTO conversation_native_observations
                   (observation_id, context_key, memory_owner, conversation_owner, turn_id, event_id,
                    kind, delivery_state, context_json, source_json, content_hash, observed_at,
                    effective_at, scope_kind, role_binding_key, context_hash)
                   VALUES (?, ?, ?, ?, ?, ?, 'input', 'input_observed', ?, '{}', 'h2', ?, ?, 'private', ?, '')""",
                (
                    "obs-legacy-1", context.key, "m1", "c1", "t2", "e2",
                    raw_ctx, stamp(NOW - timedelta(hours=1)), stamp(NOW - timedelta(hours=1)),
                    role_binding_json,
                ),
            )
            # 3) Stale >24h input (must NOT count)
            conn.execute(
                """INSERT INTO conversation_native_observations
                   (observation_id, context_key, memory_owner, conversation_owner, turn_id, event_id,
                    kind, delivery_state, context_json, source_json, content_hash, observed_at,
                    effective_at, scope_kind, role_binding_key, context_hash)
                   VALUES (?, ?, ?, ?, ?, ?, 'input', 'input_observed', ?, '{}', 'h3', ?, ?, 'private', ?, ?)""",
                (
                    "obs-stale-1", context.key, "m1", "c1", "t3", "e3",
                    ref_ctx, stamp(NOW - timedelta(hours=30)), stamp(NOW - timedelta(hours=30)),
                    role_binding_json, ctx_hash,
                ),
            )
            # 4) Other role's private input (must NOT count)
            conn.execute(
                """INSERT INTO conversation_native_observations
                   (observation_id, context_key, memory_owner, conversation_owner, turn_id, event_id,
                    kind, delivery_state, context_json, source_json, content_hash, observed_at,
                    effective_at, scope_kind, role_binding_key, context_hash)
                   VALUES (?, ?, ?, ?, ?, ?, 'input', 'input_observed', ?, '{}', 'h4', ?, ?, 'private', '', ?)""",
                (
                    "obs-other-role", other_role_ctx.key, "m2", "c2", "t4", "e4",
                    other_ref, stamp(NOW - timedelta(hours=1)), stamp(NOW - timedelta(hours=1)),
                    other_hash,
                ),
            )
            # 5) Group input (must NOT count)
            conn.execute(
                """INSERT INTO conversation_native_observations
                   (observation_id, context_key, memory_owner, conversation_owner, turn_id, event_id,
                    kind, delivery_state, context_json, source_json, content_hash, observed_at,
                    effective_at, scope_kind, role_binding_key, context_hash)
                   VALUES (?, ?, ?, ?, ?, ?, 'input', 'input_observed', ?, '{}', 'h5', ?, ?, 'group', '', ?)""",
                (
                    "obs-group", group_ctx.key, "m3", "c3", "t5", "e5",
                    group_ref, stamp(NOW - timedelta(hours=1)), stamp(NOW - timedelta(hours=1)),
                    group_hash,
                ),
            )

        # Verify query plans for both Phase 1 (hashed) and Phase 2 (legacy) use bounded index seeks.
        plan_hashed = _plan(
            runtime,
            """SELECT COUNT(*) AS n FROM conversation_native_observations
               WHERE kind = 'input' AND context_hash IN (?)
                 AND observed_at >= ? AND observed_at <= ?
                 AND delivery_state = 'input_observed'""",
            (ctx_hash, stamp(NOW - timedelta(hours=24)), stamp(NOW)),
        )
        self.assertTrue(
            "idx_native_obs_kind_hash_obs_delivery" in plan_hashed
            or "idx_native_obs_context_hash" in plan_hashed or "idx_native_obs_input_observed" in plan_hashed,
            plan_hashed,
        )
        self.assertIn("observed_at>", plan_hashed)
        self.assertNotIn("SCAN conversation_native_observations", plan_hashed)

        plan_legacy_unhashed = _plan(
            runtime,
            """SELECT COUNT(*) AS n FROM conversation_native_observations
               WHERE kind = 'input' AND context_hash = ''
                 AND observed_at >= ? AND observed_at <= ?
                 AND delivery_state = 'input_observed'""",
            (stamp(NOW - timedelta(hours=24)), stamp(NOW)),
        )
        self.assertTrue(
            "idx_native_obs_kind_hash_obs_delivery" in plan_legacy_unhashed
            or "idx_native_obs_context_hash" in plan_legacy_unhashed
            or "idx_native_obs_input_observed" in plan_legacy_unhashed,
            plan_legacy_unhashed,
        )
        self.assertIn("observed_at>", plan_legacy_unhashed)
        self.assertNotIn("SCAN conversation_native_observations", plan_legacy_unhashed)

        plan_legacy_fallback = _plan(
            runtime,
            """SELECT COUNT(*) AS n FROM conversation_native_observations
               WHERE kind = 'input' AND delivery_state = 'input_observed'
                 AND observed_at >= ? AND observed_at <= ?""",
            (stamp(NOW - timedelta(hours=24)), stamp(NOW)),
        )
        self.assertIn("idx_native_obs_input_observed", plan_legacy_fallback)
        self.assertNotIn("SCAN conversation_native_observations", plan_legacy_fallback)

        body_clock = RoleBodyClock(app.tasks, app.role_life)
        # Mixed hashed + unhashed count = 2.
        self.assertTrue(has_unhashed_context_rows(runtime, "conversation_native_observations", kind="input"))
        self.assertEqual(body_clock.workload(context, now=NOW), 2)

        # A rapid follow-up in a partially migrated minute does not add another unit.
        with runtime.transaction() as conn:
            conn.execute("""INSERT INTO conversation_native_observations
                (observation_id, context_key, memory_owner, conversation_owner, turn_id, event_id,
                 kind, delivery_state, context_json, source_json, content_hash, observed_at, effective_at,
                 scope_kind, role_binding_key, context_hash)
                SELECT 'obs-bridge', context_key, memory_owner, conversation_owner, 't-next', 'e-next',
                       kind, delivery_state, ?, source_json, 'h-next', observed_at, effective_at,
                       scope_kind, role_binding_key, ''
                FROM conversation_native_observations WHERE observation_id = 'obs-hashed-1'""", (raw_ctx,))
        self.assertEqual(body_clock.workload(context, now=NOW), 2)

        # After dedup migrates all legacy rows, count remains 2 and legacy fallback is skipped.
        dedup_native_storage(runtime, now=stamp(NOW))
        self.assertFalse(has_unhashed_context_rows(runtime, "conversation_native_observations", kind="input"))
        self.assertEqual(body_clock.workload(context, now=NOW), 2)

    def test_modified_companion_v2_modules_have_zero_astrbot_host_imports(self):
        repo_root = Path(__file__).resolve().parents[1]
        for rel in (
            "companion_v2/proactive/service.py",
            "companion_v2/storage/native_conversation_schema.py",
            "companion_v2/storage/native_dedup.py",
            "companion_v2/role_work/life/body_clock.py",
        ):
            tree = ast.parse((repo_root / rel).read_text(encoding="utf-8"), filename=rel)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertFalse(
                            alias.name.startswith(("astrbot", "astrbot_host")),
                            f"{rel} imports forbidden host module {alias.name}",
                        )
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertFalse(
                        node.module.startswith(("astrbot", "astrbot_host")),
                        f"{rel} imports forbidden host module {node.module}",
                    )


if __name__ == "__main__":
    unittest.main()
