"""Bounded, authenticated JSON-RPC client for the local DSH Bridge 1.x.

This transport never starts DSH, changes its permissions, or publishes its token.
The bridge is bundled with DSH Desktop's remote-control module. Its private
protocol is capability checked rather than treated as a stable public SDK.
"""
from __future__ import annotations

import asyncio
import ipaddress
import json
from pathlib import Path
from typing import Any

MAX_FRAME = 8 * 1024 * 1024


class BridgeError(RuntimeError):
    """A bounded public error, without upstream payloads or credentials."""


class BridgeClient:
    def __init__(self, endpoint: Path, *, namespace: str, timeout: float = 15):
        self.endpoint = Path(endpoint)
        self.namespace = namespace
        self.timeout = timeout
        self.features: dict[str, Any] = {}
        self._reader = self._writer = self._task = None
        self._pending: dict[int, asyncio.Future] = {}
        self._counter = 0
        self._connect_lock = asyncio.Lock()
        self._write_lock = asyncio.Lock()

    @property
    def connected(self):
        return self._writer is not None and not self._writer.is_closing() and self._task is not None and not self._task.done()

    async def connect(self):
        async with self._connect_lock:
            if self.connected:
                return
            await self.close()
            try:
                data = json.loads(await asyncio.to_thread(self.endpoint.read_text, encoding="utf-8"))
                host, port, token = data["host"], data["port"], data["token"]
                if not isinstance(host, str) or not ipaddress.ip_address(host).is_loopback:
                    raise ValueError("non-loopback host")
                if type(port) is not int or not 0 < port < 65536 or not isinstance(token, str) or not token:
                    raise ValueError("invalid endpoint")
                self._reader, self._writer = await asyncio.wait_for(
                    asyncio.open_connection(host, port, limit=MAX_FRAME + 1), self.timeout)
                self._task = asyncio.create_task(self._read(), name="companion-dsh-rpc")
                result = await self.request("initialize", {
                    "authToken": token, "protocolVersion": "1.0", "runtime": "dsh",
                    "connectorId": self.namespace, "sessionNamespace": self.namespace,
                    "clientInfo": {"name": "companion-dsh", "version": "1"},
                }, _initializing=True)
                identity = result.get("identity", {})
                if identity.get("runtime") != "dsh" or not str(identity.get("protocolVersion", "")).startswith("1."):
                    raise ValueError("unsupported bridge")
                self.features = result.get("features", {})
                if not isinstance(self.features, dict) or not self.features.get("sessionDiscovery"):
                    raise ValueError("missing discovery capability")
            except asyncio.CancelledError:
                await self.close()
                raise
            except Exception:
                await self.close()
                raise BridgeError("DSH 本机桥接不可用，或协议不兼容；请检查远程控制模块。") from None

    async def request(self, method: str, params: dict | None = None, *, _initializing=False):
        if not _initializing:
            await self.connect()
        self._counter += 1
        request_id = self._counter
        future = asyncio.get_running_loop().create_future()
        self._pending[request_id] = future
        try:
            frame = (json.dumps({"jsonrpc": "2.0", "id": request_id, "method": method,
                                 "params": params or {}}, ensure_ascii=False) + "\n").encode()
            if len(frame) > MAX_FRAME:
                raise BridgeError("DSH 请求过大。")
            async with self._write_lock:
                self._writer.write(frame)
                await self._writer.drain()
            # Cold session inventory/title projection can exceed 15 seconds.
            # Keep mutation deadlines unchanged and never replay timed-out work.
            read_methods = {"initialize", "ping", "runtime.getCapabilities", "session.list",
                            "session.getSnapshot", "session.getState", "session.getNotices"}
            deadline = max(self.timeout, 60) if method in read_methods else self.timeout
            return await asyncio.wait_for(future, deadline)
        except (OSError, asyncio.TimeoutError):
            # A timeout after writing a mutation does NOT establish rejection.
            await self.close()
            if method in {"initialize", "ping", "runtime.getCapabilities", "session.list",
                          "session.getSnapshot", "session.getState", "session.getNotices"}:
                raise BridgeError("DSH 只读查询超时或连接中断；未提交任何任务操作，请稍后重新查询。") from None
            raise BridgeError("DSH 请求超时或连接中断；操作结果未知，请先查询状态，不要重复提交。") from None
        finally:
            self._pending.pop(request_id, None)

    async def _read(self):
        try:
            while raw := await self._reader.readline():
                if len(raw) > MAX_FRAME:
                    raise ValueError("frame too large")
                frame = json.loads(raw)
                future = self._pending.get(frame.get("id"))
                if future is None or future.done():
                    continue
                if "error" in frame:
                    # Upstream errors may contain command arguments and paths.
                    future.set_exception(BridgeError("DSH 拒绝了请求；请检查会话是否仍可用。"))
                else:
                    future.set_result(frame.get("result"))
        except (OSError, ValueError, asyncio.CancelledError):
            pass
        finally:
            for future in tuple(self._pending.values()):
                if not future.done():
                    future.set_exception(BridgeError("DSH 连接已关闭；请求结果可能未知。"))

    async def close(self):
        task, writer = self._task, self._writer
        self._task = self._writer = self._reader = None
        self.features = {}
        if task is not None and task is not asyncio.current_task():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        if writer is not None:
            writer.close()
            try:
                await writer.wait_closed()
            except OSError:
                pass

    async def sessions(self):
        result, cursor = [], None
        for _ in range(20):
            page = await self.request("session.list", {"limit": 100, **({"cursor": cursor} if cursor else {})})
            result.extend(page.get("sessions", []))
            cursor = page.get("nextCursor")
            if not cursor:
                return result
        raise BridgeError("DSH 会话列表过大，请先减少可见会话。")

    async def snapshot(self, session: dict, *, limit=1000):
        params = {"sessionId": session["sessionId"], "externalSessionId": session["externalSessionId"], "limit": limit}
        result, items = None, []
        for _ in range(20):
            page = await self.request("session.getSnapshot", params)
            result = page if result is None else result
            items.extend(page.get("items", []))
            cursor = page.get("nextCursor")
            if not cursor:
                return {**result, "items": items}
            params["cursor"] = cursor
        raise BridgeError("DSH 历史过大，本次未能完整读取指定窗口。")
