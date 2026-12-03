"""Isolated DSH transport/progress tests; never import the plugin or user stores.

Run: python -X utf8 -m unittest discover -s tests -p test_dsh_bridge_progress.py -v
"""
from __future__ import annotations

import asyncio
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch


ROOT = Path(__file__).resolve().parents[1]


def load_source(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


bridge = load_source("isolated_dsh_bridge", "astrbot_host/dsh/bridge.py")
progress = load_source("isolated_dsh_progress", "astrbot_host/dsh/progress.py")


def item(seq, *, type="message", role="assistant", status="done", kind="markdown", text="reply", **content):
    return {"type": type, "role": role, "status": status,
            "source": {"lastSeq": seq, "time": f"time-{seq}"},
            "content": {"kind": kind, "text": text, **content}}


class ProgressSelectionTests(unittest.TestCase):
    def select(self, items, **snapshot):
        return progress.select_progress({"externalSessionId": "synthetic-session", "items": items, **snapshot},
                                        {"status": "running"})

    def test_latest_two_completed_visible_replies_after_filtering(self):
        items = [item(1, text="old"), item(5, text="recent"), item(9, text="latest"),
                 item(10, status="running", text="unfinished"),
                 item(11, type="reasoning", text="private thoughts"),
                 item(12, type="tool", text="tool output", name="read", args={"private": "args"}),
                 item(13, kind="image", text="image placeholder"),
                 item(14, kind="markdown", dshAttachment={"id": "attachment"}),
                 item(15, role="user", text="user text"), item(16, role="system"),
                 item(17, kind="reasoning"), item(18, text="  \n "), item(19, status="failed")]
        result = self.select(list(reversed(items)))
        self.assertEqual([r["text"] for r in result["replies"]], ["recent", "latest"])
        self.assertEqual([r["sequence"] for r in result["replies"]], [5, 9])
        self.assertEqual(result["replies"][1]["time"], "time-9")
        self.assertNotIn("private thoughts", json.dumps(result))
        self.assertNotIn("tool output", json.dumps(result))
        self.assertNotIn("private", json.dumps(result))

    def test_text_and_markdown_are_visible_but_other_content_is_not(self):
        result = self.select([item(1, kind="text", text="plain"), item(2, text="markdown"),
                              item(3, kind="json"), item(4, kind="tool")])
        self.assertEqual([r["text"] for r in result["replies"]], ["plain", "markdown"])

    def test_ten_most_recent_statuses_sorted_by_source_sequence(self):
        items = [item(n, type="tool", name=f"tool-{n}", isError=n == 13,
                      args={"token": "do-not-copy"}, result="do-not-copy") for n in range(1, 14)]
        items += [item(14, type="turn.start", status="running"),
                  item(15, type="turn.end", reason={"kind": "error", "detail": "do-not-copy"})]
        result = self.select(list(reversed(items)))
        self.assertEqual([s["sequence"] for s in result["statuses"]], list(range(6, 16)))
        self.assertEqual(result["statuses"][-1]["reason"], "error")
        self.assertTrue(result["statuses"][-3]["is_error"])
        self.assertEqual(result["statuses"][-2]["kind"], "turn.start")
        self.assertNotIn("do-not-copy", json.dumps(result))
        self.assertEqual(set(result["statuses"][0]), {"sequence", "time", "kind", "status", "tool", "is_error"})

    def test_seq_fallback_and_order_seq_tie_breaker(self):
        first, second = item(1, text="first"), item(1, text="second")
        first["source"] = {"seq": 7}
        second["source"] = {"seq": 7}
        first["orderSeq"], second["orderSeq"] = 1, 2
        result = self.select([second, first])
        self.assertEqual([r["text"] for r in result["replies"]], ["first", "second"])
        self.assertEqual([r["sequence"] for r in result["replies"]], [7, 7])

    def test_empty_history_is_explicitly_partial_and_does_not_invent_evidence(self):
        result = progress.select_progress({}, {})
        self.assertEqual(result["replies"], [])
        self.assertEqual(result["statuses"], [])
        self.assertEqual(result["requested"], {"replies": 2, "statuses": 10})
        self.assertFalse(result["history_complete"])
        self.assertEqual(result["current_status"], "unknown")
        self.assertIsNone(result["session_id"])
        self.assertIn("不能据此保证任务已完成", result["interpretation"])

    def test_history_coverage_requires_explicit_true_and_respects_primary_flag(self):
        for values, expected in [({"complete": True}, True), ({"snapshotComplete": True}, True),
                                 ({"snapshotComplete": False, "complete": True}, False),
                                 ({"complete": 1}, False), ({"complete": "true"}, False)]:
            with self.subTest(values=values):
                self.assertIs(self.select([], **values)["history_complete"], expected)

    def test_reply_status_and_notice_truncation_preserve_visible_markers(self):
        result = progress.select_progress({"items": [item(1, text="x" * 6001),
            item(2, type="turn.end", reason={"kind": "y" * 501})]}, {},
            [{"status": "open", "responseRequired": True, "title": "z" * 201}])
        for text, prefix in [(result["replies"][0]["text"], "x" * 1000),
                             (result["statuses"][0]["reason"], "y" * 120),
                             (result["pending"][0]["title"], "z" * 200)]:
            self.assertEqual(text, prefix + "\n[内容已截断]")
        self.assertEqual(progress.safe_text("x" * 6000, 6000), "x" * 6000)

    def test_secrets_are_redacted_before_returning_evidence(self):
        result = self.select([item(1, text="Bearer abc123 api_key=secret-value password=hunter")])
        text = result["replies"][0]["text"]
        self.assertEqual(text.count("[REDACTED]"), 3)
        for secret in ("abc123", "secret-value", "hunter"):
            self.assertNotIn(secret, text)

    def test_only_open_response_required_notices_with_bounded_projection(self):
        notices = [{"status": "open", "responseRequired": True, "noticeId": str(n),
                    "interactionType": "approval", "title": "approve", "secret": "not-copied"}
                   for n in range(12)]
        notices += [{"status": "closed", "responseRequired": True},
                    {"status": "open", "responseRequired": False}]
        result = progress.select_progress({}, {}, notices)
        self.assertEqual(len(result["pending"]), 10)
        self.assertEqual(result["pending"][-1]["notice_id"], "9")
        self.assertEqual(set(result["pending"][0]), {"notice_id", "type", "title"})


class ReadProgressTests(unittest.IsolatedAsyncioTestCase):
    session = {"sessionId": "test:session", "externalSessionId": "session", "title": "not-an-rpc-param"}

    def client(self, snapshots):
        client = AsyncMock()
        client.snapshot.side_effect = snapshots
        client.request.side_effect = [{"status": "running"}, {"notices": []}]
        return client

    async def test_increases_tail_once_and_uses_only_read_only_rpcs(self):
        complete = {"items": [item(1), item(2)] + [item(n, type="tool") for n in range(3, 13)],
                    "snapshotComplete": True}
        client = self.client([{"items": [], "complete": False}, complete])
        result = await progress.read_progress(client, self.session)
        self.assertEqual([c.kwargs["limit"] for c in client.snapshot.await_args_list], [1000, 5000])
        for call in client.snapshot.await_args_list:
            self.assertEqual(call.args, (self.session,))
        self.assertEqual([c.args for c in client.request.await_args_list], [
            ("session.getState", {"sessionId": "test:session", "externalSessionId": "session"}),
            ("session.getNotices", {"sessionId": "test:session", "externalSessionId": "session"})])
        self.assertEqual(len(result["replies"]), 2)
        self.assertTrue(result["history_complete"])

    async def test_complete_short_history_does_not_expand(self):
        client = self.client([{"items": [], "complete": True}])
        result = await progress.read_progress(client, self.session)
        self.assertEqual(client.snapshot.await_count, 1)
        self.assertTrue(result["history_complete"])

    async def test_enough_filtered_evidence_does_not_expand_partial_tail(self):
        items = [item(1), item(2)] + [item(n, type="tool") for n in range(3, 13)]
        client = self.client([{"items": items}])
        result = await progress.read_progress(client, self.session)
        self.assertEqual(client.snapshot.await_count, 1)
        self.assertFalse(result["history_complete"])

    async def test_missing_statuses_alone_expands_and_remains_honestly_partial(self):
        tail = {"items": [item(1), item(2)]}
        client = self.client([tail, tail])
        result = await progress.read_progress(client, self.session)
        self.assertEqual(client.snapshot.await_count, 2)
        self.assertEqual(len(result["replies"]), 2)
        self.assertEqual(result["statuses"], [])
        self.assertFalse(result["history_complete"])


class BridgeTransportTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="companion-dsh-test-")
        self.endpoint = Path(self.directory.name) / "endpoint.json"
        self.requests = []
        self.connections = 0
        self.writers = set()
        self.handlers = set()
        self.behavior = None
        self.initialize_result = {"identity": {"runtime": "dsh", "protocolVersion": "1.0"},
                                  "features": {"sessionDiscovery": True, "approval": True}}
        self.server = await asyncio.start_server(self.handle_connection, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]
        self.write_endpoint()
        self.client = bridge.BridgeClient(self.endpoint, namespace="isolated-tests", timeout=0.5)

    def write_endpoint(self, **changes):
        self.endpoint.write_text(json.dumps({"host": "127.0.0.1", "port": self.port,
                                             "token": "synthetic-token", **changes}), encoding="utf-8")

    async def respond(self, writer, frame, result=None, **extra):
        writer.write((json.dumps({"jsonrpc": "2.0", "id": frame["id"], "result": result, **extra}) + "\n").encode())
        await writer.drain()

    async def handle_connection(self, reader, writer):
        task = asyncio.current_task()
        self.handlers.add(task)
        self.writers.add(writer)
        self.connections += 1
        try:
            while raw := await reader.readline():
                frame = json.loads(raw)
                self.requests.append(frame)
                if frame["method"] == "initialize":
                    await self.respond(writer, frame, self.initialize_result)
                elif self.behavior:
                    await self.behavior(reader, writer, frame)
                else:
                    await self.respond(writer, frame, {"echo": frame["params"]})
        finally:
            self.writers.discard(writer)
            self.handlers.discard(task)
            writer.close()
            await writer.wait_closed()

    async def asyncTearDown(self):
        await self.client.close()
        self.server.close()
        await self.server.wait_closed()
        for writer in tuple(self.writers):
            writer.close()
        tasks = tuple(self.handlers)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self.directory.cleanup()

    async def test_initialization_protocol_identity_and_connection_reuse(self):
        self.assertEqual(await self.client.request("ping"), {"echo": {}})
        await self.client.connect()
        await self.client.request("ping", {"text": "中文"})
        self.assertEqual(self.connections, 1)
        initialize = self.requests[0]
        self.assertEqual(initialize["jsonrpc"], "2.0")
        self.assertEqual(initialize["method"], "initialize")
        self.assertEqual(initialize["params"], {
            "authToken": "synthetic-token", "protocolVersion": "1.0", "runtime": "dsh",
            "connectorId": "isolated-tests", "sessionNamespace": "isolated-tests",
            "clientInfo": {"name": "companion-dsh", "version": "1"}})
        self.assertEqual(self.client.features, self.initialize_result["features"])
        self.assertTrue(self.client.connected)
        await self.client.close()
        self.assertFalse(self.client.connected)
        self.assertEqual(self.client.features, {})

    async def test_non_loopback_and_invalid_endpoints_rejected_without_network(self):
        invalid = [{"host": "192.0.2.1"}, {"host": "0.0.0.0"}, {"host": "::"},
                   {"host": "example.com"}, {"host": "localhost"}, {"host": 123},
                   {"port": 0}, {"port": 65536}, {"port": True}, {"port": "80"},
                   {"token": ""}, {"token": 12}]
        with patch.object(bridge.asyncio, "open_connection", new_callable=AsyncMock) as connect:
            for values in invalid:
                with self.subTest(values=values):
                    self.write_endpoint(**values)
                    with self.assertRaises(bridge.BridgeError):
                        await self.client.connect()
                    self.assertFalse(self.client.connected)
            connect.assert_not_awaited()

    async def test_cancelled_initialization_requires_a_new_handshake(self):
        started = asyncio.Event()

        async def wait_for_initialization(*_args, **_kwargs):
            started.set()
            await asyncio.Event().wait()

        with patch.object(self.client, "request", side_effect=wait_for_initialization):
            task = asyncio.create_task(self.client.connect())
            await asyncio.wait_for(started.wait(), timeout=2)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assertFalse(self.client.connected)
        self.assertEqual(self.client.features, {})
        self.assertEqual(await self.client.request("ping"), {"echo": {}})
        self.assertEqual([call["method"] for call in self.requests], ["initialize", "ping"])

    async def test_ipv6_loopback_is_allowed_by_endpoint_policy(self):
        self.write_endpoint(host="::1")
        with patch.object(bridge.asyncio, "open_connection", new_callable=AsyncMock,
                          side_effect=OSError("synthetic connection unavailable")) as connect:
            with self.assertRaises(bridge.BridgeError):
                await self.client.connect()
            self.assertEqual(connect.await_args.args, ("::1", self.port))

    async def test_incompatible_initialization_closes_and_hides_payload(self):
        cases = [{"identity": {"runtime": "other", "protocolVersion": "1.0"}},
                 {"identity": {"runtime": "dsh", "protocolVersion": "2.0"}},
                 {"identity": {"runtime": "dsh", "protocolVersion": "1.0"}, "features": []},
                 {"identity": {"runtime": "dsh", "protocolVersion": "1.0"}, "features": {}}]
        for value in cases:
            with self.subTest(value=value):
                self.initialize_result = value
                with self.assertRaises(bridge.BridgeError) as error:
                    await self.client.connect()
                self.assertNotIn("synthetic-token", str(error.exception))
                self.assertFalse(self.client.connected)
                self.assertEqual(self.client._pending, {})

    async def test_concurrent_requests_correlate_out_of_order_responses(self):
        frames = []
        async def reverse(reader, writer, frame):
            frames.append(frame)
            if len(frames) == 2:
                await self.respond(writer, frames[1], {"value": frames[1]["params"]["value"]})
                await self.respond(writer, frames[0], {"value": frames[0]["params"]["value"]})
        self.behavior = reverse
        results = await asyncio.gather(self.client.request("read", {"value": 1}),
                                       self.client.request("read", {"value": 2}))
        self.assertEqual(results, [{"value": 1}, {"value": 2}])
        self.assertEqual(self.connections, 1)
        self.assertEqual(len({f["id"] for f in self.requests}), 3)
        self.assertEqual(self.client._pending, {})

    async def test_notifications_and_unknown_response_ids_do_not_steal_response(self):
        async def noise(reader, writer, frame):
            writer.write(b'{"jsonrpc":"2.0","method":"notice","params":{}}\n')
            writer.write(b'{"jsonrpc":"2.0","id":99999,"result":"unrelated"}\n')
            await self.respond(writer, frame, "correct")
        self.behavior = noise
        self.assertEqual(await self.client.request("read"), "correct")

    async def test_rpc_error_is_sanitized_without_leaking_server_payload(self):
        async def reject(reader, writer, frame):
            await self.respond(writer, frame, error={"code": -1, "message": "secret-server-content"})
        self.behavior = reject
        with self.assertRaises(bridge.BridgeError) as error:
            await self.client.request("read")
        self.assertNotIn("secret-server-content", str(error.exception))
        self.assertEqual(self.client._pending, {})

    async def test_disconnect_fails_all_pending_and_next_call_reinitializes(self):
        frames = []
        async def disconnect(reader, writer, frame):
            frames.append(frame)
            if len(frames) == 2:
                writer.close()
        self.behavior = disconnect
        results = await asyncio.gather(self.client.request("read1"), self.client.request("read2"),
                                       return_exceptions=True)
        self.assertTrue(all(isinstance(result, bridge.BridgeError) for result in results))
        self.assertEqual(self.client._pending, {})
        self.assertFalse(self.client.connected)
        self.behavior = None
        self.assertEqual(await self.client.request("read3"), {"echo": {}})
        self.assertEqual(self.connections, 2)
        self.assertEqual([r["method"] for r in self.requests].count("initialize"), 2)

    async def test_timeout_closes_connection_without_replaying_request(self):
        received = asyncio.Event()
        async def stall(reader, writer, frame):
            received.set()
        self.behavior = stall
        await self.client.connect()
        self.client.timeout = 0.05
        with self.assertRaises(bridge.BridgeError) as error:
            await self.client.request("synthetic.mutation", {"value": 1})
        self.assertTrue(received.is_set())
        self.assertIn("结果未知", str(error.exception))
        self.assertFalse(self.client.connected)
        self.assertEqual(self.client._pending, {})
        self.assertEqual([r["method"] for r in self.requests].count("synthetic.mutation"), 1)

    async def test_malformed_frame_fails_pending_instead_of_hanging(self):
        async def malformed(reader, writer, frame):
            writer.write(b'not-json\n')
            await writer.drain()
        self.behavior = malformed
        with self.assertRaises(bridge.BridgeError):
            await self.client.request("read")
        self.assertEqual(self.client._pending, {})

    async def test_snapshot_pages_use_only_read_rpc_and_preserve_tail_limit(self):
        async def pages(reader, writer, frame):
            params = frame["params"]
            if "cursor" not in params:
                await self.respond(writer, frame, {"items": [{"id": "one"}], "nextCursor": "page-2", "complete": False})
            else:
                await self.respond(writer, frame, {"items": [{"id": "two"}]})
        self.behavior = pages
        result = await self.client.snapshot({"sessionId": "ns:s", "externalSessionId": "s"}, limit=5000)
        self.assertEqual(result["items"], [{"id": "one"}, {"id": "two"}])
        self.assertFalse(result["complete"])
        reads = self.requests[1:]
        self.assertEqual([r["method"] for r in reads], ["session.getSnapshot"] * 2)
        self.assertEqual(reads[0]["params"], {"sessionId": "ns:s", "externalSessionId": "s", "limit": 5000})
        self.assertEqual(reads[1]["params"], {**reads[0]["params"], "cursor": "page-2"})


if __name__ == "__main__":
    unittest.main()
