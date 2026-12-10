"""A watch lands in her own day, and a missing profile never breaks the watch."""

from dataclasses import replace
from datetime import datetime, timezone
from types import SimpleNamespace as NS
import unittest

from astrbot_host.native_extensions.bili.runtime import BiliRuntime
from companion_v2.foundation.refs import ScopeKind, ScopeRef


NOW = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)


def _scope():
    return ScopeRef("install-1", "qq", ScopeKind.PRIVATE, "private-1",
                    bot_id="bot-1", account_id="account-1",
                    conversation_id="conversation-1", session_id="session-1")


def _task_context():
    return NS(role_binding=NS(role=NS(subject_id="role-1")), scope=_scope(),
              key="context-key-1")


class FakeLedger:
    """够用的台账壳，只实现落账那条路用到的三个方法。

    真实台账的契约照抄了两点：``activity()`` 找不到抛 ``KeyError``，
    ``transition_activity`` 会推进 revision。少了这两点，「先 ACTIVE 再完成」
    那条改动在测试里就测不出来。
    """

    def __init__(self):
        self.added = []
        self.transitions = []

    def activity(self, activity_id, *, owner):
        for item in self.added:
            if item.activity_id == activity_id:
                return item
        raise KeyError(activity_id)

    def add_activity(self, activity):
        self.added.append(activity)
        return activity

    def transition_activity(self, activity_id, *, owner, expected_revision, state,
                            operation_id, checkpoint=None, observed_at=None):
        current = self.activity(activity_id, owner=owner)
        if current.revision != expected_revision:
            raise AssertionError("activity revision conflict")
        updated = replace(current, state=state, revision=current.revision + 1,
                          updated_at=observed_at,
                          checkpoint=current.checkpoint if checkpoint is None else checkpoint)
        self.added[self.added.index(current)] = updated
        self.transitions.append(operation_id)
        return updated


def _application(ledger):
    """活动落账只需要台账与一个唤醒钩子；后者是真实 application 的契约。"""
    return NS(role_life=ledger, notify=lambda: None)


class BiliRoleActivityTests(unittest.TestCase):
    def runtime(self, *, application):
        controller = NS(session=NS(application=application) if application else None,
                        last_session=None)
        return BiliRuntime(NS(), {}, self.temporary.name, controller)

    def setUp(self):
        from tempfile import TemporaryDirectory

        self.temporary = TemporaryDirectory(prefix="bili-activity-")

    def tearDown(self):
        self.temporary.cleanup()

    def test_watch_becomes_a_completed_role_activity(self):
        ledger = FakeLedger()
        runtime = self.runtime(application=_application(ledger))
        activity = runtime.record_role_activity(
            _task_context(), activity_id="bili-watch:2026-12-08:BV1xx411c7mD",
            title="看了 B 站视频《标题》", summary="这条视频讲了三个步骤。", watched_at=NOW)
        self.assertIsNotNone(activity)
        self.assertEqual(len(ledger.added), 1)
        stored = ledger.added[0]
        self.assertEqual(stored.activity_id, "bili-watch:2026-12-08:BV1xx411c7mD")
        self.assertEqual(stored.role_id, "role-1")
        self.assertEqual(stored.description, "看了 B 站视频《标题》")
        self.assertEqual(stored.checkpoint, "这条视频讲了三个步骤。")
        self.assertEqual(stored.state.value, "completed")
        # 两跳：先落一条 active，再推进成 completed——收据就是这一步写出来的
        self.assertEqual(stored.revision, 2)
        self.assertEqual(ledger.transitions, ["bili-watch:2026-12-08:BV1xx411c7mD:completed"])

    def test_no_profile_loaded_returns_none_instead_of_raising(self):
        runtime = self.runtime(application=None)
        self.assertIsNone(runtime.record_role_activity(
            _task_context(), activity_id="bili-watch:2026-12-08:BV1xx411c7mD",
            title="标题", summary="摘要", watched_at=NOW))

    def test_missing_task_context_returns_none(self):
        ledger = FakeLedger()
        runtime = self.runtime(application=_application(ledger))
        self.assertIsNone(runtime.record_role_activity(
            None, activity_id="bili-watch:2026-12-08:BV1xx411c7mD",
            title="标题", summary="摘要", watched_at=NOW))
        self.assertEqual(ledger.added, [])

    def test_long_text_is_bounded_to_the_ledger_limit(self):
        ledger = FakeLedger()
        runtime = self.runtime(application=_application(ledger))
        runtime.record_role_activity(
            _task_context(), activity_id="bili-watch:2026-12-08:BV1xx411c7mD",
            title="标" * 40000, summary="摘" * 40000, watched_at=NOW)
        stored = ledger.added[0]
        self.assertEqual(len(stored.description), 16384)
        self.assertEqual(len(stored.checkpoint), 16384)

    def test_application_prefers_the_live_session_over_the_last_one(self):
        live, stale = FakeLedger(), FakeLedger()
        runtime = self.runtime(application=_application(live))
        runtime.controller.last_session = NS(application=_application(stale))
        runtime.record_role_activity(
            _task_context(), activity_id="bili-watch:2026-12-08:BV1xx411c7mD",
            title="标题", summary="摘要", watched_at=NOW)
        self.assertEqual(len(live.added), 1)
        self.assertEqual(stale.added, [])
