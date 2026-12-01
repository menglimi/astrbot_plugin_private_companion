from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

from companion_v2.conversation.foreground import ModelDraft
from companion_v2.conversation.segmentation import SegmentationPolicy
from companion_v2.execution.models import ProviderBinding, TaskContext, stamp
from companion_v2.foundation.refs import AudienceRef, ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding
from companion_v2.model_gateway.models import (
    Amount,
    LocalProvider,
    ToolCall,
)
from companion_v2.model_gateway.core_observations import record_observation
from companion_v2.storage.compaction import compact_and_slim_databases
from companion_v2.storage.core_reply_telemetry_schema import ensure_core_reply_telemetry_schema
from companion_v2.storage.runtime import StorageRuntime
from companion_v2.storage.telemetry_archive import (
    TelemetryArchiveStore,
    archive_cold_telemetry,
    prune_expired_runtime_metadata,
)
from tests.proactive_support import ContactFixture
from tests.test_host_application import HostFixture, NOW
from tests.test_role_tool_loop import answered, requested


def _make_context(index: int, kind: ScopeKind = ScopeKind.PRIVATE) -> TaskContext:
    inst = "pc24-inst"
    scope = ScopeRef(
        inst,
        "onebot",
        kind,
        f"native-{index}",
        "bot-a",
        "login-a",
        f"conv-{index}",
        f"sess-{index}",
    )
    subject = SubjectRef(inst, SubjectKind.HUMAN, f"user-{index}")
    return TaskContext(
        ResolvedIdentity(
            AuthenticatedHostPrincipal(
                inst,
                "host-a",
                "onebot",
                f"acct-{index}",
                "bot-a",
                "login-a",
            ),
            subject,
            f"binding-{index}",
            1,
            1,
        ),
        RoleBinding(scope, SubjectRef(inst, SubjectKind.BOT, "role-a"), 1),
        AudienceRef(scope, (subject,)),
    )


def _make_core_record(
    turn_id: str,
    received_at: datetime,
    *,
    provider: str = "prov-a",
    input_tokens: int = 1000,
    cached_tokens: int = 400,
    output_tokens: int = 200,
) -> dict:
    ts = stamp(received_at)
    return {
        "version": 1,
        "revision": 2,
        "turn_id": turn_id,
        "event_id": f"ev-{turn_id}",
        "execution_path": "astrbot_core",
        "received_at": ts,
        "waiting_llm_at": ts,
        "request_hook_at": ts,
        "observed_at": ts,
        "generation_state": "completed",
        "generation_finished_at": ts,
        "request_observation_available": True,
        "request_observation_complete": True,
        "tool_requery_observed": False,
        "requests": [
            {
                "position": 1,
                "state": "completed",
                "started_at": ts,
                "finished_at": ts,
                "latency_ms": 320,
                "ttft_ms": 110,
                "provider": provider,
                "measurement_basis": "provider_response",
                "usage": {
                    "input_tokens": input_tokens,
                    "output_tokens": output_tokens,
                    "tokens": input_tokens + output_tokens,
                    "cached_input_tokens": cached_tokens,
                    "cache_creation_tokens": 0,
                    "availability": "reported",
                    "cache_availability": "reported",
                    "cost_availability": "unavailable",
                },
            }
        ],
        "tools": [],
    }


