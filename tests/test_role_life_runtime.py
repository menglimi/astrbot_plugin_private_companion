"""Use the real owner, task, source, model and journal layers in an isolated store."""

import asyncio
from dataclasses import replace
from datetime import datetime, timedelta
import json
import unittest
from unittest.mock import patch

from companion_v2.configuration.registry import FieldRegistry
from companion_v2.execution.models import TaskContext, digest
from companion_v2.foundation.refs import AudienceRef
from companion_v2.model_gateway.routing import configuration_fields
from companion_v2.model_gateway.models import ProviderResponse
from companion_v2.role_work.reader import reading_profile
from companion_v2.role_work.life.management import RoleLifeManagement
from companion_v2.role_work.models import RoleActivityState as State
from companion_v2.role_work.journal import JournalContext, JournalDerivatives, JournalDraft, JournalKey, JournalKind, JournalRef
from companion_v2.role_work.journal.writing import writing_profiles
from tests.test_host_application import HostFixture
from tests.test_management_access import SCOPE
from tests.test_role_tool_loop import answered


class LifeFixture(HostFixture):
    def setUp(self):
        super().setUp()
        self.profiles += writing_profiles("primary", max_output_tokens=100) + (reading_profile("primary", max_output_tokens=100),)
        self.registry = FieldRegistry(version="life.test.v1", fields=configuration_fields(self.profiles))
        self.sequence = 0

    async def setup_life(self, *, enable=True):
        self.host_instance = await self.start()
        self.app = self.host_instance.application
        binding = self.app.tasks.identity.resolve_role(SCOPE, observed_at=self.clock.now()).unwrap()
        self.task_context = TaskContext(self.important, binding, AudienceRef(SCOPE, (self.important.subject,)))
        self.app.life_runtime.bind(self.task_context, "原人格")
        self.manager = RoleLifeManagement(self.app, self.task_context)
        self.model_behavior = self.model
        if enable:
            await self.configure(enabled=True, diary_enabled=False)

    async def model(self, envelope):
        fmt = envelope.original.output_format
        if fmt == "role_reading":
            return answered(json.dumps({"reflection": "这篇资料让我想到一个还未想明白的问题。"}, ensure_ascii=False))
        if fmt == "journal_derivatives":
            return answered(json.dumps({"summary": "读到一篇资料，记下一点想法。", "dream_fragments": [], "continuity": ""}, ensure_ascii=False))
        if fmt == "journal_selection":
            data = json.loads(next(m.payload for m in envelope.original.context.materials if m.purpose == "material_candidates"))
            return answered(json.dumps({"material_ids": [m["id"] for m in data[-8:]]}))
        kind = json.loads(next(m.payload for m in envelope.original.context.materials if m.purpose == "writing_date"))["kind"]
        return answered(json.dumps({"body": "我记得一个小小的念头。", "form": "随记",
            "recall": "fragments" if kind == "dream" else None, "afterglow": ""}, ensure_ascii=False))

    def status(self):
        return self.manager.status(self.core)

    async def command(self, action, item=None, **args):
        self.sequence += 1
        status = self.status()
        body = dict(action=action, operation_key="command-" + str(self.sequence), view_token=status["view_token"])
        if item:
            body.update(view_token=item["view_token"], expected_revision=item["revision"])
            if "activity_id" in item:
                body["activity_id"] = item["activity_id"]
            else:
                body.update(kind=item["kind"], local_date=item["local_date"])
        body.update(args)
        return await self.manager.command(self.core, body)

    async def configure(self, **changes):
        result = await self.command("configure", changes=changes, edit_token=self.status()["edit_token"])
        self.assertTrue(result.is_success, result)
        self.manager.life.refresh()
        return result

    async def add_text(self, text="这是实际提供给角色阅读的外部资料。"):
        result = await self.command("add_text", text=text, title="一篇阅读资料")
        self.assertTrue(result.is_success, result)
        return self.status()["activities"]

    async def settle(self):
        await self.until(lambda: not self.app.life_runtime.active_handles)

    async def open_reading_slot(self):
        await self.until(lambda: self.manager.life.next_reading_at is not None)
        self.assertEqual(self.called, [])
        start = datetime.fromisoformat(self.manager.life.next_reading_at)
        self.advance(self.app, (start - self.clock.now()).total_seconds())


