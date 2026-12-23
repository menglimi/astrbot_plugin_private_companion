"""Targeted regression tests for 30-day cross-date diary retry & backfill."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
import unittest

from companion_v2.execution.models import digest
from companion_v2.foundation.refs import OperationRef, VersionRef
from companion_v2.role_work.journal.material_producer import RoleCalendarJournalMaterialProducer
from companion_v2.role_work.journal.models import JournalContext, JournalKey, JournalKind
from companion_v2.role_work.journal.scheduling import is_within_backfill_window
from companion_v2.role_work.journal.triggers import MAX_DIARY_BACKFILL_DAYS
from companion_v2.storage.models import OperationState
from tests.test_role_life_runtime import LifeFixture


class CrossDateDiaryBackfillTests(LifeFixture, unittest.IsolatedAsyncioTestCase):
    async def test_30_day_backfill_window_and_retrospective_prompt_wording(self):
        await self.setup_life()
        captured_prompts = []
        original_model = self.model

        async def recording_model(envelope):
            if envelope.original.output_format == "journal":
                captured_prompts.append(envelope.original)
            return await original_model(envelope)

        self.model_behavior = recording_model
        status = self.status()
        today_str = status["today_local_date"]
        self.assertEqual(status["backfill_max_days"], MAX_DIARY_BACKFILL_DAYS)
        today_date = date.fromisoformat(today_str)
        self.assertTrue(is_within_backfill_window(today_str, today=today_str))
        self.assertTrue(is_within_backfill_window((today_date - timedelta(days=30)).isoformat(), today=today_str))
        self.assertFalse(is_within_backfill_window((today_date - timedelta(days=31)).isoformat(), today=today_str))

        # >30 days rejected cleanly with journal_trigger_too_old
        too_old = (today_date - timedelta(days=31)).isoformat()
        old_res = await self.command("backfill", local_date=too_old)
        self.assertTrue(old_res.failure is not None)
        self.assertEqual(old_res.failure.code, "journal_trigger_too_old")

        # Future date rejected with journal_trigger_in_future
        future_day = (today_date + timedelta(days=1)).isoformat()
        future_res = await self.command("diary", local_date=future_day)
        self.assertTrue(future_res.failure is not None)
        self.assertEqual(future_res.failure.code, "journal_trigger_in_future")

        # Invalid date rejected cleanly
        bad_res = await self.command("backfill", local_date="not-a-date")
        self.assertTrue(bad_res.failure is not None)
        self.assertEqual(bad_res.failure.code, "journal_date_invalid")

        # Past date (yesterday) succeeds via backfill and uses retrospective prompt wording
        yesterday = (today_date - timedelta(days=1)).isoformat()
        self.assertIn(yesterday, [item["local_date"] for item in status["missing_diary_dates"]])
        res = await self.command("backfill", local_date=yesterday)
        self.assertTrue(res.is_success, res)
        self.assertEqual(res.unwrap().state, "written")

        # Retrospective prompt checks: trigger event does NOT say "今天的私人日记", writing_date has is_backfill=True
        self.assertTrue(captured_prompts)
        req = captured_prompts[-1]
        src_record = self.app.role_journal.sources.read(
            req.event.source,
            resolved=self.task_context.actor,
            capability="role.journal.write",
            observed_at=self.clock.now(),
            authorizer=self.app.tasks.identity,
        ).unwrap()
        self.assertIn("回想起", src_record.payload)
        self.assertIn(yesterday, src_record.payload)
        self.assertNotIn("想写下今天的私人日记", src_record.payload)
        writing_date_mat = next(m for m in req.context.materials if m.purpose == "writing_date")
        writing_date_doc = json.loads(writing_date_mat.payload)
        self.assertEqual(writing_date_doc["date"], yesterday)
        self.assertIs(writing_date_doc.get("is_backfill"), True)

        # Idempotent: second backfill for same date replays without overwriting or calling LLM again
        calls_before = len(captured_prompts)
        second = await self.command("backfill", local_date=yesterday)
        self.assertTrue(second.is_success, second)
        self.assertTrue(second.unwrap().replayed)
        self.assertIn(second.unwrap().state, ("written", "active"))
        self.assertEqual(len(captured_prompts), calls_before)

        # Missing diary list no longer contains yesterday; persisted receipt carries created_at
        after = self.status()
        self.assertNotIn(yesterday, [item["local_date"] for item in after["missing_diary_dates"]])
        matched_receipt = next(r for r in after["receipts"] if r.get("local_date") == yesterday)
        self.assertTrue(matched_receipt.get("created_at"))

    async def test_legacy_unknown_trigger_without_binding_resolves_within_30_days_and_abandons_and_retries(self):
        await self.setup_life()
        status = self.status()
        today_date = date.fromisoformat(status["today_local_date"])
        past_day = (today_date - timedelta(days=10)).isoformat()
        target_key = JournalKey(self.manager.owner, JournalKind.DIARY, past_day)
        lineage = digest(target_key)
        op_id = "journal-trigger-" + digest([target_key, None])
        op_ref = OperationRef(
            op_id,
            self.app.journal_triggers.OWNER,
            self.task_context.scope,
            VersionRef(lineage, 1),
            op_id + ":" + self.task_context.key,
        )
        # Insert a legacy UNKNOWN operation created today for a diary 10 days ago with NO runtime_metadata binding!
        self.app.role_journal.operations.reserve(op_ref, parameter_hash=digest(["legacy", past_day]), observed_at=self.clock.now())
        self.app.role_journal.operations.transition(
            op_id,
            expected_state=OperationState.ACCEPTED,
            next_state=OperationState.UNKNOWN,
            observed_at=self.clock.now(),
        )
        with self.runtime.transaction() as conn:
            conn.execute("DELETE FROM runtime_metadata WHERE key = ?", (self.app.journal_triggers.binding_key(op_id),))

        before = self.status()
        receipt = next((r for r in before["receipts"] if r.get("operation_id") == op_id), None)
        self.assertIsNotNone(receipt)
        self.assertEqual(receipt["local_date"], past_day)
        self.assertEqual(receipt["kind"], "diary")
        self.assertEqual(receipt["state"], "unknown")
        self.assertTrue(receipt["abandonable"])
        self.assertTrue(receipt["created_at"])

        missing_entry = next(m for m in before["missing_diary_dates"] if m["local_date"] == past_day)
        self.assertEqual(missing_entry["state"], "unknown")
        self.assertEqual(missing_entry["operation_id"], op_id)
        self.assertTrue(missing_entry["abandonable"])

        # Abandon without supplying kind/local_date -> legacy 30d lookup resolves it cleanly!
        abandoned = await self.command("abandon_unknown_trigger", operation_id=op_id)
        self.assertTrue(abandoned.is_success, abandoned)
        self.assertEqual(abandoned.unwrap()["state"], "abandoned_unknown")
        self.assertTrue(abandoned.unwrap()["retryable"])

        # Retry action regenerates the past-date diary cleanly!
        retried = await self.command("retry", local_date=past_day, retry_of=op_id, kind="diary")
        self.assertTrue(retried.is_success, retried)
        self.assertEqual(retried.unwrap().state, "written")

        final = self.status()
        self.assertNotIn(past_day, [m["local_date"] for m in final["missing_diary_dates"]])

    async def test_calendar_producer_uses_neutral_date_wording(self):
        await self.setup_life()
        producer = RoleCalendarJournalMaterialProducer(self.runtime)
        # Verify the template wording uses "当日日程脉络" rather than "今日日程脉络"
        import inspect
        src = inspect.getsource(producer._day_occurrences)
        self.assertIn("当日日程脉络", src)
        self.assertNotIn("今日日程脉络", src)


if __name__ == "__main__":
    unittest.main()
