"""Mi Home control follows the reference plugin: profile-declared names only."""

import asyncio
import json
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from astrbot_host.native_extensions.reality.mihome_client import (
    MiHomeAuthError,
    MiHomeClient,
    MiHomeClientError,
    MiHomeControlError,
    MiHomeSceneError,
)
from astrbot_host.native_extensions.reality.mihome_device_profiles import (
    CATEGORY_AC,
    CATEGORY_FAN,
    CATEGORY_NONE,
    CATEGORY_PROFILES,
    CATEGORY_PURIFIER,
    CATEGORY_SPEAKER,
    CATEGORY_VACUUM,
    CATEGORY_WATER_HEATER,
    MODEL_PROFILES,
)
from astrbot_host.native_extensions.reality.mihome_web_api import MiHomeWebAPI, WebAPIError
from companion_v2.reality.provider import NativeRealityError, _parse_verb


AC_MODEL = "lumi.acpartner.mcn02"
AC_DID = "2004717121"


class FakeClient:
    def __init__(self):
        self.calls = []

    async def set_property(self, did, prop, value, device_name=""):
        self.calls.append(("set_property", did, prop, value))
        return True

    async def run_action(self, did, action, device_name=""):
        self.calls.append(("run_action", did, action))
        return True


def api_for(*, admin_only=False, allowed=None, model=AC_MODEL, alias="客厅空调", category=CATEGORY_NONE):
    if allowed is None:
        allowed = (alias,)
    api = object.__new__(MiHomeWebAPI)
    config = {
        "enabled": True,
        "device_map": json.dumps({alias: AC_DID}, ensure_ascii=False),
        "device_category_map": json.dumps({alias: category}, ensure_ascii=False) if category != CATEGORY_NONE else "{}",
        "control_tool": {"enable": True, "admin_only": admin_only, "allowed_devices": list(allowed)},
        "enable_readonly_tool": True,
        "scene_tool": {"enable": False, "admin_only": True},
    }
    api.plugin = SimpleNamespace(mihome_config=config, client=FakeClient(),
                                 data_manager=SimpleNamespace(auth_exists=lambda: True))
    api._operation_lock = asyncio.Lock()
    api._cached_device_rows = lambda: [
        {"did": AC_DID, "model": model, "name": alias, "aliases": [alias]}]
    api._mapping_snapshot = lambda: ({alias: AC_DID}, {alias: category} if category != CATEGORY_NONE else {}, [])
    api._ensure_operation_available = lambda **_kwargs: None
    return api


async def _keep_config():
    return None


class MiHomePowerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.cloud = Mock()
        self.cloud.get_devices_list.return_value = [
            {"did": did, "model": "example.switch"} for did in ("123", "123.s11", "123.s12", "123.s15")
        ]
        manager = Mock()
        with patch.object(MiHomeClient, "_initialize_api"):
            self.client = MiHomeClient(manager)
        self.client.api = self.cloud
        self.client._load_or_fetch_device_spec = Mock(return_value={
            "properties": [
                {"name": name, "description": "power", "type": "bool", "rw": "rw", "range": None,
                 "method": {"siid": siid, "piid": 1}}
                for name, siid in [("on", 10), ("switch-on", 11), ("switch-on-12", 12)]
            ],
            "actions": [],
        })
        self.target = {"did": "123", "siid": 11, "piid": 1}

    async def test_channel_status_preserves_false_through_web_api(self):
        plugin = SimpleNamespace(client=self.client, data_manager=self.client.data_manager,
                                 mihome_config={"device_map": '{"lamp":"123.s11"}',
                                                "enable_readonly_tool": True})
        api = MiHomeWebAPI(plugin)
        api._device_snapshot = self.cloud.get_devices_list()
        self.cloud.get_devices_prop.return_value = [{**self.target, "code": 0, "value": False}]
        status = await api.extension_read_device_status("lamp")
        self.assertTrue(status["available"], status)
        self.assertIs(status["properties"]["on"], False)
        self.cloud.get_devices_prop.assert_called_once_with([self.target])

    async def test_sync_resolves_rooms_per_home_and_restores_them_after_reload(self):
        self.cloud.get_devices_list.return_value = [
            {"did": "123", "home_id": "1", "roomid": "8"},
            {"did": "123.s11", "home_id": "1"},
            {"did": "456", "home_id": "2", "room_id": 8},
            {"did": "789", "room_name": "阳台"},
        ]
        self.cloud.get_shared_devices_list.return_value = []
        self.cloud.get_homes_list.return_value = [
            {"id": 1, "roomlist": [{"id": "8", "name": "卧室"}]},
            {"id": 2, "roomlist": [{"id": "8", "name": "客厅"}]},
        ]
        manager = self.client.data_manager
        manager.load_state.return_value = {}
        devices = await self.client.get_devices()
        expected = {"123":"卧室", "123.s11":"卧室", "456":"客厅", "789":"阳台"}
        self.assertEqual({item["did"]: item["room_name"] for item in devices}, expected)
        manager.load_state.return_value = manager.update_state.call_args.kwargs
        api = MiHomeWebAPI(SimpleNamespace(client=self.client, data_manager=manager, mihome_config={}))
        self.assertEqual({item["did"]: item["room_name"] for item in api.extension_snapshot()["devices"]}, expected)
        self.cloud.get_homes_list.assert_called_once()

    async def test_batch_refresh_keeps_confirmed_channels_across_snapshots_and_partial_failure(self):
        manager = self.client.data_manager
        manager.auth_exists.return_value = True
        manager.load_state.return_value = {}
        mapping = {"left": "123.s11", "right": "123.s12", "locked": "123", "offline": "456"}
        config = {"device_map": json.dumps(mapping), "enable_readonly_tool": True,
                  "control_tool": {"enable": True, "allowed_devices": ["left", "right", "offline"]}}
        api = MiHomeWebAPI(SimpleNamespace(client=self.client, data_manager=manager, mihome_config=config))
        api._device_snapshot = [{"did": did, "name": name, "model": "example.switch",
                                 "isOnline": name != "offline"} for name, did in mapping.items()]
        right = {**self.target, "siid": 12}
        self.cloud.get_devices_prop.return_value = [
            {**right, "code": 0, "value": True}, {**self.target, "code": 0, "value": False},
        ]
        self.assertEqual(await api.extension_refresh_states(), {"updated": 2})
        self.assertCountEqual(self.cloud.get_devices_prop.call_args.args[0], [self.target, right])
        first = {row["name"]: row.get("power_state") for row in api.extension_snapshot()["devices"]}
        self.assertIs(first["left"]["on"], False)
        self.assertIs(first["right"]["on"], True)
        self.assertIsNone(first["locked"])
        self.assertIsNone(first["offline"])
        self.cloud.get_devices_prop.return_value = [{**right, "code": 0, "value": False}]
        self.assertEqual(await api.extension_refresh_states(), {"updated": 1})
        second = {row["name"]: row.get("power_state") for row in api.extension_snapshot()["devices"]}
        self.assertEqual(second["left"], {**first["left"], "stale": True})
        self.assertIs(second["right"]["on"], False)
        self.assertFalse(second["right"]["stale"])
        self.cloud.get_devices_list.assert_not_called()
        self.cloud.set_devices_prop.assert_not_called()
        config["enable_readonly_tool"] = False
        self.assertEqual(await api.extension_refresh_states(), {"updated": 0})
        self.assertFalse(any("power_state" in row for row in api.extension_snapshot()["devices"]))
        self.assertEqual(self.cloud.get_devices_prop.call_count, 2)

    async def test_batch_never_guesses_a_missing_did_across_devices(self):
        self.cloud.get_devices_prop.return_value = [{"code": 0, "siid": 10, "piid": 1, "value": True}]
        rows = [{"did": did, "model": "example.switch"} for did in ("123", "456")]
        self.assertEqual(await self.client.refresh_power_states(rows), 0)
        self.assertEqual(self.client.power_snapshot("123"), {"stale": True})
        self.assertEqual(self.client.power_snapshot("456"), {"stale": True})

    async def test_power_updates_only_the_parent_and_child_on_the_same_channel(self):
        self.cloud.get_devices_list.return_value.append({"did": "123.s10", "model": "example.switch"})
        self.cloud.get_devices_prop.side_effect = lambda batch: [
            {**item, "code": 0, "value": False} for item in batch
        ]
        await self.client.refresh_power_states(self.cloud.get_devices_list.return_value)
        self.cloud.set_devices_prop.return_value = {"code": 0}
        await self.client.control_power("123.s10", True)
        self.assertIs(self.client.power_snapshot("123")["on"], True)
        self.assertIs(self.client.power_snapshot("123.s10")["on"], True)
        self.assertIs(self.client.power_snapshot("123.s11")["on"], False)
        self.cloud.set_devices_prop.assert_called_once()

    async def test_batch_distinguishes_unreadable_power_from_a_failed_read(self):
        self.cloud.get_devices_prop.return_value = []
        rows = [{"did": did, "model": "example.switch"} for did in ("123.s11", "123.s15")]
        self.assertEqual(await self.client.refresh_power_states(rows), 0)
        self.cloud.get_devices_prop.assert_called_once_with([self.target])
        self.assertEqual(self.client.power_snapshot("123.s11"), {"stale": True})
        self.assertEqual(self.client.power_snapshot("123.s15"),
                         {"readable": False, "writable": False, "stale": True})

    async def test_pending_write_confirms_only_after_matching_readback(self):
        self.cloud.set_devices_prop.return_value = {"code": 1}
        self.cloud.get_devices_prop.side_effect = [
            [{**self.target, "code": 0, "value": True}],
            [{**self.target, "code": 0, "value": 0}],
        ]
        with patch("asyncio.sleep"):
            self.assertTrue(await self.client.control_power("123.s11", False))
        self.cloud.set_devices_prop.assert_called_once_with({**self.target, "value": False})
        self.assertIs(self.client.power_snapshot("123.s11")["on"], False)
        self.assertIsNone(self.client.power_snapshot("123"))
        self.assertEqual(self.cloud.get_devices_prop.call_count, 2)
        for call in self.cloud.get_devices_prop.call_args_list:
            self.assertEqual(call.args, ([self.target],))

    async def test_another_channel_or_failed_query_cannot_confirm_power(self):
        self.cloud.set_devices_prop.return_value = {"code": 0, "result": [{"code": 1}]}
        self.cloud.get_devices_prop.side_effect = [
            [{**self.target, "code": 0, "value": True}], TimeoutError(),
        ]
        with patch("asyncio.sleep"):
            self.assertFalse(await self.client.control_power("123.s12", True))
        self.cloud.set_devices_prop.assert_called_once_with({**self.target, "siid": 12, "value": True})
        with self.assertRaises(MiHomeControlError):
            await self.client.control_power("123.s15", True)
        self.assertEqual(self.cloud.set_devices_prop.call_count, 1)

    async def test_plain_device_keeps_its_own_address_and_requires_a_receipt(self):
        self.cloud.set_devices_prop.side_effect = [{"code": 0}, {}, {"code": -1}]
        self.assertTrue(await self.client.control_power("123", True))
        self.cloud.set_devices_prop.assert_called_once_with({**self.target, "siid": 10, "value": True})
        self.assertFalse(await self.client.control_power("123", False))
        with self.assertRaises(MiHomeControlError):
            await self.client.control_power("123", False)
        self.cloud.get_devices_prop.assert_not_called()

    async def test_malformed_channel_spec_items_and_broken_device_do_not_break_home_refresh(self):
        bad_spec = {
            "properties": [
                {"name": "missing-method", "description": "bad", "type": "bool", "rw": "rw", "range": None},
                {"name": "null-method", "description": "bad", "type": "bool", "rw": "rw", "range": None, "method": None},
                {"name": "missing-siid", "description": "bad", "type": "bool", "rw": "rw", "range": None,
                 "method": {"piid": 1}},
                {"name": "switch-on-11", "description": "power", "type": "bool", "rw": "rw", "range": None,
                 "method": {"siid": 11, "piid": 1}},
            ],
            "actions": [
                {"name": "broken-action", "description": "bad", "method": {"aiid": 1}},
                {"name": "null-action", "description": "bad", "method": None},
            ],
        }
        good_spec = {
            "properties": [
                {"name": "on", "description": "power", "type": "bool", "rw": "rw", "range": None,
                 "method": {"siid": 2, "piid": 1}},
            ],
            "actions": [],
        }

        def fetch_spec(model):
            if model == "example.broken":
                raise TypeError("corrupt metadata")
            if model == "example.panel":
                return bad_spec
            return good_spec

        self.client._load_or_fetch_device_spec = Mock(side_effect=fetch_spec)
        self.cloud.get_devices_prop.return_value = [
            {"did": "123", "siid": 11, "piid": 1, "code": 0, "value": True},
            {"did": "456", "siid": 2, "piid": 1, "code": 0, "value": False},
        ]
        rows = [
            {"did": "999.s1", "model": "example.broken"},
            {"did": "123.s11", "model": "example.panel"},
            {"did": "456", "model": "example.lamp"},
        ]
        updated = await self.client.refresh_power_states(rows)
        self.assertEqual(updated, 2)
        self.assertEqual(self.client.power_snapshot("999.s1"), {"stale": True})
        self.assertIs(self.client.power_snapshot("123.s11")["on"], True)
        self.assertIs(self.client.power_snapshot("456")["on"], False)

    def test_channel_power_normalization_runs_before_supports_power_filter(self):
        self.client._load_or_fetch_device_spec = Mock(return_value={
            "properties": [
                {"name": "switch-on-11", "description": "alarm", "type": "bool", "rw": "rw", "range": None,
                 "method": {"siid": 11, "piid": 1}},
                {"name": "volume", "description": "volume", "type": "uint", "rw": "rw", "range": [0, 100, 1],
                 "method": {"siid": 11, "piid": 2}},
            ],
            "actions": [],
        })
        device = self.client._device_from_row({"did": "123.s11", "model": "xiaomi.wifispeaker.l15a"})
        self.assertNotIn("on", device.prop_list)
        self.assertNotIn("switch-on-11", device.prop_list)
        self.assertIn("volume", device.prop_list)

    async def test_pending_confirmation_releases_api_lock_during_sleep_and_normalizes_numeric_strings(self):
        self.cloud.get_devices_list.return_value = [
            {"did": "123", "model": "example.ac"},
            {"did": "456", "model": "example.lamp"},
        ]
        self.client._load_or_fetch_device_spec = Mock(side_effect=lambda model: (
            {
                "properties": [
                    {"name": "target_temperature", "description": "temp", "type": "float", "rw": "rw",
                     "range": [16, 31, 0.5], "method": {"siid": 2, "piid": 2}},
                    {"name": "brightness", "description": "brightness", "type": "uint", "rw": "rw",
                     "range": [1, 100, 1], "method": {"siid": 2, "piid": 3}},
                ],
                "actions": [],
            }
            if model == "example.ac"
            else {
                "properties": [
                    {"name": "on", "description": "power", "type": "bool", "rw": "rw", "range": None,
                     "method": {"siid": 2, "piid": 1}},
                ],
                "actions": [],
            }
        ))

        def set_prop_side_effect(method):
            if method["did"] == "123":
                return {"code": 1}
            return {"code": 0}

        self.cloud.set_devices_prop.side_effect = set_prop_side_effect
        self.cloud.get_devices_prop.side_effect = [
            [{"did": "123", "siid": 2, "piid": 2, "code": 0, "value": "25.5"}],
            [{"did": "123", "siid": 2, "piid": 3, "code": 0, "value": "60"}],
        ]
        sleep_entered = asyncio.Event()
        allow_resume = asyncio.Event()
        observed_lock_states = []
        update_threads = []
        loop_thread = threading.get_ident()
        self.client.data_manager.update_state.side_effect = lambda **kw: update_threads.append(threading.get_ident())

        async def controlled_sleep(_delay):
            observed_lock_states.append(self.client._api_lock.locked())
            sleep_entered.set()
            await allow_resume.wait()

        with patch("astrbot_host.native_extensions.reality.mihome_client.asyncio.sleep", side_effect=controlled_sleep):
            pending_task = asyncio.create_task(self.client.set_property("123", "target_temperature", "25.5"))
            await asyncio.wait_for(sleep_entered.wait(), timeout=2.0)
            self.assertEqual(observed_lock_states, [False])
            # Sibling device command completes while the pending confirmation is sleeping.
            sibling_confirmed = await asyncio.wait_for(self.client.control_power("456", True), timeout=2.0)
            self.assertTrue(sibling_confirmed)
            allow_resume.set()
            self.assertTrue(await pending_task)

        with patch("astrbot_host.native_extensions.reality.mihome_client.asyncio.sleep"):
            self.assertTrue(await self.client.set_property("123", "brightness", "60"))

        self.assertTrue(update_threads)
        self.assertTrue(all(tid != loop_thread for tid in update_threads))
        # Numeric strings returned by read queries are also normalized cleanly.
        self.cloud.get_devices_prop.side_effect = None
        self.cloud.get_devices_prop.return_value = [
            {"did": "123", "siid": 2, "piid": 2, "code": 0, "value": "24.5"},
            {"did": "123", "siid": 2, "piid": 3, "code": 0, "value": "80.0"},
        ]
        props = await self.client.get_device_props("123", ["target_temperature", "brightness"])
        self.assertEqual(props["readable"], {"target_temperature": 24.5, "brightness": 80})
        int_prop = SimpleNamespace(type="uint")
        self.assertIsNone(self.client._property_value(int_prop, "-5"))
        self.assertIsNone(self.client._property_value(int_prop, True))
        self.assertIsNone(self.client._property_value(int_prop, "abc"))
        float_prop = SimpleNamespace(type="float")
        self.assertIsNone(self.client._property_value(float_prop, "nan"))
        self.assertIsNone(self.client._property_value(float_prop, False))

    def test_non_channel_device_skips_malformed_method_entries_even_with_duplicate_names(self):
        self.client._load_or_fetch_device_spec = Mock(return_value={
            "properties": [
                {"name": "on", "description": "power", "type": "bool", "rw": "rw", "range": None,
                 "method": {"siid": 2, "piid": 1}},
                {"name": "on", "description": "bad", "type": "bool", "rw": "rw", "range": None,
                 "method": 123},
                {"name": "missing_siid", "description": "bad", "type": "bool", "rw": "rw", "range": None,
                 "method": {"piid": 2}},
                {"name": "missing_piid", "description": "bad", "type": "bool", "rw": "rw", "range": None,
                 "method": {"siid": 2}},
            ],
            "actions": [
                {"name": "toggle", "description": "toggle", "method": {"siid": 2, "aiid": 1}},
                {"name": "toggle", "description": "bad", "method": ["not-a-dict"]},
                {"name": "missing_aiid", "description": "bad", "method": {"siid": 2}},
            ],
        })
        device = self.client._device_from_row({"did": "123", "model": "example.switch"})
        self.assertEqual(list(device.prop_list.keys()), ["on"])
        self.assertEqual(list(device.action_list.keys()), ["toggle"])

    async def test_set_property_guards_concurrent_logout_and_state_save_errors(self):
        # Logout clearing self.api while waiting for _api_lock must raise client error without polluting _power_states.
        async with self.client._api_lock:
            task = asyncio.create_task(self.client.control_power("123", True))
            await asyncio.sleep(0)
            self.client.api = None
            self.client._power_states.clear()
        with self.assertRaises(MiHomeClientError) as caught:
            await task
        self.assertIs(type(caught.exception), MiHomeClientError)
        self.assertIsNone(self.client.power_snapshot("123"))

        # Real logout clears auth_exists() and recreates self.api; waiting set_property must raise MiHomeAuthError
        # (for HTTP 401) and never write an internal_error or old device alias to state.json.
        self.client.api = self.cloud
        self.client.data_manager.update_state.reset_mock()
        async with self.client._api_lock:
            auth_task = asyncio.create_task(self.client.control_power("123", True, "客厅灯"))
            await asyncio.sleep(0)
            self.client.data_manager.auth_exists.return_value = False
            self.client.api = Mock()
            self.client._power_states.clear()
        with self.assertRaises(MiHomeAuthError):
            await auth_task
        self.assertIsNone(self.client.power_snapshot("123"))
        self.client.data_manager.update_state.assert_not_called()

        # Concurrent logout during pending code==1 confirmation sleep must not write old device/error back to state.
        self.client.api = self.cloud
        self.client.data_manager.auth_exists.return_value = True
        self.client.data_manager.update_state.reset_mock()
        self.cloud.set_devices_prop.return_value = {"code": 1}
        sleep_entered = asyncio.Event()
        allow_resume = asyncio.Event()

        async def sleep_during_logout(_delay):
            sleep_entered.set()
            await allow_resume.wait()

        with patch("astrbot_host.native_extensions.reality.mihome_client.asyncio.sleep", side_effect=sleep_during_logout):
            pending_task = asyncio.create_task(self.client.control_power("123.s11", True, "旧账号卧室灯"))
            await asyncio.wait_for(sleep_entered.wait(), timeout=2.0)
            async with self.client._api_lock:
                self.client.data_manager.auth_exists.return_value = False
                self.client.api = Mock()
                self.client._power_states.clear()
            allow_resume.set()
            self.assertFalse(await pending_task)
        self.assertIsNone(self.client.power_snapshot("123.s11"))
        self.client.data_manager.update_state.assert_not_called()

        # Failed write on a shared multi-channel switch marks both parent and child stale via method.
        self.client.api = self.cloud
        self.client.data_manager.auth_exists.return_value = True
        self.cloud.get_devices_list.return_value.append({"did": "123.s10", "model": "example.switch"})
        self.cloud.get_devices_prop.side_effect = lambda batch: [
            {**item, "code": 0, "value": True} for item in batch
        ]
        await self.client.refresh_power_states(self.cloud.get_devices_list.return_value)
        self.cloud.set_devices_prop.side_effect = RuntimeError("network_drop")
        with self.assertRaises(MiHomeControlError):
            await self.client.control_power("123.s10", False)
        self.assertTrue(self.client.power_snapshot("123")["stale"])
        self.assertTrue(self.client.power_snapshot("123.s10")["stale"])
        self.cloud.set_devices_prop.side_effect = None

        # Disk failure while persisting last_control_error must not invalidate an already confirmed switch write.
        self.cloud.set_devices_prop.return_value = {"code": 0}
        self.client.data_manager.update_state.side_effect = OSError("disk full")
        self.assertTrue(await self.client.control_power("123", True))
        snapshot = self.client.power_snapshot("123")
        self.assertIs(snapshot["on"], True)
        self.assertFalse(snapshot["stale"])

    async def test_pending_readback_confirmation_cannot_overwrite_a_newer_concurrent_write(self):
        self.cloud.set_devices_prop.side_effect = lambda method: (
            {"code": 1} if method["value"] is True else {"code": 0}
        )
        read_started = asyncio.Event()
        allow_read_finish = asyncio.Event()
        loop = asyncio.get_running_loop()

        def slow_read(_batch):
            loop.call_soon_threadsafe(read_started.set)
            # Wait briefly until Task B queues on _api_lock.
            fut = asyncio.run_coroutine_threadsafe(allow_read_finish.wait(), loop)
            fut.result(timeout=2.0)
            return [{**self.target, "siid": 10, "code": 0, "value": True}]

        self.cloud.get_devices_prop.side_effect = slow_read
        with patch("astrbot_host.native_extensions.reality.mihome_client.asyncio.sleep"):
            task_a = asyncio.create_task(self.client.control_power("123", True))
            await asyncio.wait_for(read_started.wait(), timeout=2.0)
            task_b = asyncio.create_task(self.client.control_power("123", False))
            await asyncio.sleep(0)
            allow_read_finish.set()
            res_a, res_b = await asyncio.gather(task_a, task_b)
        self.assertTrue(res_a)
        self.assertTrue(res_b)
        self.assertIs(self.client.power_snapshot("123")["on"], False)

    async def test_superseded_pending_write_does_not_overwrite_state_error_or_shared_cold_channel(self):
        # Case 1: Superseded code==1 write must not overwrite newer write's clean last_control_error.
        self.cloud.set_devices_prop.side_effect = lambda method: (
            {"code": 1} if method["value"] is True else {"code": 0}
        )
        sleep_entered = asyncio.Event()
        allow_resume = asyncio.Event()
        state_writes = []
        self.client.data_manager.update_state.side_effect = lambda **kw: state_writes.append(kw)

        async def wait_for_supersede(_delay):
            sleep_entered.set()
            await allow_resume.wait()

        with patch("astrbot_host.native_extensions.reality.mihome_client.asyncio.sleep", side_effect=wait_for_supersede):
            task_a = asyncio.create_task(self.client.control_power("123", True, "客厅灯"))
            await asyncio.wait_for(sleep_entered.wait(), timeout=2.0)
            self.assertTrue(await self.client.control_power("123", False, "客厅灯"))
            allow_resume.set()
            self.assertFalse(await task_a)
        self.assertIs(self.client.power_snapshot("123")["on"], False)
        self.assertEqual(state_writes, [{"last_control_error": "", "last_control_device": "客厅灯"}])

        # Case 2: Cold-start concurrent write on shared parent/child channel ("123" vs "123.s10")
        # before _power_channels is populated must track write_seq by canonical (did, siid, piid).
        self.cloud.get_devices_list.return_value.append({"did": "123.s10", "model": "example.switch"})
        self.client._power_channels.clear()
        self.client._power_states.clear()
        self.client._power_write_seqs.clear()
        sleep_entered.clear()
        allow_resume.clear()
        self.cloud.get_devices_prop.return_value = [{"did": "123", "siid": 10, "piid": 1, "code": 0, "value": True}]

        with patch("astrbot_host.native_extensions.reality.mihome_client.asyncio.sleep", side_effect=wait_for_supersede):
            child_task = asyncio.create_task(self.client.control_power("123.s10", True, "子按键"))
            await asyncio.wait_for(sleep_entered.wait(), timeout=2.0)
            self.assertTrue(await self.client.control_power("123", False, "主开关"))
            # Populate _power_channels before child_task wakes up to simulate interleaved refresh.
            self.client._power_channels[("123", "10", "1")] = ["123", "123.s10"]
            allow_resume.set()
            self.assertFalse(await child_task)
        self.assertIs(self.client.power_snapshot("123")["on"], False)
        self.assertIsNone(self.client.power_snapshot("123.s10"))

    async def test_failed_newer_power_write_supersedes_pending_readback_confirmation(self):
        # Case 1: Newer write rejected by cloud (-70404) must supersede an earlier sleeping code==1 write.
        self.cloud.set_devices_prop.side_effect = lambda method: (
            {"code": 1} if method["value"] is True else {"code": -70404}
        )
        self.cloud.get_devices_prop.return_value = [
            {"did": "123", "siid": 10, "piid": 1, "code": 0, "value": True}
        ]
        sleep_entered = asyncio.Event()
        allow_resume = asyncio.Event()
        state_writes = []
        self.client.data_manager.update_state.side_effect = lambda **kw: state_writes.append(kw)

        async def wait_for_failure(_delay):
            sleep_entered.set()
            await allow_resume.wait()

        with patch("astrbot_host.native_extensions.reality.mihome_client.asyncio.sleep", side_effect=wait_for_failure):
            task_a = asyncio.create_task(self.client.control_power("123", True, "客厅灯"))
            await asyncio.wait_for(sleep_entered.wait(), timeout=2.0)
            with self.assertRaises(MiHomeControlError):
                await self.client.control_power("123", False, "客厅灯")
            allow_resume.set()
            self.assertFalse(await task_a)

        self.assertTrue(self.client.power_snapshot("123")["stale"])
        self.assertEqual(
            state_writes,
            [{"last_control_error": "cloud_rejected:-70404", "last_control_device": "客厅灯"}],
        )

        # Case 2: Newer write failing with a transport exception also supersedes the sleeping write.
        self.client._power_states.clear()
        self.client._power_write_seqs.clear()
        state_writes.clear()
        sleep_entered.clear()
        allow_resume.clear()

        def fail_on_false(method):
            if method["value"] is True:
                return {"code": 1}
            raise RuntimeError("network_drop")

        self.cloud.set_devices_prop.side_effect = fail_on_false
        with patch("astrbot_host.native_extensions.reality.mihome_client.asyncio.sleep", side_effect=wait_for_failure):
            task_a = asyncio.create_task(self.client.control_power("123", True, "客厅灯"))
            await asyncio.wait_for(sleep_entered.wait(), timeout=2.0)
            with self.assertRaises(MiHomeControlError):
                await self.client.control_power("123", False, "客厅灯")
            allow_resume.set()
            self.assertFalse(await task_a)

        self.assertTrue(self.client.power_snapshot("123")["stale"])
        self.assertEqual(len(state_writes), 1)
        self.assertIn("内部错误", state_writes[0]["last_control_error"])

    async def test_refresh_power_states_skips_entire_shared_channel_after_concurrent_write(self):
        rows = [
            {"did": "123", "model": "example.switch"},
            {"did": "123.s10", "model": "example.switch"},
        ]
        self.cloud.get_devices_list.return_value = list(rows)

        # Case 1: Cold-start code==0 write on child card during _power_queries must not leave split parent=False/child=True.
        self.client._power_channels.clear()
        self.client._power_states.clear()
        self.client._power_write_seqs.clear()
        self.cloud.set_devices_prop.return_value = {"code": 0}
        self.cloud.get_devices_prop.return_value = [
            {"did": "123", "siid": 10, "piid": 1, "code": 0, "value": False}
        ]
        loop = asyncio.get_running_loop()
        query_entered = asyncio.Event()
        allow_query_finish = asyncio.Event()
        orig_power_queries = self.client._power_queries

        def paused_power_queries(device_rows):
            loop.call_soon_threadsafe(query_entered.set)
            fut = asyncio.run_coroutine_threadsafe(allow_query_finish.wait(), loop)
            fut.result(timeout=2.0)
            return orig_power_queries(device_rows)

        with patch.object(self.client, "_power_queries", side_effect=paused_power_queries):
            refresh_task = asyncio.create_task(self.client.refresh_power_states(rows))
            await asyncio.wait_for(query_entered.wait(), timeout=2.0)
            self.assertTrue(await self.client.control_power("123.s10", True))
            allow_query_finish.set()
            updated = await refresh_task
        self.assertEqual(updated, 0)
        self.assertIs(self.client.power_snapshot("123.s10")["on"], True)
        self.assertIsNone(self.client.power_snapshot("123"))

        # Case 2: In-flight code==1 write started during refresh_power_states skips the whole channel even before readback completes.
        self.client._power_channels.clear()
        self.client._power_states.clear()
        self.client._power_write_seqs.clear()
        query_entered.clear()
        allow_query_finish.clear()
        sleep_entered = asyncio.Event()
        allow_sleep_resume = asyncio.Event()
        read_responses = iter([
            [{"did": "123", "siid": 10, "piid": 1, "code": 0, "value": False}],
            [{"did": "123", "siid": 10, "piid": 1, "code": 0, "value": True}],
        ])
        self.cloud.set_devices_prop.return_value = {"code": 1}
        self.cloud.get_devices_prop.side_effect = lambda _batch: next(read_responses)

        async def pause_confirm(_delay):
            sleep_entered.set()
            await allow_sleep_resume.wait()

        with (
            patch.object(self.client, "_power_queries", side_effect=paused_power_queries),
            patch("astrbot_host.native_extensions.reality.mihome_client.asyncio.sleep", side_effect=pause_confirm),
        ):
            refresh_task = asyncio.create_task(self.client.refresh_power_states(rows))
            await asyncio.wait_for(query_entered.wait(), timeout=2.0)
            write_task = asyncio.create_task(self.client.control_power("123.s10", True))
            await asyncio.wait_for(sleep_entered.wait(), timeout=2.0)
            allow_query_finish.set()
            self.assertEqual(await refresh_task, 0)
            self.assertIsNone(self.client.power_snapshot("123"))
            self.assertIsNone(self.client.power_snapshot("123.s10"))
            allow_sleep_resume.set()
            self.assertTrue(await write_task)
        self.assertIs(self.client.power_snapshot("123")["on"], True)
        self.assertIs(self.client.power_snapshot("123.s10")["on"], True)

    async def test_get_devices_get_scenes_and_run_scene_guard_concurrent_logout(self):
        self.cloud.get_devices_list.return_value = [{"did": "123", "name": "客厅灯", "model": "example.switch"}]
        self.cloud.get_scenes_list = Mock(return_value=[{"scene_id": "s1", "name": "回家", "home_id": "h1"}])
        self.cloud.run_scene = Mock(return_value=False)
        self.client.data_manager.load_state = Mock(return_value={})
        self.client.data_manager.update_state.reset_mock()

        # Queued get_devices and get_scenes must raise MiHomeAuthError after logout without writing state.json.
        async with self.client._api_lock:
            devices_task = asyncio.create_task(self.client.get_devices())
            scenes_task = asyncio.create_task(self.client.get_scenes())
            await asyncio.sleep(0)
            self.client.data_manager.auth_exists.return_value = False
            self.client.api = Mock()
        with self.assertRaises(MiHomeAuthError):
            await devices_task
        with self.assertRaises(MiHomeAuthError):
            await scenes_task
        self.client.data_manager.update_state.assert_not_called()

        # Mid-flight auth loss during get_scenes and get_devices must abort before persisting cache.
        self.client.api = self.cloud
        self.client.data_manager.auth_exists.return_value = True

        def fetch_scenes_then_clear_auth():
            self.client.data_manager.auth_exists.return_value = False
            return [{"scene_id": "s1", "name": "回家", "home_id": "h1"}]

        self.cloud.get_scenes_list.side_effect = fetch_scenes_then_clear_auth
        with self.assertRaises(MiHomeAuthError):
            await self.client.get_scenes()
        self.client.data_manager.update_state.assert_not_called()

        self.client.data_manager.auth_exists.return_value = True

        def fetch_devices_then_clear_auth():
            self.client.data_manager.auth_exists.return_value = False
            return [{"did": "123", "name": "客厅灯", "model": "example.switch"}]

        self.cloud.get_devices_list.side_effect = fetch_devices_then_clear_auth
        with self.assertRaises(MiHomeAuthError):
            await self.client.get_devices()
        self.client.data_manager.update_state.assert_not_called()

        # get_scenes persists its scene cache while still holding _api_lock so logout cannot interleave before save.
        self.client.data_manager.auth_exists.return_value = True
        self.cloud.get_scenes_list.side_effect = None
        lock_held_on_save = []

        def check_lock_on_save(**kw):
            if "scenes" in kw:
                lock_held_on_save.append(self.client._api_lock.locked())
            return True

        self.client.data_manager.update_state.side_effect = check_lock_on_save
        await self.client.get_scenes()
        self.assertEqual(lock_held_on_save, [True])

        # Disk failure while persisting run_scene error must preserve MiHomeSceneError without crashing on OSError.
        self.client.data_manager.auth_exists.return_value = True
        self.client.data_manager.update_state.side_effect = OSError("disk full")
        with self.assertRaises(MiHomeSceneError):
            await self.client.run_scene("s1", "h1", "回家")
        self.client.data_manager.update_state.side_effect = None


