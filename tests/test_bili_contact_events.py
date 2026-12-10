"""看视频回执变成接触候选，且只候选一次。"""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest

from companion_v2.foundation.refs import ScopeKind, ScopeRef
from companion_v2.proactive.bili_events import BiliContactEvents, RECEIPT_PREFIX
from companion_v2.storage.runtime import StorageRuntime


NOW = datetime(2026, 12, 8, 15, 0, tzinfo=timezone.utc)


def _scope():
    return ScopeRef("install-1", "qq", ScopeKind.PRIVATE, "private-1",
                    bot_id="bot-1", account_id="account-1",
                    conversation_id="conversation-1", session_id="session-1")


def _context():
    return NS(scope=_scope(), audience=NS(scope=_scope()), key="context-key-1")


class FakePreferences:
    def __init__(self, blocked=""):
        self.blocked = blocked
        self.asked = []

    def reason(self, purpose):
        self.asked.append(purpose)
        return self.blocked


class BiliContactEventsTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory(prefix="bili-events-")
        self.runtime = StorageRuntime.open(data_root=Path(self.temporary.name) / "v2",
                                           installation_id="bili-events")
        self.known = set()
        self.contacts = NS(runtime=self.runtime, task_id=self._task_id)
        self.events = BiliContactEvents(self.contacts)

    def tearDown(self):
        self.runtime.close()
        self.temporary.cleanup()

    def _task_id(self, context, opportunity):
        return "task-" + opportunity.opportunity_id

    def publish(self, bvid="BV1xx411c7mD", *, title="标题", summary="摘要",
                watched_at=None, age=timedelta(0), score=8.0):
        stamp = (watched_at or NOW) - age
        with self.runtime.transaction() as connection:
            connection.execute(
                "INSERT INTO runtime_metadata(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (RECEIPT_PREFIX + bvid,
                 json.dumps({"bvid": bvid, "title": title, "summary": summary,
                             "watched_at": stamp.isoformat(timespec="seconds"),
                             "source": "proactive", "score": score},
                            ensure_ascii=False)))

    def test_a_fresh_receipt_becomes_one_candidate(self):
        self.publish()
        candidate = self.events.select(_context(), FakePreferences(), NOW)
        self.assertIsNotNone(candidate)
        opportunity, intents, marker = candidate
        # 机会按天而不是按视频：今天提过一次就没了，不会因为又看了几条再拿机会
        self.assertEqual(opportunity.opportunity_id, "bili-watch-2026-12-08")
        self.assertEqual(len(intents), 1)
        self.assertEqual(intents[0].purpose, "life")
        self.assertIn("标题", intents[0].thought.summary)
        self.assertIn("摘要", intents[0].thought.summary)
        self.assertEqual(marker["bvid"], "BV1xx411c7mD")

    def test_low_score_is_not_worth_talking_about(self):
        self.publish(score=4.0)
        self.assertIsNone(self.events.select(_context(), FakePreferences(), NOW))

    def test_a_good_score_qualifies(self):
        self.publish(score=8.5)
        self.assertIsNotNone(self.events.select(_context(), FakePreferences(), NOW))

    def test_receipt_without_a_score_is_not_offered(self):
        self.publish(score=None)
        self.events._wants_to_share = lambda context, day: True
        self.assertIsNone(self.events.select(_context(), FakePreferences(), NOW))

    def test_invalid_or_non_finite_scores_are_not_offered(self):
        for score in ("8", True, float("nan"), float("inf")):
            with self.subTest(score=score):
                self.publish(score=score)
                self.events._wants_to_share = lambda context, day: True
                self.assertIsNone(self.events.select(_context(), FakePreferences(), NOW))

    def test_only_the_best_of_the_day_is_offered(self):
        self.publish("BV1bad000001", title="差的", score=4.0, age=timedelta(minutes=10))
        self.publish("BV1good00002", title="好的", score=9.0)
        opportunity, intents, marker = self.events.select(_context(), FakePreferences(), NOW)
        self.assertEqual(marker["bvid"], "BV1good00002")
        self.assertIn("好的", intents[0].thought.summary)

    def test_some_days_she_just_does_not_bring_it_up(self):
        # 掷骰决定今天提不提；扫一批上下文键，应当既有提的也有不提的
        from companion_v2.proactive.bili_events import BiliContactEvents as Events

        wanted = {Events._wants_to_share(_context(), NOW.date().replace(day=day))
                  for day in range(1, 29)}
        self.assertEqual(wanted, {True, False})

    def test_no_receipt_means_no_candidate(self):
        self.assertIsNone(self.events.select(_context(), FakePreferences(), NOW))

    def test_stale_receipt_is_ignored(self):
        self.publish(age=timedelta(hours=30))
        self.assertIsNone(self.events.select(_context(), FakePreferences(), NOW))

    def test_future_receipt_is_ignored(self):
        self.publish(watched_at=NOW + timedelta(hours=2))
        self.assertIsNone(self.events.select(_context(), FakePreferences(), NOW))

    def test_suppressed_purpose_skips_the_scan(self):
        self.publish()
        preferences = FakePreferences(blocked="quiet_hours")
        self.assertIsNone(self.events.select(_context(), preferences, NOW))
        self.assertEqual(preferences.asked, ["life"])

    def test_already_discussed_receipt_is_skipped(self):
        self.publish()
        context = _context()
        opportunity, _, _ = self.events.select(context, FakePreferences(), NOW)
        self.known.add(self._task_id(context, opportunity))
        self.events._known = lambda ctx, opp: opp.opportunity_id in {
            item.replace("task-", "", 1) for item in self.known}
        self.assertIsNone(self.events.select(context, FakePreferences(), NOW))

    def test_newest_receipt_wins_when_scores_tie(self):
        self.publish("BV1old000001", title="旧的", age=timedelta(hours=3))
        self.publish("BV1new000002", title="新的")
        _, intents, marker = self.events.select(_context(), FakePreferences(), NOW)
        self.assertEqual(marker["bvid"], "BV1new000002")
        self.assertIn("新的", intents[0].thought.summary)

    def test_validate_rejects_a_malformed_marker(self):
        from companion_v2.execution.models import TaskError

        with self.assertRaises(TaskError):
            self.events.validate(_context(), {"bvid": "x"}, NOW)

    def test_validate_accepts_a_live_marker(self):
        self.publish()
        _, _, marker = self.events.select(_context(), FakePreferences(), NOW)
        self.assertTrue(self.events.validate(_context(), marker, NOW))

    def test_broken_receipt_json_is_skipped(self):
        with self.runtime.transaction() as connection:
            connection.execute(
                "INSERT INTO runtime_metadata(key, value) VALUES (?, ?)",
                (RECEIPT_PREFIX + "BV1broken", "not-json"))
        self.publish()
        _, _, marker = self.events.select(_context(), FakePreferences(), NOW)
        self.assertEqual(marker["bvid"], "BV1xx411c7mD")
