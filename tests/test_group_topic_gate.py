import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace as NS

from companion_v2.conversation.group_topic_gate import (
    admit,
    commit_reply,
    commit_reply_state,
    decide,
    evaluate,
    score,
    topic_cluster_key,
)
from companion_v2.foundation.refs import ScopeKind, ScopeRef
from companion_v2.storage.runtime import StorageRuntime


NOW = datetime(2026, 11, 6, 20, 0, tzinfo=timezone.utc)


def state(replies=(), topics=None):
    return {"replies": [when.isoformat() for when in replies], "topics": dict(topics or {})}


class TopicScoreTests(unittest.TestCase):
    def test_explicit_short_question_scores_higher_than_long_context(self):
        self.assertGreater(score("mention", "这是什么？"), score("context_word", "很长的一段背景说明，需要多轮确认才能回答清楚。" * 5))

    def test_short_text_and_reply_to_id_isolate_cluster_keys(self):
        # Short text (<8 chars) includes sender so unrelated speakers don't collide.
        k_a = topic_cluster_key("interest", "真的吗", sender="u1")
        k_b = topic_cluster_key("interest", "真的吗", sender="u2")
        self.assertNotEqual(k_a, k_b)

        # Quoted reply includes reply_to_id so quotes targeting different messages don't collide.
        q1 = topic_cluster_key("question", "关于刚才那个方案你觉得靠谱吗", sender="u1", reply_to_id="msg-101")
        q2 = topic_cluster_key("question", "关于刚才那个方案你觉得靠谱吗", sender="u1", reply_to_id="msg-202")
        self.assertNotEqual(q1, q2)

        # Substantive unquoted text (>=8 chars) still clusters across speakers for starvation fairness.
        long_a = topic_cluster_key("question", "周末一起去秋叶原逛逛怎么样", sender="u1")
        long_b = topic_cluster_key("question", "周末一起去秋叶原逛逛怎么样", sender="u2")
        self.assertEqual(long_a, long_b)


