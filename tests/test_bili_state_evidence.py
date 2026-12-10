"""她刷的视频要出现在状态轮的「实际活动」里。

状态轮（``state/maintenance.py``）把 ``actual_activity_records`` 当作更新心情与
精力的事实依据，而那份材料来自 ``role_state.activity_context``。所以这条链不需要
新代码——需要的是有人证明它真的通着：一旦有人收窄那道过滤（scope、context_key、
证据授权），「她刚看完一条视频」就会从状态轮里安静消失，谁也发现不了。
"""

from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest

from astrbot_host.native_extensions.bili.runtime import BiliRuntime
from companion_v2.role_work.state.service import ACTIVITY_NOTE_CHARS
from tests.test_management_access import NOW
from tests.test_role_state import StateFixture

SHOW = "bili-watch:2026-12-08:BV1xx411c7mD"


class BiliStateEvidenceTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self._data = TemporaryDirectory(prefix="bili-state-")
        self.addCleanup(self._data.cleanup)

    def bili(self, app):
        return BiliRuntime(NS(), {"enabled": True}, self._data.name,
                           NS(session=NS(application=app), last_session=None))

    def watch(self, app, context, *, identifier=SHOW):
        return self.bili(app).record_role_activity(
            context, activity_id=identifier, title="看了《夜航船》",
            summary="讲一条在夜里开走的船，看着看着就安静下来了。", watched_at=NOW)

    def test_a_watch_shows_up_as_an_actual_activity_of_that_window(self):
        _, app, context, _ = self.setup_state()
        self.grant(context.actor, context.scope, "role.life.read")
        self.watch(app, context)
        items = app.role_state.activity_context(context)["items"]
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["kind"], "external")
        self.assertEqual(items[0]["state"], "completed")
        self.assertEqual(items[0]["description"], "看了《夜航船》")
        # 只有标题还不够：状态轮要靠她自己留下的那句话判断这条视频带来什么感受
        self.assertEqual(items[0]["note"], "讲一条在夜里开走的船，看着看着就安静下来了。")

    def test_a_long_note_is_bounded_so_the_state_material_stays_small(self):
        _, app, context, _ = self.setup_state()
        self.grant(context.actor, context.scope, "role.life.read")
        self.bili(app).record_role_activity(
            context, activity_id=SHOW, title="看了《夜航船》",
            summary="她" * 5000, watched_at=NOW)
        note = app.role_state.activity_context(context)["items"][0]["note"]
        self.assertEqual(len(note), ACTIVITY_NOTE_CHARS)

    def test_the_state_round_material_carries_the_watch(self):
        # 状态轮拿到的就是这份 items；这里断言的是「材料里真的有它」。
        _, app, context, _ = self.setup_state()
        self.grant(context.actor, context.scope, "role.life.read")
        self.watch(app, context)
        snapshot = app.role_state.activity_context(context)
        self.assertEqual([item["description"] for item in snapshot["items"]],
                         ["看了《夜航船》"])
        self.assertFalse(snapshot["partial"])

    def test_without_the_read_grant_the_window_sees_nothing(self):
        _, app, context, _ = self.setup_state()
        self.watch(app, context)
        self.assertEqual(app.role_state.activity_context(context),
                         {"items": [], "partial": False, "state": "unavailable"})