class MiHomeControlProfileTests(unittest.IsolatedAsyncioTestCase):
    async def test_light_uses_kelvin_in_both_tool_and_panel_and_labels_its_mode(self):
        api = api_for(model="lemesh.light.wy0c24", alias="书房灯")
        profile = api.extension_device_profile("书房灯")
        fields = {item["key"]: item for item in profile["writable_properties"]}
        color = fields["color_temperature"]
        self.assertEqual((color["minimum"], color["maximum"], color["unit"]), (2700, 6500, "K"))
        self.assertEqual(fields["mode"]["value_labels"]["9"], "阅读")
        verb, _, kelvin = _parse_verb({"action":"set_color_temperature", "value":"4000"})
        await api.extension_device_action("书房灯", verb, kelvin)
        await api.extension_device_action("书房灯", "set_mode", "阅读")
        await api.extension_device_action("书房灯", "color_temperature", "3200")
        with self.assertRaises(WebAPIError):
            await api.extension_device_action("书房灯", verb, 100)
        with self.assertRaises(NativeRealityError):
            _parse_verb({"action":"set_brightness", "value":"4000"})
        self.assertEqual(api._client.calls, [("set_property", AC_DID, "color_temperature", 4000),
            ("set_property", AC_DID, "mode", 9), ("set_property", AC_DID, "color_temperature", 3200)])

    async def test_decimal_temperatures_and_enumerations_follow_the_exact_model(self):
        for model, step, cooling in [("iot.acpartner.x2", 1, 0), ("xiaomi.airc.h69h00", 0.5, 2)]:
            api = api_for(model=model)
            fields = {p["key"]: p for p in api.extension_device_profile("客厅空调")["writable_properties"]}
            self.assertEqual(fields["target_temperature"]["step"], step)
            self.assertEqual((await api.extension_device_action("客厅空调", "模式", "制冷"))["value"], cooling)
            self.assertEqual((await api.extension_device_action("客厅空调", "风速", "自动"))["value"], 0)
        self.assertEqual((await api.extension_device_action("客厅空调", "温度", "25.5"))["value"], 25.5)

    async def test_speaker_clock_is_not_exposed_as_a_power_switch(self):
        api = api_for(model="xiaomi.wifispeaker.l15a", alias="音箱")
        self.assertFalse(api.extension_device_profile("音箱")["power_supported"])
        with self.assertRaises(WebAPIError):
            await api.extension_control_power("音箱", True)
        await api.extension_device_action("音箱", "音量", "0")
        await api.extension_device_action("音箱", "静音", "关")
        self.assertEqual(api._client.calls, [("set_property", AC_DID, "volume", 0),
                                             ("set_property", AC_DID, "mute", False)])

    async def test_sync_does_not_reauthorize_an_existing_alias_on_new_profile_match(self):
        api = api_for(allowed=())
        api._persist_config = _keep_config
        await api._auto_assign_aliases([{"did": AC_DID, "model": "iot.acpartner.x2"}])
        self.assertEqual(api._tool_settings()["control_tool"]["allowed_devices"], [])

    async def test_sync_derives_missing_aliases_from_cloud_names(self):
        api = api_for()
        api._mapping_snapshot = lambda: ({}, {}, [])
        api._persist_config = _keep_config
        changed = await api._auto_assign_aliases([
            {"did": "1", "name": "卧室灯开关"},
            {"did": "2", "name": "排插"},
            {"did": "3", "name": "排插"},
        ])
        self.assertTrue(changed)
        mapping = json.loads(api.plugin.mihome_config["device_map"])
        self.assertEqual(mapping, {"卧室灯开关": "1", "排插": "2", "排插 2": "3"})

        api._mapping_snapshot = lambda: (mapping, {}, [])
        self.assertFalse(await api._auto_assign_aliases([{"did": "1", "name": "改过的名字"}]),
                         "已有别名的设备不能被自动改名")

    async def test_sync_fills_the_profile_category_and_the_power_whitelist(self):
        api = api_for()
        api._mapping_snapshot = lambda: ({}, {}, [])
        api._persist_config = _keep_config
        await api._auto_assign_aliases([{"did": AC_DID, "name": "远程空调", "model": AC_MODEL}])
        config = api.plugin.mihome_config
        self.assertEqual(json.loads(config["device_category_map"]), {"远程空调": "空调类别"})
        self.assertIn("远程空调", config["control_tool"]["allowed_devices"])
        self.assertTrue(config["control_tool"]["enable"])

    async def test_ir_devices_are_never_auto_allowlisted(self):
        api = api_for()
        api._mapping_snapshot = lambda: ({}, {}, [])
        api._persist_config = _keep_config
        await api._auto_assign_aliases([{"did": "ir.1234", "name": "客厅电视", "model": "miir.tv"}])
        self.assertNotIn("客厅电视", api.plugin.mihome_config["control_tool"]["allowed_devices"])

    async def test_inspect_exposes_the_profile_chinese_names(self):
        profile = api_for().extension_device_profile("客厅空调")
        self.assertEqual(profile["model"], AC_MODEL)
        self.assertTrue(profile["direct_control_supported"])
        names = [item["name"] for item in profile["writable_properties"]]
        self.assertIn("温度", names)
        self.assertIn("模式", names)
        self.assertIn("开关", names)
        self.assertIn("target_temperature", [item["key"] for item in profile["writable_properties"]])
        self.assertTrue(any(item["name"] for item in profile["readable_properties"]))

    async def test_a_chinese_property_name_folds_into_the_cloud_key(self):
        api = api_for()
        receipt = await api.extension_device_action("客厅空调", "温度", "26")
        self.assertEqual(receipt["property"], "target_temperature")
        self.assertEqual(receipt["value"], 26)
        self.assertTrue(receipt["confirmed"])
        self.assertEqual(api._client.calls, [("set_property", AC_DID, "target_temperature", 26)])

    async def test_a_chinese_value_folds_through_the_value_map(self):
        api = api_for()
        await api.extension_device_action("客厅空调", "模式", "制冷")
        self.assertEqual(api._client.calls, [("set_property", AC_DID, "mode", 1)])

    async def test_a_name_the_profile_never_declared_is_refused(self):
        api = api_for()
        with self.assertRaises(WebAPIError) as caught:
            await api.extension_device_action("客厅空调", "起飞", "现在")
        self.assertEqual(caught.exception.status_code, 403)
        self.assertEqual(api._client.calls, [], "被拒绝的名称不能触达设备")

    async def test_admin_only_refuses_the_native_model_call(self):
        api = api_for(admin_only=True)
        with self.assertRaises(WebAPIError) as caught:
            await api.extension_device_action("客厅空调", "温度", "26", native=True)
        self.assertEqual(caught.exception.status_code, 403)
        self.assertIn("核心管理员", str(caught.exception.message))
        self.assertEqual(api._client.calls, [])

    async def test_a_core_administrator_window_may_still_control(self):
        api = api_for(admin_only=True)
        api._is_core_admin = lambda actor: (actor or {}).get("subject_id") == "admin-1"
        receipt = await api.extension_device_action(
            "客厅空调", "温度", "26", native=True, actor={"subject_id": "admin-1", "kind": "human"})
        self.assertTrue(receipt["confirmed"])
        self.assertEqual(api._client.calls, [("set_property", AC_DID, "target_temperature", 26)])

    async def test_an_unmapped_alias_cannot_be_inspected(self):
        api = api_for()
        with self.assertRaises(WebAPIError) as caught:
            api.extension_device_profile("不存在的设备")
        self.assertEqual(caught.exception.status_code, 404)

    async def test_profile_action_enforces_numeric_ranges_enums_and_power_support(self):
        light = api_for(model="lemesh.light.wy0c24", alias="书房灯")
        for action, bad_value in [
            ("color_temperature", "99999"),
            ("color_temperature", "100"),
            ("色温", "99999"),
            ("色温", "2699"),
            ("色温", "6501"),
            ("亮度", "0"),
            ("亮度", "101"),
            ("brightness", True),
            ("brightness", float("nan")),
            ("mode", "乱编模式"),
            ("模式", "乱编模式"),
            ("模式", "999"),
            ("模式", "开"),
            ("set_mode", "乱编模式"),
            ("夜灯", "乱编"),
        ]:
            with self.assertRaises(WebAPIError, msg=f"{action}={bad_value!r}") as caught:
                await light.extension_device_action("书房灯", action, bad_value)
            self.assertEqual(caught.exception.status_code, 400, f"{action}={bad_value!r}")
        self.assertEqual(light._client.calls, [])

        ac_half = api_for(model="xiaomi.airc.h69h00", alias="卧室空调")
        for action, bad_value in [
            ("温度", "99"),
            ("target_temperature", "15"),
            ("温度", "25.3"),
            ("温度", float("inf")),
            ("模式", "乱编模式"),
            ("模式", "开"),
            ("风速", "九档"),
        ]:
            with self.assertRaises(WebAPIError, msg=f"{action}={bad_value!r}") as caught:
                await ac_half.extension_device_action("卧室空调", action, bad_value)
            self.assertEqual(caught.exception.status_code, 400)
        self.assertEqual(ac_half._client.calls, [])

        ac_int = api_for(model="iot.acpartner.x2", alias="客厅空调")
        with self.assertRaises(WebAPIError) as caught:
            await ac_int.extension_device_action("客厅空调", "温度", "25.5")
        self.assertEqual(caught.exception.status_code, 400)
        with self.assertRaises(WebAPIError) as caught:
            await ac_int.extension_device_action("客厅空调", "开关", "乱编")
        self.assertEqual(caught.exception.status_code, 400)
        self.assertEqual((await ac_int.extension_device_action("客厅空调", "开关", "开"))["value"], True)
        self.assertEqual(ac_int._client.calls, [("set_property", AC_DID, "on", True)])

        speaker = api_for(model="xiaomi.wifispeaker.l15a", alias="音箱")
        for action, bad_value in [("音量", "-50"), ("volume", "101"), ("开关", "开"), ("on", True), ("静音", "乱编")]:
            with self.assertRaises(WebAPIError, msg=f"{action}={bad_value!r}") as caught:
                await speaker.extension_device_action("音箱", action, bad_value)
            self.assertEqual(caught.exception.status_code, 400)
        self.assertEqual(speaker._client.calls, [])

        vacuum = api_for(model="xiaomi.vacuum.ov21cn", alias="扫地机")
        with self.assertRaises(WebAPIError) as caught:
            await vacuum.extension_device_action("扫地机", "音量", "-50")
        self.assertEqual(caught.exception.status_code, 400)
        self.assertEqual((await vacuum.extension_device_action("扫地机", "音量", "50"))["value"], 50)

        kettle = api_for(model="xiaomi.kettle.ym3pro", alias="水壶")
        with self.assertRaises(WebAPIError) as caught:
            await kettle.extension_device_action("水壶", "温度", "120")
        self.assertEqual(caught.exception.status_code, 400)
        self.assertEqual((await kettle.extension_device_action("水壶", "温度", "85"))["value"], 85)

        viomi = api_for(model="viomi.aircondition.y71", alias="主卧空调")
        viomi_fields = {item["key"]: item for item in viomi.extension_device_profile("主卧空调")["writable_properties"]}
        self.assertEqual(viomi_fields["target_temperature"]["step"], 0.5)
        with self.assertRaises(WebAPIError) as caught:
            await viomi.extension_device_action("主卧空调", "温度", "99")
        self.assertEqual(caught.exception.status_code, 400)
        with self.assertRaises(WebAPIError) as caught:
            await viomi.extension_device_action("主卧空调", "温度", "24.3")
        self.assertEqual(caught.exception.status_code, 400)
        self.assertEqual((await viomi.extension_device_action("主卧空调", "温度", "24.5"))["value"], 24.5)

        fryer = api_for(model="careli.fryer.maf07c", alias="炸锅")
        fryer_fields = {item["key"]: item for item in fryer.extension_device_profile("炸锅")["writable_properties"]}
        self.assertEqual(fryer_fields["target_temperature"]["step"], 5)
        self.assertEqual(fryer_fields["cooking_weight"]["step"], 100)
        for action, bad_value in [("温度", "183"), ("重量", "123")]:
            with self.assertRaises(WebAPIError) as caught:
                await fryer.extension_device_action("炸锅", action, bad_value)
            self.assertEqual(caught.exception.status_code, 400)
        self.assertEqual((await fryer.extension_device_action("炸锅", "温度", "180"))["value"], 180)
        self.assertEqual((await fryer.extension_device_action("炸锅", "重量", "500"))["value"], 500)

    async def test_valid_value_map_modes_across_models_and_categories_are_preserved(self):
        cases = [
            (api_for(model="careli.fryer.maf07c", alias="炸锅"), "炸锅", "模式",
             [("蛋糕", 8), ("羊排", 4), ("红薯", 7), ("手动模式", 0)]),
            (api_for(model="deerma.mfcp.v3", alias="料理锅"), "料理锅", "模式",
             [("安全模式", 7), ("食谱", 8), ("预约模式", 9)]),
            (api_for(model="xiaomi.vacuum.ov21cn", alias="扫地机"), "扫地机", "清扫方式",
             [("建图", 2), ("定制清扫", 5), ("指哪扫哪", 6), ("AI托管清扫", 11)]),
            (api_for(model="", category=CATEGORY_AC, alias="次卧空调"), "次卧空调", "模式",
             [("除湿", "dry"), ("送风", "fan")]),
            (api_for(model="", category=CATEGORY_VACUUM, alias="通用扫地机"), "通用扫地机", "清扫方式",
             [("定制清扫", 5), ("指哪扫哪", 6)]),
        ]
        for api, alias, prop_name, valid_pairs in cases:
            for label, expected in valid_pairs:
                receipt = await api.extension_device_action(alias, prop_name, label)
                self.assertEqual(receipt["value"], expected, f"{alias} {prop_name}={label}")
            with self.assertRaises(WebAPIError) as caught:
                await api.extension_device_action(alias, prop_name, "乱编模式")
            self.assertEqual(caught.exception.status_code, 400)
        # set_mode verb on generic AC category also allows value_map modes outside help_examples.
        generic_ac = api_for(model="", category=CATEGORY_AC, alias="次卧空调")
        self.assertEqual((await generic_ac.extension_device_action("次卧空调", "set_mode", "送风"))["value"], "fan")

        # Properties with property_value_map must not fall back to flat value_map labels of other properties,
        # while explicit property_value_aliases remain accepted.
        fryer = api_for(model="careli.fryer.maf07c", alias="炸锅")
        with self.assertRaises(WebAPIError) as caught:
            await fryer.extension_device_action("炸锅", "模式", "脆烤")
        self.assertEqual(caught.exception.status_code, 400)
        vacuum = api_for(model="xiaomi.vacuum.ov21cn", alias="扫地机")
        with self.assertRaises(WebAPIError) as caught:
            await vacuum.extension_device_action("扫地机", "模式", "仅扫地")
        self.assertEqual(caught.exception.status_code, 400)
        purifier = api_for(model="zhimi.airp.rma3", alias="净化器")
        self.assertEqual((await purifier.extension_device_action("净化器", "屏幕", "亮"))["value"], 2)
        with self.assertRaises(WebAPIError) as caught:
            await purifier.extension_device_action("净化器", "屏幕", "自动")
        self.assertEqual(caught.exception.status_code, 400)

        # CATEGORY_PURIFIER boolean switches fold 开/关 to bool and reject invalid strings.
        generic_purifier = api_for(model="", category=CATEGORY_PURIFIER, alias="通用净化器")
        self.assertIs((await generic_purifier.extension_device_action("通用净化器", "童锁", "开"))["value"], True)
        with self.assertRaises(WebAPIError) as caught:
            await generic_purifier.extension_device_action("通用净化器", "童锁", "乱编")
        self.assertEqual(caught.exception.status_code, 400)

        # Integer properties from help_hints accept exact whole-number floats like 26.0 consistently.
        ac_hint = api_for(model=AC_MODEL, alias="客厅空调")
        self.assertEqual((await ac_hint.extension_device_action("客厅空调", "温度", 26.0))["value"], 26)
        with self.assertRaises(WebAPIError) as caught:
            await ac_hint.extension_device_action("客厅空调", "温度", 25.5)
        self.assertEqual(caught.exception.status_code, 400)

        # Category-only fallback profiles (unlisted models) must not over-block valid MIoT values.
        unlisted_ac = api_for(model="", category=CATEGORY_AC, alias="未收录空调")
        self.assertEqual((await unlisted_ac.extension_device_action("未收录空调", "模式", "2"))["value"], 2)
        self.assertEqual((await unlisted_ac.extension_device_action("未收录空调", "温度", "25.5"))["value"], 25.5)
        self.assertEqual((await unlisted_ac.extension_device_action("未收录空调", "温度", "31"))["value"], 31)
        self.assertIs((await unlisted_ac.extension_device_action("未收录空调", "扫风", "开扫风"))["value"], True)
        self.assertIs((await unlisted_ac.extension_device_action("未收录空调", "扫风", "关扫风"))["value"], False)
        # Verify every explicit boolean alias declared across all CATEGORY_PROFILES resolves on its boolean field.
        for cat_name, prof in CATEGORY_PROFILES.items():
            bool_aliases = {k: v for k, v in prof.get("value_map", {}).items() if isinstance(v, bool)}
            if not bool_aliases:
                continue
            cat_api = api_for(model="", category=cat_name, alias="设备")
            cat_profile = cat_api.extension_device_profile("设备")
            bool_fields = [
                field for field in cat_profile["writable_properties"]
                if cat_api._is_bool_select_field(model="", category=cat_name, key=field["key"], field=field)
            ]
            for label, expected in bool_aliases.items():
                matched = False
                for field in bool_fields:
                    folded = cat_api._device_value(
                        model="", category=cat_name, key=field["key"], value=label, is_bool=True
                    )
                    if folded is expected:
                        self.assertIs(cat_api._validate_profile_property_value(cat_profile, field["key"], folded), expected)
                        matched = True
                self.assertTrue(matched, f"{cat_name} boolean alias {label!r} not accepted by any boolean field")
        unlisted_fan = api_for(model="", category=CATEGORY_FAN, alias="未收录风扇")
        self.assertEqual((await unlisted_fan.extension_device_action("未收录风扇", "模式", "0"))["value"], 0)
        unlisted_speaker = api_for(model="", category=CATEGORY_SPEAKER, alias="未收录音箱")
        self.assertEqual((await unlisted_speaker.extension_device_action("未收录音箱", "音量", "0"))["value"], 0)
        unlisted_heater = api_for(model="", category=CATEGORY_WATER_HEATER, alias="未收录热水器")
        self.assertEqual((await unlisted_heater.extension_device_action("未收录热水器", "温度", "35"))["value"], 35)
        self.assertEqual((await unlisted_heater.extension_device_action("未收录热水器", "温度", "100"))["value"], 100)
        unlisted_vacuum = api_for(model="", category=CATEGORY_VACUUM, alias="未收录扫地机")
        self.assertEqual((await unlisted_vacuum.extension_device_action("未收录扫地机", "清扫方式", "11"))["value"], 11)

        # All boolean switch properties (power and non-power) accept standard boolean string forms.
        light = api_for(model="lemesh.light.wy0c24", alias="书房灯")
        for raw, expected in [("true", True), ("false", False), ("1", True), ("0", False),
                              ("on", True), ("off", False), ("开启", True), ("关闭", False)]:
            self.assertIs((await light.extension_device_action("书房灯", "夜灯", raw))["value"], expected)
        speaker = api_for(model="xiaomi.wifispeaker.l15a", alias="音箱")
        for raw, expected in [("true", True), ("false", False), ("1", True), ("0", False), ("开启", True), ("关闭", False)]:
            self.assertIs((await speaker.extension_device_action("音箱", "静音", raw))["value"], expected)
        ac_switch = api_for(model="iot.acpartner.x2", alias="客厅空调")
        self.assertIs((await ac_switch.extension_device_action("客厅空调", "开关", "1"))["value"], True)
        self.assertIs((await ac_switch.extension_device_action("客厅空调", "开关", "0"))["value"], False)

        # Numeric properties must not fall back to unrelated flat value_map or GLOBAL_VAL_MAP labels.
        for api_inst, alias, prop_name, bad_label in [
            (api_for(model="zhimi.airp.rma3", alias="净化器"), "净化器", "风速", "睡眠"),
            (api_for(model="zhimi.airp.rma3", alias="净化器"), "净化器", "风速", "息屏"),
            (api_for(model="careli.fryer.maf07c", alias="炸锅"), "炸锅", "时间", "牛排"),
            (api_for(model="xiaomi.vacuum.ov21cn", alias="扫地机"), "扫地机", "音量", "仅拖地"),
            (api_for(model="deerma.mfcp.v3", alias="料理锅"), "料理锅", "火力", "煮粥"),
            (api_for(model="lemesh.light.wy0c24", alias="书房灯"), "书房灯", "亮度", "二档"),
        ]:
            with self.assertRaises(WebAPIError, msg=f"{alias} {prop_name}={bad_label}") as caught:
                await api_inst.extension_device_action(alias, prop_name, bad_label)
            self.assertEqual(caught.exception.status_code, 400)

        # Illustrative non-boolean help_examples without property_value_map must not reject other values.
        synthetic_profile = {
            "model": "",
            "category": CATEGORY_NONE,
            "power_supported": True,
            "writable_properties": [{"key": "custom_mode", "name": "模式", "kind": "select", "options": ["标准", "节能"]}],
        }
        self.assertEqual(
            generic_ac._validate_profile_property_value(synthetic_profile, "custom_mode", "夜间"),
            "夜间",
        )

        # Every declared property_value_map entry across all models and categories passes validation.
        for model_name, prof in MODEL_PROFILES.items():
            if not prof.get("property_value_map"):
                continue
            api = api_for(model=model_name, alias="设备")
            profile = api.extension_device_profile("设备")
            for prop_key, mapping in prof["property_value_map"].items():
                for label, expected in mapping.items():
                    folded = api._device_value(model=model_name, category=profile["category"], key=prop_key, value=label)
                    self.assertEqual(api._validate_profile_property_value(profile, prop_key, folded), expected)
        for cat_name, prof in CATEGORY_PROFILES.items():
            if not prof.get("property_value_map"):
                continue
            api = api_for(model="", category=cat_name, alias="设备")
            profile = api.extension_device_profile("设备")
            for prop_key, mapping in prof["property_value_map"].items():
                for label, expected in mapping.items():
                    folded = api._device_value(model="", category=cat_name, key=prop_key, value=label)
                    self.assertEqual(api._validate_profile_property_value(profile, prop_key, folded), expected)


if __name__ == "__main__":
    unittest.main()
