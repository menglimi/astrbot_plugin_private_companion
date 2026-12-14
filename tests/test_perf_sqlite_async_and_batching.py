"""Regression tests for SQLite mutation-only epochs, batch prefetching, single-flight, and async offload."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from tests import astrbot_data_root  # noqa: F401
from astrbot_host.configuration_api import ConfigurationWebAPI
from astrbot_host.life_api import LifeWebAPI
from astrbot_host.model_api import ModelWebAPI
from astrbot_host.state_api import StateWebAPI
from companion_v2.execution.models import TaskError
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
from companion_v2.identity_policy.models import AuthorizationTier
from companion_v2.identity_policy.repository import PersistentIdentityDirectory
from companion_v2.memory.group.slang import GroupSlang
from companion_v2.role_work.journal.models import (
    DreamRecall,
    JournalContext,
    JournalDraft,
    JournalKey,
    JournalKind,
    JournalOrigin,
    JournalRef,
)
from companion_v2.role_work.state.configuration import (
    ensure_role_state_grants,
    ensure_window_presentation_grants,
)
from companion_v2.role_work.state.snapshot_projection import read_last_dream_projection
from companion_v2.sources.dependencies import (
    active_validation_batch,
    prefetch_sources_in_batch,
    validation_batch,
)
from companion_v2.storage.read_cache import (
    CONFIGURATION_STORE_TABLES,
    RevisionReadCache,
    cached_dual_read,
    cached_read,
    mutate_table,
)
from companion_v2.storage.runtime import StorageRuntime
from tests.test_management_access import NOW
from tests.test_role_life_context import LifeContextFixture


class MutationEpochAndSingleFlightTests(unittest.TestCase):
    def test_mutate_table_ignores_pure_insert_and_invalidates_on_update_delete_replace(self):
        with TemporaryDirectory(prefix="perf-mutate-") as tmp, StorageRuntime.open(
            data_root=Path(tmp), installation_id="perf-inst"
        ) as runtime:
            with runtime.transaction() as conn:
                conn.execute("CREATE TABLE IF NOT EXISTS demo_items (k TEXT PRIMARY KEY, v TEXT)")

            loads = 0

            def load_v():
                nonlocal loads
                loads += 1
                row = runtime.read_one("SELECT v FROM demo_items WHERE k = ?", ("k1",))
                return row["v"] if row else None

            tables = frozenset({mutate_table("demo_items")})

            with runtime.transaction() as conn:
                conn.execute("INSERT INTO demo_items VALUES (?, ?)", ("k1", "v1"))

            self.assertEqual(cached_read(runtime, "demo.k1", tables, load_v), "v1")
            self.assertEqual(loads, 1)

            # Pure INSERT of another row bumps plain table epoch but NOT :mutate epoch.
            before_plain = runtime.table_write_epoch_snapshot((frozenset({"demo_items"}),))
            before_mut = runtime.table_write_epoch_snapshot((tables,))
            with runtime.transaction() as conn:
                conn.execute("INSERT INTO demo_items VALUES (?, ?)", ("k2", "v2"))
            self.assertGreater(
                runtime.table_write_epoch_snapshot((frozenset({"demo_items"}),)),
                before_plain,
            )
            self.assertEqual(runtime.table_write_epoch_snapshot((tables,)), before_mut)
            self.assertEqual(cached_read(runtime, "demo.k1", tables, load_v), "v1")
            self.assertEqual(loads, 1, "pure INSERT must not bust mutate_table cache")

            # UPDATE bumps :mutate immediately.
            with runtime.transaction() as conn:
                conn.execute("UPDATE demo_items SET v = ? WHERE k = ?", ("v1-updated", "k1"))
            self.assertEqual(cached_read(runtime, "demo.k1", tables, load_v), "v1-updated")
            self.assertEqual(loads, 2)

            # INSERT OR REPLACE bumps :mutate immediately.
            with runtime.transaction() as conn:
                conn.execute("INSERT OR REPLACE INTO demo_items VALUES (?, ?)", ("k1", "v1-replaced"))
            self.assertEqual(cached_read(runtime, "demo.k1", tables, load_v), "v1-replaced")
            self.assertEqual(loads, 3)

            # ON CONFLICT DO UPDATE bumps :mutate immediately.
            with runtime.transaction() as conn:
                conn.execute(
                    "INSERT INTO demo_items VALUES (?, ?) ON CONFLICT(k) DO UPDATE SET v = excluded.v",
                    ("k1", "v1-upsert"),
                )
            self.assertEqual(cached_read(runtime, "demo.k1", tables, load_v), "v1-upsert")
            self.assertEqual(loads, 4)

            # DELETE bumps :mutate immediately.
            with runtime.transaction() as conn:
                conn.execute("DELETE FROM demo_items WHERE k = ?", ("k1",))
            self.assertIsNone(cached_read(runtime, "demo.k1", tables, load_v))
            self.assertEqual(loads, 5)

    def test_singleflight_coalesces_concurrent_loads_and_avoids_nested_deadlock(self):
        with TemporaryDirectory(prefix="perf-sf-") as tmp, StorageRuntime.open(
            data_root=Path(tmp), installation_id="perf-sf"
        ) as runtime:
            barrier = threading.Barrier(6)
            loader_calls = 0
            loader_lock = threading.Lock()
            tables = frozenset({"runtime_metadata"})

            def slow_loader():
                nonlocal loader_calls
                with loader_lock:
                    loader_calls += 1
                # Nested read inside read_snapshot must never deadlock singleflight.
                with runtime.read_snapshot():
                    nested = cached_read(
                        runtime,
                        "sf.inner",
                        tables,
                        lambda: "inner-ok",
                        singleflight=True,
                    )
                time.sleep(0.05)
                return f"outer:{nested}"

            results: list[str] = []
            errors: list[BaseException] = []

            def worker():
                try:
                    barrier.wait(timeout=5.0)
                    results.append(
                        cached_read(runtime, "sf.outer", tables, slow_loader, singleflight=True)
                    )
                except BaseException as exc:
                    errors.append(exc)

            threads = [threading.Thread(target=worker) for _ in range(6)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=10.0)

            self.assertEqual(errors, [])
            self.assertEqual(results, ["outer:inner-ok"] * 6)
            self.assertEqual(loader_calls, 1)
            self.assertGreaterEqual(runtime._read_cache.stats()["coalesced"], 1)

    def test_cached_dual_read_singleflight_coalesces_and_skips_cache_on_config_drift(self):
        with TemporaryDirectory(prefix="perf-dual-") as tmp:
            root = Path(tmp)
            with StorageRuntime.open(data_root=root / "main", installation_id="perf-dual") as main_rt, \
                 StorageRuntime.open(data_root=root / "cfg", installation_id="perf-dual") as cfg_rt:
                main_rt._configuration_store = cfg_rt
                barrier = threading.Barrier(4)
                calls = 0

                def dual_loader():
                    nonlocal calls
                    calls += 1
                    time.sleep(0.04)
                    return {"ok": True}

                out = []

                def worker():
                    barrier.wait(timeout=5.0)
                    out.append(
                        cached_dual_read(
                            main_rt,
                            "dual.key",
                            frozenset({"runtime_metadata"}),
                            dual_loader,
                            singleflight=True,
                        )
                    )

                threads = [threading.Thread(target=worker) for _ in range(4)]
                for t in threads:
                    t.start()
                for t in threads:
                    t.join(timeout=10.0)

                self.assertEqual(len(out), 4)
                self.assertEqual(calls, 1)

                # Concurrent config mutation during load must not poison cache.
                drift_calls = 0

                def drifting_loader():
                    nonlocal drift_calls
                    drift_calls += 1
                    if drift_calls == 1:
                        with cfg_rt.transaction() as conn:
                            conn.execute(
                                "INSERT OR REPLACE INTO runtime_metadata VALUES (?, ?)",
                                ("cfg.drift", "1"),
                            )
                        return "stale-val"
                    return "fresh-val"

                first = cached_dual_read(
                    main_rt,
                    "dual.drift",
                    frozenset({"runtime_metadata"}),
                    drifting_loader,
                    config_tables=frozenset({"runtime_metadata"}),
                    singleflight=True,
                )
                second = cached_dual_read(
                    main_rt,
                    "dual.drift",
                    frozenset({"runtime_metadata"}),
                    drifting_loader,
                    config_tables=frozenset({"runtime_metadata"}),
                    singleflight=True,
                )
                self.assertEqual(first, "stale-val")
                self.assertEqual(second, "fresh-val")
                self.assertEqual(drift_calls, 2)

    def test_epoch_token_and_table_snapshot_are_lock_free_under_runtime_lock_contention(self):
        with TemporaryDirectory(prefix="perf-lockfree-") as tmp, StorageRuntime.open(
            data_root=Path(tmp), installation_id="perf-lockfree"
        ) as runtime:
            with runtime.transaction() as conn:
                conn.execute("CREATE TABLE IF NOT EXISTS lockfree_items (k TEXT PRIMARY KEY, v TEXT)")
                conn.execute("INSERT INTO lockfree_items VALUES (?, ?)", ("k1", "v1"))

            tables = frozenset({"lockfree_items"})
            mut_tables = frozenset({mutate_table("lockfree_items")})

            # Warm read cache and verify baseline token.
            loads = 0

            def _load_v1():
                nonlocal loads
                loads += 1
                row = runtime.read_one("SELECT v FROM lockfree_items WHERE k = ?", ("k1",))
                return row["v"] if row else None

            self.assertEqual(cached_read(runtime, "lf.k1", tables, _load_v1), "v1")
            self.assertEqual(loads, 1)
            baseline_token = runtime.read_cache.epoch_token(tables)
            baseline_snap = runtime.table_write_epoch_snapshot((tables, mut_tables))
            self.assertIsNotNone(baseline_token)

            # Hold runtime._lock from a background thread (simulating slow optimize/vacuum/writer wait).
            lock_acquired = threading.Event()
            release_lock = threading.Event()

            def _hold_runtime_lock():
                with runtime._lock:
                    lock_acquired.set()
                    release_lock.wait(timeout=5.0)

            holder = threading.Thread(target=_hold_runtime_lock, daemon=True)
            holder.start()
            self.assertTrue(lock_acquired.wait(timeout=2.0))
            try:
                # epoch_token(), table_write_epoch_snapshot(), and read_snapshot()+cached_read()
                # must ALL complete in < 1ms without waiting for runtime._lock!
                t0 = time.perf_counter()
                tok_under_lock = runtime.read_cache.epoch_token(tables)
                tok_ms = (time.perf_counter() - t0) * 1000.0
                self.assertEqual(tok_under_lock, baseline_token)
                self.assertLess(tok_ms, 5.0, f"epoch_token blocked on runtime._lock: {tok_ms:.3f}ms")

                # Average over 20 calls must be well under 1ms per call.
                t_batch = time.perf_counter()
                for _ in range(20):
                    self.assertEqual(runtime.read_cache.epoch_token(tables), baseline_token)
                avg_ms = ((time.perf_counter() - t_batch) * 1000.0) / 20.0
                self.assertLess(avg_ms, 1.0, f"epoch_token average {avg_ms:.3f}ms >= 1ms under runtime._lock")

                t_snap = time.perf_counter()
                snap_under_lock = runtime.table_write_epoch_snapshot((tables, mut_tables))
                snap_ms = (time.perf_counter() - t_snap) * 1000.0
                self.assertEqual(snap_under_lock, baseline_snap)
                self.assertLess(snap_ms, 1.0, f"table_write_epoch_snapshot blocked: {snap_ms:.3f}ms")

                # Even inside read_snapshot(), cached_read hits cache in < 1ms without touching runtime._lock.
                with runtime.read_snapshot():
                    t_read = time.perf_counter()
                    val = cached_read(runtime, "lf.k1", tables, _load_v1)
                    read_ms = (time.perf_counter() - t_read) * 1000.0
                self.assertEqual(val, "v1")
                self.assertEqual(loads, 1, "expected warm cache hit under runtime._lock")
                self.assertLess(read_ms, 5.0, f"read_snapshot cached_read stalled: {read_ms:.3f}ms")
            finally:
                release_lock.set()
                holder.join(timeout=2.0)

            # While an active write transaction is open in another thread:
            # epoch_token() fails open immediately (< 1ms -> None) and table_write_epoch_snapshot()
            # returns the last committed snapshot without blocking; once committed, readers immediately
            # observe the new value (exact monotonicity, never stale).
            tx_entered = threading.Event()
            tx_commit = threading.Event()

            def _writer_txn():
                with runtime.transaction() as conn:
                    conn.execute("UPDATE lockfree_items SET v = ? WHERE k = ?", ("v2", "k1"))
                    tx_entered.set()
                    tx_commit.wait(timeout=5.0)

            writer = threading.Thread(target=_writer_txn, daemon=True)
            writer.start()
            self.assertTrue(tx_entered.wait(timeout=2.0))
            try:
                t_tx = time.perf_counter()
                tok_during_tx = runtime.read_cache.epoch_token(tables)
                tx_tok_ms = (time.perf_counter() - t_tx) * 1000.0
                self.assertIsNone(tok_during_tx)
                self.assertLess(tx_tok_ms, 1.0, f"epoch_token during tx took {tx_tok_ms:.3f}ms")

                t_tx_snap = time.perf_counter()
                snap_during_tx = runtime.table_write_epoch_snapshot((tables, mut_tables))
                tx_snap_ms = (time.perf_counter() - t_tx_snap) * 1000.0
                self.assertEqual(snap_during_tx, baseline_snap)
                self.assertLess(tx_snap_ms, 1.0, f"table_write_epoch_snapshot during tx took {tx_snap_ms:.3f}ms")
            finally:
                tx_commit.set()
                writer.join(timeout=2.0)

            # Immediately after commit: token and snapshot strictly advance, and cached_read returns "v2"!
            after_token = runtime.read_cache.epoch_token(tables)
            after_snap = runtime.table_write_epoch_snapshot((tables, mut_tables))
            self.assertIsNotNone(after_token)
            self.assertNotEqual(after_token, baseline_token)
            self.assertGreater(after_snap[0], baseline_snap[0])
            self.assertGreater(after_snap[1], baseline_snap[1])
            self.assertEqual(cached_read(runtime, "lf.k1", tables, _load_v1), "v2")
            self.assertEqual(loads, 2)


class JournalBatchingAndDreamCacheTests(LifeContextFixture):
    def test_explain_query_plan_uses_indexes_for_batched_reads_and_grants(self):
        plans = {
            "sources_in": (
                "SELECT source_id, lineage_id, source_revision, owner, state FROM sources WHERE source_id IN (?, ?)",
                ("s1", "s2"),
            ),
            "deps_in": (
                "SELECT dependent_id, dependent_lineage, dependent_revision, input_id, input_lineage, input_revision "
                "FROM source_dependencies WHERE dependent_id IN (?, ?)",
                ("s1", "s2"),
            ),
            "journals_in": (
                "SELECT * FROM role_journals WHERE entry_key IN (?, ?)",
                ("e1", "e2"),
            ),
            "grants_cap": (
                "SELECT payload_json FROM identity_grants "
                "WHERE subject_kind = ? AND subject_id = ? AND capability = ? ORDER BY grant_id",
                ("human", "u1", "role.state.read"),
            ),
        }
        for name, (sql, params) in plans.items():
            rows = self.runtime.read_all("EXPLAIN QUERY PLAN " + sql, params)
            details = [r["detail"] for r in rows]
            self.assertTrue(
                any("SEARCH " in d for d in details),
                f"{name} did not use index SEARCH: {details}",
            )
            self.assertFalse(
                any(d.startswith("SCAN ") for d in details),
                f"{name} unexpectedly did full table SCAN: {details}",
            )

    def test_batched_journal_validation_cuts_sql_queries_and_survives_unrelated_source_insert(self):
        # 10 chained diaries referencing 30 distinct sources.
        all_sources = [self.event(f"batch-src-{i}").source for i in range(30)]
        prev_ref: JournalRef | None = None
        last_key: JournalKey | None = None
        for day_idx in range(10):
            local_date = (NOW - timedelta(days=12 - day_idx)).date().isoformat()
            key = JournalKey(self.owner, JournalKind.DIARY, local_date)
            draft = JournalDraft(
                context=JournalContext(key, self.context.scope, "UTC"),
                origin=JournalOrigin.GENERATED,
                form="diary",
                body=f"diary {day_idx}",
                sources=tuple(all_sources[day_idx * 3 : (day_idx + 1) * 3]),
                journals=(prev_ref,) if prev_ref is not None else (),
            )
            receipt = self.journal.save(
                draft,
                operation_id=f"op-batch-{day_idx}",
                expected_revision=0,
                observed_at=NOW,
            )
            prev_ref = JournalRef(key, receipt.head.revision)
            last_key = key

        assert last_key is not None
        sql_calls = 0
        orig_read_one = self.runtime.read_one
        orig_read_all = self.runtime.read_all

        def count_one(*args, **kwargs):
            nonlocal sql_calls
            sql_calls += 1
            return orig_read_one(*args, **kwargs)

        def count_all(*args, **kwargs):
            nonlocal sql_calls
            sql_calls += 1
            return orig_read_all(*args, **kwargs)

        # Cold get_for_audience should prefetch sources in chunks instead of 30+ point read_ones.
        with patch.object(self.runtime, "read_one", side_effect=count_one), \
             patch.object(self.runtime, "read_all", side_effect=count_all):
            entry = self.journal.get_for_audience(
                last_key,
                scope=self.context.scope,
                recipient=self.context.actor.subject,
                observed_at=NOW,
            )
        self.assertEqual(entry.reference.key, last_key)
        # Without prefetch_sources_in_batch, 30 sources + 10 journals = 40+ read_one calls.
        # With batching, sources are prefetched directly on batch.connection (zero read_one per source).
        self.assertLessEqual(sql_calls, 12)

        # Inserting a brand-new unrelated chat message source must NOT bust the journal cache.
        self.event("unrelated-chat-message")
        with patch.object(self.journal, "_validated", side_effect=AssertionError("should hit cache")):
            cached_entry = self.journal.get_for_audience(
                last_key,
                scope=self.context.scope,
                recipient=self.context.actor.subject,
                observed_at=NOW,
            )
        self.assertEqual(cached_entry.reference.key, last_key)

        # Revoking a referenced source runs UPDATE sources -> MUST invalidate immediately!
        self.journal.sources.revoke(all_sources[0], expected_governance_revision=1, observed_at=NOW).unwrap()
        with self.assertRaises(TaskError) as ctx:
            self.journal.get_for_audience(
                last_key,
                scope=self.context.scope,
                recipient=self.context.actor.subject,
                observed_at=NOW,
            )
        self.assertEqual(ctx.exception.code, "source_revoked")

    def test_read_last_dream_projection_caches_latest_dream_after_a_long_history(self):
        src_ref = self.event("dream-src").source
        latest_source = self.event("latest-dream-src").source
        prev_ref: JournalRef | None = None
        # The more recent dream has 65 entries in its dependency graph.
        for i in range(63):
            local_date = (NOW - timedelta(days=80 - i)).date().isoformat()
            key = JournalKey(self.owner, JournalKind.DIARY, local_date)
            draft = JournalDraft(
                context=JournalContext(key, self.context.scope, "UTC"),
                origin=JournalOrigin.GENERATED,
                form="diary",
                body=f"d-{i}",
                sources=(src_ref,),
                journals=(prev_ref,) if prev_ref is not None else (),
            )
            r = self.journal.save(draft, operation_id=f"op-d-{i}", expected_revision=0, observed_at=NOW)
            prev_ref = JournalRef(key, r.head.revision)

        d1_date = (NOW - timedelta(days=2)).date().isoformat()
        d1_key = JournalKey(self.owner, JournalKind.DREAM, d1_date)
        d1_draft = JournalDraft(
            context=JournalContext(d1_key, self.context.scope, "UTC"),
            origin=JournalOrigin.GENERATED,
            form="dream",
            body="valid dream summary",
            afterglow="warm",
            recall=DreamRecall.FULL,
            sources=(src_ref,),
            journals=(prev_ref,) if prev_ref is not None else (),
        )
        d1_r = self.journal.save(d1_draft, operation_id="op-dream-1", expected_revision=0, observed_at=NOW)
        d1_ref = JournalRef(d1_key, d1_r.head.revision)

        d2_date = (NOW - timedelta(days=1)).date().isoformat()
        d2_key = JournalKey(self.owner, JournalKind.DREAM, d2_date)
        d2_draft = JournalDraft(
            context=JournalContext(d2_key, self.context.scope, "UTC"),
            origin=JournalOrigin.GENERATED,
            form="dream",
            body="latest dream",
            recall=DreamRecall.FULL,
            sources=(latest_source,),
            journals=(d1_ref,),
        )
        self.journal.save(d2_draft, operation_id="op-dream-2", expected_revision=0, observed_at=NOW)

        app = NS(role_journal=self.journal, now=lambda: NOW)
        first = read_last_dream_projection(app, self.runtime, self.context, now=NOW)
        self.assertIsNotNone(first)
        self.assertEqual(first["local_date"], d2_date)
        self.assertEqual(first["summary"], "latest dream")

        # Unrelated INSERT INTO sources must NOT invalidate cached dream projection.
        self.event("unrelated-chat-for-dream")
        with patch.object(
            self.journal, "get_for_audience", side_effect=AssertionError("warm dream cache must not re-validate")
        ):
            second = read_last_dream_projection(app, self.runtime, self.context, now=NOW)
        self.assertEqual(second["local_date"], d2_date)
        # Returned dict must be isolated from cached state.
        second["summary"] = "mutated-by-caller"
        third = read_last_dream_projection(app, self.runtime, self.context, now=NOW)
        self.assertEqual(third["summary"], "latest dream")

        # Fall back only when the latest dream has actually become unavailable.
        self.journal.sources.revoke(latest_source, expected_governance_revision=1, observed_at=NOW).unwrap()
        fallback = read_last_dream_projection(app, self.runtime, self.context, now=NOW)
        self.assertEqual(fallback["local_date"], d1_date)
        self.assertEqual(fallback["summary"], "valid dream summary")
        self.journal.sources.revoke(src_ref, expected_governance_revision=1, observed_at=NOW).unwrap()
        after_revoke = read_last_dream_projection(app, self.runtime, self.context, now=NOW)
        self.assertIsNone(after_revoke)

    def test_grants_for_subject_capability_and_state_grant_memo(self):
        identity = PersistentIdentityDirectory(self.runtime)
        subject = self.context.actor.subject
        identity.issue_grant(
            grant_id="g-cap-a",
            subject=subject,
            scope=self.context.scope,
            capability="custom.cap.a",
            tier=AuthorizationTier.STANDARD,
            valid_from=NOW,
            expected_revision=identity.revision,
        )
        identity.issue_grant(
            grant_id="g-cap-b",
            subject=subject,
            scope=self.context.scope,
            capability="custom.cap.b",
            tier=AuthorizationTier.STANDARD,
            valid_from=NOW,
            expected_revision=identity.revision,
        )
        cap_a = identity.grants_for_subject_capability(subject, "custom.cap.a")
        self.assertEqual([g.grant_id for g in cap_a], ["g-cap-a"])

        # State grant ensure memo skips redundant configuration reads on steady-state calls.
        ensure_window_presentation_grants(self.runtime, self.context, NOW)
        ensure_role_state_grants(self.runtime, self.context, NOW)
        with patch(
            "companion_v2.role_work.state.configuration.StateConfigurationOwner.read",
            side_effect=AssertionError("steady-state ensure_*_grants should hit memo"),
        ):
            ensure_window_presentation_grants(self.runtime, self.context, NOW)
            ensure_role_state_grants(self.runtime, self.context, NOW)


class WebApiSingleFlightAndOffloadTests(unittest.IsolatedAsyncioTestCase):
    async def test_configuration_api_uses_epoch_token_and_coalesces_concurrent_status(self):
        with TemporaryDirectory(prefix="perf-cfg-") as tmp:
            root = Path(tmp)
            with StorageRuntime.open(data_root=root / "main", installation_id="perf-cfg") as main_rt, \
                 StorageRuntime.open(data_root=root / "cfg", installation_id="perf-cfg") as cfg_rt:
                app = NS(
                    runtime=main_rt,
                    configuration=NS(store=cfg_rt, registry=NS(fingerprint="fp-1")),
                    now=lambda: NOW,
                )
                tok1 = ConfigurationWebAPI._config_cache_token(app, main_rt, cfg_rt)
                self.assertIsNotNone(tok1)
                self.assertEqual(tok1[0], "epoch")

                # Unrelated INSERT into sources does not invalidate config cache token.
                with main_rt.transaction() as conn:
                    conn.execute(
                        "INSERT OR REPLACE INTO runtime_metadata VALUES (?, ?)",
                        ("unrelated.key", "v"),
                    )
                tok2 = ConfigurationWebAPI._config_cache_token(app, main_rt, cfg_rt)
                self.assertEqual(tok1, tok2)

                # Mutating configuration_values invalidates immediately.
                with cfg_rt.transaction() as conn:
                    conn.execute(
                        "INSERT OR REPLACE INTO runtime_metadata VALUES (?, ?)",
                        ("account.links", "{}"),
                    )
                tok3 = ConfigurationWebAPI._config_cache_token(app, main_rt, cfg_rt)
                self.assertNotEqual(tok1, tok3)

                # Concurrent status requests on the same context coalesce on _status_inflight.
                ctx = NS(key="ctx-1", scope=NS(kind=ScopeKind.PRIVATE))
                session = NS(application=app, profile=NS(target=ctx))
                controller = NS(
                    _terminated=False,
                    session=session,
                    last_session=session,
                    runtime=main_rt,
                    context=None,
                    now=lambda: NOW,
                )
                api = ConfigurationWebAPI(controller, allowed_sections=("recall",))
                sync_calls = 0
                in_flight = 0
                max_concurrent = 0

                def fake_read_sync(_app, _ctx, _op, requested):
                    nonlocal sync_calls, in_flight, max_concurrent
                    in_flight += 1
                    max_concurrent = max(max_concurrent, in_flight)
                    sync_calls += 1
                    time.sleep(0.05)
                    in_flight -= 1
                    return {name: {"section": name} for name in requested}, {}

                fake_req = NS(username="admin", query=NS(keys=lambda: ["sections"], getlist=lambda k: ["recall"], get=lambda k, d="": "recall" if k == "sections" else d))
                with patch("astrbot_host.configuration_api.request", fake_req), \
                     patch("astrbot_host.configuration_api.dashboard_operator", return_value=NS(subject="admin", binding_id="b1", binding_revision=1)), \
                     patch.object(api, "_read_sections_sync", side_effect=fake_read_sync):
                    r1, r2 = await asyncio.gather(api._run("status"), api._run("status"))
                self.assertEqual(max_concurrent, 1, "concurrent config status calls must serialize per context")
                self.assertEqual(sync_calls, 2)  # fake bypassed _section_cache; real _read_sections_sync hits cache on #2
                self.assertEqual(r1["status"], "ok")
                self.assertEqual(r2["status"], "ok")

    async def test_state_and_life_api_cache_epoch_ignores_source_inserts(self):
        with TemporaryDirectory(prefix="perf-sl-") as tmp:
            root = Path(tmp)
            with StorageRuntime.open(data_root=root / "main", installation_id="perf-sl") as main_rt, \
                 StorageRuntime.open(data_root=root / "cfg", installation_id="perf-sl") as cfg_rt:
                main_rt._configuration_store = cfg_rt
                session = NS(
                    application=NS(
                        configuration=NS(store=cfg_rt),
                        life_runtime=None,
                        state="running",
                    ),
                    profile=NS(target=None),
                )
                s_tok1 = StateWebAPI._status_cache_epoch(main_rt, session)
                l_tok1 = LifeWebAPI._status_cache_epoch(main_rt, session)
                self.assertIsNotNone(s_tok1)
                self.assertIsNotNone(l_tok1)

                # Simulate an incoming message INSERT into sources (plain epoch bumps, :mutate does not).
                main_rt._table_write_epochs["sources"] = main_rt._table_write_epochs.get("sources", 0) + 1
                self.assertEqual(StateWebAPI._status_cache_epoch(main_rt, session), s_tok1)
                self.assertEqual(LifeWebAPI._status_cache_epoch(main_rt, session), l_tok1)

                # Simulate a source revocation (UPDATE sources -> :mutate epoch bumps).
                main_rt._table_mutation_epochs["sources"] = main_rt._table_mutation_epochs.get("sources", 0) + 1
                self.assertNotEqual(StateWebAPI._status_cache_epoch(main_rt, session), s_tok1)
                self.assertNotEqual(LifeWebAPI._status_cache_epoch(main_rt, session), l_tok1)

    async def test_model_api_status_coalesces_concurrent_requests(self):
        controller = NS(
            _terminated=False,
            _control_lock=asyncio.Lock(),
            session=NS(application=NS()),
            last_session=None,
            runtime=NS(),
        )
        api = ModelWebAPI(controller)
        in_flight = 0
        max_concurrent = 0

        def fake_auth(**_kwargs):
            return controller.session, NS(), NS(), {}

        def fake_proj(*_args, **_kwargs):
            nonlocal in_flight, max_concurrent
            in_flight += 1
            max_concurrent = max(max_concurrent, in_flight)
            time.sleep(0.05)
            in_flight -= 1
            return Outcome.success({"ok": True})

        fake_req = NS(query={"layer": "role"})
        with patch("astrbot_host.model_api.request", fake_req), \
             patch.object(api, "_authorized", side_effect=fake_auth), \
             patch.object(api, "read_status_projection", side_effect=fake_proj):
            r1, r2 = await asyncio.gather(api._run("status"), api._run("status"))
        self.assertEqual(max_concurrent, 1)
        self.assertEqual(r1["status"], "ok")
        self.assertEqual(r2["status"], "ok")

    async def test_group_slang_observe_offloads_sync_sqlite_off_event_loop(self):
        loop_tid = threading.get_ident()
        observed_tids: list[int] = []

        class FakeStore:
            def settings(self):
                observed_tids.append(threading.get_ident())
                return {"slang_learning": True, "learning_interval_seconds": 60}

        class FakeAccess:
            def check(self, _ctx, _cap):
                observed_tids.append(threading.get_ident())

        class FakeRuntime:
            async def read_all_async(self, *_args, **_kwargs):
                return ()

        fake_service = NS(
            store=FakeStore(),
            app=NS(messages=NS(group_memory=NS(access=FakeAccess(), runtime=FakeRuntime()))),
            owner=lambda _ctx: "owner-1",
        )
        slang = GroupSlang(fake_service)
        ctx = NS(scope=NS(kind=ScopeKind.GROUP, native_scope_id="g-1"))
        with patch("companion_v2.conversation.native_observations.input_rows_for_context", side_effect=lambda *a, **kw: (observed_tids.append(threading.get_ident()), ())[1]):
            await slang.observe(ctx, "batch-1")
        self.assertEqual(len(observed_tids), 3)
        self.assertTrue(
            all(tid != loop_tid for tid in observed_tids),
            f"sync SQLite ran on event loop thread {loop_tid}: {observed_tids}",
        )


if __name__ == "__main__":
    unittest.main()
