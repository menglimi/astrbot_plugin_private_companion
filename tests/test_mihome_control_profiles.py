"""Mi Home control follows the reference plugin: profile-declared names only."""

import asyncio
import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from astrbot_host.native_extensions.reality.mihome_client import MiHomeClient, MiHomeControlError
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


def api_for(*, admin_only=False, allowed=None, model=AC_MODEL, alias="客厅空调"):
    if allowed is None:
        allowed = (alias,)
    api = object.__new__(MiHomeWebAPI)
    config = {
        "enabled": True,
        "device_map": json.dumps({alias: AC_DID}, ensure_ascii=False),
        "device_category_map": "{}",
        "control_tool": {"enable": True, "admin_only": admin_only, "allowed_devices": list(allowed)},
        "enable_readonly_tool": True,
        "scene_tool": {"enable": False, "admin_only": True},
    }
    api.plugin = SimpleNamespace(mihome_config=config, client=FakeClient(),
                                 data_manager=SimpleNamespace(auth_exists=lambda: True))
    api._operation_lock = asyncio.Lock()
    api._cached_device_rows = lambda: [
        {"did": AC_DID, "model": model, "name": alias, "aliases": [alias]}]
    api._mapping_snapshot = lambda: ({alias: AC_DID}, {}, [])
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


if __name__ == "__main__":
    unittest.main()
