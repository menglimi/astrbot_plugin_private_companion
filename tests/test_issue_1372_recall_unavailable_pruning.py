"""Regression tests for PC #1372: permanent sourceless recall pruning & diagnostics."""

from __future__ import annotations

from contextlib import closing
from datetime import timedelta
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from starlette.requests import Request

from astrbot.api.web import PluginRequest, bind_request_context
from astrbot_host.management_identity import dashboard_operator
from astrbot_host.memory_api import PREFIX
from astrbot_host.memory_page_api import MEMORY_PLUGIN_ID, MemoryPageAPI, MemoryPageUnavailable
from companion_v2.conversation.native_observations import NativeConversationObservations
from companion_v2.execution.models import TaskError, digest, encode, stamp
from companion_v2.memory.management import MemoryManagement
from companion_v2.memory.models import Proposal
from companion_v2.memory.query import MemoryQuery
from companion_v2.memory.semantic import MemorySemanticRecall
from tests import test_astrbot_staging_host as support
from tests.memory_support import MemoryFixture
from tests.native_adapter_support import FakeEvent, FakeProvider, FakeReverseApi
from tests.test_management_access import NOW


class _StubGateway:
    def __init__(self, binding="embed-model@1"):
        self._binding = binding
        self.port = self
        self.embed_calls = []

    def binding(self, provider, kind):
        return self._binding

    async def embed(self, owner, texts, provider):
        self.embed_calls.append(list(texts))
        return self._binding, [(1.0, 0.0) for _ in texts]


