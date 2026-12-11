"""Regression suite: group_admission SHA-256 hoist, style_evidence async offload,
SemanticStore persistent WAL read connection & PRAGMA data_version cache,
event_loop_watchdog innermost stdlib/C frame fallback, and piggybacked Laya elapsed_ms propagation.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from astrbot_host.core_reply_decision import prepare_core_reply_decision
from astrbot_host.event_loop_watchdog import extract_blocker_stack
from astrbot_host.turn_intent_router import prepare_turn_intent_bundle
from companion_v2.conversation import group_admission as group_admission_mod
from companion_v2.conversation.group_admission import GroupReplyAdmission
from companion_v2.execution.models import digest as real_digest, stamp
from companion_v2.expression.style_evidence import (
    ExpressionSampleCatalog,
    INPUT_SAMPLE_SOURCE,
    StyleSample,
)
from companion_v2.storage import semantic as semantic_mod
from companion_v2.storage.semantic import SemanticStore


def _fake_frame(filename: str, lineno: int, func_name: str, back=None):
    return NS(
        f_code=NS(co_filename=filename, co_name=func_name),
        f_lineno=lineno,
        f_back=back,
    )


class GroupAdmissionDigestHoistTests(unittest.TestCase):
    def test_current_core_turns_computes_instruction_digest_once_across_n_turns(self):
        store = GroupReplyAdmission.__new__(GroupReplyAdmission)
        store.runtime = object()
        scope_key = "scope-k"
        instruction = "很长的角色指令内容" * 50
        expected = real_digest(instruction)
        now = datetime(2026, 12, 11, 12, 0, 0, tzinfo=timezone.utc)
        turns = [
            {
                "scope_key": scope_key,
                "instruction_digest": expected if idx % 2 == 0 else "other",
                "admitted_at": stamp(now),
                "event_id": f"e-{idx}",
            }
            for idx in range(50)
        ]
        store._core_turns = lambda _ctx: turns
        ctx = NS(scope=NS(key=scope_key))

        digest_calls = 0

        def _counting_digest(value):
            nonlocal digest_calls
            digest_calls += 1
            return real_digest(value)

        with patch.object(group_admission_mod, "boundary", return_value=None), patch.object(
            group_admission_mod, "digest", side_effect=_counting_digest
        ):
            matched = store._current_core_turns(ctx, instruction, now)

        self.assertEqual(len(matched), 25)
        self.assertEqual(digest_calls, 1, "digest(instruction) must be hoisted out of the loop (O(1))")


class StyleEvidenceAsyncAndShortCircuitTests(unittest.IsolatedAsyncioTestCase):
    async def test_async_helpers_offload_to_worker_thread_and_legacy_short_circuits_input_scan(self):
        main_tid = threading.get_ident()
        observed_tids: list[int] = []
        input_rows_called = False

        catalog = ExpressionSampleCatalog.__new__(ExpressionSampleCatalog)
        catalog.runtime = NS(read_snapshot=lambda: _NullCtx())
        catalog.messages = NS()
        catalog._authorize = lambda _ctx, _at: "private"
        catalog._authorize_durable_source = lambda *_a, **_kw: None
        catalog._owner = lambda: catalog.messages

        def _fake_input_rows(*_args, **_kwargs):
            nonlocal input_rows_called
            input_rows_called = True
            return ()

        catalog._input_rows = _fake_input_rows

        def _fake_legacy_samples(*_args, **_kwargs):
            observed_tids.append(threading.get_ident())
            return (StyleSample(handle="h-1", text="样本一"),)

        now = datetime(2026, 12, 11, 12, 0, 0, tzinfo=timezone.utc)
        with patch("companion_v2.expression.legacy_import.samples", side_effect=_fake_legacy_samples):
            result = await catalog.describe_handles_async(
                ["h-1"],
                now,
                now,
                NS(),
                now,
                source_kind=INPUT_SAMPLE_SOURCE,
                durable=True,
            )

        self.assertEqual(result, ["样本一"])
        self.assertFalse(input_rows_called, "should skip _input_rows when legacy samples satisfy all handles")
        self.assertEqual(len(observed_tids), 1)
        self.assertNotEqual(observed_tids[0], main_tid, "describe_handles_async must run on a worker thread")


class _NullCtx:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class SemanticStorePersistentReaderAndCacheTests(unittest.TestCase):
    def test_persistent_reader_reuses_one_connection_caches_by_data_version_and_closes_cleanly(self):
        with TemporaryDirectory(prefix="semantic-persistent-") as tmp:
            store = SemanticStore(Path(tmp), persistent_reader=True)
            try:
                connect_count = 0
                pragma_count = 0
                real_connect = sqlite3.connect
                real_pragmas = semantic_mod.apply_sidecar_pragmas

                def _counting_connect(*args, **kwargs):
                    nonlocal connect_count
                    connect_count += 1
                    return real_connect(*args, **kwargs)

                def _counting_pragmas(*args, **kwargs):
                    nonlocal pragma_count
                    pragma_count += 1
                    return real_pragmas(*args, **kwargs)

                with patch.object(semantic_mod.sqlite3, "connect", side_effect=_counting_connect), patch.object(
                    semantic_mod, "apply_sidecar_pragmas", side_effect=_counting_pragmas
                ):
                    first = store.settings()
                    self.assertEqual(first["timeout_seconds"], 8)
                    # Mutating returned dict must never poison cache
                    first["timeout_seconds"] = 999
                    for _ in range(19):
                        snap = store.settings()
                        self.assertEqual(snap["timeout_seconds"], 8)
                    self.assertEqual(connect_count, 1, "persistent reader should open only 1 read connection")
                    self.assertEqual(pragma_count, 1, "apply_sidecar_pragmas should run only once per read connection")

                # Local write invalidates cache immediately
                updated = store.configure({"timeout_seconds": 12}, first["revision"])
                self.assertEqual(updated["timeout_seconds"], 12)
                self.assertEqual(store.settings()["timeout_seconds"], 12)

                # External connection write invalidates cache via PRAGMA data_version
                ext = sqlite3.connect(store.path)
                try:
                    ext.execute(
                        "UPDATE settings SET revision=revision+1, payload=? WHERE id=1",
                        ('{"timeout_seconds": 19}',),
                    )
                    ext.commit()
                finally:
                    ext.close()
                self.assertEqual(store.settings()["timeout_seconds"], 19)
            finally:
                store.close()
        # TemporaryDirectory exit succeeds on Windows with zero WinError 32!

    def test_standalone_non_persistent_store_works_in_tempdir_without_explicit_close(self):
        with TemporaryDirectory(prefix="semantic-standalone-") as tmp:
            store = SemanticStore(Path(tmp))
            s1 = store.settings()
            s2 = store.settings()
            self.assertEqual(s1, s2)
            store.configure({"timeout_seconds": 15}, s1["revision"])
            self.assertEqual(store.settings()["timeout_seconds"], 15)


class WatchdogInnermostFrameTests(unittest.TestCase):
    def test_prepends_innermost_stdlib_frame_when_app_frames_are_launcher_only(self):
        f_launch = _fake_frame("/opt/astrbot/backend/launch_backend.py", 343, "main", back=None)
        f_main = _fake_frame("/opt/astrbot/backend/app/main.py", 176, "<module>", back=f_launch)
        f_loop = _fake_frame("/opt/python/lib/asyncio/base_events.py", 1900, "_run_once", back=f_main)
        f_select = _fake_frame("/opt/python/lib/asyncio/windows_events.py", 444, "select", back=f_loop)

        stack = extract_blocker_stack(f_select, max_frames=4)
        self.assertEqual(stack[0], "asyncio/windows_events.py:444(select)")
        self.assertEqual(stack[1], "app/main.py:176(<module>)")
        self.assertEqual(stack[2], "backend/launch_backend.py:343(main)")

    def test_normal_app_frames_keep_existing_stdlib_filtering(self):
        f_main = _fake_frame("/opt/astrbot/backend/app/main.py", 176, "<module>", back=None)
        f_app = _fake_frame(
            "/opt/astrbot/plugins/private_companion/companion_v2/conversation/group_admission.py",
            419,
            "_current_core_turns",
            back=f_main,
        )
        f_stdlib = _fake_frame("/opt/python/lib/asyncio/tasks.py", 120, "__step", back=f_app)

        stack = extract_blocker_stack(f_stdlib, max_frames=4)
        self.assertEqual(stack[0], "conversation/group_admission.py:419(_current_core_turns)")
        self.assertNotIn("asyncio/tasks.py:120(__step)", stack)


class PiggybackedLayaElapsedPropagationTests(unittest.IsolatedAsyncioTestCase):
    async def test_piggybacked_timeout_propagates_real_elapsed_ms_instead_of_zero(self):
        class _SlowTimeoutService:
            def __init__(self):
                self._values = {
                    "enabled": True,
                    "mode": "custom",
                    "decision_fields": {"action": True},
                }
                self.store = NS(raw=lambda: dict(self._values))

            async def classify_questions(self, _state, _questions, *, timeout_seconds=None):
                await asyncio.sleep(0.08)
                return {"status": "ok", "answers": {}}

        prepared = {
            "event_ref": "laya-elapsed-ref",
            "turn_id": "core-reply:laya-elapsed",
            "channel": "group",
            "text": "大家晚安呀",
            "native_input": NS(
                text="大家晚安呀",
                at=datetime(2026, 12, 11, 12, 0, 0, tzinfo=timezone.utc),
            ),
            "group_admission": {"mentioned": False},
            "group_trigger": {"mentioned": False},
        }
        event = NS(
            unified_msg_origin="onebot_qq:GroupMessage:55501",
            message_str="大家晚安呀",
            get_extra=lambda _k, default=None: default,
            set_extra=lambda _k, _v: None,
        )
        bundle = await prepare_turn_intent_bundle(
            event=event,
            prepared=prepared,
            scope_kind="group",
            user_text="大家晚安呀",
            service=_SlowTimeoutService(),
            enabled=True,
            include_group_decision=True,
            timeout_seconds=0.05,
        )
        self.assertIsNone(bundle)
        self.assertEqual(prepared.get("_laya_bundle_outcome"), "bundle_failed")
        self.assertEqual(prepared.get("_laya_bundle_reason"), "laya_inference_timeout")
        self.assertGreaterEqual(prepared.get("_laya_bundle_elapsed_ms", 0), 35)

        decision = await prepare_core_reply_decision(event, prepared, application=None)
        self.assertEqual(decision["status"], "failed")
        self.assertEqual(decision["reason"], "laya_inference_timeout")
        self.assertGreaterEqual(
            decision["elapsed_ms"],
            35,
            "core_reply_decision must log real piggybacked timeout elapsed_ms instead of 0",
        )


if __name__ == "__main__":
    unittest.main()