class LifeRuntimeTests(LifeFixture, unittest.IsolatedAsyncioTestCase):
    async def test_privately_realigns_exact_confirmed_revisions_and_preserves_the_original_body(self):
        await self.setup_life()
        journal = self.app.role_journal
        today = self.clock.now().date()
        keys = tuple(JournalKey(self.manager.owner, JournalKind.DIARY, (today - timedelta(days=offset)).isoformat())
                     for offset in (2, 1, 0))
        original, child, grandchild = keys
        for index, key in enumerate(keys):
            deps = (JournalRef(keys[index - 1], 1),) if index else ()
            draft = JournalDraft(JournalContext(key, SCOPE, "Asia/Shanghai"), body=f"第 {index} 篇日记", journals=deps)
            journal.save(draft, expected_revision=0, operation_id=f"fixture-journal-{index}")
        derived = JournalDerivatives(JournalRef(child, 1), summary="旧索引")
        journal.save_derivatives(derived, operation_id="fixture-child-derivative")

        def view(key):
            return next(item for item in self.status()["journals"] if item["local_date"] == key.local_date)

        self.assertTrue((await self.command("edit", view(original), body="更正正文。")).is_success)
        item = view(child)
        pending = item["unavailable_details"]["realign_token"]
        self.assertIsNone(item["body"])
        self.assertFalse(view(grandchild)["unavailable_details"].get("realign_token"))
        self.assertTrue((await self.command("edit", view(original), body="再次更正正文。")).is_success)
        stale = await self.command("realign_journal_dependencies", item, dependency_token=pending)
        self.assertEqual(stale.failure.code, "journal_realign_stale")
        self.assertEqual(journal.head(child).revision, 1)

        current = view(child)["unavailable_details"]["realign_token"]
        args = {"dependency_token": current, "operation_key": "confirmed-realign"}
        resolved = await self.command("realign_journal_dependencies", item, **args)
        self.assertTrue(resolved.is_success, resolved)
        self.assertTrue((await self.command("realign_journal_dependencies", item, **args)).unwrap()["replayed"])
        entry = journal.get(child)
        self.assertEqual(entry.reference.revision, 2)
        self.assertEqual(entry.draft.body, "第 1 篇日记")
        self.assertEqual(entry.draft.journals, (JournalRef(original, 3),))
        self.assertIsNone(journal.derivatives(child))
        child_receipt = journal.operation_receipt(resolved.unwrap()["operation_id"] + ":realign", owner=self.manager.owner)
        self.assertEqual(child_receipt.action, "realign_dependencies")

        pending = view(grandchild)["unavailable_details"]["realign_token"]
        result = await self.command("realign_journal_dependencies", view(grandchild), dependency_token=pending)
        self.assertTrue(result.is_success, result)
        self.assertEqual(journal.get(grandchild).draft.journals, (JournalRef(child, 2),))

    async def test_a_snoozed_sleep_is_checked_again_by_the_host(self):
        await self.setup_life()
        await self.configure(sleep_enabled=False)
        routine = self.manager.life
        sleep = routine.start_sleep("night", 2, sleep_kind="night")
        with patch("companion_v2.role_work.life.body_clock.oversleep_extension",
                   side_effect=lambda activity, **_: 0 if activity.sleep.oversleep_minutes else 15):
            self.advance(self.app, (sleep.work.due_at - self.clock.now()).total_seconds())
            await self.until(lambda: routine.activity(sleep.activity_id).sleep.oversleep_minutes == 15)
            extended = routine.activity(sleep.activity_id)
            self.assertIs(extended.state, State.ACTIVE)
            self.advance(self.app, (extended.work.due_at - self.clock.now()).total_seconds())
            await self.until(lambda: routine.activity(sleep.activity_id).state is State.COMPLETED)

    async def test_unknown_read_result_is_not_automatically_or_explicitly_replayed(self):
        await self.setup_life()
        book = (await self.add_text())[0]
        async def unknown(envelope):
            return ProviderResponse("unknown")
        self.model_behavior = unknown
        (await self.command("read", book)).unwrap()
        await self.settle()
        item = self.status()["activities"][0]
        self.assertEqual(item["task"]["state"], "unknown")
        self.assertEqual(item["state"], "paused")
        retry = await self.command("read", item)
        self.assertEqual(retry.failure.code, "life_reading_unresolved")
        self.assertEqual(len(self.called), 1)

    async def test_withdrawal_cancels_all_unread_spans_of_the_same_original(self):
        await self.setup_life()
        items = await self.add_text("甲" * 12001)
        (await self.command("withdraw", items[0])).unwrap()
        self.assertEqual({a["state"] for a in self.status()["activities"]}, {"cancelled"})
        await self.configure(reading_enabled=True)
        self.app.life_runtime.advance()
        self.assertEqual(self.called, [])

    async def test_journal_archive_cursor_does_not_skip_the_other_kind_on_a_boundary_date(self):
        from companion_v2.role_work.journal.models import JournalDraft, JournalKind, DreamRecall
        await self.setup_life()
        first = self.clock.now()
        for day in range(55):
            for kind in (JournalKind.DIARY, JournalKind.DREAM) if day % 2 else (JournalKind.DIARY,):
                target = self.app.journal_triggers.target(self.task_context, kind,
                    (first - timedelta(days=day)).date().isoformat(), "Asia/Shanghai")
                self.app.role_journal.save(JournalDraft(target, body="私人文字。",
                    recall=DreamRecall.FRAGMENTS if kind is JournalKind.DREAM else None), expected_revision=0,
                    operation_id=f"archive-{day}-{kind.value}")
        first_page = self.status()
        second = self.manager.status(self.core, before=first_page["next_date"])
        all_keys = {(j["kind"], j["local_date"]) for j in first_page["journals"] + second["journals"]}
        self.assertEqual(len(all_keys), 82)

    async def test_read_sleep_dream_diary_derivatives_and_archive_edits(self):
        await self.setup_life()
        book = (await self.add_text())[0]
        self.assertEqual((book["state"], len(self.called)), ("planned", 0))
        self.assertTrue((await self.command("read", book)).is_success)
        await self.settle()
        book = self.status()["activities"][0]
        self.assertEqual(book["state"], "completed", book)
        self.assertEqual(book["task"]["state"], "succeeded", book)
        self.assertIn("问题", book["reflection"])
        self.assertEqual(self.called[0].original.output_format, "role_reading")
        diary = (await self.command("diary")).unwrap()
        self.assertEqual(diary.state, "written")
        journal = self.status()["journals"][0]
        self.assertTrue(journal["summary"])
        self.assertTrue((await self.command("edit", journal, body="我重新写下这一点想法。")).is_success)
        self.assertFalse((await self.command("edit", journal, body="旧页面的修改")).is_success)
        current = self.status()["journals"][0]
        self.assertEqual(current["body"], "我重新写下这一点想法。")
        self.assertIsNone(current["summary"])
        self.assertTrue((await self.command("delete", current)).is_success)
        deleted = self.status()["journals"][0]
        self.assertEqual(deleted["state"], "deleted")
        self.assertTrue((await self.command("restore", deleted, body="主动恢复的正文")).is_success)
        sleep = (await self.command("sleep", minutes=1)).unwrap()["activity_id"]
        self.advance(self.app, 61)
        await self.until(lambda: any(j["kind"] == "dream" for j in self.status()["journals"]))
        await self.settle()
        dreams = [j for j in self.status()["journals"] if j["kind"] == "dream"]
        self.assertEqual(len(dreams), 1)
        self.assertTrue(dreams[0]["summary"])
        self.assertEqual(self.manager.life.activity(sleep).state, State.COMPLETED)
        self.assertEqual(self.sent, [])

    async def test_manual_dream_restores_deleted_day_with_original_sleep(self):
        await self.setup_life()
        sleep_id = (await self.command("sleep", minutes=1)).unwrap()["activity_id"]
        self.advance(self.app, 61)
        await self.until(lambda: any(j["kind"] == "dream" for j in self.status()["journals"]))
        await self.settle()
        status = self.status()
        dream = next(j for j in status["journals"] if j["kind"] == "dream")
        activity = next(a for a in status["sleep_activities"] if a["activity_id"] == sleep_id)
        self.assertEqual(activity["dream_date"], dream["local_date"])
        self.assertTrue(any(r.get("kind") == "dream" and r["local_date"] == activity["dream_date"]
                            for r in status["receipts"]))
        self.assertTrue((await self.command("delete", dream)).is_success)
        restored = (await self.command("dream", activity)).unwrap()
        self.assertEqual(restored.state, "written")
        key = JournalKey(self.manager.owner, JournalKind.DREAM, dream["local_date"])
        draft = self.app.role_journal.get(key).draft
        self.assertIn(sleep_id, [ref.lineage_id for ref in draft.activities])

    async def test_automatic_queue_covers_all_original_characters(self):
        await self.setup_life()
        original = "甲" * 6000 + "乙" * 111
        await self.add_text(original)
        await self.configure(reading_enabled=True)
        await self.open_reading_slot()
        await self.until(lambda: any(a["state"] == "completed" for a in self.status()["activities"]))
        self.advance(self.app, 21)
        await self.until(lambda: all(a["state"] == "completed" for a in self.status()["activities"]))
        inputs = [json.loads(e.original.context.materials[0].payload) for e in self.called]
        self.assertEqual(sorted((x["start"], x["end"]) for x in inputs), [(0, 6000), (6000, 6111)])
        self.assertEqual("".join(x["text"] for x in sorted(inputs, key=lambda x: x["start"])), original)

    async def test_configuration_and_sleep_recover_without_replaying_finished_model(self):
        await self.setup_life()
        await self.configure(diary_enabled=True, diary_time="23:45")
        await self.command("sleep", minutes=1)
        await self.app.close()
        self.runtime.close()
        self.clock.advance(timedelta(minutes=2))
        self.runtime = self.open_runtime()
        self.host_instance = self.host(runtime=self.runtime)
        self.app = self.host_instance.application
        self.app.life_runtime.bind(self.task_context, "原人格")
        self.manager = RoleLifeManagement(self.app, self.task_context)
        await self.start(self.host_instance, task_generation=1, model_generation=1)
        await self.until(lambda: any(j["kind"] == "dream" for j in self.status()["journals"]))
        await self.settle()
        self.assertEqual(self.manager.life.settings["diary_time"], "23:45")
        self.assertIn(self.manager.life.schedule_id, self.app.journal_schedule._schedules)
        self.assertEqual(self.manager.life.activities()[0].updated_at, self.clock.now())
        count = len(self.called)
        for _ in range(3):
            self.app.life_runtime.advance()
        self.assertEqual(len(self.called), count)

    async def test_disabled_configuration_has_no_grants_or_automatic_work(self):
        await self.setup_life(enable=False)
        await self.add_text()
        self.app.life_runtime.advance()
        self.assertEqual(self.called, [])
        self.assertFalse((await self.command("sleep", minutes=1)).is_success)
        await self.configure(enabled=True, diary_enabled=False)
        await self.configure(enabled=False)
        self.assertFalse(self.app.tasks.identity.authorize(self.important, scope=SCOPE, capability="role.life.run", observed_at=self.clock.now()).is_success)
        self.assertTrue(self.app.tasks.identity.authorize(self.important, scope=SCOPE, capability="text", observed_at=self.clock.now()).is_success)
        self.assertEqual(self.app.journal_schedule._schedules, {})

    async def test_withdrawing_original_hides_reflection_and_invalidates_dependent_diary(self):
        await self.setup_life()
        book = (await self.add_text())[0]
        (await self.command("read", book)).unwrap()
        await self.settle()
        (await self.command("diary")).unwrap()
        book = self.status()["activities"][0]
        (await self.command("withdraw", book)).unwrap()
        status = self.status()
        self.assertIsNone(status["activities"][0]["reflection"])
        self.assertIsNone(status["journals"][0]["body"])
        self.assertEqual(status["journals"][0]["unavailable_reason"], "source_revoked")

    async def test_edit_warning_lists_descendants_and_hidden_diary_names_stale_revision(self):
        from companion_v2.role_work.journal.models import JournalDraft, JournalKind, JournalRef

        await self.setup_life()
        today = self.clock.now().date()
        dates = [(today - timedelta(days=offset)).isoformat() for offset in (4, 3, 2, 1)]
        targets = [
            self.app.journal_triggers.target(
                self.task_context, JournalKind.DIARY, local_date, "Asia/Shanghai",
            )
            for local_date in dates
        ]
        first, second, third, fourth = targets
        self.app.role_journal.save(
            JournalDraft(first, body="原始来源日记。"),
            expected_revision=0,
            operation_id="dependency-source",
        )
        self.app.role_journal.save(
            JournalDraft(second, body="引用来源日记的后续记录。", journals=(JournalRef(first.key, 1),)),
            expected_revision=0,
            operation_id="dependency-middle",
        )
        self.app.role_journal.save(
            JournalDraft(third, body="继续引用后续记录的内容。", journals=(JournalRef(second.key, 1),)),
            expected_revision=0,
            operation_id="dependency-leaf",
        )

        before_edit = next(item for item in self.status()["journals"] if item["local_date"] == dates[0])
        self.assertEqual(before_edit["dependent_journal_count"], 2)
        self.assertEqual(
            before_edit["dependent_journals"],
            [
                {"kind": "diary", "local_date": dates[1]},
                {"kind": "diary", "local_date": dates[2]},
            ],
        )

        (await self.command("edit", before_edit, body="更正后的来源日记。")).unwrap()
        self.app.role_journal.save(
            JournalDraft(fourth, body="引用更正后的来源日记。", journals=(JournalRef(first.key, 2),)),
            expected_revision=0,
            operation_id="dependency-new-revision",
        )
        after_edit = self.status()["journals"]
        source = next(item for item in after_edit if item["local_date"] == dates[0])
        self.assertEqual(source["dependent_journal_count"], 1)
        self.assertEqual(source["dependent_journals"], [{"kind": "diary", "local_date": dates[3]}])
        hidden = next(item for item in after_edit if item["local_date"] == dates[1])
        self.assertEqual(hidden["unavailable_reason"], "journal_dependency_changed")
        self.assertEqual(
            hidden["unavailable_details"]["dependency"],
            {"kind": "diary", "local_date": dates[0], "expected_revision": 1, "current_revision": 2},
        )

    async def test_completed_reading_test_record_can_be_removed_from_the_shelf(self):
        await self.setup_life()
        book = (await self.add_text())[0]
        (await self.command("read", book)).unwrap()
        await self.settle()
        activity = self.status()["activities"][0]
        self.assertEqual(activity["state"], "completed")
        removed = await self.command("remove", activity)
        self.assertTrue(removed.is_success, removed.failure)
        self.assertEqual(self.status()["activities"], [])

    async def test_unfinished_reading_record_cannot_be_removed(self):
        await self.setup_life()
        book = (await self.add_text())[0]
        result = await self.command("remove", book)
        self.assertFalse(result.is_success)
        self.assertEqual(result.failure.code, "life_activity_not_removable")
        self.assertEqual(len(self.status()["activities"]), 1)

    async def test_read_failure_does_not_complete_and_requires_explicit_retry(self):
        await self.setup_life()
        book = (await self.add_text())[0]
        async def bad(envelope):
            return answered("invalid json")
        self.model_behavior = bad
        await self.configure(reading_enabled=True)
        await self.open_reading_slot()
        await self.until(lambda: self.status()["activities"][0]["state"] == "paused")
        await self.settle()
        self.assertEqual(len(self.called), 1)
        self.model_behavior = self.model
        book = self.status()["activities"][0]
        (await self.command("read", book)).unwrap()
        await self.settle()
        self.assertEqual(self.status()["activities"][0]["state"], "completed")
        self.assertEqual(len(self.called), 2)

    async def test_admin_and_target_identity_cannot_be_replaced(self):
        await self.setup_life()
        data = self.status()
        request = dict(action="add_text", operation_key="unauthorized", view_token=data["view_token"], text="原文", title="书")
        denied = await self.manager.command(self.important, request)
        self.assertFalse(denied.is_success)
        wrong = replace(self.task_context, role_binding=replace(self.task_context.role_binding, revision=999))
        with self.assertRaises(Exception):
            RoleLifeManagement(self.app, wrong).status(self.core)
        self.assertEqual(self.status()["activities"], [])

    async def test_shutdown_cancels_reader_without_inventing_completion(self):
        await self.setup_life()
        book = (await self.add_text())[0]
        entered = asyncio.Event()
        async def held(envelope):
            entered.set()
            await asyncio.Event().wait()
        self.model_behavior = held
        (await self.command("read", book)).unwrap()
        await asyncio.wait_for(entered.wait(), 2)
        report = await self.app.close()
        self.assertEqual(report.state, "stopped")
        self.assertEqual(report.pending_handles, ())
        a = self.manager._activity(book["activity_id"])
        self.assertEqual(a.state, State.PAUSED)
        self.assertIsNone(a.reading)
