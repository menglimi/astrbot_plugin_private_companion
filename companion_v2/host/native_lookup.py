"""从 tool port 链里找一项内置能力的运行实例。

可选 tool port 会被包成 ``CompositeAstrBotToolPort``，真正的 registry 藏在
``ports`` 里。所以直接 ``getattr(port, "service")`` 在生产装配下**恒为 None**——
正常情况下那只会让功能安静地不工作，不报错，很难发现。

``active_service`` 而不是 ``service``：前者会检查 ``lease.state == "running"``，
后者不看。卸载中或启动失败的能力应该被当成「没有」，不然会拿到一个半死的实例。

``main.py`` 与 tick 两边都要这套找法，收在一处免得漂移。
"""

from __future__ import annotations

from typing import Any


def active_native_service(application: Any, extension_id: str) -> Any:
    """沿 ``native_tool_port`` 与它的 ``ports`` 链找 ``active_service``。"""
    pending = [getattr(application, "native_tool_port", None)]
    seen: set[int] = set()
    while pending:
        port = pending.pop()
        if port is None or id(port) in seen:
            continue
        seen.add(id(port))
        if callable(getattr(port, "active_service", None)):
            try:
                return port.active_service(extension_id)
            except Exception:  # noqa: BLE001 - 装配异常等同于「没有」
                return None
        pending.extend(getattr(port, "ports", ()) or ())
    return None
