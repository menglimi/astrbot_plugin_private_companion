"""Regression tests for tick spin elimination, cached keys, and revision-keyed read cache (#1009)."""

from __future__ import annotations

import asyncio
from dataclasses import asdict, fields, replace
from datetime import timedelta
import json
import sqlite3
import time
import unittest
from unittest import mock

from companion_v2.configuration.models import ConfigLayer, ConfigTarget
from companion_v2.configuration.owners import SparseConfigurationOwner
from companion_v2.conversation.native_turns import (
    NativeConversationTurns,
    foreground_busy,
    has_open_turn,
    latest_scope,
)
from companion_v2.execution.models import TaskContext, digest, encode, stamp
from companion_v2.foundation.refs import ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.host.tick_budget import TickReport
from companion_v2.identity_policy.models import AuthorizationTier
from companion_v2.identity_policy.object_access import ObjectAccessPolicy
from companion_v2.identity_policy.personas import (
    PersonaBinding,
    PersonaDirectory,
    PersonaSelector,
    SelectorKind,
)
from companion_v2.identity_policy.repository import PersistentIdentityDirectory
from companion_v2.proactive.rhythm import ContactRhythm
from companion_v2.proactive.service import CONTACT_KIND
from companion_v2.relationships import account_link_identity, account_link_settings
from companion_v2.relationships.account_links import KEY as ACCOUNT_LINKS_KEY, PrivateAccountLinks, member_for
from companion_v2.role_work.life.body_clock import RoleBodyClock
from companion_v2.role_work.models import RoleActivity, RoleActivityState
from companion_v2.role_work.work_models import RoleWorkSpec
from companion_v2.role_work.state.configuration import (
    configuration_fields as state_configuration_fields,
    target_for as state_target_for,
)
from companion_v2.storage.runtime import StorageRuntime
from tests.test_host_application import HostFixture
from tests.test_management_access import NOW
from tests.test_role_state import StateFixture


class QueryCounter:
    """Count synchronous SQLite read_one / read_all calls on one or more StorageRuntimes."""

    def __init__(self, *runtimes):
        seen = set()
        self.runtimes = []
        for runtime in runtimes:
            if runtime is not None and id(runtime) not in seen:
                seen.add(id(runtime))
                self.runtimes.append(runtime)
        self.read_one_calls = 0
        self.read_all_calls = 0
        self._originals = []

    @property
    def total(self) -> int:
        return self.read_one_calls + self.read_all_calls

    def reset(self) -> None:
        self.read_one_calls = 0
        self.read_all_calls = 0

    def __enter__(self):
        for runtime in self.runtimes:
            orig_one = runtime.read_one
            orig_all = runtime.read_all

            def wrap_one(statement, parameters, _orig=orig_one):
                self.read_one_calls += 1
                return _orig(statement, parameters)

            def wrap_all(statement, parameters, _orig=orig_all):
                self.read_all_calls += 1
                return _orig(statement, parameters)

            self._originals.append((runtime, orig_one, orig_all))
            runtime.read_one = wrap_one
            runtime.read_all = wrap_all
        return self

    def __exit__(self, exc_type, exc, tb):
        for runtime, orig_one, orig_all in self._originals:
            runtime.read_one = orig_one
            runtime.read_all = orig_all
        self._originals.clear()


class ImmutableKeyCachingTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    async def test_task_context_and_address_keys_are_cached_without_altering_serialization(self):
        _, _, context, _ = self.setup_state()
        fresh_context = TaskContext(context.actor, context.role_binding, context.audience)
        with mock.patch("companion_v2.execution.models.digest", wraps=digest) as spy:
            first = fresh_context.key
            for _ in range(50):
                self.assertEqual(fresh_context.key, first)
            self.assertEqual(spy.call_count, 1)

        # Serialization & dataclass introspection must not expose the cached property.
        self.assertEqual(tuple(f.name for f in fields(fresh_context)), ("actor", "role_binding", "audience"))
        self.assertNotIn("key", asdict(fresh_context))
        restored = TaskContext.restore(json.loads(encode(fresh_context)))
        self.assertEqual(restored.key, first)

        # dataclasses.replace produces a fresh instance whose key reflects the new field.
        changed_binding = replace(fresh_context.role_binding, revision=fresh_context.role_binding.revision + 1)
        replaced = replace(fresh_context, role_binding=changed_binding)
        self.assertNotEqual(replaced.key, first)

        # ScopeRef, ConfigTarget, and PersonaSelector also cache .key cleanly.
        scope = replace(fresh_context.scope)
        with mock.patch("companion_v2.foundation.refs.hashlib.sha256", wraps=__import__("hashlib").sha256) as spy:
            sk = scope.key
            for _ in range(20):
                self.assertEqual(scope.key, sk)
            self.assertEqual(spy.call_count, 1)
        self.assertNotEqual(replace(scope, session_id="other-session").key, sk)

        target = ConfigTarget(scope.installation_id, ConfigLayer.WINDOW, fresh_context.role_binding.role, scope,
                              bot_id=scope.bot_id, subject=fresh_context.actor.subject)
        with mock.patch("companion_v2.configuration.models.fingerprint", wraps=__import__("companion_v2.configuration.models", fromlist=["fingerprint"]).fingerprint) as spy:
            tk = target.key
            for _ in range(20):
                self.assertEqual(target.key, tk)
            self.assertEqual(spy.call_count, 1)

        selector = PersonaSelector(scope.installation_id, SelectorKind.BOT, bot_id=scope.bot_id)
        with mock.patch("companion_v2.identity_policy.personas.hashlib.sha256", wraps=__import__("hashlib").sha256) as spy:
            sel_k = selector.key
            for _ in range(20):
                self.assertEqual(selector.key, sel_k)
            self.assertEqual(spy.call_count, 1)


class TickSpinBackoffTests(HostFixture, unittest.IsolatedAsyncioTestCase):
    async def test_next_drive_wait_never_spins_at_zero_on_budget_overflow_or_sqlite_lock(self):
        host = self.host()
        app = host.application

        # Budget overflow produces strictly positive exponential backoff, capped at MAX.
        overflow = TickReport(completed=False, ran=("life-runtime",), results={"life-runtime": None})
        waits = []
        streak = 0
        for _ in range(6):
            wait, streak, spin, _force = app._next_drive_wait(
                maintenance=overflow, deadline=None, now=NOW, overflow_streak=streak, spin_streak=0,
            )
            waits.append(wait)
            self.assertEqual(spin, 0)
        self.assertGreaterEqual(waits[0], app.MAINTENANCE_OVERFLOW_YIELD_MIN_SECONDS)
        self.assertGreater(waits[1], waits[0])
        self.assertLessEqual(waits[-1], app.MAINTENANCE_OVERFLOW_YIELD_MAX_SECONDS)
        self.assertTrue(all(w > 0 for w in waits))

        # Transient SQLite lock deferral backs off at least SQLITE_DEFERRED_YIELD_SECONDS.
        locked = TickReport(
            completed=False,
            ran=(),
            results={"reflection": {"deferred": "sqlite_operational_error", "message": "database is locked"}},
        )
        lock_wait, lock_streak, _, _ = app._next_drive_wait(
            maintenance=locked, deadline=None, now=NOW, overflow_streak=0, spin_streak=0,
        )
        self.assertGreaterEqual(lock_wait, app.SQLITE_DEFERRED_YIELD_SECONDS)
        self.assertEqual(lock_streak, 1)

        # Completing a rotation resets overflow streak and uses idle cadence when no deadline is nearer.
        completed = TickReport(completed=True, ran=("a",), results={"a": None})
        idle_wait, reset_streak, reset_spin, force = app._next_drive_wait(
            maintenance=completed, deadline=None, now=NOW, overflow_streak=5, spin_streak=4,
        )
        self.assertEqual(idle_wait, app.IDLE_TICK_INTERVAL_SECONDS)
        self.assertEqual((reset_streak, reset_spin, force), (0, 0, False))

        # Even genuine background pages or past deadlines cap 0ms bursts before yielding cooperatively.
        more_pages = TickReport(completed=True, ran=("background-deliveries",), results={"background-deliveries": True})
        spin_streak = 0
        burst_waits = []
        for _ in range(app.IMMEDIATE_SPIN_BURST_LIMIT + 3):
            wait, _, spin_streak, _ = app._next_drive_wait(
                maintenance=more_pages, deadline=None, now=NOW, overflow_streak=0, spin_streak=spin_streak,
            )
            burst_waits.append(wait)
        self.assertEqual(burst_waits[:app.IMMEDIATE_SPIN_BURST_LIMIT], [0.0] * app.IMMEDIATE_SPIN_BURST_LIMIT)
        self.assertTrue(all(w > 0 for w in burst_waits[app.IMMEDIATE_SPIN_BURST_LIMIT:]))

    async def test_budget_overflow_yields_cooperatively_and_keeps_sibling_handlers_responsive(self):
        host = self.host()
        app = host.application
        app.TICK_BUDGET_SECONDS = 1e-9  # Force every post-startup rotation slice to overflow.
        app.MAINTENANCE_OVERFLOW_YIELD_MIN_SECONDS = 0.025
        app.MAINTENANCE_OVERFLOW_YIELD_MAX_SECONDS = 0.05

        await self.start(host)
        loop = asyncio.get_running_loop()
        latencies = []
        for _ in range(5):
            started = loop.time()
            await asyncio.sleep(0.01)
            latencies.append(loop.time() - started)

        # Sibling HTTP/WebUI coroutine wakes promptly without event-loop starvation.
        self.assertLess(max(latencies), 0.25, latencies)

        # Verify _drive is not spinning hundreds of times per 150ms during overflow.
        with mock.patch.object(app._maintenance, "advance", wraps=app._maintenance.advance) as spy:
            await asyncio.sleep(0.16)
            self.assertLess(spy.call_count, 12, f"expected bounded backoff, got {spy.call_count} slices in 160ms")


class RevisionReadCacheTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    async def test_hot_metadata_reads_hit_cache_and_invalidate_immediately_on_mutations(self):
        _, app, context, manager = self.setup_state()
        runtime = self.runtime
        config_store = runtime.configuration_store

        personas = PersonaDirectory(runtime)
        identity = PersistentIdentityDirectory(runtime)
        policy = ObjectAccessPolicy(runtime)
        config_owner = SparseConfigurationOwner(runtime)
        state_fields = state_configuration_fields()
        state_target = state_target_for(context)
        links = PrivateAccountLinks(runtime)
        body_clock = RoleBodyClock(app.tasks, app.role_life)
        rhythm = ContactRhythm(runtime)
        turns = NativeConversationTurns(runtime)

        # Warm every hot-path reader once.
        route_initial = personas.route(context.scope)
        self.assertIsNotNone(route_initial)
        role_initial = personas.resolve(context.scope, observed_at=NOW).unwrap()
        self.assertEqual(identity.resolve_role(context.scope, observed_at=NOW).unwrap(), role_initial.binding)
        self.assertTrue(policy.feature_access(
            context.actor, scope=context.scope, action="calendar.read", observed_at=NOW, allow_private_owner=True
        ).is_success)
        cfg_before = config_owner.read_local(state_target, state_fields)
        self.assertEqual(links.read()["revision"], 0)
        self.assertEqual(body_clock.episodes(context), ())
        self.assertIsNone(latest_scope(runtime, context.scope))
        self.assertFalse(foreground_busy(runtime, context))
        self.assertIsNotNone(rhythm.first_opening(context, app.proactive.preferences.read(context, observed_at=NOW).unwrap(), NOW, input_at=NOW - timedelta(hours=2)))
        self.assertFalse(app.contact_schedule._recent_attempt_blocking(context, NOW, timedelta(minutes=30)))
        self.assertFalse(app.contact_schedule._recent_attempt_blocking(context, NOW, timedelta(minutes=30), include_skips=True))

        # Repeated steady-state reads must perform ZERO SQLite queries.
        prefs = app.proactive.preferences.read(context, observed_at=NOW).unwrap()
        with QueryCounter(runtime, config_store) as counter:
            for _ in range(10):
                self.assertEqual(personas.route(context.scope), route_initial)
                self.assertEqual(personas.resolve(context.scope, observed_at=NOW).unwrap(), role_initial)
                self.assertEqual(identity.resolve_role(context.scope, observed_at=NOW).unwrap(), role_initial.binding)
                self.assertTrue(policy.feature_access(
                    context.actor, scope=context.scope, action="calendar.read", observed_at=NOW, allow_private_owner=True
                ).is_success)
                self.assertEqual(config_owner.read_local(state_target, state_fields), cfg_before)
                self.assertEqual(links._read_readonly()["revision"], 0)
                self.assertEqual(body_clock.episodes(context), ())
                self.assertIsNone(latest_scope(runtime, context.scope))
                self.assertFalse(has_open_turn(runtime, context.key, scope_kind="private"))
                self.assertFalse(foreground_busy(runtime, context))
                rhythm.first_opening(context, prefs, NOW, input_at=NOW - timedelta(hours=2))
                app.contact_schedule._recent_attempt_blocking(context, NOW, timedelta(minutes=30))
                app.contact_schedule._recent_attempt_blocking(context, NOW, timedelta(minutes=30), include_skips=True)
            self.assertEqual(counter.total, 0, f"expected 0 SQLite reads on warm cache, got {counter.total}")

        # 1. Config change immediately invalidates SparseConfigurationOwner cache.
        self.configure(manager, planning_enabled=True, planning_timezone="UTC")
        cfg_after = config_owner.read_local(state_target, state_fields)
        self.assertEqual(cfg_after.fields["role.state.planning_timezone"].value, "UTC")
        self.assertTrue(cfg_after.fields["role.state.planning_enabled"].value)

        # 2. Persona binding change immediately invalidates PersonaDirectory.resolve & resolve_role.
        new_role = SubjectRef(context.scope.installation_id, SubjectKind.BOT, "persona-next")
        selector = next(s for s, _ in route_initial.selectors() if s.kind is SelectorKind.SESSION)
        personas.set_binding(
            PersonaBinding(
                "switch-binding",
                selector,
                new_role,
                revision=1,
                effective_from=NOW + timedelta(minutes=10),
                authority="test-switch",
                source="unit-test",
                precedence=10,
            ),
            expected_revision=0,
            observed_at=NOW + timedelta(seconds=1),
        )
        # Before effective_from: still original role; at effective_from: immediately new role!
        self.assertEqual(
            personas.resolve(context.scope, observed_at=NOW + timedelta(minutes=5)).unwrap().binding.role,
            role_initial.binding.role,
        )
        self.assertEqual(
            personas.resolve(context.scope, observed_at=NOW + timedelta(minutes=10)).unwrap().binding.role,
            new_role,
        )
        self.assertEqual(
            identity.resolve_role(context.scope, observed_at=NOW + timedelta(minutes=10)).unwrap().role,
            new_role,
        )

        # 3. Access tier change immediately invalidates ObjectAccessPolicy cache.
        before_access = policy.feature_access(
            context.actor, scope=context.scope, action="diagnostics.storage.read", observed_at=NOW
        )
        self.assertFalse(before_access.is_success)
        policy.set_tier(context.actor.subject, AuthorizationTier.CORE, expected_revision=policy.revision, observed_at=NOW)
        after_access = policy.feature_access(
            context.actor, scope=context.scope, action="diagnostics.storage.read", observed_at=NOW
        )
        self.assertTrue(after_access.is_success)
        self.assertIs(after_access.unwrap().tier, AuthorizationTier.CORE)

        # 4. PrivateAccountLinks.read() returns a defensive copy so mutating it never poisons cache.
        mutated = links.read()
        mutated["revision"] = 999
        mutated["groups"].append({"id": "poison"})
        self.assertEqual(links.read()["revision"], 0)
        self.assertEqual(links.read()["groups"], [])

        # 5. RoleBodyClock._records immediately invalidates on new role_activities row.
        sleep_work = RoleWorkSpec("sleep", context.key, "sleep-req-1", due_at=NOW + timedelta(hours=7))
        app.role_life.add_activity(
            RoleActivity(
                "sleep-act-1",
                context.role_binding.role.subject_id,
                context.scope,
                NOW,
                RoleActivityState.ACTIVE,
                description="入睡",
                work=sleep_work,
            )
        )
        episodes = body_clock.episodes(context)
        self.assertEqual(len(episodes), 1)
        self.assertEqual(episodes[0].activity_id, "sleep-act-1")

        # 6. Native turns admit/interrupt immediately invalidates latest_scope & foreground_busy.
        from types import SimpleNamespace
        src = self.source(app, context, "hello-native")
        turns.admit(context, SimpleNamespace(at=NOW, instruction="role-inst"), "turn-1", src)
        self.assertTrue(has_open_turn(runtime, context.key, scope_kind="private"))
        self.assertTrue(foreground_busy(runtime, context))
        self.assertEqual(latest_scope(runtime, context.scope)["turn_id"], "turn-1")
        turns.interrupt_open(at=NOW + timedelta(seconds=5))
        self.assertFalse(has_open_turn(runtime, context.key, scope_kind="private"))
        self.assertFalse(foreground_busy(runtime, context))

        # 7. Recent proactive cooldown cache ignores failed/undelivered tasks and
        # invalidates immediately upon confirmed delivery or cleanly skipped drafts.
        with runtime.transaction() as conn:
            ts_created = stamp(NOW - timedelta(minutes=5))
            ts_now = stamp(NOW)
            conn.execute(
                """INSERT INTO execution_tasks(
                       task_id, origin_key, kind, lane, dedupe_key, request_hash, revision,
                       state, generation, attempt_no, attempt_id, next_run_at, deadline_at,
                       created_at, updated_at, record_json
                   ) VALUES (?, ?, ?, 'background', ?, 'req-hash', 1, 'failed', 1, 1, NULL, ?, ?, ?, ?, '{}')""",
                ("contact-task-failed", context.key, CONTACT_KIND, "dedupe-failed", ts_created, ts_now, ts_created, ts_now),
            )
        # Failed proactive task must NEVER occupy cooldown!
        self.assertFalse(app.contact_schedule._recent_attempt_blocking(context, NOW, timedelta(minutes=30)))
        self.assertFalse(app.contact_schedule._recent_attempt_blocking(context, NOW, timedelta(minutes=30), include_skips=True))

        with runtime.transaction() as conn:
            ts_delivered = stamp(NOW - timedelta(minutes=5))
            conn.execute(
                """INSERT INTO operations(
                       operation_id, owner, installation_id, platform, scope_kind, native_scope_id,
                       lineage_id, operation_revision, idempotency_key, parameter_hash,
                       state, commit_state, created_at, updated_at
                   ) VALUES (?, 'proactive', ?, ?, ?, ?, 'lin-1', 1, 'idem-1', 'param-1', 'completed', 'committed', ?, ?)""",
                ("op-delivered-1", context.scope.installation_id, context.scope.platform,
                 context.scope.kind.value, context.scope.native_scope_id, ts_delivered, ts_delivered),
            )
            conn.execute(
                """INSERT INTO proactive_contacts(
                       contact_id, task_id, origin_key, record_json, body, payload_hash, operation_id, created_at
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                ("contact-delivered-1", "contact-task-1", context.key,
                 '{"decision":"send","administrator_test":false}', "早呀", "hash-1", "op-delivered-1", ts_delivered),
            )
            conn.execute(
                """INSERT INTO background_deliveries(
                       delivery_id, owner, origin_key, request_json, payload_hash, sender_json,
                       task_id, state, delivered_at
                   ) VALUES (?, 'proactive.contact', ?, ?, 'hash-1', '{}', 'deliv-task-1', 'delivered', ?)""",
                ("deliv-1", context.key, '{"source_ref":"contact-delivered-1"}', ts_delivered),
            )
        self.assertTrue(app.contact_schedule._recent_attempt_blocking(context, NOW, timedelta(minutes=30)))
        self.assertTrue(app.contact_schedule._recent_attempt_blocking(context, NOW, timedelta(minutes=30), include_skips=True))
        self.assertFalse(app.contact_schedule._recent_attempt_blocking(context, NOW, timedelta(minutes=1)))

    async def test_rolled_back_transaction_never_poisons_read_cache(self):
        _, _, context, _ = self.setup_state()
        runtime = self.runtime
        policy = ObjectAccessPolicy(runtime)
        initial_tier = policy._subject_tier(context.actor.subject)
        self.assertIsNot(initial_tier, AuthorizationTier.CORE)

        try:
            with runtime.transaction() as conn:
                conn.execute(
                    """INSERT INTO subject_access_tiers VALUES (?, ?, ?, ?, ?)
                       ON CONFLICT(subject_kind, subject_id) DO UPDATE SET tier = excluded.tier""",
                    (context.actor.subject.kind.value, context.actor.subject.subject_id, "core", 99, stamp(NOW)),
                )
                # Inside uncommitted transaction, writer sees uncommitted tier (bypassing shared cache).
                self.assertIs(policy._subject_tier(context.actor.subject), AuthorizationTier.CORE)
                raise RuntimeError("abort write")
        except RuntimeError:
            pass

        # After rollback, readers must see the committed tier, never the aborted CORE tier.
        self.assertIs(policy._subject_tier(context.actor.subject), initial_tier)

    async def test_steady_state_tick_query_count_drops_dramatically_with_revision_cache(self):
        _, app, context, _ = self.setup_state()
        runtime = self.runtime
        config_store = runtime.configuration_store
        personas = PersonaDirectory(runtime)
        identity = PersistentIdentityDirectory(runtime)
        policy = ObjectAccessPolicy(runtime)
        config_owner = SparseConfigurationOwner(runtime)
        state_fields = state_configuration_fields()
        state_target = state_target_for(context)
        body_clock = RoleBodyClock(app.tasks, app.role_life)
        rhythm = ContactRhythm(runtime)
        prefs = app.proactive.preferences.read(context, observed_at=NOW).unwrap()

        def run_one_tick_reads(at=NOW):
            personas.route(context.scope)
            personas.resolve(context.scope, observed_at=NOW)
            identity.resolve_role(context.scope, observed_at=NOW)
            policy.feature_access(
                context.actor, scope=context.scope, action="calendar.read", observed_at=NOW, allow_private_owner=True
            )
            config_owner.read_local(state_target, state_fields)
            body_clock.episodes(context)
            foreground_busy(runtime, context)
            rhythm.first_opening(context, prefs, NOW, input_at=NOW - timedelta(hours=2))
            app.contact_schedule._recent_attempt_blocking(context, at, timedelta(minutes=30))

        # Measure 5 uncached passes (simulating pre-fix cold reads every tick).
        with QueryCounter(runtime, config_store) as uncached:
            for _ in range(5):
                runtime.invalidate_read_cache()
                run_one_tick_reads()

        # Measure 5 cached steady-state passes after 1 warm-up.
        runtime.invalidate_read_cache()
        run_one_tick_reads()
        with QueryCounter(runtime, config_store) as cached:
            for second in range(1, 6):
                run_one_tick_reads(NOW + timedelta(seconds=second))

        self.assertGreater(uncached.total, 40)
        self.assertEqual(cached.total, 0)
        self.assertGreater(runtime.read_cache.stats()["hits"], 0)

    async def test_external_cross_connection_writes_immediately_invalidate_revision_cache(self):
        _, _, context, _ = self.setup_state()
        rt1 = self.runtime
        id1 = PersistentIdentityDirectory(rt1)
        policy1 = ObjectAccessPolicy(rt1)

        # Grant a capability and warm BOTH authorize() and _subject_tier() on rt1.
        id1.issue_grant(
            grant_id="external-revoke-grant",
            subject=context.actor.subject,
            scope=context.scope,
            capability="source.read",
            tier=AuthorizationTier.STANDARD,
            valid_from=NOW,
            expected_revision=id1.revision,
        )
        self.assertTrue(
            id1.authorize(context.actor, scope=context.scope, capability="source.read", observed_at=NOW).is_success
        )
        initial_tier = policy1._subject_tier(context.actor.subject)
        self.assertIsNot(initial_tier, AuthorizationTier.CORE)

        # 1) External StorageRuntime revokes the grant on the same SQLite file.
        rt2 = StorageRuntime.open(data_root=rt1.data_root, installation_id=rt1.installation_id)
        try:
            id2 = PersistentIdentityDirectory(rt2)
            id2.revoke_grant(
                "external-revoke-grant",
                revoked_at=NOW,
                expected_revision=id2.revision,
            )
        finally:
            rt2.close()

        # rt1 MUST immediately observe the external revocation via PRAGMA data_version!
        after_revoke = id1.authorize(
            context.actor, scope=context.scope, capability="source.read", observed_at=NOW
        )
        self.assertFalse(after_revoke.is_success)
        self.assertEqual(after_revoke.failure.code, "authorization_revoked")

        # 2) Raw sqlite3.connect updates subject_access_tiers externally.
        raw = sqlite3.connect(str(rt1.database_path), timeout=5.0)
        try:
            raw.execute(
                """INSERT INTO subject_access_tiers VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(subject_kind, subject_id) DO UPDATE SET tier = excluded.tier""",
                (context.actor.subject.kind.value, context.actor.subject.subject_id, "core", 77, stamp(NOW)),
            )
            raw.commit()
        finally:
            raw.close()

        # rt1 MUST immediately observe the externally updated tier!
        self.assertIs(policy1._subject_tier(context.actor.subject), AuthorizationTier.CORE)

    async def test_pinned_snapshot_does_not_repopulate_live_cache_after_external_commit(self):
        _, _, context, _ = self.setup_state()
        runtime = self.runtime
        policy = ObjectAccessPolicy(runtime)
        subject = context.actor.subject
        initial_tier = policy._subject_tier(subject)
        self.assertIsNot(initial_tier, AuthorizationTier.CORE)

        with runtime.read_snapshot() as snapshot:
            snapshot.execute("SELECT 1 FROM subject_access_tiers LIMIT 1").fetchall()
            writer = sqlite3.connect(str(runtime.database_path), timeout=5.0)
            try:
                writer.execute(
                    """INSERT INTO subject_access_tiers VALUES (?, ?, ?, ?, ?)
                       ON CONFLICT(subject_kind, subject_id) DO UPDATE SET tier = excluded.tier""",
                    (subject.kind.value, subject.subject_id, "core", 77, stamp(NOW)),
                )
                writer.commit()
            finally:
                writer.close()
            self.assertIs(policy._subject_tier(subject), initial_tier)

        self.assertIs(policy._subject_tier(subject), AuthorizationTier.CORE)

    async def test_public_account_link_helpers_return_defensive_copies_preventing_cache_poisoning(self):
        _, _, context, _ = self.setup_state()
        runtime = self.runtime
        member = member_for(context)
        seeded = {
            "revision": 1,
            "groups": [{
                "id": "group-1",
                "persona_id": "persona-1",
                "share_context": True,
                "members": [member],
                "identity": {
                    "enabled": True,
                    "tier": "important",
                    "permissions": {"conversation.reply": True},
                },
                "sharing": {},
                "shared_values": {},
                "shared_revision": 0,
            }],
            "receipts": {},
        }
        with runtime.configuration_store.transaction() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO runtime_metadata VALUES (?, ?)",
                (ACCOUNT_LINKS_KEY, json.dumps(seeded)),
            )
        runtime.private_account_link_persona = lambda _m: "persona-1"

        eff = account_link_identity.effective(runtime, context.actor.subject, context.scope, NOW)
        self.assertEqual(eff["tier"], "important")
        eff["tier"] = "POISONED"
        eff["permissions"]["conversation.reply"] = False
        self.assertEqual(
            account_link_identity.effective(runtime, context.actor.subject, context.scope, NOW)["tier"],
            "important",
        )
        self.assertTrue(
            account_link_identity.effective(runtime, context.actor.subject, context.scope, NOW)["permissions"]["conversation.reply"]
        )

        grp_scope = account_link_identity.group_for_scope(runtime, context.actor.subject, context.scope, NOW)
        grp_scope["persona_id"] = "POISONED"
        self.assertEqual(
            account_link_identity.group_for_scope(runtime, context.actor.subject, context.scope, NOW)["persona_id"],
            "persona-1",
        )

        target = ConfigTarget(
            context.scope.installation_id,
            ConfigLayer.WINDOW,
            context.role_binding.role,
            context.scope,
            bot_id=context.scope.bot_id,
            subject=context.actor.subject,
        )
        grp_target = account_link_settings.group_for_target(runtime, target)
        self.assertEqual(grp_target["id"], "group-1")
        grp_target["id"] = "POISONED"
        self.assertEqual(account_link_settings.group_for_target(runtime, target)["id"], "group-1")


if __name__ == "__main__":
    unittest.main()