class RecallUnavailablePruningTests(MemoryFixture, unittest.IsolatedAsyncioTestCase):
    def _recall_rows(self, table):
        with closing(sqlite3.connect(self.recall.index.path)) as db:
            db.row_factory = sqlite3.Row
            return db.execute(f"SELECT * FROM {table}").fetchall()

    def _sync_state(self, kind="sources", namespace="personal"):
        from companion_v2.memory.models import owner_key
        partition = digest([owner_key(self.context), namespace, kind, "incremental-recall.v1"])
        with closing(sqlite3.connect(self.recall.index.path)) as db:
            row = db.execute("SELECT state_json FROM recall_sync WHERE partition = ?", (partition,)).fetchone()
        return json.loads(row[0]) if row else None

    def _semantic(self, gateway):
        service = SimpleNamespace(query=self.recall)
        return MemorySemanticRecall(service, gateway, lambda: {
            "enabled": True,
            "memory_enabled": True,
            "embedding_provider": "embed-primary",
            "batch_size": 16,
        })

    async def test_revoked_and_deleted_native_history_pruned_on_first_backfill_and_zero_on_second(self):
        # 1. Active normal source (should remain and get embedded)
        self.evidence("keep alive memory content")
        # 2. Source that will be revoked (permanent sourceless)
        revoked_ev = self.evidence("revoked historical content")
        # 3. Native observation that will be physically deleted from main table (permanent sourceless)
        native_obs = NativeConversationObservations(self.messages)
        native_input = SimpleNamespace(
            route=SimpleNamespace(scope=self.context.scope),
            principal=self.context.actor.principal,
            role=self.context.role_binding.role,
            recipients=self.context.audience,
            event_id="native-evt-del-1",
            text="native deleted history line",
            at=self.clock.now(),
            quotes=(),
            instruction="test role instruction",
        )
        native_obs.capture_input(self.context, native_input, turn_id="native-turn-del-1")

        # Warm the recall projection so all 3 documents exist in recall_documents & recall_lexical.
        warmed = self.query("", kind="sources").unwrap()
        self.assertEqual(len(warmed["items"]), 3)
        self.assertEqual(len(self._recall_rows("recall_documents")), 3)
        self.assertEqual(len(self._recall_rows("recall_lexical")), 3)

        # Revoke source #2 and physically delete native observation #3 from authoritative table.
        self.memory.sources.revoke(
            revoked_ev.source, expected_governance_revision=1, observed_at=self.clock.now(),
        ).unwrap()
        with self.runtime.transaction() as conn:
            conn.execute("DELETE FROM conversation_native_observations WHERE event_id = ?", ("native-evt-del-1",))

        # Seed a stale vector for the revoked doc to ensure recall_vectors is also cleaned.
        revoked_doc = next(
            row for row in self._recall_rows("recall_documents")
            if "revoked historical content" in row["document_json"]
        )
        self.recall.index.put_vector(
            revoked_doc["owner"], revoked_doc["id"],
            model="old-model@0", values=(0.5, 0.5), expected_hash=revoked_doc["hash"],
        )
        self.assertEqual(len(self._recall_rows("recall_vectors")), 1)

        # First backfill: prunes the 2 permanent sourceless docs, embeds the 1 healthy doc.
        gateway = _StubGateway()
        semantic = self._semantic(gateway)
        first = await semantic.backfill(self.context, "sources")
        self.assertEqual(first["checked"], 3)
        self.assertEqual(first["unavailable"], 2)
        self.assertEqual(first["pruned"], 2)
        self.assertEqual(first["written"], 1)

        # All dead docs are 100% purged from recall_documents, recall_lexical, and recall_vectors.
        remaining_docs = self._recall_rows("recall_documents")
        self.assertEqual(len(remaining_docs), 1)
        self.assertIn("keep alive memory content", remaining_docs[0]["document_json"])
        self.assertEqual(len(self._recall_rows("recall_lexical")), 1)
        vectors = self._recall_rows("recall_vectors")
        self.assertEqual(len(vectors), 1)
        self.assertEqual(vectors[0]["id"], remaining_docs[0]["id"])

        # Evidence honesty preserved in recall_sync AND in fresh RecallQuery responses!
        state = self._sync_state("sources")
        self.assertTrue(state["unavailable"])
        self.assertEqual(state["unavailable_pruned_count"], 2)

        queried = self.query("keep", kind="sources").unwrap()
        self.assertEqual(len(queried["items"]), 1)
        self.assertTrue(queried["unavailable_sources"])
        self.assertFalse(queried["complete"])

        # Second backfill: 0 rows scanned!
        second = await semantic.backfill(self.context, "sources")
        self.assertEqual(second["checked"], 0)
        self.assertEqual(second.get("pruned", 0), 0)
        self.assertEqual(len(gateway.embed_calls), 1)

    async def test_temporary_permission_or_lock_failure_never_prunes_recoverable_docs(self):
        self.evidence("recoverable memory content")
        warmed = self.query("", kind="sources").unwrap()
        self.assertEqual(len(warmed["items"]), 1)
        self.assertEqual(len(self._recall_rows("recall_documents")), 1)

        gateway = _StubGateway()
        semantic = self._semantic(gateway)

        # Simulate a temporary permission denial (must NOT prune).
        with patch.object(
            self.memory.access, "source",
            side_effect=TaskError("source_audience_denied", "temporary policy block"),
        ):
            first = await semantic.backfill(self.context, "sources")
        self.assertEqual(first["checked"], 1)
        self.assertEqual(first.get("pruned", 0), 0)
        self.assertEqual(first.get("deferred", 0), 1)
        self.assertEqual(len(self._recall_rows("recall_documents")), 1)
        self.assertFalse(self._sync_state("sources")["unavailable"])

        # Simulate a temporary index busy lock (must NOT prune).
        with patch.object(
            self.recall.objects, "read",
            side_effect=TaskError("memory_index_busy", "sqlite busy"),
        ):
            busy = await semantic.backfill(self.context, "sources")
        self.assertEqual(busy["checked"], 1)
        self.assertEqual(busy.get("pruned", 0), 0)
        self.assertEqual(busy.get("deferred", 0), 1)
        self.assertEqual(len(self._recall_rows("recall_documents")), 1)

        # Once temporary issue clears, the doc embeds and remains searchable.
        recovered = await semantic.backfill(self.context, "sources")
        self.assertEqual(recovered["checked"], 1)
        self.assertEqual(recovered["written"], 1)
        self.assertEqual(len(self._recall_rows("recall_vectors")), 1)

    async def test_expired_source_is_classified_as_permanent_and_pruned(self):
        ev = self.evidence("expiring soon")
        warmed = self.query("", kind="sources").unwrap()
        self.assertEqual(len(warmed["items"]), 1)
        expires_at = self.clock.now() + timedelta(minutes=1)
        with self.runtime.transaction() as conn:
            conn.execute(
                "UPDATE sources SET expires_at = ? WHERE source_id = ?",
                (stamp(expires_at), ev.source.source_id),
            )
            # Also update stored event_json source expires_at so SourceRef identity matches when validated.
            row = conn.execute(
                "SELECT event_key, event_json FROM conversation_inputs WHERE json_extract(event_json, '$.source.source_id') = ?",
                (ev.source.source_id,),
            ).fetchone()
            event_doc = json.loads(row["event_json"])
            event_doc["source"]["expires_at"] = stamp(expires_at)
            conn.execute(
                "UPDATE conversation_inputs SET event_json = ? WHERE event_key = ?",
                (json.dumps(event_doc, ensure_ascii=False), row["event_key"]),
            )
        self.clock.advance(timedelta(minutes=5))
        gateway = _StubGateway()
        semantic = self._semantic(gateway)
        first = await semantic.backfill(self.context, "sources")
        self.assertEqual(first["pruned"], 1)
        self.assertEqual(len(self._recall_rows("recall_documents")), 0)
        self.assertTrue(self._sync_state("sources")["unavailable"])
        self.assertEqual(self._sync_state("sources")["unavailable_pruned_count"], 1)
        second = await semantic.backfill(self.context, "sources")
        self.assertEqual(second["checked"], 0)


