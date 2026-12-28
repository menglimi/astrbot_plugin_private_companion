"""Withdrawing accepted guidance is idempotent for one ``operation_key``.

The dashboard sends one ``operation_key`` per click and reuses it when the same
request is retried on the network.  ``accept``/``reject``/``retain`` already
answer such a replay with ``replayed: True`` and the settled state; ``withdraw``
used to raise ``self_review_command_invalid`` because the row was no longer
``accepted``, so a retried withdrawal looked like a failed one even though the
first request had already settled it.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from companion_v2.execution.models import digest, stamp
from companion_v2.foundation.refs import (RoleOwnerRef, ScopeKind, ScopeRef, SubjectKind,
                                          SubjectRef)
from companion_v2.role_work.journal.self_review_management import SelfReviewManagement
from companion_v2.role_work.journal.self_review_service import SelfReviewService
from companion_v2.storage.runtime import StorageRuntime


NOW = datetime(2026, 11, 1, 22, 0, tzinfo=timezone(timedelta(hours=8)))
OWNER = RoleOwnerRef("install-1", "bot-1", "kazusa")
SCOPE = ScopeRef("install-1", "qq", ScopeKind.PRIVATE, "private-kazusa", bot_id="bot-1",
                 account_id="acc-1", conversation_id="conv-1", session_id="session-1")
CONTEXT = SimpleNamespace(key="companion:role:kazusa", scope=SCOPE)
OPERATOR = SimpleNamespace(subject=SubjectRef("install-1", SubjectKind.HUMAN, "owner-1"),
                           binding_id="binding:1", binding_revision=3)


class FakeEvidence:
    def describe_handles(self, handles, opened_at, closed_at, context, at):
        return [{"handle": handle, "kind": "reply", "text": "已送达回复：" + handle}
                for handle in handles]


class SelfReviewWithdrawReplayTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory(prefix="companion-v2-self-review-withdraw-")
        self.runtime = StorageRuntime.open(data_root=Path(self.temporary.name) / "v2-data",
                                           installation_id="self-review-withdraw")
        self.notified = []
        app = SimpleNamespace(runtime=self.runtime, role_self_review_evidence=FakeEvidence(),
                              notify=lambda: self.notified.append(1),
                              role_growth=SimpleNamespace(runtime=self.runtime))
        service = SelfReviewService(self.runtime)
        service.app = app
        app.self_review = service
        self.management = SelfReviewManagement(app)
        # Authorization and the clock are not what these contracts cover.
        self.management.management._authorize = lambda operator, context, at: (OWNER, 4)
        self.management.management.ledger = SimpleNamespace(now=lambda: NOW)

    def tearDown(self):
        self.runtime.close()
        self.temporary.cleanup()

    def insert_accepted(self, *, day=0, label="nightly"):
        created = NOW - timedelta(days=day)
        request_key = f"{label}:window:{created.date().isoformat()}"
        run_id = "self-review:" + digest([CONTEXT.key, request_key])
        window = {"opened_at": (created - timedelta(days=1)).isoformat(),
                  "closed_at": created.isoformat(), "handles": [f"h-{label}-{day}"],
                  "kinds": ["conversation"]}
        with self.runtime.transaction() as connection:
            connection.execute("INSERT INTO role_self_review_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (run_id, digest(OWNER), digest(SCOPE), json.dumps(window), f"material-{label}-{day}",
                 f"summary {label}", "decided", stamp(created), stamp(created)))
            connection.execute("INSERT INTO role_self_review_items VALUES "
                "(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (run_id + ":item:0", run_id, digest(OWNER), digest(SCOPE), "keep",
                 f"observation {label}", "next action", 0.8, json.dumps([f"h-{label}-{day}"]),
                 stamp(created + timedelta(hours=24)), "accepted", stamp(created),
                 None, None, None, 0))
        return run_id + ":item:0"

    def active_item(self, item_id):
        page = self.management.list(operator=OPERATOR, context=CONTEXT, state="active", limit=50)
        self.assertTrue(page.is_success, page.failure)
        matches = [item for item in page.unwrap()["items"] if item["item_id"] == item_id]
        self.assertEqual(len(matches), 1)
        return matches[0]

    def stored(self, item_id):
        return self.runtime.read_one(
            "SELECT state, decided_at, decided_by, decision_key FROM role_self_review_items "
            "WHERE item_id = ?", (item_id,))

    def withdraw(self, item_id, view_token, operation_key):
        return self.management.command(operator=OPERATOR, context=CONTEXT, item_id=item_id,
                                       action="withdraw", view_token=view_token,
                                       operation_key=operation_key)

    def test_a_retried_withdraw_with_the_same_operation_key_replays_as_withdrawn(self):
        item_id = self.insert_accepted()
        token = self.active_item(item_id)["view_token"]

        first = self.withdraw(item_id, token, "withdraw-once")
        self.assertTrue(first.is_success, first.failure)
        self.assertEqual(first.unwrap(),
                         {"item_id": item_id, "state": "withdrawn", "replayed": False})
        settled = self.stored(item_id)
        self.assertEqual(settled["state"], "rejected")
        self.assertEqual(settled["decided_by"], "withdrawn:owner-1")
        notified_once = len(self.notified)

        # The same click retried on the network reuses operation_key and view_token.
        again = self.withdraw(item_id, token, "withdraw-once")
        self.assertTrue(again.is_success, again.failure)
        self.assertEqual(again.unwrap(),
                         {"item_id": item_id, "state": "withdrawn", "replayed": True})
        # A replay reads the settled row; it neither rewrites it nor notifies again.
        self.assertEqual(dict(self.stored(item_id)), dict(settled))
        self.assertEqual(len(self.notified), notified_once)

    def test_a_withdraw_with_a_new_operation_key_is_still_refused(self):
        item_id = self.insert_accepted()
        token = self.active_item(item_id)["view_token"]
        first = self.withdraw(item_id, token, "withdraw-once")
        self.assertTrue(first.is_success, first.failure)
        settled = self.stored(item_id)

        other = self.withdraw(item_id, token, "withdraw-twice")
        self.assertFalse(other.is_success)
        self.assertEqual(other.failure.code, "self_review_command_invalid")
        self.assertEqual(other.failure.reason, "only accepted guidance can be withdrawn")
        self.assertEqual(dict(self.stored(item_id)), dict(settled))

    def test_the_view_token_is_checked_before_a_replay_is_answered(self):
        item_id = self.insert_accepted()
        token = self.active_item(item_id)["view_token"]
        first = self.withdraw(item_id, token, "withdraw-once")
        self.assertTrue(first.is_success, first.failure)

        stale = self.withdraw(item_id, "not-the-view-token", "withdraw-once")
        self.assertFalse(stale.is_success)
        self.assertEqual(stale.failure.code, "self_review_view_stale")


if __name__ == "__main__":
    unittest.main()