class Pc24RetentionAndMetadataTtlTests(unittest.TestCase):
    def test_archive_uses_the_latest_observation_revision_after_an_interrupted_transfer(self):
        with TemporaryDirectory() as folder:
            runtime = StorageRuntime.open(data_root=Path(folder), installation_id="pc24-inst")
            try:
                context = _make_context(1)
                old_at = NOW - timedelta(days=20)
                archive = TelemetryArchiveStore(runtime.data_root)
                record_observation(runtime, context, _make_core_record("turn-revised", old_at))
                row = dict(runtime.read_one(
                    "SELECT * FROM astrbot_core_reply_observations WHERE turn_id = ?", ("turn-revised",)))
                archive.archive_core_rows([row], archived_at=stamp(NOW))
                new = _make_core_record("turn-revised", old_at, input_tokens=1200)
                record_observation(runtime, context, {**new, "revision": 3})

                result = archive_cold_telemetry(runtime, now=NOW)

                self.assertEqual(result["core_rows_archived"], 1)
                saved = archive.core_observation("turn-revised")
                self.assertEqual(saved["revision"], 3)
                self.assertEqual(json.loads(saved["record_json"])["requests"][0]["usage"]["input_tokens"], 1200)
                self.assertEqual(archive_cold_telemetry(runtime, now=NOW)["core_rows_archived"], 0)
            finally:
                runtime.close()

    def test_prune_expired_runtime_metadata_prunes_ephemeral_and_preserves_permanent_keys(self):
        now = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
        old_20d = stamp(now - timedelta(days=20))
        fresh_2d = stamp(now - timedelta(days=2))
        old_45d = stamp(now - timedelta(days=45))
        fresh_10d = stamp(now - timedelta(days=10))

        with TemporaryDirectory(prefix="pc24-meta-") as tmp, StorageRuntime.open(
            data_root=Path(tmp), installation_id="pc24-inst"
        ) as runtime:
            with runtime.transaction() as conn:
                # 1. feedback.injection: 1 expired, 1 fresh
                conn.execute(
                    "INSERT INTO runtime_metadata VALUES (?, ?)",
                    (
                        "role.expression.feedback.injection.v1:old",
                        json.dumps({"batch_id": "b1", "staged_at": old_20d}),
                    ),
                )
                conn.execute(
                    "INSERT INTO runtime_metadata VALUES (?, ?)",
                    (
                        "role.expression.feedback.injection.v1:fresh",
                        json.dumps({"batch_id": "b2", "staged_at": fresh_2d}),
                    ),
                )
                # 2. feedback.pending: 1 expired, 1 fresh
                conn.execute(
                    "INSERT INTO runtime_metadata VALUES (?, ?)",
                    (
                        "role.expression.feedback.pending.v1:old",
                        json.dumps({"batch_id": "b3", "delivered_at": old_20d}),
                    ),
                )
                conn.execute(
                    "INSERT INTO runtime_metadata VALUES (?, ?)",
                    (
                        "role.expression.feedback.pending.v1:fresh",
                        json.dumps({"batch_id": "b4", "delivered_at": fresh_2d}),
                    ),
                )
                # 3. astrbot.core-expression-stage: 1 expired ISO, 1 fresh ISO, 8 legacy "true"
                conn.execute(
                    "INSERT INTO runtime_metadata VALUES (?, ?)",
                    ("astrbot.core-expression-stage.ts-old", old_20d),
                )
                conn.execute(
                    "INSERT INTO runtime_metadata VALUES (?, ?)",
                    ("astrbot.core-expression-stage.ts-fresh", fresh_2d),
                )
                for idx in range(8):
                    conn.execute(
                        "INSERT INTO runtime_metadata VALUES (?, ?)",
                        (f"astrbot.core-expression-stage.legacy-{idx:02d}", "true"),
                    )
                # 4. expression.sample_review.v1: old pending, fresh pending, old approved, old rejected
                conn.execute(
                    "INSERT INTO runtime_metadata VALUES (?, ?)",
                    (
                        "expression.sample_review.v1:pending-old",
                        json.dumps({
                            "handle": "h1",
                            "state": "pending",
                            "revision": 1,
                            "seen_at": old_45d,
                            "decided_at": None,
                        }),
                    ),
                )
                conn.execute(
                    "INSERT INTO runtime_metadata VALUES (?, ?)",
                    (
                        "expression.sample_review.v1:pending-fresh",
                        json.dumps({
                            "handle": "h2",
                            "state": "pending",
                            "revision": 1,
                            "seen_at": fresh_10d,
                            "decided_at": None,
                        }),
                    ),
                )
                conn.execute(
                    "INSERT INTO runtime_metadata VALUES (?, ?)",
                    (
                        "expression.sample_review.v1:approved-old",
                        json.dumps({
                            "handle": "h3",
                            "state": "approved",
                            "revision": 2,
                            "seen_at": old_45d,
                            "decided_at": old_45d,
                        }),
                    ),
                )
                conn.execute(
                    "INSERT INTO runtime_metadata VALUES (?, ?)",
                    (
                        "expression.sample_review.v1:rejected-old",
                        json.dumps({
                            "handle": "h4",
                            "state": "rejected",
                            "revision": 2,
                            "seen_at": old_45d,
                            "decided_at": old_45d,
                        }),
                    ),
                )
                # 5. Protected permanent keys that must NEVER be pruned
                conn.execute(
                    "INSERT INTO runtime_metadata VALUES (?, ?)",
                    (
                        "astrbot.core-tool.native-tool-album-1",
                        json.dumps({"action": "image.generate", "task_id": "t-1"}),
                    ),
                )
                conn.execute(
                    "INSERT INTO runtime_metadata VALUES (?, ?)",
                    (
                        "role.expression.feedback.usage.v1:owner:sig-1",
                        json.dumps({"signal_id": "sig-1", "positive_count": 3}),
                    ),
                )
                conn.execute(
                    "INSERT INTO runtime_metadata VALUES (?, ?)",
                    ("custom.protected.setting", json.dumps({"keep": True})),
                )

            stats = prune_expired_runtime_metadata(
                runtime,
                ttl_days=14,
                sample_pending_ttl_days=30,
                legacy_stage_keep=3,
                now=now,
            )
            self.assertEqual(stats["feedback_injection_pruned"], 1)
            self.assertEqual(stats["feedback_pending_pruned"], 1)
            # 1 expired ISO + 5 excess legacy "true" (8 - 3 kept) = 6
            self.assertEqual(stats["expression_stage_pruned"], 6)
            self.assertEqual(stats["sample_review_pending_pruned"], 1)
            self.assertEqual(stats["total_pruned"], 9)

            remaining = {
                row["key"]
                for row in runtime.read_all("SELECT key FROM runtime_metadata", ())
            }
            # All fresh & protected entries must remain intact
            expected_present = {
                "role.expression.feedback.injection.v1:fresh",
                "role.expression.feedback.pending.v1:fresh",
                "astrbot.core-expression-stage.ts-fresh",
                "astrbot.core-expression-stage.legacy-05",
                "astrbot.core-expression-stage.legacy-06",
                "astrbot.core-expression-stage.legacy-07",
                "expression.sample_review.v1:pending-fresh",
                "expression.sample_review.v1:approved-old",
                "expression.sample_review.v1:rejected-old",
                "astrbot.core-tool.native-tool-album-1",
                "role.expression.feedback.usage.v1:owner:sig-1",
                "custom.protected.setting",
            }
            for key in expected_present:
                self.assertIn(key, remaining)

            # All expired entries must be gone
            expected_removed = {
                "role.expression.feedback.injection.v1:old",
                "role.expression.feedback.pending.v1:old",
                "astrbot.core-expression-stage.ts-old",
                "astrbot.core-expression-stage.legacy-00",
                "astrbot.core-expression-stage.legacy-04",
                "expression.sample_review.v1:pending-old",
            }
            for key in expected_removed:
                self.assertNotIn(key, remaining)

            # compact_and_slim_databases integrates metadata_prune cleanly & idempotently
            compaction_report = compact_and_slim_databases(runtime, now=now)
            self.assertIn("metadata_prune", compaction_report["steps"])
            self.assertEqual(compaction_report["steps"]["metadata_prune"]["total_pruned"], 0)


