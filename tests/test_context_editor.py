"""Tests for visual context editor API, mandatory optimistic lock, multimodal safety & 30-snapshot ring."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch


class _FakeQuery(dict):
    def get(self, key, default=None):
        return super().get(key, default)


class _FakeConversation:
    def __init__(self, umo: str, cid: str, messages: list[dict], *, title: str = "测试会话"):
        self.user_id = umo
        self.cid = cid
        self.title = title
        self.persona_id = "default"
        self.history = json.dumps(messages, ensure_ascii=False)
        self.updated_at = "2026-12-06T10:00:00+00:00"


class _FakeSessionLockManager:
    def __init__(self):
        self.acquired: list[str] = []

    @asynccontextmanager
    async def acquire_lock(self, umo: str):
        self.acquired.append(umo)
        yield


class _FakeConversationManager:
    def __init__(self):
        self.session_conversations: dict[str, str] = {}
        self.store: dict[tuple[str, str], _FakeConversation] = {}
        self.session_lock_manager = _FakeSessionLockManager()
        self.last_update_history_type: type | None = None

    def seed(self, umo: str, cid: str, messages: list[dict], *, title: str = "测试会话"):
        self.session_conversations[umo] = cid
        self.store[(umo, cid)] = _FakeConversation(umo, cid, messages, title=title)

    async def get_conversations(self, umo: str | None = None):
        if umo is None:
            return list(self.store.values())
        return [conv for (u, _), conv in self.store.items() if u == umo]

    async def inventory(self, *, settings=None):
        return [{"native": True, "managed": True, "unified_msg_origin": umo}
                for umo in self.session_conversations]

    async def get_curr_conversation_id(self, umo: str):
        return self.session_conversations.get(umo)

    async def get_conversation(self, umo: str, cid: str, create_if_not_exists: bool = False):
        return self.store.get((umo, cid))

    async def update_conversation(self, umo: str, cid: str, history=None, **kwargs):
        self.last_update_history_type = type(history)
        conv = self.store[(umo, cid)]
        conv.history = json.dumps(history, ensure_ascii=False) if isinstance(history, list) else history


def _install_fake_astrbot_request(query: dict | None = None, body: dict | None = None, username: str = "admin"):
    import sys
    import types

    req_obj = SimpleNamespace(
        query=_FakeQuery(query or {}),
        username=username,
        headers={},
        body_called=False,
    )

    async def _body():
        req_obj.body_called = True
        return json.dumps(body or {}, ensure_ascii=False).encode("utf-8")

    req_obj.body = _body
    astrbot_mod = sys.modules.setdefault("astrbot", types.ModuleType("astrbot"))
    api_mod = sys.modules.setdefault("astrbot.api", types.ModuleType("astrbot.api"))
    web_mod = types.ModuleType("astrbot.api.web")
    web_mod.request = req_obj
    astrbot_mod.api = api_mod
    api_mod.web = web_mod
    sys.modules["astrbot.api.web"] = web_mod
    return req_obj


class ContextEditorTests(unittest.TestCase):
    def test_edit_insert_delete_rollback_30_snapshot_cap_and_mandatory_hash(self):
        from astrbot_host import context_editor_api as cea

        with tempfile.TemporaryDirectory() as tmpdir:
            conv_mgr = _FakeConversationManager()
            umo = "onebot:FriendMessage:10001"
            cid = "conv-1"
            initial = [
                {"role": "user", "content": "你好呀"},
                {"role": "assistant", "content": "早上好，今天想做什么？"},
                {"role": "user", "content": "想听点轻音乐"},
            ]
            conv_mgr.seed(umo, cid, initial)
            clock = [datetime(2026, 12, 6, 10, 0, 0, tzinfo=timezone.utc)]

            def _tick():
                clock[0] += timedelta(seconds=1)
                return clock[0]

            controller = SimpleNamespace(
                context=SimpleNamespace(conversation_manager=conv_mgr),
                session_topology=conv_mgr,
                data_root=Path(tmpdir),
                now=_tick,
                _terminated=False,
            )
            api = cea.ContextEditorWebAPI(controller)

            try:
                with patch.object(cea, "require_controller_management_operator", return_value="admin"), \
                     patch.object(cea, "current_request_username", return_value="admin"):

                    # 1. List conversations + inspect history
                    cea.request = _install_fake_astrbot_request(query={})
                    convs = asyncio.run(api.conversations())
                    self.assertEqual(convs["status"], "ok")
                    self.assertEqual(convs["data"]["conversations"][0]["message_count"], 3)

                    cea.request = _install_fake_astrbot_request(query={"umo": umo, "cid": cid})
                    hist = asyncio.run(api.history())
                    self.assertEqual(hist["status"], "ok")
                    h0 = hist["data"]["history_hash"]
                    self.assertEqual(len(h0), 64)

                    # 2. Missing expected_hash MUST be rejected on edit/insert/delete/rollback!
                    for endpoint, payload in (
                        (api.edit_message, {"umo": umo, "cid": cid, "index": 0, "role": "user", "content": "改"}),
                        (api.insert_message, {"umo": umo, "cid": cid, "role": "user", "content": "插"}),
                        (api.delete_messages, {"umo": umo, "cid": cid, "indices": [0]}),
                        (api.rollback, {"umo": umo, "cid": cid, "snapshot_id": "any"}),
                    ):
                        cea.request = _install_fake_astrbot_request(body=payload)
                        res = asyncio.run(endpoint())
                        self.assertEqual(res["status"], "error")
                        self.assertEqual(res["data"]["code"], "context_editor_conflict")

                    # 3. Valid edit succeeds, saves snapshot, passes list[dict] to update_conversation
                    cea.request = _install_fake_astrbot_request(body={
                        "umo": umo, "cid": cid, "index": 1,
                        "role": "assistant", "content": "早上好！刚泡好咖啡。",
                        "expected_hash": h0,
                    })
                    edited = asyncio.run(api.edit_message())
                    self.assertEqual(edited["status"], "ok")
                    self.assertEqual(conv_mgr.last_update_history_type, list)
                    self.assertIn(umo, conv_mgr.session_lock_manager.acquired)
                    snap_before_edit = edited["data"]["saved_snapshot"]["snapshot_id"]
                    h1 = edited["data"]["history_hash"]

                    # 4. Stale expected_hash rejected on rollback!
                    cea.request = _install_fake_astrbot_request(body={
                        "umo": umo, "cid": cid, "snapshot_id": snap_before_edit, "expected_hash": h0,
                    })
                    stale_rb = asyncio.run(api.rollback())
                    self.assertEqual(stale_rb["status"], "error")
                    self.assertEqual(stale_rb["data"]["code"], "context_editor_conflict")

                    # 5. Valid rollback with current expected_hash restores original & creates pre_rollback backup
                    cea.request = _install_fake_astrbot_request(body={
                        "umo": umo, "cid": cid, "snapshot_id": snap_before_edit, "expected_hash": h1,
                    })
                    rb = asyncio.run(api.rollback())
                    self.assertEqual(rb["status"], "ok")
                    self.assertEqual(rb["data"]["pre_rollback_snapshot"]["action"], "pre_rollback")
                    restored = json.loads(conv_mgr.store[(umo, cid)].history)
                    self.assertEqual(restored[1]["content"], "早上好，今天想做什么？")

                    # 6. Insert + Delete + 35 edits -> strictly bounded to 30 snapshots
                    cur_hash = rb["data"]["history_hash"]
                    for step in range(35):
                        cea.request = _install_fake_astrbot_request(body={
                            "umo": umo, "cid": cid, "index": 0, "role": "user",
                            "content": f"版本 {step}", "expected_hash": cur_hash,
                        })
                        r = asyncio.run(api.edit_message())
                        self.assertEqual(r["status"], "ok")
                        cur_hash = r["data"]["history_hash"]

                    cea.request = _install_fake_astrbot_request(query={"umo": umo, "cid": cid})
                    snaps = asyncio.run(api.snapshots())
                    self.assertEqual(snaps["status"], "ok")
                    self.assertEqual(len(snaps["data"]["snapshots"]), 30)
            finally:
                store = getattr(controller, "_context_snapshot_store", None)
                if store is not None:
                    store.close()

    def test_multimodal_validation_and_media_block_preservation(self):
        from astrbot_host import context_editor_api as cea

        with tempfile.TemporaryDirectory() as tmpdir:
            conv_mgr = _FakeConversationManager()
            umo = "onebot:FriendMessage:20002"
            cid = "conv-mm"
            mm_msg = {
                "role": "user",
                "content": [
                    {"type": "text", "text": "看看我拍的猫"},
                    {"type": "image_url", "image_url": {"url": "https://example.invalid/cat.jpg"}},
                ],
            }
            conv_mgr.seed(umo, cid, [mm_msg])
            controller = SimpleNamespace(
                context=SimpleNamespace(conversation_manager=conv_mgr),
                session_topology=conv_mgr,
                data_root=Path(tmpdir),
                now=lambda: datetime(2026, 12, 6, 10, 0, tzinfo=timezone.utc),
                _terminated=False,
            )
            api = cea.ContextEditorWebAPI(controller)
            try:
                with patch.object(cea, "require_controller_management_operator", return_value="admin"), \
                     patch.object(cea, "current_request_username", return_value="admin"):
                    cea.request = _install_fake_astrbot_request(query={"umo": umo, "cid": cid})
                    hist = asyncio.run(api.history())
                    msg_view = hist["data"]["messages"][0]
                    self.assertTrue(msg_view["raw_content_is_list"])
                    self.assertEqual(msg_view["editable_text"], "看看我拍的猫")
                    self.assertEqual(msg_view["media_part_types"], ["image_url"])
                    h0 = hist["data"]["history_hash"]

                    # Editing text with preserve_multimodal=True preserves the image_url block verbatim!
                    cea.request = _install_fake_astrbot_request(body={
                        "umo": umo, "cid": cid, "index": 0,
                        "role": "user", "content": "看看我拍的橘猫",
                        "preserve_multimodal": True,
                        "expected_hash": h0,
                    })
                    edited = asyncio.run(api.edit_message())
                    self.assertEqual(edited["status"], "ok")
                    saved = json.loads(conv_mgr.store[(umo, cid)].history)
                    self.assertIsInstance(saved[0]["content"], list)
                    self.assertEqual(saved[0]["content"][0], {"type": "text", "text": "看看我拍的橘猫"})
                    self.assertEqual(saved[0]["content"][1], {"type": "image_url", "image_url": {"url": "https://example.invalid/cat.jpg"}})
                    h1 = edited["data"]["history_hash"]

                    # Malformed multimodal list payloads MUST be rejected!
                    for bad_content in (
                        ["raw-string-not-dict"],
                        [{"type": "script_injection", "payload": "boom"}],
                        [{"type": "text", "text": 12345}],
                        [{"type": "image_url", "image_url": {"url": ""}}],
                        [{"type": "text", "text": "x"}] * 65,
                        [{"type": "text", "text": "a" * 205_000}],
                    ):
                        cea.request = _install_fake_astrbot_request(body={
                            "umo": umo, "cid": cid, "role": "user",
                            "content": bad_content, "expected_hash": h1,
                        })
                        res = asyncio.run(api.insert_message())
                        self.assertEqual(res["status"], "error")
                        self.assertEqual(res["data"]["code"], "context_editor_invalid_content")
            finally:
                store = getattr(controller, "_context_snapshot_store", None)
                if store is not None:
                    store.close()

    def test_conversation_ownership_is_checked_before_reads_and_writes(self):
        from astrbot_host import context_editor_api as cea

        class HostManager(_FakeConversationManager):
            async def get_conversation(self, umo, cid, create_if_not_exists=False):
                return next((row for (_, key), row in self.store.items() if key == cid), None)

        manager = HostManager()
        managed = "onebot:FriendMessage:10001"
        unmanaged = "onebot:FriendMessage:10002"
        history = [{"role": "user", "content": "保留原文"}]
        manager.seed(managed, "managed", history)
        manager.seed(unmanaged, "other", history)
        manager.session_conversations.pop(unmanaged)
        controller = SimpleNamespace(context=SimpleNamespace(conversation_manager=manager),
                                     session_topology=manager, _terminated=False)
        api = cea.ContextEditorWebAPI(controller)
        with patch.object(cea, "require_controller_management_operator", return_value="admin"), \
                patch.object(cea, "current_request_username", return_value="admin"):
            cea.request = _install_fake_astrbot_request(query={})
            listing = asyncio.run(api.conversations())
            self.assertEqual([row["umo"] for row in listing["data"]["conversations"]], [managed])
            for umo in (managed, unmanaged):
                cea.request = _install_fake_astrbot_request(query={"umo": umo, "cid": "other"})
                result = asyncio.run(api.history())
                self.assertEqual(result["data"]["code"], "conversation_not_found")
                cea.request = _install_fake_astrbot_request(body={
                    "umo": umo, "cid": "other", "index": 0, "content": "更改",
                    "expected_hash": cea.history_hash(history),
                })
                result = asyncio.run(api.edit_message())
                self.assertEqual(result["data"]["code"], "conversation_not_found")
        self.assertIsNone(manager.last_update_history_type)
        self.assertEqual(json.loads(manager.store[(unmanaged, "other")].history), history)

    def test_async_auth_upfront_off_loop_and_snapshot_begin_error_not_masked(self):
        from astrbot_host import context_editor_api as cea
        from companion_v2.execution.models import TaskError

        with tempfile.TemporaryDirectory() as tmpdir:
            auth_threads: list[int] = []
            list_threads: list[int] = []
            loop_threads: list[int] = []

            def _deny_auth(controller, username, *, require_runtime):
                self.assertTrue(require_runtime)
                auth_threads.append(threading.get_ident())
                raise TaskError("dashboard_identity_required", "login required")

            controller = SimpleNamespace(
                context=SimpleNamespace(conversation_manager=_FakeConversationManager()),
                data_root=Path(tmpdir),
                _terminated=False,
            )
            api = cea.ContextEditorWebAPI(controller)

            async def _run_unauth():
                loop_threads.append(threading.get_ident())
                req = _install_fake_astrbot_request(body={"umo": "u", "expected_hash": "a" * 64})
                cea.request = req
                with patch.object(cea, "require_controller_management_operator", side_effect=_deny_auth), \
                     patch.object(cea, "current_request_username", return_value=""):
                    res = await api.edit_message()
                return res, req.body_called

            res, body_called = asyncio.run(_run_unauth())
            self.assertEqual(res["status"], "error")
            self.assertEqual(res["data"]["code"], "dashboard_identity_required")
            self.assertFalse(body_called, "unauthenticated request must not read request body")
            self.assertNotEqual(auth_threads[0], loop_threads[0], "auth must run in asyncio.to_thread")

            # Verify list_host_conversations offloads normalization off event loop
            orig_summarize = cea._summarize_conversations_sync

            def _spy_summarize(entries):
                list_threads.append(threading.get_ident())
                return orig_summarize(entries)

            async def _run_list():
                loop_tid = threading.get_ident()
                with patch.object(cea, "_summarize_conversations_sync", side_effect=_spy_summarize):
                    await cea.list_host_conversations(controller)
                return loop_tid

            loop_tid = asyncio.run(_run_list())
            self.assertNotEqual(list_threads[0], loop_tid)

            # Verify BEGIN IMMEDIATE lock failure is NOT masked by secondary ROLLBACK error
            store = cea.ContextSnapshotStore(Path(tmpdir) / "snap_err.sqlite3")
            try:
                fake_conn = SimpleNamespace(in_transaction=False)

                def _fail_begin(sql, *args):
                    if sql == "BEGIN IMMEDIATE":
                        raise sqlite3.OperationalError("database is locked")
                    if sql == "ROLLBACK":
                        raise sqlite3.OperationalError("cannot rollback - no transaction is active")

                fake_conn.execute = _fail_begin
                with patch.object(store, "_connection", return_value=fake_conn):
                    with self.assertRaises(sqlite3.OperationalError) as ctx_err:
                        store.save_snapshot(
                            umo="u", conversation_id="c", messages=[],
                            created_at="2026-12-06T10:00:00+00:00",
                        )
                self.assertIn("database is locked", str(ctx_err.exception))
            finally:
                store.close()


if __name__ == "__main__":
    unittest.main()
