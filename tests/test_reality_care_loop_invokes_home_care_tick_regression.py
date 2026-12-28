"""Regression: the reality care loop must also tick home_care routines.

``extension_home_care_tick`` runs the user's "turn the light off at bedtime"
routines once a day and its docstring promises it is called by the reality
runtime loop.  The care loop used to poll only ``extension_care_tick``; these
tests pin that both ticks are polled every iteration and that one failing tick
never starves or kills the other.
"""

import asyncio
import logging
import sys
import types
import unittest
from unittest.mock import patch


def _astrbot_stub_modules():
    """Minimal in-memory stand-ins for the AstrBot SDK (only used when the
    real runtime cannot be imported because a dependency is missing)."""

    def package(name):
        module = types.ModuleType(name)
        module.__path__ = []
        return module

    class AstrBotConfig(dict):
        def save_config(self, *args, **kwargs):
            return True

    root = package("astrbot")
    api = package("astrbot.api")
    api.logger = logging.getLogger("astrbot")
    api.AstrBotConfig = AstrBotConfig

    def _api_getattr(name):
        class _Dummy:
            def __init__(self, *args, **kwargs):
                pass

            def __call__(self, *args, **kwargs):
                return None

            def __getattr__(self, item):
                return _Dummy()

        return _Dummy()

    api.__getattr__ = _api_getattr
    root.api = api

    event = types.ModuleType("astrbot.api.event")

    class AstrMessageEvent:
        pass

    class _Filter:
        def __getattr__(self, item):
            def deco(*args, **kwargs):
                def inner(fn):
                    return fn

                return inner

            return deco

    event.AstrMessageEvent = AstrMessageEvent
    event.filter = _Filter()

    message_components = types.ModuleType("astrbot.api.message_components")

    class Image:
        pass

    class Plain:
        pass

    message_components.Image = Image
    message_components.Plain = Plain

    provider = types.ModuleType("astrbot.api.provider")

    class ProviderRequest:
        pass

    provider.ProviderRequest = ProviderRequest

    star = types.ModuleType("astrbot.api.star")

    class Context:
        pass

    star.Context = Context

    web = types.ModuleType("astrbot.api.web")

    class _Request:
        username = "tester"
        plugin_name = "astrbot_plugin_private_companion"
        query = {}
        headers = {}
        cookies = {}
        path = "/"
        method = "GET"

        async def body(self):
            return b""

    web.request = _Request()
    web.json_response = lambda payload, headers=None: ("json", payload, headers or {})

    async def stream_response(gen, content_type=None, headers=None):
        return ("stream", content_type, headers or {})

    web.stream_response = stream_response
    web.file_response = lambda path, filename=None, headers=None: ("file", path, filename, headers or {})

    api.event = event
    api.message_components = message_components
    api.provider = provider
    api.star = star
    api.web = web
    return {
        "astrbot": root,
        "astrbot.api": api,
        "astrbot.api.event": event,
        "astrbot.api.message_components": message_components,
        "astrbot.api.provider": provider,
        "astrbot.api.star": star,
        "astrbot.api.web": web,
    }


def _load_reality_runtime():
    try:
        from astrbot_host.native_extensions.reality import runtime as module
        return module
    except (ImportError, OSError, RuntimeError):
        pass
    # Drop any half-imported real AstrBot package, then retry behind stubs.
    for name in [key for key in sys.modules if key == "astrbot" or key.startswith("astrbot.")]:
        sys.modules.pop(name, None)
    with patch.dict(sys.modules, _astrbot_stub_modules()):
        from astrbot_host.native_extensions.reality import runtime as module
    return module


reality_runtime = _load_reality_runtime()
RealityRuntime = reality_runtime.RealityRuntime


class _FakeWebAPI:
    def __init__(self, care_error=None, home_care_error=None):
        self.calls = []
        self.care_error = care_error
        self.home_care_error = home_care_error

    async def extension_care_tick(self, now=None):
        self.calls.append("extension_care_tick")
        if self.care_error is not None:
            raise self.care_error
        return {"impulses": 0}

    async def extension_home_care_tick(self, now=None):
        self.calls.append("extension_home_care_tick")
        if self.home_care_error is not None:
            raise self.home_care_error
        return {"ran": 1}


def _runtime_with(web_api):
    runtime = object.__new__(RealityRuntime)
    runtime.mihome_web_api = web_api
    return runtime


class _StopLoop:
    """Async ``asyncio.sleep`` replacement that ends the loop after N waits."""

    def __init__(self, after_wait=1):
        self.after_wait = after_wait
        self.waits = []

    async def __call__(self, seconds):
        self.waits.append(seconds)
        if len(self.waits) >= self.after_wait:
            raise asyncio.CancelledError


class CareLoopInvokesHomeCareTickRegressionTests(unittest.IsolatedAsyncioTestCase):
    async def test_one_iteration_polls_both_care_and_home_care_ticks(self):
        web_api = _FakeWebAPI()
        runtime = _runtime_with(web_api)
        sleep = _StopLoop(after_wait=1)
        with patch.object(reality_runtime.asyncio, "sleep", sleep):
            with self.assertRaises(asyncio.CancelledError):
                await runtime._care_loop()
        self.assertEqual(web_api.calls, ["extension_care_tick", "extension_home_care_tick"])
        self.assertEqual(sleep.waits, [300])

    async def test_every_iteration_polls_home_care_tick_not_only_the_first(self):
        web_api = _FakeWebAPI()
        runtime = _runtime_with(web_api)
        sleep = _StopLoop(after_wait=3)
        with patch.object(reality_runtime.asyncio, "sleep", sleep):
            with self.assertRaises(asyncio.CancelledError):
                await runtime._care_loop()
        self.assertEqual(web_api.calls.count("extension_care_tick"), 3)
        self.assertEqual(web_api.calls.count("extension_home_care_tick"), 3)

    async def test_failing_care_tick_does_not_skip_home_care_tick(self):
        web_api = _FakeWebAPI(care_error=RuntimeError("care boom"))
        runtime = _runtime_with(web_api)
        sleep = _StopLoop(after_wait=1)
        with patch.object(reality_runtime.asyncio, "sleep", sleep), \
                patch.object(reality_runtime.logger, "warning") as warning:
            with self.assertRaises(asyncio.CancelledError):
                await runtime._care_loop()
        self.assertEqual(web_api.calls, ["extension_care_tick", "extension_home_care_tick"])
        self.assertEqual(sleep.waits, [300])
        warning.assert_called_once()

    async def test_failing_home_care_tick_is_logged_and_loop_survives(self):
        web_api = _FakeWebAPI(home_care_error=RuntimeError("home care boom"))
        runtime = _runtime_with(web_api)
        sleep = _StopLoop(after_wait=2)
        with patch.object(reality_runtime.asyncio, "sleep", sleep), \
                patch.object(reality_runtime.logger, "warning") as warning:
            with self.assertRaises(asyncio.CancelledError):
                await runtime._care_loop()
        self.assertEqual(web_api.calls.count("extension_care_tick"), 2)
        self.assertEqual(web_api.calls.count("extension_home_care_tick"), 2)
        self.assertEqual(len(sleep.waits), 2)
        self.assertEqual(warning.call_count, 2)

    async def test_no_web_api_still_sleeps_without_raising(self):
        runtime = _runtime_with(None)
        sleep = _StopLoop(after_wait=1)
        with patch.object(reality_runtime.asyncio, "sleep", sleep):
            with self.assertRaises(asyncio.CancelledError):
                await runtime._care_loop()
        self.assertEqual(sleep.waits, [300])


if __name__ == "__main__":
    unittest.main()
