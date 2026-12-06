"""Hot-path SQLite indexes and revision-cache contracts (PR #1125).

Covers the four ``_PERFORMANCE_INDEX_STATEMENTS`` entries this change adds, the
proactive and ``conversation_contexts`` rewrites they serve, and the read-cache
contract that a transient read failure fails open without poisoning the revision
cache. One seeded ``StorageRuntime`` is shared per class so the 147-table schema
build runs once instead of once per test.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from tests import astrbot_data_root  # noqa: F401
from companion_v2.conversation.native_turns import NativeConversationTurns
from companion_v2.execution.models import TaskContext, encode
from companion_v2.expression.configuration import _sole_private_participant
from companion_v2.expression.private_scope import _distinct_role_private_contexts
from companion_v2.foundation.refs import AudienceRef, ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.identity_policy.models import (
    AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding)
from companion_v2.proactive.scheduling import ContactSchedule
from companion_v2.proactive.service import CONTACT_KIND, ProactiveContacts
from companion_v2.storage.native_dedup import (
    _CONTEXT_CACHE, has_unhashed_context_rows, matching_context_hashes,
    resolve_context_json, store_context_json, warm_context_cache)
from companion_v2.storage.read_cache import _TransientReadError
from companion_v2.storage.runtime import StorageReaderBusyError, StorageRuntime

INSTALLATION_ID = "hot-path-1125"
NEW_INDEXES = (
    "idx_execution_tasks_origin_kind_created",
    "idx_proactive_contacts_origin_purpose_created",
    "idx_proactive_contacts_origin_voice_recent",
    "idx_proactive_contacts_origin_poke_recent",
)
UPSTREAM_INDEXES = (
    "idx_execution_tasks_origin_kind_id",
    "idx_execution_tasks_kind_state_created",
    "idx_conversation_batches_group_role",
)
TASK_LATEST = ("SELECT created_at AS at FROM execution_tasks WHERE origin_key = ? AND kind = ? "
               "ORDER BY created_at DESC LIMIT 1")
TASK_LATEST_LEGACY = "SELECT MAX(created_at) AS at FROM execution_tasks WHERE origin_key = ? AND kind = ?"
_JOIN = ("FROM execution_tasks t LEFT JOIN proactive_contacts c ON c.task_id = t.task_id "
         "WHERE t.origin_key = ? AND t.kind = ? "
         "AND COALESCE(json_extract(c.record_json, '$.decision'), 'send') != 'skip'")
TASK_JOINED = f"SELECT t.created_at AS at {_JOIN} ORDER BY t.created_at DESC LIMIT 1"
TASK_JOINED_LEGACY = f"SELECT MAX(t.created_at) AS at {_JOIN}"
PURPOSE = ("SELECT record_json, created_at FROM proactive_contacts WHERE origin_key = ? "
           "AND json_extract(record_json, '$.purpose') = ? ORDER BY created_at DESC LIMIT 1")
PURPOSE_LEGACY = ("SELECT MAX(created_at) AS at FROM proactive_contacts WHERE origin_key = ? "
                  "AND json_extract(record_json, '$.purpose') = ?")
VOICE = ("SELECT created_at FROM proactive_contacts WHERE origin_key = ? "
         "AND json_extract(record_json, '$.voice') IS NOT NULL ORDER BY created_at DESC LIMIT 1")
POKE = ("SELECT created_at FROM proactive_contacts WHERE origin_key = ? "
        "AND json_extract(record_json, '$.poke') IS NOT NULL ORDER BY created_at DESC LIMIT 1")
VOICE_LEGACY = ("SELECT created_at FROM proactive_contacts WHERE origin_key = ? "
                "AND json_extract(record_json, ?) IS NOT NULL ORDER BY created_at DESC LIMIT 1")
INLINE_SCOPE = """json_extract(context_json, '$.role_binding.role.subject_id') = ?
    AND json_extract(context_json, '$.role_binding.scope.bot_id') = ?
    AND json_extract(context_json, '$.role_binding.scope.installation_id') = ?
    AND json_extract(context_json, '$.audience.scope.kind') = 'private'"""
HASH_SCOPE = """json_extract(context_json, '$.role_binding.role.subject_id') = ?
    AND json_extract(context_json, '$.role_binding.scope.bot_id') = ?
    AND json_extract(context_json, '$.role_binding.scope.installation_id') = ?
    AND scope_kind IN ('private', '')"""


def make_context(index=1, kind=ScopeKind.PRIVATE, bot_id="bot-a") -> TaskContext:
    scope = ScopeRef(INSTALLATION_ID, "onebot", kind, f"native-{index}", bot_id, "login-a",
                     f"conv-{index}", f"sess-{index}")
    principal = AuthenticatedHostPrincipal(
        INSTALLATION_ID, "host-a", "onebot", f"user-{index}", bot_id, "login-a")
    actor = ResolvedIdentity(principal, SubjectRef(
        INSTALLATION_ID, SubjectKind.HUMAN, f"human-{index}"), f"b-{index}", 1, 1)
    role = SubjectRef(INSTALLATION_ID, SubjectKind.BOT, "role-a")
    return TaskContext(actor, RoleBinding(scope, role, 1), AudienceRef(scope, (actor.subject,)))


def scope_parameters(context) -> tuple[str, str, str]:
    return (context.role_binding.role.subject_id, context.scope.bot_id,
            context.scope.installation_id)


def at_day(month: int, day: int) -> datetime:
    return datetime(2026, month, day, tzinfo=timezone.utc)


class _BareReader:
    """Runtime-shaped stub with no ``_read_cache``: the bare-connection branch."""

    def __init__(self, *, error=None, rows=()) -> None:
        self._error, self._rows, self.calls = error, rows, 0

    def has_table(self, name: str) -> bool:  # noqa: ARG002 - signature parity
        return True

    def read_all(self, statement: str, parameters: tuple = ()) -> list:  # noqa: ARG002
        self.calls += 1
        if self._error is not None:
            raise self._error
        return list(self._rows)

    def read_one(self, statement: str, parameters: tuple = ()) -> object:  # noqa: ARG002
        self.calls += 1
        if self._error is not None:
            raise self._error
        return self._rows[0] if self._rows else None


def seed_hot_path(runtime, rows: int = 240) -> None:
    """Seed deliberate timestamp ties across six origins plus three private contexts."""
    contacts, tasks, batches = [], [], []
    for index in range(rows):
        origin, slot = f"origin-{index % 6}", (index // 6) % 3
        record = {"purpose": ("voluntary", "followup", "reminder")[index % 3],
                  "decision": "skip" if index % 7 == 0 else "sealed"}
        if slot == 0:
            record["voice"] = {"asset": f"voice-{index}"}
        elif slot == 1:
            record["poke"] = {"count": index}
        created = f"2026-12-{1 + index % 9:02d}T0{index % 5}:00:00+00:00"
        contacts.append((f"contact-{index}", f"task-{index}", origin, json.dumps(record),
                         "body", "hash", f"operation-{index}", created))
        tasks.append((f"task-{index}", origin, CONTACT_KIND, "background", f"dedupe-{index}",
                      f"request-{index}", 1, "succeeded", 1, 1, f"attempt-{index}",
                      "2026-12-06T00:00:00+00:00", "2026-12-07T00:00:00+00:00",
                      created, created, "{}"))
        if index % 6 == 0:
            batches.append((f"batch-{index}", origin, encode(make_context(1)), "role",
                            "sealed", 1, created, None, "[]", None, None, 0, "text"))
    connection = sqlite3.connect(runtime._database_path)
    try:
        connection.execute("PRAGMA foreign_keys = OFF")
        connection.executemany(
            "INSERT INTO proactive_contacts VALUES (?,?,?,?,?,?,?,?)", contacts)
        connection.executemany(
            "INSERT INTO execution_tasks VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", tasks)
        connection.executemany(
            "INSERT INTO conversation_batches VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", batches)
        for extra in range(3):
            store_context_json(
                connection,
                json.dumps({"role_binding": {
                    "role": {"subject_id": "role-a"},
                    "scope": {"bot_id": "bot-a", "installation_id": INSTALLATION_ID}},
                    "audience": {"scope": {"kind": "private",
                                           "conversation_id": f"conv-seed-{extra}"}},
                    "actor": {"subject": {"subject_id": "human-1"}}}, separators=(",", ":")),
                context_key=f"ctx-seed-{extra}", scope_kind="private",
                role_binding_key="role", created_at=f"2026-12-06T00:00:0{extra}+00:00")
        connection.commit()
    finally:
        connection.close()


class HotPathTests(unittest.TestCase):
    """One seeded database shared by every read-only and fail-open assertion."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = TemporaryDirectory(prefix="hot-path-1125-")
        cls.runtime = StorageRuntime.open(
            data_root=Path(cls._tmp.name), installation_id=INSTALLATION_ID)
        NativeConversationTurns(cls.runtime)
        seed_hot_path(cls.runtime)

    @classmethod
    def tearDownClass(cls):
        cls.runtime.close()
        cls._tmp.cleanup()

    def plan(self, sql, parameters=()) -> str:
        return " | ".join(str(row["detail"]) for row in self.runtime.read_all(
            "EXPLAIN QUERY PLAN " + sql, parameters))

    def plans(self) -> dict:
        return {"execution_tasks": self.plan(TASK_LATEST, ("origin-1", CONTACT_KIND)),
                "purpose": self.plan(PURPOSE, ("origin-1", "voluntary")),
                "voice": self.plan(VOICE, ("origin-1",)),
                "poke": self.plan(POKE, ("origin-1",))}

    def store(self, context, *, scope_kind="private",
              created_at="2026-12-06T00:00:01+00:00") -> str:
        with self.runtime.transaction() as connection:
            _, digest = store_context_json(
                connection, encode(context), context_key=context.key, scope_kind=scope_kind,
                role_binding_key="role", created_at=created_at)
        return digest

    def counting_read_all(self, calls):
        original = self.runtime.read_all

        def counting(statement, parameters=()):
            calls.append(statement)
            return original(statement, parameters)

        self.runtime.read_all = counting
        return original

    def test_query_plans_seek_new_indexes_before_and_after_analyze(self):
        names = {row["name"] for row in self.runtime.read_all(
            "SELECT name FROM sqlite_master WHERE type = 'index'", ())}
        for name in NEW_INDEXES + UPSTREAM_INDEXES:
            self.assertIn(name, names)
        targets = {
            "execution_tasks": ("idx_execution_tasks_origin_kind_created", "execution_tasks"),
            "purpose": ("idx_proactive_contacts_origin_purpose_created", "proactive_contacts"),
            "voice": ("idx_proactive_contacts_origin_voice_recent", "proactive_contacts"),
            "poke": ("idx_proactive_contacts_origin_poke_recent", "proactive_contacts"),
        }
        for phase in ("before", "after"):
            for label, (index_name, table) in targets.items():
                plan = self.plans()[label]
                self.assertIn(index_name, plan, msg=f"{phase} ANALYZE {label}: {plan}")
                self.assertNotIn(f"SCAN {table}", plan, msg=f"{phase} ANALYZE {label}: {plan}")
            if phase == "before":
                with self.runtime.transaction() as connection:
                    connection.execute("ANALYZE")

    def test_task_and_contact_rewrites_match_legacy_queries(self):
        for origin in ("origin-0", "origin-1", "origin-5"):
            legacy = self.runtime.read_one(TASK_LATEST_LEGACY, (origin, CONTACT_KIND))
            rewritten = self.runtime.read_one(TASK_LATEST, (origin, CONTACT_KIND))
            self.assertIsNotNone(legacy, msg=origin)
            self.assertEqual(legacy["at"], rewritten["at"])
        for origin in ("origin-0", "origin-2"):
            legacy = self.runtime.read_one(TASK_JOINED_LEGACY, (origin, CONTACT_KIND))
            rewritten = self.runtime.read_one(TASK_JOINED, (origin, CONTACT_KIND))
            self.assertIsNotNone(legacy, msg=origin)
            self.assertEqual(legacy["at"], rewritten["at"])
        for origin in ("origin-0", "origin-3"):
            for name, sql in (("voice", VOICE), ("poke", POKE)):
                legacy = self.runtime.read_one(VOICE_LEGACY, (origin, f"$.{name}"))
                rewritten = self.runtime.read_one(sql, (origin,))
                self.assertIsNotNone(legacy, msg=f"{origin}/{name}")
                self.assertEqual(legacy["created_at"], rewritten["created_at"])
            row = self.runtime.read_one(PURPOSE, (origin, "voluntary"))
            self.assertIsNotNone(row)
            self.assertEqual(json.loads(row["record_json"])["purpose"], "voluntary")
            self.assertEqual(
                row["created_at"],
                self.runtime.read_one(PURPOSE_LEGACY, (origin, "voluntary"))["at"])

    def test_recent_attempt_and_last_plan_reads_use_rewritten_queries(self):
        host, context = SimpleNamespace(runtime=self.runtime), SimpleNamespace(key="origin-2")
        blocked = ContactSchedule._recent_attempt_blocking
        self.assertFalse(blocked(host, context, at_day(12, 31), timedelta(days=1),
                                 include_skips=True))
        self.assertTrue(blocked(host, context, at_day(11, 1), timedelta(days=1),
                                include_skips=True))
        self.assertTrue(blocked(host, context, at_day(11, 1), timedelta(days=1)))
        self.assertFalse(blocked(host, context, at_day(12, 31), timedelta(days=1)))
        for name, sql in (("voice", VOICE), ("poke", POKE)):
            legacy = self.runtime.read_one(sql, ("origin-3",))
            self.assertIsNotNone(legacy, msg=name)
            self.assertEqual(
                ProactiveContacts._last_plan_at(host, SimpleNamespace(key="origin-3"), name),
                datetime.fromisoformat(legacy["created_at"]))

    def test_sources_no_longer_use_aggregate_or_parameterised_extract(self):
        root = Path(__file__).resolve().parent.parent
        scheduling = (root / "companion_v2/proactive/scheduling.py").read_text(encoding="utf-8")
        service = (root / "companion_v2/proactive/service.py").read_text(encoding="utf-8")
        self.assertNotIn("MAX(created_at) AS at FROM execution_tasks", scheduling)
        self.assertNotIn("MAX(t.created_at) AS at", scheduling)
        self.assertIn(TASK_LATEST, scheduling)
        self.assertNotIn("json_extract(record_json, ?)", service)
        self.assertIn("json_extract(record_json, '$.voice') IS NOT NULL", service)
        self.assertIn("json_extract(record_json, '$.poke') IS NOT NULL", service)
        self.assertIn("prior_by_purpose", service)

    def test_scope_kind_pushdown_matches_direct_scan_and_excludes_group_rows(self):
        parameters = scope_parameters(make_context(1))
        direct = {row["context_hash"] for row in self.runtime.read_all(
            f"SELECT context_hash FROM conversation_contexts WHERE {HASH_SCOPE}", parameters)}
        pushed = matching_context_hashes(self.runtime, HASH_SCOPE, parameters)
        self.assertEqual(set(pushed), direct)
        self.assertEqual(matching_context_hashes(self.runtime, HASH_SCOPE, parameters), pushed)
        private, inconsistent = make_context(1, bot_id="bot-scope"), make_context(
            2, bot_id="bot-scope")
        self.store(private, created_at="2026-12-06T00:00:01+00:00")
        # scope_kind says group while the JSON still claims a private audience.
        self.store(inconsistent, scope_kind="group", created_at="2026-12-06T00:00:02+00:00")
        scoped = scope_parameters(private)
        scoped_down = matching_context_hashes(self.runtime, HASH_SCOPE, scoped)
        without = matching_context_hashes(self.runtime, INLINE_SCOPE, scoped)
        self.assertEqual(len(scoped_down), 1)
        self.assertEqual(len(without), 2)
        self.assertNotEqual(set(scoped_down), set(without))

    def test_role_private_reads_skip_other_audiences_and_serve_from_cache(self):
        self.store(make_context(7, bot_id="bot-sole"), created_at="2026-12-06T00:00:01+00:00")
        self.store(make_context(9, bot_id="bot-sole"), scope_kind="group",
                   created_at="2026-12-06T00:00:02+00:00")
        # Without the scope_kind pushdown the two subjects would look ambiguous.
        self.assertEqual(
            _sole_private_participant(self.runtime, make_context(7, bot_id="bot-sole")),
            "human-7")
        calls = []
        original = self.counting_read_all(calls)
        try:
            _sole_private_participant(self.runtime, make_context(7, bot_id="bot-sole"))
            self.assertEqual(calls, [])
        finally:
            self.runtime.read_all = original
        private = make_context(1, bot_id="bot-distinct")
        group = make_context(2, ScopeKind.GROUP, bot_id="bot-distinct")
        connection = sqlite3.connect(self.runtime._database_path)
        try:
            connection.execute("PRAGMA foreign_keys = OFF")
            for name, candidate, created in (
                    ("private", private, "2026-12-06T00:00:01+00:00"),
                    ("group", group, "2026-12-06T00:00:02+00:00")):
                connection.execute(
                    "INSERT INTO conversation_batches VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (f"batch-distinct-{name}", name, encode(candidate), "role", "sealed", 1,
                     created, None, "[]", None, None, 0, "text"))
            connection.commit()
        finally:
            connection.close()
        query = make_context(1, bot_id="bot-distinct")
        distinct = _distinct_role_private_contexts(self.runtime, query)
        self.assertEqual([item.key for item in distinct], [private.key])
        self.assertEqual(distinct, _distinct_role_private_contexts(self.runtime, query))
        calls = []
        original = self.counting_read_all(calls)
        try:
            _distinct_role_private_contexts(self.runtime, query)
            self.assertEqual(calls, [])
        finally:
            self.runtime.read_all = original

    def test_warm_context_cache_resolves_without_extra_row_fetch(self):
        context = make_context(42)
        encoded = encode(context)
        digest = self.store(context)
        _CONTEXT_CACHE.pop(digest, None)
        warm_context_cache(self.runtime, [digest])
        reference = json.dumps({"_ctx_ref": digest}, separators=(",", ":"))
        self.assertEqual(resolve_context_json(self.runtime, reference), encoded)
        self.assertEqual(resolve_context_json(self.runtime, reference), encoded)

    def test_revision_cache_hit_and_write_epoch_invalidation(self):
        parameters = ("role-a", "bot-b", INSTALLATION_ID)
        calls = []
        original = self.counting_read_all(calls)
        try:
            self.assertEqual(matching_context_hashes(self.runtime, HASH_SCOPE, parameters), ())
            self.assertEqual(matching_context_hashes(self.runtime, HASH_SCOPE, parameters), ())
            self.assertEqual(len(calls), 1)  # second call served from the revision cache
            digest = self.store(make_context(3, bot_id="bot-b"))
            self.assertEqual(
                matching_context_hashes(self.runtime, HASH_SCOPE, parameters), (digest,))
            self.assertEqual(len(calls), 2)  # a write epoch bump forces a reload
        finally:
            self.runtime.read_all = original

    def test_transient_and_missing_schema_contracts(self):
        size_before = self.runtime.read_cache.stats()["size"]
        original = self.runtime.read_all
        for error in (sqlite3.OperationalError("database is locked"),
                      StorageReaderBusyError("V2 SQLite reader pool exhausted")):
            def broken(statement, parameters=(), error=error):
                raise error

            self.runtime.read_all = broken
            try:
                self.assertEqual(matching_context_hashes(self.runtime, "1 = 1"), ())
                self.assertIsNone(_sole_private_participant(self.runtime, make_context(1)))
                self.assertEqual(
                    _distinct_role_private_contexts(self.runtime, make_context(1)), ())
                with self.assertRaises(_TransientReadError):
                    matching_context_hashes(self.runtime, "1 = 1", raise_on_transient=True)
                self.assertEqual(self.runtime.read_cache.stats()["size"], size_before)
            finally:
                self.runtime.read_all = original
        # Recovery is immediate: the transient failures were never cached.
        self.assertGreater(len(matching_context_hashes(self.runtime, "1 = 1")), 1)
        self.assertEqual(_sole_private_participant(self.runtime, make_context(1)), "human-1")

        def missing(statement, parameters=()):
            if "context_hash" in statement and "conversation_contexts" in statement:
                raise sqlite3.OperationalError("no such column: scope_kind")
            raise sqlite3.OperationalError("no such table: conversation_contexts")

        self.runtime.read_all = missing
        try:
            self.assertEqual(matching_context_hashes(self.runtime, "1 = 6"), ())
            self.assertEqual(
                matching_context_hashes(self.runtime, "1 = 7", raise_on_transient=True), ())
            self.assertIsNone(
                _sole_private_participant(self.runtime, make_context(1, bot_id="bot-missing")))
            self.assertEqual(_distinct_role_private_contexts(
                self.runtime, make_context(1, bot_id="bot-missing")), ())
        finally:
            self.runtime.read_all = original


