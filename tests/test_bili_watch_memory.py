"""看过的视频要变成她记忆里的经历，而不只是一条台账。

这条链路的关键在收据：``memory/activity_ingestion`` 只认 ``role_life_operations``
里的行。所以这里的用例断言的不是「活动写进去了」，而是**收据存在、记忆面能摄取**。
"""

from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest

from astrbot_host.native_extensions.bili.runtime import BiliRuntime
from companion_v2.memory.service import MemoryService
from companion_v2.role_work.journal.service import RoleJournalService
from companion_v2.role_work.ledger import PersistentRoleLifeLedger
from companion_v2.role_work.life.context import RoleLifeContextReader
from companion_v2.role_work.models import RoleActivity, RoleActivityState as State
from tests.memory_support import MemoryFixture
from tests.test_management_access import NOW

SHOW = "bili-watch-BV1xx411c7mD:2026-12-09"


class BiliWatchMemoryTests(MemoryFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.service = MemoryService(self.tasks)
        self.reader = RoleLifeContextReader(
            PersistentRoleLifeLedger(self.runtime, now=self.clock.now),
            RoleJournalService(self.runtime, now=self.clock.now), self.tasks)
        self.producer = self.service.attach_life(self.reader)
        self.addCleanup(self.producer.close)
        self.notified = []
        application = NS(role_life=self.reader.life, notify=lambda: self.notified.append(1))
        self._data = TemporaryDirectory(prefix="bili-watch-memory-")
        self.addCleanup(self._data.cleanup)
        self.bili = BiliRuntime(NS(), {"enabled": True}, self._data.name,
                                NS(session=NS(application=application)))

    def watch(self, identifier=SHOW, *, watched_at=NOW, title="看了《夜航船》"):
        return self.bili.record_role_activity(
            self.context, activity_id=identifier, title=title,
            summary="讲一条在夜里开走的船，看着看着就安静下来了。", watched_at=watched_at)

    def receipts(self):
        return [row["operation_id"] for row in
                self.runtime.read_all("SELECT operation_id FROM role_life_operations", ())]

    def test_a_watch_writes_a_receipt_and_completes(self):
        activity = self.watch()
        self.assertEqual(activity.state, State.COMPLETED)
        self.assertEqual(activity.revision, 2)
        self.assertEqual(self.receipts(), [SHOW + ":completed"])
        self.assertEqual(self.notified, [1])

    def test_the_memory_side_can_ingest_what_she_watched(self):
        self.watch()
        report = self.producer.advance(self.context).unwrap()
        self.assertEqual(report["saved"], 1)
        views = self.service.experiences.list(self.context).unwrap()["items"]
        self.assertEqual(len(views), 1)

    def test_watching_the_same_video_again_does_not_add_a_second_receipt(self):
        first = self.watch()
        again = self.watch()
        self.assertEqual(again.activity_id, first.activity_id)
        self.assertEqual(again.state, State.COMPLETED)
        self.assertEqual(self.receipts(), [SHOW + ":completed"])
        # 收据只有一条，所以记忆面也只摄取一次
        self.assertEqual(self.producer.advance(self.context).unwrap()["saved"], 1)

    def test_a_cancelled_activity_is_left_alone(self):
        self.reader.life.add_activity(RoleActivity(
            SHOW, self.context.role_binding.role.subject_id, self.context.scope, NOW,
            State.CANCELLED, description="看了《夜航船》"))
        result = self.watch()
        self.assertEqual(result.state, State.CANCELLED)
        self.assertEqual(self.receipts(), [])

    def test_no_profile_means_no_activity_but_the_watch_still_succeeds(self):
        bare = BiliRuntime(NS(), {"enabled": True}, self._data.name, None)
        self.assertIsNone(bare.record_role_activity(
            self.context, activity_id="bili-watch-x", title="看了《夜航船》",
            summary="摘要", watched_at=NOW))
