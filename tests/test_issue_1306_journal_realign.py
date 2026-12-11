"""Unit tests for controlled journal dependency realign (Refs #1306)."""

from __future__ import annotations

from datetime import timedelta
import unittest

from companion_v2.execution.models import TaskError, digest
from companion_v2.foundation.refs import AudienceRef, RoleOwnerRef, SourceRef, VersionRef
from companion_v2.role_work.journal import (
    JournalContext,
    JournalDraft,
    JournalKey,
    JournalKind,
    JournalOrigin,
    JournalRef,
    RoleJournalService,
)
from companion_v2.role_work.life.management import RoleLifeManagement
from companion_v2.sources.models import SourceRecord
from tests.test_host_application import HostFixture
from tests.test_management_access import NOW, ROLE, SCOPE


class JournalControlledRealignTests(HostFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.owner = RoleOwnerRef(SCOPE.installation_id, SCOPE.bot_id, ROLE.subject_id)

    def _ctx(self, day: str, kind: JournalKind = JournalKind.DIARY):
        return JournalContext(JournalKey(self.owner, kind, day), SCOPE, "Asia/Shanghai")

    def _publish_source(self, journal: RoleJournalService, name: str, *, expires_at=None, text="原文内容"):
        ref = SourceRef(name, "fixture", SCOPE, VersionRef(name, 1), NOW, expires_at=expires_at)
        journal.sources.publish(
            SourceRecord(ref, AudienceRef(SCOPE, (self.important.subject,)), digest(text), text),
            observed_at=NOW,
        ).unwrap()
        return ref

    async def _setup_host(self):
        host = await self.start(self.host())
        return host, host.application.role_journal

    async def test_controlled_realign_recovers_chain_and_writes_audit_event(self):
        host, journal = await self._setup_host()
        day1 = self._ctx("2026-09-20")
        day2 = self._ctx("2026-09-21")
        day3 = self._ctx("2026-09-22")

        src1 = self._publish_source(journal, "src-day1")
        journal.save(
            JournalDraft(day1, body="第一天初版。", sources=(src1,)),
            expected_revision=0, operation_id="save-day1-v1", observed_at=NOW,
        )
        journal.save(
            JournalDraft(day2, body="第二天引用第一天。", journals=(JournalRef(day1.key, 1),)),
            expected_revision=0, operation_id="save-day2-v1", observed_at=NOW + timedelta(seconds=1),
        )
        journal.save(
            JournalDraft(day3, body="第三天引用第二天。", journals=(JournalRef(day2.key, 1),)),
            expected_revision=0, operation_id="save-day3-v1", observed_at=NOW + timedelta(seconds=2),
        )

        # Edit day1 -> revision 1 -> 2
        journal.save(
            JournalDraft(day1, body="第一天修正标点。", origin=JournalOrigin.MANUAL, sources=(src1,)),
            expected_revision=1, operation_id="edit-day1-v2", observed_at=NOW + timedelta(seconds=3),
        )

        # day2 has a direct mismatch against active day1 -> can_realign=True
        # day3's direct parent (day2) is still invalid -> can_realign=False until day2 realigns
        self.assertTrue(journal.can_realign_dependencies(day2.key, observed_at=NOW + timedelta(seconds=4)))
        self.assertFalse(journal.can_realign_dependencies(day3.key, observed_at=NOW + timedelta(seconds=4)))

        receipt = journal.realign_journal_dependencies(
            day2.key,
            expected_revision=1,
            operation_id="realign-day2",
            observed_at=NOW + timedelta(seconds=5),
        )
        self.assertEqual(receipt.action, "realign_dependencies")
        self.assertEqual(receipt.head.revision, 2)

        restored2 = journal.get(day2.key, observed_at=NOW + timedelta(seconds=6))
        self.assertEqual(restored2.draft.body, "第二天引用第一天。")
        self.assertEqual(restored2.draft.journals, (JournalRef(day1.key, 2),))

        audit_events = journal.list_realign_audit_events(self.owner)
        self.assertEqual(len(audit_events), 1)
        self.assertEqual(audit_events[0]["operation_id"], "realign-day2")
        self.assertEqual(audit_events[0]["local_date"], "2026-09-21")
        self.assertEqual(audit_events[0]["from_revision"], 1)
        self.assertEqual(audit_events[0]["to_revision"], 2)
        self.assertEqual(audit_events[0]["updated_inputs"], [{
            "local_date": "2026-09-20",
            "kind": "diary",
            "recorded_revision": 1,
            "current_revision": 2,
        }])

        # Already aligned journal rejects redundant realign
        with self.assertRaises(TaskError) as already_err:
            journal.realign_journal_dependencies(day2.key, observed_at=NOW + timedelta(seconds=6))
        self.assertEqual(already_err.exception.code, "journal_dependencies_already_aligned")

        # Now day3 can safely realign to day2 rev 2
        self.assertTrue(journal.can_realign_dependencies(day3.key, observed_at=NOW + timedelta(seconds=6)))
        journal.realign_journal_dependencies(day3.key, observed_at=NOW + timedelta(seconds=7))
        self.assertEqual(journal.get(day3.key, observed_at=NOW + timedelta(seconds=8)).draft.body, "第三天引用第二天。")

    async def test_realign_strictly_blocks_revoked_and_expired_sources_and_deleted_upstream(self):
        host, journal = await self._setup_host()
        day1 = self._ctx("2026-09-20")
        day2_revoked = self._ctx("2026-09-21")
        day2_expired = self._ctx("2026-09-22")

        src_rev = self._publish_source(journal, "src-revokable")
        src_exp = self._publish_source(journal, "src-expiring", expires_at=NOW + timedelta(minutes=5))

        journal.save(JournalDraft(day1, body="第一天。"), expected_revision=0, operation_id="d1-v1", observed_at=NOW)
        journal.save(
            JournalDraft(day2_revoked, body="引用可撤回来源。", sources=(src_rev,), journals=(JournalRef(day1.key, 1),)),
            expected_revision=0, operation_id="d2-rev", observed_at=NOW + timedelta(seconds=1),
        )
        journal.save(
            JournalDraft(day2_expired, body="引用会过期来源。", sources=(src_exp,), journals=(JournalRef(day1.key, 1),)),
            expected_revision=0, operation_id="d2-exp", observed_at=NOW + timedelta(seconds=2),
        )
        journal.save(
            JournalDraft(day1, body="第一天修订。", origin=JournalOrigin.MANUAL),
            expected_revision=1, operation_id="d1-v2", observed_at=NOW + timedelta(seconds=3),
        )

        # Revoked source -> can_realign=False and realign raises source_revoked
        journal.sources.revoke(src_rev, expected_governance_revision=1, observed_at=NOW + timedelta(seconds=4)).unwrap()
        self.assertFalse(journal.can_realign_dependencies(day2_revoked.key, observed_at=NOW + timedelta(seconds=5)))
        with self.assertRaises(TaskError) as err_rev:
            journal.realign_journal_dependencies(day2_revoked.key, observed_at=NOW + timedelta(seconds=5))
        self.assertEqual(err_rev.exception.code, "source_revoked")
        self.assertEqual(journal.head(day2_revoked.key).revision, 1)

        # Expired source -> can_realign=False and realign raises source_expired
        after_expiry = NOW + timedelta(minutes=10)
        self.assertFalse(journal.can_realign_dependencies(day2_expired.key, observed_at=after_expiry))
        with self.assertRaises(TaskError) as err_exp:
            journal.realign_journal_dependencies(day2_expired.key, observed_at=after_expiry)
        self.assertEqual(err_exp.exception.code, "source_expired")
        self.assertEqual(journal.head(day2_expired.key).revision, 1)

        # Deleted upstream -> can_realign=False and realign raises journal_unavailable
        day2_clean = self._ctx("2026-09-23")
        journal.save(
            JournalDraft(day2_clean, body="干净下游。", journals=(JournalRef(day1.key, 2),)),
            expected_revision=0, operation_id="d2-clean", observed_at=NOW + timedelta(seconds=6),
        )
        journal.delete(day1, expected_revision=2, operation_id="d1-del", observed_at=NOW + timedelta(seconds=7))
        self.assertFalse(journal.can_realign_dependencies(day2_clean.key, observed_at=NOW + timedelta(seconds=8)))
        with self.assertRaises(TaskError) as err_del:
            journal.realign_journal_dependencies(day2_clean.key, observed_at=NOW + timedelta(seconds=8))
        self.assertEqual(err_del.exception.code, "journal_unavailable")

    async def test_life_management_exposes_can_realign_and_executes_realign_command(self):
        host, journal = await self._setup_host()
        self.grant(self.core, SCOPE, "role.life.manage")
        batch = host.receive(self.event("life-init", text="你好")).unwrap()
        ctx = self.context(host.application, batch)
        manager = RoleLifeManagement(host.application, ctx)
        operator = self.core

        day1 = self._ctx("2026-09-20")
        day2 = self._ctx("2026-09-21")
        journal.save(JournalDraft(day1, body="第一天原稿。"), expected_revision=0, operation_id="m-d1-1", observed_at=NOW)
        journal.save(
            JournalDraft(day2, body="第二天跟进。", journals=(JournalRef(day1.key, 1),)),
            expected_revision=0, operation_id="m-d2-1", observed_at=NOW + timedelta(seconds=1),
        )

        st0 = manager.status(operator)
        by_date0 = {item["local_date"]: item for item in st0["journals"]}
        self.assertEqual(by_date0["2026-09-20"]["dependent_journal_count"], 1)

        # Edit day1 via management command
        self.clock.advance(timedelta(seconds=5))
        edit_res = await manager.command(operator, {
            "action": "edit",
            "kind": "diary",
            "local_date": "2026-09-20",
            "body": "第一天小修。",
            "afterglow": "",
            "expected_revision": by_date0["2026-09-20"]["revision"],
            "view_token": by_date0["2026-09-20"]["view_token"],
            "operation_key": "op-edit-day1",
        })
        self.assertTrue(edit_res.is_success)

        # Upstream unavailable_details.dependency is preserved AND can_realign=True is exposed
        st1 = manager.status(operator)
        by_date1 = {item["local_date"]: item for item in st1["journals"]}
        d2 = by_date1["2026-09-21"]
        self.assertEqual(d2["unavailable_reason"], "journal_dependency_changed")
        self.assertEqual(d2["unavailable_details"]["dependency"]["local_date"], "2026-09-20")
        self.assertEqual(d2["unavailable_details"]["dependency"]["expected_revision"], 1)
        self.assertEqual(d2["unavailable_details"]["dependency"]["current_revision"], 2)
        self.assertTrue(d2["unavailable_details"]["can_realign"])
        self.assertIsNone(d2["body"])

        # Realign via management command
        self.clock.advance(timedelta(seconds=5))
        realign_res = await manager.command(operator, {
            "action": "realign_journal_dependencies",
            "kind": "diary",
            "local_date": "2026-09-21",
            "expected_revision": d2["revision"],
            "view_token": d2["view_token"],
            "operation_key": "op-realign-day2",
        })
        self.assertTrue(realign_res.is_success)

        st2 = manager.status(operator)
        by_date2 = {item["local_date"]: item for item in st2["journals"]}
        self.assertIsNone(by_date2["2026-09-21"]["unavailable_reason"])
        self.assertEqual(by_date2["2026-09-21"]["body"], "第二天跟进。")


if __name__ == "__main__":
    unittest.main()