class RecallDiagnosticsHostAPITests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temporary = TemporaryDirectory(prefix="companion-1372-api-")
        self.addCleanup(temporary.cleanup)
        self.native = support.WebContext()
        types = support.NativeAdapterTypes("4.27.2", FakeEvent, FakeProvider, support.NS, support.NS, FakeReverseApi)
        self.controller = support.AstrBotStagingController(
            self.native, support.host_config(),
            Path(temporary.name) / "profiles", native_types=types, now=lambda: NOW,
        )
        self.addAsyncCleanup(self.controller.terminate)
        self.controller.register_routes()
        self.routes = {(route, methods[0]): handler for route, handler, methods, _ in self.native.registered_web_apis}

    async def request(self, path="", *, username="admin", data=None):
        body = json.dumps(data).encode("utf-8") if data is not None else b""
        method = "POST" if body else "GET"

        async def receive():
            return {"type": "http.request", "body": body, "more_body": False}

        req = Request({"type": "http", "method": method, "path": PREFIX + path, "headers": [],
                       "query_string": b""}, receive=receive)
        with bind_request_context(PluginRequest(req, username=username)):
            return await self.routes[(PREFIX + path, method)]()

    async def _seed_with_revoked_doc(self):
        from companion_v2.identity_policy.models import AuthorizationTier
        (await self.controller.initialize_profile()).unwrap()
        session = self.controller.session
        target = session.profile.target
        for action in ("memory.read", "memory.forget"):
            session.application.tasks.identity.issue_grant(
                grant_id="test-1372-" + action,
                subject=target.actor.subject,
                scope=target.scope,
                capability=action,
                tier=AuthorizationTier.STANDARD,
                valid_from=NOW,
                expected_revision=session.application.tasks.identity.revision,
            )
        ev1 = (await session.bridge.capture(FakeEvent(self.native, text="保留原话", event_id="m-keep"))).unwrap()
        ev2 = (await session.bridge.capture(FakeEvent(self.native, text="待撤销原话", event_id="m-revoke"))).unwrap()
        native_obs = NativeConversationObservations(session.application.messages)
        ref1 = native_obs.capture_input(target, ev1, turn_id="t-keep")
        ref2 = native_obs.capture_input(target, ev2, turn_id="t-revoke")

        # Warm recall projection via MemoryQuery.
        mem_query = session.application.memory.query
        mem_query.begin(target, "q-warm")
        warm = mem_query.query(target, "q-warm", query_intent="", kind="sources").unwrap()
        self.assertEqual(len(warm["items"]), 2)

        # Revoke the second input source so its projection becomes permanently sourceless.
        session.application.memory.writer.sources.revoke(
            ref2, expected_governance_revision=1, observed_at=NOW,
        ).unwrap()
        return session, ref1, ref2

    async def test_memory_web_api_overview_preview_and_confirmed_prune(self):
        session, _, _ = await self._seed_with_revoked_doc()

        # 1. Overview exposes unavailable_source_docs count.
        ov = await self.request("/overview")
        self.assertEqual(ov["status"], "ok", ov)
        recall_idx = ov["data"]["local"]["recall_index"]
        self.assertEqual(recall_idx["unavailable_source_docs"], 1)
        self.assertEqual(recall_idx["unavailable_pruned_count"], 0)

        # 2. Read-only preview returns preview_token and does NOT delete anything.
        preview = await self.request("/recall-index/preview")
        self.assertEqual(preview["status"], "ok", preview)
        pdata = preview["data"]
        self.assertTrue(pdata["preview_only"])
        self.assertEqual(pdata["unavailable_source_docs"], 1)
        self.assertEqual(pdata["by_reason"].get("source_revoked"), 1)
        token = pdata["preview_token"]
        self.assertTrue(token)

        # 3. Stale token is rejected without deleting anything.
        stale = await self.request("/recall-index/prune", data={
            "expected_preview_token": "wrong-token",
            "operation_key": "prune-op-1",
        })
        self.assertEqual(stale["status"], "error")
        self.assertEqual(stale["data"]["code"], "memory_recall_prune_stale")

        # 4. Confirmed prune clears the dead projection and preserves unavailable marker.
        committed = await self.request("/recall-index/prune", data={
            "expected_preview_token": token,
            "operation_key": "prune-op-2",
        })
        self.assertEqual(committed["status"], "ok", committed)
        cdata = committed["data"]
        self.assertEqual(cdata["pruned_count"], 1)
        self.assertEqual(cdata["unavailable_source_docs"], 0)
        self.assertEqual(cdata["unavailable_pruned_count"], 1)
        self.assertTrue(cdata["unavailable"])

        # Idempotent replay with same operation_key succeeds identically.
        replayed = await self.request("/recall-index/prune", data={
            "expected_preview_token": token,
            "operation_key": "prune-op-2",
        })
        self.assertEqual(replayed, committed)

        # Overview now reports 0 unavailable_source_docs and 1 pruned.
        ov2 = await self.request("/overview")
        self.assertEqual(ov2["data"]["local"]["recall_index"]["unavailable_source_docs"], 0)
        self.assertEqual(ov2["data"]["local"]["recall_index"]["unavailable_pruned_count"], 1)

    async def test_memory_page_api_diagnostics_preview_and_confirmed_prune(self):
        await self._seed_with_revoked_doc()
        page_api = MemoryPageAPI(self.controller)

        diag = await page_api.recall_index_diagnostics(target_plugin_id=MEMORY_PLUGIN_ID)
        self.assertEqual(diag["unavailable_source_docs"], 1)
        self.assertTrue(diag["preview_only"])
        preview = await page_api.preview_prune_unavailable_recall_docs(target_plugin_id=MEMORY_PLUGIN_ID)
        self.assertEqual(preview["preview_token"], diag["preview_token"])

        with self.assertRaises(MemoryPageUnavailable) as bad:
            await page_api.prune_unavailable_recall_docs(
                target_plugin_id=MEMORY_PLUGIN_ID, expected_preview_token="stale",
            )
        self.assertEqual(bad.exception.code, "memory_recall_prune_stale")

        pruned = await page_api.prune_unavailable_recall_docs(
            target_plugin_id=MEMORY_PLUGIN_ID, expected_preview_token=preview["preview_token"],
        )
        self.assertEqual(pruned["pruned_count"], 1)
        self.assertEqual(pruned["unavailable_source_docs"], 0)
        self.assertEqual(pruned["unavailable_pruned_count"], 1)
        self.assertTrue(pruned["unavailable"])

        after = await page_api.recall_index_diagnostics(target_plugin_id=MEMORY_PLUGIN_ID)
        self.assertEqual(after["unavailable_source_docs"], 0)
        self.assertEqual(after["unavailable_pruned_count"], 1)


if __name__ == "__main__":
    unittest.main()
