"""Regression tests for home-care 30s scheduling and 2-minute catch-up grace."""

from __future__ import annotations

import asyncio
from datetime import datetime
import importlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

from astrbot_host.native_extensions.reality.runtime import RealityRuntime


AC_MODEL = "lumi.acpartner.mcn02"
AC_DID = "2004717121"
ALIAS = "客厅空调"


class _FakeClient:
    def __init__(self):
        self.calls = []

    async def control_power(self, did, is_on, device_name=""):
        self.calls.append(("control_power", did, is_on))
        return True

    async def set_property(self, did, prop, value, device_name=""):
        self.calls.append(("set_property", did, prop, value))
        return True


def _load_mihome_web_api_class():
    try:
        from astrbot_host.native_extensions.reality.mihome_web_api import MiHomeWebAPI
        return MiHomeWebAPI
    except ImportError:
        mijia_mod = ModuleType("mijiaAPI")
        for attr in ("mijiaAPI", "mijiaDevice", "LoginError", "DeviceNotFoundError",
                     "DeviceSetError", "DeviceGetError", "DeviceActionError", "APIError"):
            setattr(mijia_mod, attr, type(attr, (Exception,), {}))
        devices_mod = ModuleType("mijiaAPI.devices")
        devices_mod.DevAction = type("DevAction", (), {})
        devices_mod.DevProp = type("DevProp", (), {})
        mijia_mod.devices = devices_mod
        with patch.dict(sys.modules, {"mijiaAPI": mijia_mod, "mijiaAPI.devices": devices_mod}):
            mod = importlib.import_module("astrbot_host.native_extensions.reality.mihome_web_api")
            cls = mod.MiHomeWebAPI
        for name in (
            "astrbot_host.native_extensions.reality.mihome_web_api",
            "astrbot_host.native_extensions.reality.mihome_client",
        ):
            sys.modules.pop(name, None)
        return cls


def _api_for(cls):
    api = object.__new__(cls)
    config = {
        "enabled": True,
        "device_map": json.dumps({ALIAS: AC_DID}, ensure_ascii=False),
        "device_category_map": "{}",
        "control_tool": {"enable": True, "admin_only": True, "allowed_devices": [ALIAS]},
        "enable_readonly_tool": True,
        "scene_tool": {"enable": False, "admin_only": True},
        "home_care": {"enable": False, "routines": [], "runs": []},
    }
    api.plugin = SimpleNamespace(
        mihome_config=config,
        client=_FakeClient(),
        data_manager=SimpleNamespace(auth_exists=lambda: True),
    )
    api._operation_lock = asyncio.Lock()
    api._cached_device_rows = lambda: [
        {"did": AC_DID, "model": AC_MODEL, "name": "远程空调", "aliases": [ALIAS]},
    ]
    api._mapping_snapshot = lambda: ({ALIAS: AC_DID}, {"无类别": None}, [])
    api._ensure_operation_available = lambda **_kwargs: None

    async def _keep():
        return None

    api._persist_config = _keep
    return api


def _routine(**updates):
    value = {
        "id": "sleep_light_off",
        "label": "睡前关灯",
        "time": "23:30",
        "days": [0, 1, 2, 3, 4, 5, 6],
        "alias": ALIAS,
        "action": "power_off",
        "value": False,
        "enabled": True,
    }
    value.update(updates)
    return value


class RealityHomeCareLoopTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.MiHomeWebAPI = _load_mihome_web_api_class()

    async def test_initialize_starts_30s_home_care_loop_independent_of_300s_care_loop(self):
        with TemporaryDirectory(prefix="v2-reality-homecare-") as tmp:
            runtime = RealityRuntime(
                SimpleNamespace(get_all_stars=lambda: ()),
                {"enabled": True, "auto_connect": False},
                Path(tmp),
                SimpleNamespace(native_extensions=None, session=None, settings=None, context=SimpleNamespace(get_all_stars=lambda: ())),
            )
            self.addAsyncCleanup(runtime.terminate)
            tick_calls = []

            async def fake_home_care_tick(now=None):
                tick_calls.append(now)
                if len(tick_calls) >= 2:
                    raise asyncio.CancelledError
                return {"ran": 0}

            async def fake_care_tick():
                return None

            runtime.mihome_web_api = SimpleNamespace(
                extension_home_care_tick=fake_home_care_tick,
                extension_care_tick=fake_care_tick,
                terminate=lambda: asyncio.sleep(0),
            )
            sleep_intervals = []

            orig_sleep = asyncio.sleep

            async def fake_sleep(seconds):
                sleep_intervals.append(seconds)
                if seconds >= 300:
                    await orig_sleep(10)
                else:
                    await orig_sleep(0)

            with (
                patch.object(runtime, "_set_official_reminders_paused", return_value=None),
                patch.object(runtime, "_start_mobile_server", return_value=True),
                patch.object(runtime, "_run_wakeup_alarm_tick", return_value=None),
                patch("astrbot_host.native_extensions.reality.runtime.asyncio.sleep", side_effect=fake_sleep),
            ):
                await runtime.initialize()
                await orig_sleep(0)
                await orig_sleep(0)
                await orig_sleep(0)

            self.assertGreaterEqual(len(tick_calls), 2)
            self.assertIn(30, sleep_intervals)

    async def test_non_aligned_start_at_23_27_executes_23_30_routine_once_without_idle_cloud_calls(self):
        api = _api_for(self.MiHomeWebAPI)
        await api.extension_home_care_save({"enable": True, "routines": [_routine(time="23:30")]})

        clocks = [
            datetime(2026, 11, 5, 23, 27),
            datetime(2026, 11, 5, 23, 28),
            datetime(2026, 11, 5, 23, 29),
            datetime(2026, 11, 5, 23, 30),
            datetime(2026, 11, 5, 23, 31),
        ]
        results = []
        for at in clocks:
            results.append(await api.extension_home_care_tick(now=at))

        self.assertEqual([item["ran"] for item in results], [0, 0, 0, 1, 0])
        self.assertEqual(api.plugin.client.calls, [("control_power", AC_DID, False)])
        self.assertEqual(api.plugin.mihome_config["home_care"]["runs"][0]["marker"], "sleep_light_off:2026-11-05")

    async def test_grace_window_catches_1_to_2_minute_delay_and_dedupes_by_day_marker(self):
        api = _api_for(self.MiHomeWebAPI)
        await api.extension_home_care_save({"enable": True, "routines": [_routine(time="23:30")]})

        # Delayed tick at 23:32 still catches up within the 2-minute grace window.
        first = await api.extension_home_care_tick(now=datetime(2026, 11, 5, 23, 32))
        second = await api.extension_home_care_tick(now=datetime(2026, 11, 5, 23, 32))
        self.assertEqual(first["ran"], 1)
        self.assertEqual(second["ran"], 0)
        self.assertEqual(len(api.plugin.client.calls), 1)

        # Past the 2-minute grace window (23:33) on a fresh day does not fire late.
        too_late = await api.extension_home_care_tick(now=datetime(2026, 11, 6, 23, 33))
        self.assertEqual(too_late["ran"], 0)
        self.assertEqual(len(api.plugin.client.calls), 1)

    async def test_home_care_loop_recovers_from_transient_error(self):
        with TemporaryDirectory(prefix="v2-reality-homecare-err-") as tmp:
            runtime = RealityRuntime(
                SimpleNamespace(get_all_stars=lambda: ()),
                {"enabled": True, "auto_connect": False},
                Path(tmp),
                SimpleNamespace(native_extensions=None, session=None, settings=None, context=SimpleNamespace(get_all_stars=lambda: ())),
            )
            self.addAsyncCleanup(runtime.terminate)
            calls = 0

            async def flaky_tick():
                nonlocal calls
                calls += 1
                if calls == 1:
                    raise RuntimeError("transient error")
                return {"ran": 0}

            runtime.mihome_web_api = SimpleNamespace(
                extension_home_care_tick=flaky_tick,
                terminate=lambda: asyncio.sleep(0),
            )
            sleeps = 0

            async def fake_sleep(_seconds):
                nonlocal sleeps
                sleeps += 1
                if sleeps >= 2:
                    raise asyncio.CancelledError

            with patch("astrbot_host.native_extensions.reality.runtime.asyncio.sleep", side_effect=fake_sleep):
                with self.assertRaises(asyncio.CancelledError):
                    await runtime._home_care_loop()

            self.assertEqual(calls, 2)


if __name__ == "__main__":
    unittest.main()