class Pc24AsyncOffloadAndPeriodicRetentionTests(HostFixture, unittest.IsolatedAsyncioTestCase):
    async def test_periodic_telemetry_retention_runs_off_event_loop_and_archives_cold_data(self):
        host = self.host()
        app = host.application
        runtime = app.runtime
        ensure_core_reply_telemetry_schema(runtime)

        old_dt = NOW - timedelta(days=20)
        fresh_dt = NOW - timedelta(days=2)
        ctx = _make_context(1)
        record_observation(
            runtime,
            ctx,
            _make_core_record("turn-cold-1", old_dt, provider="p1", input_tokens=30, cached_tokens=0, output_tokens=12),
        )
        record_observation(
            runtime,
            ctx,
            _make_core_record("turn-fresh-1", fresh_dt, provider="p1", input_tokens=20, cached_tokens=0, output_tokens=10),
        )
        with runtime.transaction() as conn:
            conn.execute(
                "INSERT INTO runtime_metadata VALUES (?, ?)",
                (
                    "role.expression.feedback.injection.v1:stale-periodic",
                    json.dumps({"batch_id": "b-stale", "staged_at": stamp(old_dt)}),
                ),
            )

        loop_tid = threading.get_ident()
        retention_threads: list[int] = []
        done_event = asyncio.Event()
        orig_retention = app._run_periodic_telemetry_retention

        def tracked_retention():
            retention_threads.append(threading.get_ident())
            res = orig_retention()
            app._driver.get_loop().call_soon_threadsafe(done_event.set)
            return res

        with patch.object(app, "TELEMETRY_RETENTION_INITIAL_DELAY_SECONDS", 0.0), patch.object(
            app, "TELEMETRY_RETENTION_INTERVAL_SECONDS", 3600.0
        ), patch.object(app, "_run_periodic_telemetry_retention", side_effect=tracked_retention):
            await self.start(host)
            await asyncio.wait_for(done_event.wait(), timeout=10.0)
            if app._telemetry_retention_worker is not None:
                await asyncio.wait_for(app._telemetry_retention_worker, timeout=10.0)

        self.assertTrue(retention_threads, "periodic retention worker should have run")
        self.assertNotEqual(retention_threads[0], loop_tid, "retention worker must run off the event loop")

        # Cold observation archived and deleted from live table; fresh observation remains
        remaining_turns = [
            row["turn_id"]
            for row in runtime.read_all("SELECT turn_id FROM astrbot_core_reply_observations ORDER BY turn_id", ())
        ]
        self.assertEqual(remaining_turns, ["turn-fresh-1"])
        archive_store = TelemetryArchiveStore(runtime.data_root)
        self.assertTrue(archive_store.path.is_file())
        self.assertIsNone(
            runtime.read_one(
                "SELECT 1 FROM runtime_metadata WHERE key = ?",
                ("role.expression.feedback.injection.v1:stale-periodic",),
            )
        )

    async def test_reply_generation_gateway_and_tool_loop_transactions_run_off_event_loop(self):
        loop_tid = threading.get_ident()
        tx_threads_during_generate: list[int] = []
        tx_threads_during_tool: list[int] = []
        tool_executed = False

        async def model_with_tool_then_reply(envelope):
            nonlocal tool_executed
            if not tool_executed:
                tool_executed = True
                return requested(ToolCall("call-memo-1", "memo.list", json.dumps({})))
            return answered("好的，我都记下啦。")

        self.model_behavior = model_with_tool_then_reply
        host = await self.start()
        app = host.application

        orig_tx = app.runtime.transaction
        tracking_phase = {"active": None}

        def spy_transaction(*args, **kwargs):
            tid = threading.get_ident()
            if tracking_phase["active"] == "generate":
                tx_threads_during_generate.append(tid)
            elif tracking_phase["active"] == "tool":
                tx_threads_during_tool.append(tid)
            return orig_tx(*args, **kwargs)

        orig_generate = app.generator.generate
        orig_execute_async = app.tools.execute_async

        async def wrapped_generate(*args, **kwargs):
            tracking_phase["active"] = "generate"
            try:
                return await orig_generate(*args, **kwargs)
            finally:
                tracking_phase["active"] = None

        async def wrapped_execute_async(*args, **kwargs):
            prev = tracking_phase["active"]
            tracking_phase["active"] = "tool"
            try:
                return await orig_execute_async(*args, **kwargs)
            finally:
                tracking_phase["active"] = prev

        with patch.object(app.runtime, "transaction", side_effect=spy_transaction), patch.object(
            app.generator, "generate", side_effect=wrapped_generate
        ), patch.object(app.tools, "execute_async", side_effect=wrapped_execute_async):
            batch_id = host.receive(self.event(text="帮我看下便签")).unwrap()
            self.advance(app)
            self.assertEqual((await self.done(app, batch_id))["state"], "complete")

        self.assertEqual([e.text for e in self.sent], ["好的，我都记下啦。"])
        self.assertTrue(tx_threads_during_generate, "expected SQLite transactions during reply generation")
        self.assertTrue(
            any(tid != loop_tid for tid in tx_threads_during_generate),
            f"expected reply/gateway transactions off event loop, got {tx_threads_during_generate} (loop={loop_tid})",
        )
        self.assertTrue(tx_threads_during_tool, "expected SQLite transactions during tool_loop.execute_async")
        self.assertTrue(
            all(tid != loop_tid for tid in tx_threads_during_tool),
            f"expected ALL tool_loop transactions off event loop, got {tx_threads_during_tool} (loop={loop_tid})",
        )

    async def test_streaming_reply_append_and_finish_transactions_run_off_event_loop(self):
        loop_tid = threading.get_ident()
        stream_tx_threads: list[int] = []

        async def streaming_model(envelope):
            if envelope.on_reply_prefix is not None:
                await envelope.on_reply_prefix(ModelDraft("第一句说完啦。\n第二句也来啦。", ()))
            return answered("第一句说完啦。\n第二句也来啦。")

        self.model_behavior = streaming_model
        self.providers = (
            LocalProvider(
                ProviderBinding("model.text", "primary", "1", "model-1"),
                ("text", "tools"),
                100,
                lambda envelope: Amount(100, 100),
                self.generate,
                default_streaming=True,
            ),
        )
        host = await self.start(
            self.host(
                segmentation=SegmentationPolicy(
                    enabled=True,
                    streaming_mode="incremental",
                    min_segment_chars=2,
                    max_segments=4,
                    threshold=500,
                )
            )
        )
        app = host.application

        from companion_v2.conversation.streaming_reply import StreamingReply

        orig_append_sync = StreamingReply._append_part_sync
        orig_mark_sync = StreamingReply._mark_stream_state_sync

        def spy_append(self_sr, *args, **kwargs):
            stream_tx_threads.append(threading.get_ident())
            return orig_append_sync(self_sr, *args, **kwargs)

        def spy_mark(self_sr, *args, **kwargs):
            stream_tx_threads.append(threading.get_ident())
            return orig_mark_sync(self_sr, *args, **kwargs)

        with patch.object(StreamingReply, "_append_part_sync", spy_append), patch.object(
            StreamingReply, "_mark_stream_state_sync", spy_mark
        ):
            batch_id = host.receive(self.event(text="分段回我一下")).unwrap()
            self.advance(app)
            self.assertEqual((await self.done(app, batch_id))["state"], "complete")

        self.assertGreaterEqual(len(stream_tx_threads), 2)
        self.assertTrue(
            all(tid != loop_tid for tid in stream_tx_threads),
            f"expected all StreamingReply DB commits off event loop, got {stream_tx_threads} (loop={loop_tid})",
        )

    async def test_prepare_turn_and_streaming_validate_allow_write_transaction_in_messages_request(self):
        async def streaming_model(envelope):
            if envelope.on_reply_prefix is not None:
                await envelope.on_reply_prefix(ModelDraft("第一句先到啦。\n第二句紧跟上来。", ()))
            return answered("第一句先到啦。\n第二句紧跟上来。")

        self.model_behavior = streaming_model
        self.providers = (
            LocalProvider(
                ProviderBinding("model.text", "primary", "1", "model-1"),
                ("text", "tools"),
                100,
                lambda envelope: Amount(100, 100),
                self.generate,
                default_streaming=True,
            ),
        )
        host = await self.start(
            self.host(
                segmentation=SegmentationPolicy(
                    enabled=True,
                    streaming_mode="incremental",
                    min_segment_chars=2,
                    max_segments=4,
                    threshold=500,
                )
            )
        )
        app = host.application
        orig_request = app.messages.request
        request_write_count = 0

        def request_with_write_tx(*args, **kwargs):
            nonlocal request_write_count
            result = orig_request(*args, **kwargs)
            # Mirrors ``_record_open_items_exposure`` opening a write transaction
            # after ``messages.request`` finishes its internal read_snapshot.
            with app.runtime.transaction() as conn:
                request_write_count += 1
                conn.execute(
                    "INSERT OR REPLACE INTO runtime_metadata VALUES (?, ?)",
                    ("pc24.messages_request.write_check", str(request_write_count)),
                )
            return result

        with patch.object(app.messages, "request", side_effect=request_with_write_tx):
            batch_id = host.receive(self.event(text="测试流式与准备阶段不嵌套只读快照")).unwrap()
            self.advance(app)
            self.assertEqual((await self.done(app, batch_id))["state"], "complete")

        self.assertGreaterEqual(request_write_count, 3)
        row = app.runtime.read_one(
            "SELECT value FROM runtime_metadata WHERE key = ?",
            ("pc24.messages_request.write_check",),
        )
        self.assertIsNotNone(row)
        self.assertEqual(int(row["value"]), request_write_count)


