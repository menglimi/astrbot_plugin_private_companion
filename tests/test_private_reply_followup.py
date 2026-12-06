"""Post-debounce private follow-ups join the first pending provider request."""

from datetime import datetime, timezone, timedelta
import unittest

from astrbot_host.private_reply_followup import PrivateReplyFollowUps


def event(text, seconds=0, origin="private:session-1"):
    event = type("Event", (), {})()
    event.message_str = text
    event.unified_msg_origin = origin
    event.created_at = datetime(2026, 10, 28, 6, 40, seconds, tzinfo=timezone.utc)
    return event


class PrivateReplyFollowUpTests(unittest.TestCase):
    def test_follow_up_before_first_request_is_restored_once(self):
        now = [10.0]
        manager = PrivateReplyFollowUps(clock=lambda: now[0])
        first, second = event("早上吃了什么"), event("中午又吃了什么", 1)
        active = manager.start("target", first, "event-1", ((first, "早上吃了什么", first.created_at),))
        self.assertIsNotNone(active)
        self.assertIs(manager.fold("target", second, "中午又吃了什么"), active)
        pending, entries = manager.for_request(first)
        self.assertEqual([item[1] for item in pending], ["中午又吃了什么"])
        self.assertEqual([item[1] for item in entries], ["早上吃了什么", "中午又吃了什么"])
        self.assertEqual(manager.for_request(first), ((), entries))
        self.assertIsNone(manager.fold("target", event("再补一句", 2), "再补一句"))
        self.assertTrue(manager.finish(first))
        self.assertIsNone(manager.active_for("target"))

    def test_same_event_and_stale_turns_cannot_extend_the_window(self):
        now = [10.0]
        manager = PrivateReplyFollowUps(clock=lambda: now[0], idle_seconds=5)
        first = event("在吗")
        manager.start("target", first, "event-1", ((first, "在吗", first.created_at),))
        self.assertIsNone(manager.fold("target", first, "在吗"))
        now[0] = 16.0
        self.assertIsNone(manager.fold("target", event("晚了", 2), "晚了"))
        self.assertIsNone(manager.active_for("target"))

    def test_finish_clears_the_session_when_lifecycle_uses_a_new_wrapper(self):
        manager = PrivateReplyFollowUps()
        first = event("第一轮")
        manager.start("target", first, "event-1", ((first, "第一轮", first.created_at),))
        wrapper = event("", 1)
        self.assertTrue(manager.finish(wrapper))
        self.assertIsNone(manager.active_for("target"))
        self.assertIsNone(manager.fold("target", event("新消息", 2), "新消息"))

    def test_request_without_follow_up_still_closes_the_window(self):
        manager = PrivateReplyFollowUps()
        first = event("直接说完")
        manager.start("target", first, "event-1", ((first, "直接说完", first.created_at),))
        self.assertEqual(manager.for_request(first), ((), ((first, "直接说完", first.created_at),)))
        self.assertIsNone(manager.fold("target", event("补充", 1), "补充"))

    def test_window_releases_when_the_first_request_never_arrives(self):
        now = [10.0]
        manager = PrivateReplyFollowUps(clock=lambda: now[0], request_deadline_seconds=5)
        first = event("只发了一个表情")
        self.assertIsNotNone(manager.start(
            "target", first, "event-1", ((first, "只发了一个表情", first.created_at),)))
        now[0] = 16.0
        self.assertIsNone(manager.fold("target", event("后来的正事", 2), "后来的正事"))
        self.assertIsNone(manager.active_for("target"))
        self.assertIsNone(manager.for_request(first))

    def test_entry_folded_before_the_deadline_still_merges_when_the_request_is_late(self):
        now = [10.0]
        manager = PrivateReplyFollowUps(clock=lambda: now[0], request_deadline_seconds=5)
        first = event("在吗")
        manager.start("target", first, "event-1", ((first, "在吗", first.created_at),))
        second = event("再补一句", 1)
        self.assertIsNotNone(manager.fold("target", second, "再补一句"))
        now[0] = 30.0
        pending, entries = manager.for_request(first)
        self.assertEqual([item[1] for item in pending], ["再补一句"])
        self.assertEqual([item[1] for item in entries], ["在吗", "再补一句"])

    def test_expired_window_stops_merging_but_keeps_folded_entries(self):
        now = [10.0]
        manager = PrivateReplyFollowUps(clock=lambda: now[0], request_deadline_seconds=5)
        first = event("在吗")
        manager.start("target", first, "event-1", ((first, "在吗", first.created_at),))
        self.assertIsNotNone(manager.fold("target", event("补充一", 1), "补充一"))
        now[0] = 20.0
        self.assertIsNone(manager.fold("target", event("补充二", 2), "补充二"))
        pending, entries = manager.for_request(first)
        self.assertEqual([item[1] for item in pending], ["补充一"])
        self.assertEqual([item[1] for item in entries], ["在吗", "补充一"])

    def test_finish_event_removes_only_matching_event_identity(self):
        manager = PrivateReplyFollowUps()
        first = event("第一轮")
        second = event("第二轮", 1)
        manager.start("target", first, "event-1", ((first, "第一轮", first.created_at),))
        manager.start("target", second, "event-2", ((second, "第二轮", second.created_at),))
        self.assertFalse(manager.finish_event(first))
        self.assertIs(manager.active_for("target").event, second)
        self.assertTrue(manager.finish_event(second, reason="recall_aborted"))
        self.assertIsNone(manager.active_for("target"))
        self.assertIsNone(manager.active_for_event(second))

    def test_fold_rejects_stopped_and_recalled_owner_and_releases_stale_window(self):
        for case in ("stopped", "recall_aborted", "silent_suppressed"):
            with self.subTest(case=case):
                manager = PrivateReplyFollowUps()
                owner = event("第一条错别字")
                owner.is_stopped = lambda c=case: c == "stopped"
                extra = {}
                if case in ("recall_aborted", "silent_suppressed"):
                    extra["_companion_v2_core_reply_context"] = {case: True}
                owner.get_extra = lambda key, default=None, e=extra: e.get(key, default)
                manager.start("target", owner, "event-1", ((owner, "第一条错别字", owner.created_at),))
                self.assertIsNotNone(manager.active_for_event(owner))
                followup = event("修正后的第二条", 1)
                self.assertIsNone(manager.fold("target", followup, "修正后的第二条"))
                self.assertIsNone(manager.active_for("target"))

    def test_finish_from_aborted_turn1_never_destroys_turn2_window_or_folded_turn3(self):
        manager = PrivateReplyFollowUps()
        turn1 = event("第一句", 0)
        extras1 = {}
        turn1.get_extra = lambda key, default=None, e=extras1: e.get(key, default)
        turn1.set_extra = lambda key, val, e=extras1: e.__setitem__(key, val)
        w1 = manager.start("target", turn1, "ev-1", ((turn1, "第一句", turn1.created_at),))
        self.assertEqual(w1.turn_token, 1)

        # Turn 1 soft-barge-in aborted and closed by event identity.
        extras1["_companion_v2_soft_barge_in_aborted"] = True
        self.assertTrue(manager.finish_event(turn1, reason="soft_barge_in"))

        # Turn 2 opens a new follow-up window on the same umo and folds Turn 3.
        turn2 = event("第一句\n第二句", 1)
        extras2 = {}
        turn2.get_extra = lambda key, default=None, e=extras2: e.get(key, default)
        turn2.set_extra = lambda key, val, e=extras2: e.__setitem__(key, val)
        w2 = manager.start("target", turn2, "ev-2", ((turn2, "第一句\n第二句", turn2.created_at),))
        self.assertEqual(w2.turn_token, 2)

        turn3 = event("第三句追问", 2)
        self.assertIs(manager.fold("target", turn3, "第三句追问"), w2)

        # Turn 1 finishes later (both direct event and an untokened wrapper on the same umo).
        self.assertFalse(manager.finish(turn1))
        untokened_wrapper = event("", 3)
        self.assertFalse(manager.finish(untokened_wrapper))

        # Turn 2's window and Turn 3 remain intact!
        self.assertIs(manager.active_for("target"), w2)
        pending, entries, _pa, _aa = manager.drain_for_request(turn2, close_window=True)
        self.assertEqual([item[1] for item in pending], ["第三句追问"])
        self.assertEqual([item[1] for item in entries], ["第一句\n第二句", "第三句追问"])
        self.assertTrue(manager.finish(turn2))
        self.assertIsNone(manager.active_for("target"))


if __name__ == "__main__":
    unittest.main()
