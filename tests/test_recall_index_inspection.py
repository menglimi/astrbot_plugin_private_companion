from contextlib import closing
import unittest
from unittest.mock import patch

from companion_v2.execution.models import TaskError, digest
from companion_v2.memory.models import owner_key
from tests.memory_support import MemoryFixture


class RecallIndexInspectionTests(MemoryFixture):
    def test_checks_each_object_once_per_snapshot_and_prunes_each_projection(self):
        self.evidence("keep")
        removed = self.evidence("revoke")
        for kind in ("sources", "all"):
            self.query("", kind=kind).unwrap()
        index = self.recall.recall_index
        with patch.object(index, "permanent_unavailable_reason", wraps=index.permanent_unavailable_reason) as check:
            before = index.inspect_unavailable(self.context)
            self.assertEqual(before["total_documents"], 4)
            self.assertEqual(before["unavailable_source_docs"], 0)
            self.assertEqual(check.call_count, 2)  # None is also a decision for this snapshot.
            self.memory.sources.revoke(removed.source, expected_governance_revision=1,
                                       observed_at=self.clock.now()).unwrap()
            with self.assertRaises(TaskError) as stale:
                index.prune_unavailable_for_context(self.context, expected_preview_token=before["preview_token"])
            self.assertEqual(stale.exception.code, "memory_recall_prune_stale")
            check.reset_mock()
            preview, dead = index._inspect_owner_partitions(self.context)
            self.assertEqual(check.call_count, 2)
        self.assertEqual(preview["by_reason"], {"source_revoked": 2})
        self.assertEqual(preview["by_producer"], {"human": 2})
        self.assertEqual(len(dead), 2)
        items = [(owner, doc, value) for owner in sorted(dead) for doc, value in dead[owner]]
        self.assertEqual(preview["preview_token"], digest([
            "recall-prune-preview.v1", owner_key(self.context), self.recall.access.access.revision, items,
        ]))
        result = index.prune_unavailable_for_context(self.context, expected_preview_token=preview["preview_token"])
        self.assertEqual(result["pruned_count"], 2)
        self.assertEqual(result["partitions_updated"], 2)
        self.assertEqual(index.inspect_unavailable(self.context)["total_documents"], 2)

    def test_same_id_from_different_producers_is_checked_separately(self):
        self.evidence("keep")
        self.query("", kind="sources").unwrap()
        with closing(self.recall.index._open()) as db, db:
            db.execute("""INSERT INTO recall_documents
                (owner, id, producer, object_id, revision, hash, document_json, metadata_json)
                SELECT owner, 'missing-reply', 'reply', object_id, revision, hash, document_json, metadata_json
                FROM recall_documents WHERE producer = 'human'""")
        preview = self.recall.recall_index.inspect_unavailable(self.context)
        self.assertEqual(preview["total_documents"], 2)
        self.assertEqual(preview["by_reason"], {"reply_missing": 1})
        self.assertEqual(preview["by_producer"], {"reply": 1})