class TopicGateTests(unittest.TestCase):
    def test_disabled_gate_never_blocks(self):
        allowed, _, detail = evaluate(state(), event_id="e", reason="mention", text="在吗？",
                                      at=NOW, enabled=False, window_seconds=60, max_replies=3)
        self.assertTrue(allowed)
        self.assertEqual(detail["gate"], "disabled")

    def test_reply_budget_exhausted_skips_new_topic(self):
        recent = [NOW - timedelta(seconds=10), NOW - timedelta(seconds=5), NOW - timedelta(seconds=1)]
        allowed, new_state, detail = evaluate(state(recent), event_id="e", reason="mention",
                                              text="在吗？", at=NOW, enabled=True, window_seconds=60, max_replies=3)
        self.assertFalse(allowed)
        self.assertEqual(detail["decision"], "budget")
        # Rejected one-shot messages must not leave ghost entries in competing topics.
        self.assertNotIn("e", new_state["topics"])
        self.assertEqual(sum(item["skipped"] for item in new_state["skip_counts"].values()), 1)

    def test_admit_does_not_spend_budget_until_commit_reply_so_pc_skip_is_free(self):
        # Simulate model choosing <pc_skip/> 4 times under max_replies=2: budget stays 0!
        st = state()
        for idx in range(4):
            allowed, st, detail = admit(
                st, event_id=f"skip-{idx}", reason="question", text=f"顺便问个小问题{idx}？",
                at=NOW + timedelta(seconds=idx), enabled=True, window_seconds=60, max_replies=2,
                sender=f"u{idx}",
            )
            self.assertTrue(allowed)
            self.assertEqual(detail["decision"], "answer")
            self.assertEqual(len(st["replies"]), 0, "admit() must not spend budget before actual reply")

        # Now actually deliver 2 replies -> budget reaches 2 and 3rd candidate is gated.
        st = commit_reply_state(st, at=NOW + timedelta(seconds=5), reason="question", sender="u1", window_seconds=60)
        st = commit_reply_state(st, at=NOW + timedelta(seconds=6), reason="question", sender="u2", window_seconds=60)
        self.assertEqual(len(st["replies"]), 2)
        allowed, _, detail = admit(
            st, event_id="over", reason="question", text="第三个问题？",
            at=NOW + timedelta(seconds=7), enabled=True, window_seconds=60, max_replies=2, sender="u3",
        )
        self.assertFalse(allowed)
        self.assertEqual(detail["decision"], "budget")

    def test_hard_topic_is_deferred_when_another_topic_waits(self):
        waiting = {"old": {"created": (NOW - timedelta(seconds=5)).isoformat(), "skipped": 0}}
        long_text = "这是一段需要查资料、确认多个前提才可能回答清楚的长问题。" * 4
        allowed, new_state, detail = evaluate(state(topics=waiting), event_id="e",
                                              reason="context_word", text=long_text,
                                              at=NOW, enabled=True, window_seconds=60, max_replies=3)
        self.assertFalse(allowed)
        self.assertEqual(detail["decision"], "hard_topic")
        self.assertNotIn("e", new_state["topics"])
        self.assertEqual(sum(item["skipped"] for item in new_state["skip_counts"].values()), 1)

    def test_expired_topics_and_replies_are_dropped(self):
        old = (NOW - timedelta(seconds=200)).isoformat()
        stale = {"old": {"created": old, "skipped": 0}}
        allowed, new_state, _ = evaluate(state(replies=(NOW - timedelta(seconds=200),), topics=stale),
                                         event_id="e", reason="mention", text="在吗？", at=NOW, enabled=True,
                                         window_seconds=60, max_replies=3, ttl_seconds=90)
        self.assertTrue(allowed)
        self.assertNotIn("old", new_state["topics"])

    def test_easier_pending_topic_wins_when_current_is_harder(self):
        pending = {"easier": {"created": NOW.isoformat(), "skipped": 0, "score": 9}}
        allowed, new_state, detail = evaluate(state(topics=pending), event_id="e",
                                              reason="context_word", text="这个怎么弄？",
                                              at=NOW, enabled=True, window_seconds=60, max_replies=3)
        self.assertFalse(allowed)
        self.assertEqual(detail["decision"], "easy_first")
        self.assertNotIn("e", new_state["topics"])
        self.assertEqual(sum(item["skipped"] for item in new_state["skip_counts"].values()), 1)

    def test_starvation_forces_a_repeatedly_skipped_topic(self):
        queued = {"e": {"created": NOW.isoformat(), "skipped": 3, "score": -1}}
        allowed, new_state, detail = evaluate(state(topics=queued), event_id="e",
                                              reason="context_word", text="很长的问题" * 10,
                                              at=NOW, enabled=True, window_seconds=60, max_replies=3)
        self.assertTrue(allowed)
        self.assertEqual(detail["decision"], "starvation")
        self.assertNotIn("e", new_state["topics"])

    def test_same_sender_back_and_forth_gets_continuity_bonus_and_only_3_unanswered_spam_penalizes(self):
        # 1) Normal back-and-forth within 45s after an answered reply gets +1 continuity bonus!
        st = state()
        st = commit_reply_state(st, at=NOW - timedelta(seconds=10), reason="mention", sender="u1", window_seconds=60)
        allowed, st, detail = admit(
            st, event_id="e-follow", reason="active_follow_up", text="那然后呢？",
            at=NOW, enabled=True, window_seconds=60, max_replies=3, sender="u1",
        )
        self.assertTrue(allowed)
        self.assertEqual(detail["feedback"], 1)
        self.assertEqual(detail["score"], score("active_follow_up", "那然后呢？") + 1)

        # 2) Same sender firing 3 consecutive messages with NO committed reply in between triggers -2 mild penalty on 3rd.
        st_spam = state()
        _, st_spam, d1 = admit(
            st_spam, event_id="s1", reason="question", text="在吗？",
            at=NOW, enabled=True, window_seconds=60, max_replies=3, sender="u9",
        )
        _, st_spam, d2 = admit(
            st_spam, event_id="s2", reason="question", text="回我一下？",
            at=NOW + timedelta(seconds=2), enabled=True, window_seconds=60, max_replies=3, sender="u9",
        )
        _, st_spam, d3 = admit(
            st_spam, event_id="s3", reason="question", text="到底在不在？",
            at=NOW + timedelta(seconds=4), enabled=True, window_seconds=60, max_replies=3, sender="u9",
        )
        self.assertEqual(d1["feedback"], 0)
        self.assertEqual(d2["feedback"], 0)
        self.assertEqual(d3["feedback"], -2)
        self.assertEqual(d3["unanswered_streak"], 3)

        # 3) Once bot replies, streak resets cleanly and next turn gets +1 continuity bonus!
        st_spam = commit_reply_state(st_spam, at=NOW + timedelta(seconds=6), reason="question", sender="u9", window_seconds=60)
        _, _, d4 = admit(
            st_spam, event_id="s4", reason="question", text="好耶那继续说？",
            at=NOW + timedelta(seconds=10), enabled=True, window_seconds=60, max_replies=3, sender="u9",
        )
        self.assertEqual(d4["feedback"], 1)
        self.assertEqual(d4["unanswered_streak"], 1)

    def test_runtime_decide_and_commit_reply_persistence(self):
        with tempfile.TemporaryDirectory(prefix="topic-gate-") as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-tg")
            try:
                scope = ScopeRef(
                    "inst-tg", "qq", ScopeKind.GROUP, "9001",
                    bot_id="b1", account_id="100",
                    conversation_id="qq:GroupMessage:9001", session_id="9001",
                )
                ctx = NS(scope=scope, actor=NS(principal=NS(native_account_id="u1")))
                # Only-if-initialized returns False before gate is ever active.
                self.assertFalse(commit_reply(runtime, ctx, at=NOW, reason="question", only_if_initialized=True))

                # Two admits without commit_reply do not exhaust max_replies=1.
                ok1, _ = decide(
                    runtime, ctx, event_id="m1", reason="question", text="问一下？",
                    at=NOW, enabled=True, window_seconds=60, max_replies=1, reply_to_id="r1",
                )
                ok2, _ = decide(
                    runtime, ctx, event_id="m2", reason="question", text="再问一下？",
                    at=NOW + timedelta(seconds=2), enabled=True, window_seconds=60, max_replies=1, reply_to_id="r2",
                )
                self.assertTrue(ok1)
                self.assertTrue(ok2)

                # Committing one actual reply spends the single budget slot -> next decide returns budget!
                self.assertTrue(commit_reply(runtime, ctx, at=NOW + timedelta(seconds=3), reason="question", only_if_initialized=True))
                ok3, d3 = decide(
                    runtime, ctx, event_id="m3", reason="question", text="第三个？",
                    at=NOW + timedelta(seconds=5), enabled=True, window_seconds=60, max_replies=1,
                )
                self.assertFalse(ok3)
                self.assertEqual(d3["decision"], "budget")
            finally:
                runtime.close()


if __name__ == "__main__":
    unittest.main()
