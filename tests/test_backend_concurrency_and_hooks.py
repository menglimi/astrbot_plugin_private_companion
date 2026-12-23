"""Targeted regression tests for Wave 2 Backend Concurrency, Task Retention & Audit Bugs."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

import tests.astrbot_data_root  # noqa: F401
from astrbot_host import external_ownership
from astrbot_host.harassment import HarassmentGuard
from astrbot_host.native_extensions.reality.mobile_gateway_auth_v2 import (
    MobileGatewayAuthV2Mixin,
    _BoundedRevokedHashSet,
)
from astrbot_host.turn_semantics_bus import TurnSemanticsBus
from companion_v2.conversation.media.fallback import ImageReviewFallback
from companion_v2.identity_policy.models import AuthorizationTier
from companion_v2.relationships import harassment
from companion_v2.storage.runtime import StorageRuntime


ROOT = Path(__file__).resolve().parents[1]


class BackendAuditAndConcurrencyTests(unittest.IsolatedAsyncioTestCase):
    def test_image_review_fallback_description_reads_fallback_document_without_keyerror(self):
        fake_doc = {
            "delivery_id": "del-123",
            "manifest": {"source": {"source_id": "src-1"}},
            "destination": {"key": "private-ctx-1"},
        }
        owner = ImageReviewFallback.__new__(ImageReviewFallback)
        owner.messages = NS(
            image_review=NS(
                fallback_document=lambda part_id: fake_doc if part_id == "part-1" else None,
                substitution=lambda _part_id: {"mode": "withhold_image", "delivery_hash": "h1"},
            )
        )
        desc = owner.description("part-1")
        self.assertEqual(
            desc,
            {
                "delivery_id": "del-123",
                "manifest": fake_doc["manifest"],
                "destination": fake_doc["destination"],
            },
        )
        self.assertIsNone(owner.description("part-missing"))

    def test_harassment_guard_auto_exempts_core_tier_and_is_thread_safe(self):
        with TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp) / "data", installation_id="inst-harass")
            try:
                harassment.save_settings(
                    runtime,
                    {
                        "enabled": True,
                        "dry_run": False,
                        "exempt_admins": True,
                        "exempt_ids": "",
                        "keywords_strong": "违规测试词",
                        "model_tag_enabled": True,
                    },
                )
                now = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc).isoformat()
                with runtime.transaction() as conn:
                    conn.execute(
                        "INSERT INTO subject_access_tiers(subject_kind, subject_id, tier, revision, updated_at) "
                        "VALUES ('human', 'sub-core-owner', 'core', 1, ?)",
                        (now,),
                    )
                    conn.execute(
                        "INSERT INTO identity_bindings(binding_id, installation_id, host_id, platform, "
                        "native_account_id, revision, payload_json) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (
                            "bind-core-1",
                            "inst-harass",
                            "host-1",
                            "qq",
                            "1538054427",
                            1,
                            json.dumps(
                                {
                                    "state": "active",
                                    "subject": {
                                        "installation_id": "inst-harass",
                                        "kind": "human",
                                        "subject_id": "sub-core-owner",
                                    },
                                }
                            ),
                        ),
                    )
                guard = HarassmentGuard()
                # CORE user mapped via identity_bindings -> subject_access_tiers is auto-exempt
                core_res = guard.check(
                    runtime, scope="s1", user_id="1538054427", text="违规测试词", now=1000.0
                )
                self.assertFalse(core_res["blocked"])
                tag_res = guard.record_model_tag(
                    runtime, scope="s1", user_id="1538054427", reason="test", now=1000.0
                )
                self.assertFalse(tag_res["recorded"])

                # Explicit authorization_tier=AuthorizationTier.CORE is also exempt
                explicit_res = guard.check(
                    runtime,
                    scope="s1",
                    user_id="99999",
                    text="违规测试词",
                    now=1000.0,
                    authorization_tier=AuthorizationTier.CORE,
                )
                self.assertFalse(explicit_res["blocked"])

                # Concurrent multi-threaded checks on a non-core user must not raise or corrupt _State
                def worker(idx: int):
                    return guard.check(
                        runtime,
                        scope="s1",
                        user_id="stranger-1",
                        text=f"你好 {idx}",
                        now=1000.0 + idx * 0.01,
                    )

                with ThreadPoolExecutor(max_workers=8) as pool:
                    results = list(pool.map(worker, range(40)))
                self.assertEqual(len(results), 40)
            finally:
                runtime.close()

    def test_main_hooks_have_unique_priorities_and_wakeup_guard_on_media_finalize(self):
        source = (ROOT / "main.py").read_text(encoding="utf-8")
        # Check finalize_companion_core_media_request checks _is_host_wakeup_event
        idx = source.index("async def finalize_companion_core_media_request")
        body = source[idx:idx + 350]
        self.assertIn("if _is_host_wakeup_event(event):", body)

        # Check all negative high-magnitude on_llm_request priorities are unique
        llm_prios = re.findall(r"@filter\.on_llm_request\(priority=(-100000\d)\)", source)
        self.assertEqual(len(llm_prios), len(set(llm_prios)), f"Duplicate on_llm_request priorities: {llm_prios}")
        self.assertGreaterEqual(len(llm_prios), 6)

        # Check all negative high-magnitude on_agent_begin priorities are unique
        begin_prios = re.findall(r"@filter\.on_agent_begin\(priority=(-100000\d)\)", source)
        self.assertEqual(len(begin_prios), len(set(begin_prios)), f"Duplicate on_agent_begin priorities: {begin_prios}")
        self.assertGreaterEqual(len(begin_prios), 3)

    async def test_turn_semantics_bus_and_external_ownership_retain_background_tasks(self):
        bus = TurnSemanticsBus(host_context=None, install=False)
        started = asyncio.Event()
        release = asyncio.Event()

        async def slow_subscriber(_payload):
            started.set()
            await release.wait()

        bus.subscribe(slow_subscriber, subscriber_id="sub-1")
        bus.publish("turn-1", {"turn_tone": "warm"})
        await asyncio.wait_for(started.wait(), 1.0)
        self.assertEqual(len(bus._background_tasks), 1)
        release.set()
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        self.assertEqual(len(bus._background_tasks), 0)
        bus.close()

        # external_ownership retains and reaps async room_hint tasks
        hint_started = asyncio.Event()
        hint_release = asyncio.Event()

        async def world_target(_payload):
            hint_started.set()
            await hint_release.wait()

        reg = external_ownership.registry_for("inst-wave2-task-test")
        with patch.object(reg, "world_hint_targets", return_value=[("map", world_target)]):
            count = external_ownership.dispatch_room_hint(
                "inst-wave2-task-test", NS(), {"room": "study"}
            )
            self.assertEqual(count, 1)
            await asyncio.wait_for(hint_started.wait(), 1.0)
            self.assertGreaterEqual(len(external_ownership._BACKGROUND_TASKS), 1)
            hint_release.set()
            await asyncio.sleep(0)
            await asyncio.sleep(0)
            self.assertEqual(len(external_ownership._BACKGROUND_TASKS), 0)

    async def test_bounded_revoked_refresh_hashes_and_async_revoke_persistence(self):
        bounded = _BoundedRevokedHashSet(maxlen=20, ttl_seconds=60.0)
        for idx in range(30):
            bounded.add(f"hash-{idx}")
        self.assertEqual(len(bounded), 20)
        self.assertNotIn("hash-0", bounded)
        self.assertIn("hash-29", bounded)

        # Verify async revoke offloads persistence via asyncio.to_thread
        class DummyGateway(MobileGatewayAuthV2Mixin):
            def __init__(self):
                import threading
                self._mobile_state_lock = threading.Lock()
                self._mobile_sessions = {"tok1": {"user_id": "u1", "device_id": "dev-1"}}
                self._mobile_refresh_tokens = {"rt1": {"user_id": "u1", "device_id": "dev-1"}}
                self._mobile_revoked_refresh_hashes = _BoundedRevokedHashSet()
                self._mobile_background_tasks = set()
                self._mobile_event_ws_clients = {}
                self._mobile_event_ws_meta = {}
                self._mobile_snapshot_owner = NS(session_changed=lambda _uid: None)
                self.saved_called = False

            def _mobile_save_persisted_state(self, *, explicit_empty=False):
                self.saved_called = True
                return True

        gw = DummyGateway()
        res = await gw._mobile_revoke_device_for_user_async("u1", "dev-1")
        self.assertTrue(res["found"])
        self.assertTrue(res["persisted"])
        self.assertTrue(gw.saved_called)
        self.assertIn("rt1", gw._mobile_revoked_refresh_hashes)


if __name__ == "__main__":
    unittest.main()