class BareReaderContractTests(unittest.TestCase):
    """No ``StorageRuntime``: the bare-connection branch of every contract."""

    def test_bare_reader_transient_errors_fail_open_and_return_rows(self):
        for error in (sqlite3.OperationalError("database is locked"),
                      StorageReaderBusyError("reader pool exhausted")):
            reader = _BareReader(error=error)
            self.assertEqual(matching_context_hashes(reader, "1 = 1"), ())
            with self.assertRaises(_TransientReadError):
                matching_context_hashes(reader, "1 = 1", raise_on_transient=True)
        reader = _BareReader(rows=({"context_hash": "hash-a"},))
        self.assertEqual(matching_context_hashes(reader, "1 = 1"), ("hash-a",))
        self.assertEqual(reader.calls, 1)  # No cache: every call loads.

    def test_has_unhashed_context_rows_and_warm_transient_contract(self):
        reader = _BareReader(error=sqlite3.OperationalError("database is locked"))
        self.assertTrue(has_unhashed_context_rows(reader, "conversation_native_turns"))
        with self.assertRaises(_TransientReadError):
            has_unhashed_context_rows(
                reader, "conversation_native_turns", raise_on_transient=True)
        missing = _BareReader(error=sqlite3.OperationalError("no such table: native"))
        self.assertTrue(has_unhashed_context_rows(missing, "conversation_native_turns"))
        self.assertTrue(has_unhashed_context_rows(
            missing, "conversation_native_turns", raise_on_transient=True))
        warm_context_cache(reader, ["hash-a"])  # Fail-open by default.
        with self.assertRaises(_TransientReadError):
            warm_context_cache(reader, ["hash-a"], raise_on_transient=True)


if __name__ == "__main__":
    unittest.main()
