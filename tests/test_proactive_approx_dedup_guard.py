"""Tests for approximate proactive deduplication and judge duplicate-rewrite guards."""

from datetime import timedelta
import json
import unittest

from companion_v2.conversation.foreground import BackgroundPromptTrigger
from companion_v2.proactive.persona_judge import PersonaJudge
from companion_v2.proactive.service import _duplicate_match_reason
from tests.contact_schedule_support import ContactScheduleFixture
from tests.test_proactive_appointments_and_judge import JudgeFixture
from tests.test_role_tool_loop import answered


class ApproximateDedupMatcherUnitTests(unittest.TestCase):
    def test_exact_punctuation_paraphrase_and_clause_reorder_classification(self):
        self.assertEqual(_duplicate_match_reason("刚想起上次的话题。", "刚想起上次的话题。"), "exact_repeat")
        self.assertEqual(
            _duplicate_match_reason("刚想起上次的话题。", "刚想起上次的话题！"),
            "near_repeat",
        )
        # Paraphrased repeat of a frozen activity state.
        self.assertEqual(
            _duplicate_match_reason(
                "正端着盆去晾第二趟衣服呢，外面太阳刚好照过来。",
                "端着盆准备去晾第二趟衣服，外面太阳刚好照过来了。",
            ),
            "near_repeat",
        )
        # Clause-reordered repeat caught via character bigram Jaccard.
        self.assertEqual(
            _duplicate_match_reason(
                "外面太阳刚好照过来了，我端着盆准备去晾第二趟衣服。",
                "我端着盆准备去晾第二趟衣服，外面太阳刚好照过来了。",
            ),
            "near_repeat",
        )

    def test_distinct_messages_and_short_greetings_do_not_false_positive(self):
        self.assertIsNone(_duplicate_match_reason("早安呀，今天还好吗？", "早安呀，昨晚睡得好吗？"))
        self.assertIsNone(
            _duplicate_match_reason(
                "刚刚泡了一杯热茶，顺便把窗边的书都整理好了。",
                "刚刚煮了一碗热汤，顺便把阳台的衣服都收进来了。",
            )
        )
        self.assertIsNone(
            _duplicate_match_reason(
                "端着盆准备去晾第二趟衣服，外面太阳刚好照过来了。",
                "端着盆准备去晾第二趟衣服，外面太阳刚好照过来了！",
                allow_approximate=False,
            )
        )


class ApproximateDedupServiceTests(ContactScheduleFixture, unittest.IsolatedAsyncioTestCase):
    async def test_near_duplicate_proactive_contact_skips_with_near_repeat_until_window_expires(self):
        app = await self.enabled()
        first_body = "端着盆准备去晾第二趟衣服，外面太阳刚好照过来了。"
        near_body = "正端着盆去晾第二趟衣服呢，外面太阳刚好照过来。"

        bodies = iter((first_body, near_body, near_body))

        async def model(_env):
            return answered(json.dumps({"decision": "send", "text": next(bodies)}, ensure_ascii=False))

        self.model_behavior = model

        first = (await self.contact(app, self.opportunity("laundry-1"))).unwrap().task
        await self.delivery_state(app, first.task_id, "delivered")
        self.advance(app, 10)

        second = (await self.contact(app, self.opportunity("laundry-2"))).unwrap().task
        data = json.loads(
            app.runtime.read_one("SELECT record_json FROM proactive_contacts WHERE task_id = ?", (second.task_id,))[0]
        )
        self.assertEqual((data["decision"], data["skip_reason"], data["dedup_reason"]), ("skip", "duplicate", "near_repeat"))
        self.assertEqual(len(self.sent), 1)

        # Once the dedup window (default 240 min) expires, the message is allowed again.
        self.clock.advance(timedelta(minutes=241))
        third = (await self.contact(app, self.opportunity("laundry-3"))).unwrap().task
        await self.delivery_state(app, third.task_id, "delivered")
        self.assertEqual(len(self.sent), 2)


