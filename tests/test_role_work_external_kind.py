"""External role activities are a real work kind, not an unhandled string.

``astrbot_host/external_activity.py`` builds ``RoleWorkSpec("external", ...)``
before it runs a registered activity. The spec used to accept only reading and
sleep, so that path raised ``unknown role execution kind`` the moment it ran —
the whole external-activity feature was unreachable.
"""

from datetime import datetime, timezone
import unittest

from companion_v2.foundation.refs import ScopeKind, ScopeRef, SourceRef, VersionRef
from companion_v2.role_work.work_models import RoleWorkSpec


NOW = datetime(2026, 12, 8, tzinfo=timezone.utc)


def _scope():
    return ScopeRef("install-1", "qq", ScopeKind.PRIVATE, "private-1",
                    bot_id="bot-1", account_id="account-1",
                    conversation_id="conversation-1", session_id="session-1")


def _source():
    return SourceRef("source-1", "conversation.host_input", _scope(), VersionRef("source-1", 1), NOW)


class RoleWorkSpecExternalTests(unittest.TestCase):
    def test_external_kind_is_accepted(self):
        spec = RoleWorkSpec("external", "context-key", "request-1")
        self.assertEqual(spec.kind, "external")
        self.assertIsNone(spec.source)
        self.assertIsNone(spec.due_at)

    def test_external_rejects_reading_and_sleep_fields(self):
        for overrides in ({"source": _source()}, {"content_hash": "h"},
                          {"start_offset": 0}, {"end_offset": 1}, {"due_at": NOW}):
            with self.subTest(overrides=overrides):
                with self.assertRaises(ValueError) as caught:
                    RoleWorkSpec("external", "context-key", "request-1", **overrides)
                self.assertIn("external execution carries no original span or wake time",
                              str(caught.exception))

    def test_external_still_requires_stable_identities(self):
        for overrides in ({"context_key": ""}, {"request_id": ""},
                          {"context_key": "x" * 257}):
            with self.subTest(overrides=overrides):
                with self.assertRaises(ValueError):
                    RoleWorkSpec("external", **{"context_key": "c", "request_id": "r", **overrides})

    def test_unknown_kind_is_still_refused(self):
        with self.assertRaises(ValueError) as caught:
            RoleWorkSpec("telepathy", "context-key", "request-1")
        self.assertEqual(str(caught.exception), "unknown role execution kind")

    def test_reading_and_sleep_keep_their_own_rules(self):
        with self.assertRaises(ValueError):
            RoleWorkSpec("reading", "context-key", "request-1")
        with self.assertRaises(ValueError):
            RoleWorkSpec("sleep", "context-key", "request-1")
        self.assertIsNotNone(RoleWorkSpec("sleep", "context-key", "request-1", due_at=NOW).due_at)
