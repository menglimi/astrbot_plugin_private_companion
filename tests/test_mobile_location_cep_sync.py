"""Regression tests for mobile location CEP replay, AMap enrichment re-emission,
heartbeat propagation, and IntegrationRegistry.get_device_context() pull.

Synthetic ids and generic cities only.
"""

from __future__ import annotations

import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

from tests.test_mobile_location_chain import _ensure_astrbot_stubs

if "astrbot" not in sys.modules:
    _ensure_astrbot_stubs()

from astrbot_host.extension_bus import CompanionExtensionBus
from astrbot_host.integration_registry import UnifiedCompanionExtensionAPI
from astrbot_host.native_extensions.reality.mobile_gateway import (
    MobileGatewayMixin,
    _MobileRequestState,
    _mobile_request_state,
)


class _GatewayCepHarness(MobileGatewayMixin):
    def __init__(self, data_dir: Path, bus: CompanionExtensionBus):
        self.data_dir = data_dir
        self._bus = bus
        self._cfg = {
            "mobile.enabled": True,
            "mobile.host": "127.0.0.1",
            "mobile.port": 6322,
            "mobile.pairing_token": "cep-location-sync-pairing-token-123456",
            "mobile.allowed_user_id": "20001",
            "mobile.session_ttl_hours": 168,
            "mobile.location_ttl_seconds": 1800,
            "mobile.amap_reverse_geocode_enabled": True,
            "mobile.amap_api_key": "test-amap-key",
        }
        self._host_api = NS(
            extension_bus=bus,
            reality_mobile_context=lambda uid: {
                "schema": "companion.reality-mobile-context.v1",
                "user_id": uid,
                "subject_ref": f"subject:user:{uid}",
                "context_key": f"ctx-{uid}",
                "snapshot_authorized": True,
            },
            mobile_persona_read=lambda uid: {"bot_name": "小禾"},
        )
        self._mobile_gateway_init()

    def _cfg_bool(self, key, default=False):
        return bool(self._cfg.get(key, default))

    def _cfg_str(self, key, default=""):
        return str(self._cfg.get(key, default))

    def _cfg_int(self, key, default=0, minimum=None, maximum=None):
        val = int(self._cfg.get(key, default))
        if minimum is not None:
            val = max(minimum, val)
        if maximum is not None:
            val = min(maximum, val)
        return val

    def v2_host_api(self):
        return self._host_api

    def _user(self, uid, create=False):
        return {"user_id": uid, "bot_name": "小禾"}

    async def call(self, handler, *, token: str = "", payload: dict | None = None):
        headers = {"authorization": f"Bearer {token}"} if token else {}
        state = _MobileRequestState(
            headers=headers,
            host="127.0.0.1:6322",
            remote_addr="127.0.0.1",
            payload=dict(payload or {}),
        )
        tok = _mobile_request_state.set(state)
        try:
            return await handler()
        finally:
            _mobile_request_state.reset(tok)


class MobileLocationCepSyncTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="pc-mob-cep-sync-")
        self.addCleanup(self._tmp.cleanup)
        self.data_dir = Path(self._tmp.name)

    def _seed_location(self, gw: _GatewayCepHarness, *, uid: str = "20001", lat: float = 30.2741, lng: float = 120.1551, amap: dict | None = None) -> None:
        now = time.time()
        gw._mobile_sessions[gw._mobile_token_key("a" * 64)] = {
            "user_id": uid,
            "device_id": "dev-1",
            "device_name": "TestPhone",
            "created_at": now - 60,
            "last_seen_at": now,
            "expires_at": now + 86400,
            "pairing_hash": gw._mobile_pairing_scope_hash(),
            "snapshot_session_ref": "sess:1",
            "snapshot_subject_ref": f"subject:user:{uid}",
            "snapshot_context_key": f"ctx-{uid}",
        }
        item: dict = {
            "latitude": lat,
            "longitude": lng,
            "accuracy_m": 4.0,
            "altitude_m": 12.0,
            "speed_mps": 0.0,
            "bearing": None,
            "label": "",
            "place": {"matched": False, "name": "", "kind": ""},
            "captured_at": now,
            "received_at": now,
            "arrived_at": now,
            "_seq": 1,
            "_source_session_ref": "sess:1",
        }
        if amap:
            item["amap"] = dict(amap)
        gw._mobile_locations[uid] = item

    async def test_amap_enrichment_reemits_device_context_updated(self) -> None:
        bus = CompanionExtensionBus()
        received: list[dict] = []
        bus.events.subscribe("device.context_updated", lambda payload: received.append(dict(payload)), subscriber_id="test_map")

        gw = _GatewayCepHarness(self.data_dir, bus)
        self._seed_location(gw, lat=30.2741, lng=120.1551, amap=None)
        grid_key = gw._mobile_amap_grid_key(30.2741, 120.1551)
        ok = gw._apply_mobile_amap_result(
            grid_key,
            {
                "province": "浙江省",
                "city": "杭州市",
                "district": "西湖区",
                "area_label": "浙江省·杭州市·西湖区",
            },
            user_id="20001",
            expected_seq=1,
        )
        self.assertTrue(ok)
        # Allow scheduled emit_nowait coroutine to run
        import asyncio
        await asyncio.sleep(0.05)
        self.assertTrue(received, "AMap enrichment must re-emit device.context_updated to CEP subscribers")
        loc = received[-1].get("location") or {}
        amap_out = (loc.get("place") or {}).get("amap") or {}
        self.assertEqual(amap_out.get("city"), "杭州市")
        self.assertEqual(amap_out.get("district"), "西湖区")

    async def test_replay_restored_locations_and_registry_get_device_context(self) -> None:
        bus = CompanionExtensionBus()
        received: list[dict] = []
        bus.events.subscribe("device.context_updated", lambda payload: received.append(dict(payload)), subscriber_id="test_map")

        gw = _GatewayCepHarness(self.data_dir, bus)
        self._seed_location(
            gw,
            lat=32.0603,
            lng=118.7969,
            amap={"province": "江苏省", "city": "南京市", "district": "玄武区", "area_label": "江苏省·南京市·玄武区"},
        )
        emitted = gw._mobile_replay_restored_locations()
        self.assertEqual(emitted, 1)
        import asyncio
        await asyncio.sleep(0.05)
        self.assertTrue(received)
        self.assertEqual(received[-1]["user_id"], "20001")
        self.assertEqual(((received[-1]["location"].get("place") or {}).get("amap") or {}).get("city"), "南京市")

        # UnifiedCompanionExtensionAPI.get_device_context requires a registered extension bound to the authorized account!
        native_ext = NS(active_service=lambda name: gw if name == "reality" else None)
        controller = NS(_terminated=False, native_extensions=native_ext, context=NS(), session=None)
        api = UnifiedCompanionExtensionAPI(controller)
        unreg = api.get_device_context(user_id="20001")
        self.assertFalse(unreg.get("available"))
        self.assertEqual(unreg.get("error"), "unregistered_extension")

        api.register_extension(
            "ext_location_sync",
            capabilities=("device_context.read",),
            authorized_accounts=("20001",),
        )
        pulled = api.get_device_context(user_id="20001", extension_id="ext_location_sync")
        self.assertTrue(pulled.get("ok"))
        self.assertTrue(pulled.get("available"))
        self.assertEqual(pulled.get("user_id"), "20001")
        self.assertTrue((pulled.get("location") or {}).get("available"))
        self.assertEqual((((pulled["location"].get("place") or {}).get("amap") or {}).get("city")), "南京市")

        # Heartbeat also refreshes and re-emits device.context_updated
        before_cnt = len(received)
        body, status = await gw.call(gw.mobile_location_heartbeat, token="a" * 64, payload={})
        self.assertEqual(status, 200)
        self.assertTrue(body.get("ok"))
        await asyncio.sleep(0.05)
        self.assertGreater(len(received), before_cnt)


if __name__ == "__main__":
    unittest.main()