class JudgeDuplicateGuardTests(JudgeFixture, unittest.IsolatedAsyncioTestCase):
    async def test_judge_rewrite_producing_near_repeat_is_blocked_from_delivery(self):
        first_body = "端着盆准备去晾第二趟衣服，外面太阳刚好照过来了。"
        draft_body = "刚走到阳台看见云彩被夕阳染得粉粉的，忍不住想拍给你看。"
        rewritten_near = "正端着盆去晾第二趟衣服呢，外面太阳刚好照过来。"

        compose_bodies = iter((first_body, draft_body))

        async def compose(envelope):
            if not isinstance(envelope.original.event, BackgroundPromptTrigger):
                return answered("记住了。")
            return answered(json.dumps({"decision": "send", "text": next(compose_bodies)}, ensure_ascii=False))

        self.model_behavior = compose
        host = await self.judged_host(proactive_closing_contacts_threshold=9)
        app = host.application
        first = await self.judged(app)
        self.assertEqual(first["decision"], "send")
        await self.delivery_state(app, self.contacts(app)[0]["task_id"], "delivered")

        async def rewrite_to_near_repeat(_env):
            return answered(json.dumps({
                "decision": "rewrite",
                "score": 90,
                "category": "wording",
                "reason": "换种说法",
                "text": rewritten_near,
            }, ensure_ascii=False))

        self.judge_behavior = rewrite_to_near_repeat
        self.advance(app, 120)
        await self.until(lambda: len(self.contacts(app)) == 2)
        self.advance(app, 5)
        app.contact_schedule.advance()
        await self.until(lambda: self.records(app)[1]["decision"] != "judge_pending")
        second = self.records(app)[1]
        self.assertEqual(
            (second["decision"], second["skip_reason"], second["dedup_reason"]),
            ("skip", "duplicate", "near_repeat"),
        )
        self.assertEqual(len(self.sent), 2)  # Only foreground reply + first proactive contact.

    async def test_judge_send_tagged_duplicate_is_withheld_and_withheld_sets_skip_reason(self):
        host = await self.judged_host()
        app = host.application

        async def send_but_duplicate(_env):
            return answered('{"decision":"send","score":88,"category":"duplicate","reason":"和刚发过的意思重复"}')

        self.judge_behavior = send_but_duplicate
        record = await self.judged(app)
        self.assertEqual((record["decision"], record["skip_reason"]), ("skip", "duplicate"))
        self.assertFalse(record["judge"]["allowed"])
        self.assertEqual(len(self.sent), 1)

        # Cached verdicts with category='duplicate' must also stay withheld.
        cached = PersonaJudge(app.runtime).cached(
            self.contact_context(), record["judge"]["signature"], self.clock.now(),
            ttl_minutes=60, threshold=10,
        )
        self.assertIsNotNone(cached)
        self.assertFalse(cached.allowed)
        self.assertEqual(cached.category, "duplicate")

        # PersonaJudge.withheld() records truthful non-review skip_reason and score=None (never fake persona_review).
        contact_row = self.contacts(app)[0]
        raw = json.loads(contact_row["record_json"])
        raw["decision"] = "judge_pending"
        raw["skip_reason"] = None
        with app.runtime.transaction() as connection:
            connection.execute(
                "UPDATE proactive_contacts SET record_json = ? WHERE contact_id = ?",
                (json.dumps(raw, ensure_ascii=False), contact_row["contact_id"]),
            )
        self.assertTrue(PersonaJudge(app.runtime).withheld(
            self.contact_context().key, contact_row["contact_id"], "judge_timeout", reason="判定超时"
        ))
        updated = json.loads(
            app.runtime.read_one(
                "SELECT record_json FROM proactive_contacts WHERE contact_id = ?",
                (contact_row["contact_id"],),
            )[0]
        )
        self.assertEqual((updated["decision"], updated["skip_reason"]), ("skip", "judge_unavailable"))
        self.assertEqual(updated["judge"]["decision"], "withheld")
        self.assertIsNone(updated["judge"]["score"])


if __name__ == "__main__":
    unittest.main()