class Pc24ProactiveOffloadTests(ContactFixture, unittest.IsolatedAsyncioTestCase):
    async def test_cancelling_admission_retires_the_task_after_the_worker_finishes(self):
        app = await self.enabled()
        opportunity = self.opportunity("cancel-contact-admission")
        context = self.contact_context()
        task_id = app.proactive.task_id(context, opportunity)
        entered, submitted = asyncio.Event(), asyncio.Event()
        release = threading.Event()
        loop = asyncio.get_running_loop()
        original_capture = app.proactive._capture_expression
        original_submit = app.tasks.submit

        def capture(*args):
            loop.call_soon_threadsafe(entered.set)
            assert release.wait(5)
            return original_capture(*args)

        def submit(spec):
            try:
                return original_submit(spec)
            finally:
                if spec.task_id == task_id:
                    loop.call_soon_threadsafe(submitted.set)

        with (patch.object(app.proactive, "_capture_expression", side_effect=capture),
              patch.object(app.tasks, "submit", side_effect=submit)):
            invocation = asyncio.create_task(self.contact(app, opportunity))
            try:
                await asyncio.wait_for(entered.wait(), timeout=5)
                invocation.cancel()
                await asyncio.sleep(0)
            finally:
                release.set()
            with self.assertRaises(asyncio.CancelledError):
                await invocation
            await asyncio.wait_for(submitted.wait(), timeout=5)
            await self.until(lambda: app.tasks.read(context, task_id).is_success)

        self.assertEqual(app.tasks.read(context, task_id).unwrap().state, "cancelled")
        self.assertNotIn(task_id, app.proactive._pending)
        self.assertEqual(self.called, [])

    async def test_proactive_contact_admission_and_commit_transactions_run_off_event_loop(self):
        loop_tid = threading.get_ident()
        proactive_tx_threads: list[int] = []
        app = await self.enabled()

        async def send_body(_envelope):
            return answered('{"decision":"send","text":"记得多喝温水哦。","decision_confidence":0.95}')

        self.model_behavior = send_body
        orig_tx = app.runtime.transaction
        active = {"on": False}

        def spy_tx(*args, **kwargs):
            if active["on"]:
                proactive_tx_threads.append(threading.get_ident())
            return orig_tx(*args, **kwargs)

        with patch.object(app.runtime, "transaction", side_effect=spy_tx):
            active["on"] = True
            try:
                task = (await self.contact(app, self.opportunity("pc24-offload-check"))).unwrap().task
            finally:
                active["on"] = False

        self.assertIsNotNone(task)
        self.assertTrue(proactive_tx_threads, "expected SQLite transactions during proactive.contact()")
        self.assertTrue(
            any(tid != loop_tid for tid in proactive_tx_threads),
            f"expected proactive admission/commit transactions off event loop, got {proactive_tx_threads} (loop={loop_tid})",
        )


if __name__ == "__main__":
    unittest.main()
