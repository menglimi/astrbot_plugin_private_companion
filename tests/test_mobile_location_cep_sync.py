"""Regression tests for mobile location CEP replay, AMap enrichment re-emission,
heartbeat propagation, and IntegrationRegistry.get_device_context() pull.

Synthetic ids and generic cities only.
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

from tests.test_mobile_location_chain import _ensure_astrbot_stubs

if "astrbot" not in sys.modules:
    _ensure_astrbot_stubs()

from astrbot_host.extension_bus import CompanionExtensionBus
from astrbot_host.integration_registry import UnifiedCompanionExtensionAPI
from astrbot_host.native_extensions.reality import mobile_gateway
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

        # UnifiedCompanionExtensionAPI.get_device_context requires host-granted account scope AND per-call extension_token!
        native_ext = NS(active_service=lambda name: gw if name == "reality" else None)
        controller = NS(_terminated=False, native_extensions=native_ext, context=NS(), session=None)
        api = UnifiedCompanionExtensionAPI(controller, claim=True)
        unreg = api.get_device_context(user_id="20001")
        self.assertFalse(unreg.get("available"))
        self.assertEqual(unreg.get("error"), "unregistered_extension")

        ext_tok = api.register_extension(
            "ext_location_sync",
            capabilities=("device_context.read",),
        )
        api.grant_extension_accounts(
            "ext_location_sync",
            ("20001",),
            host_grant_authority=controller._cep_v2_grant_authority,
        )
        missing_tok = api.get_device_context(user_id="20001", extension_id="ext_location_sync")
        self.assertFalse(missing_tok.get("available"))
        self.assertEqual(missing_tok.get("error"), "extension_credential_required")

        pulled = api.get_device_context(
            user_id="20001",
            extension_id="ext_location_sync",
            extension_token=ext_tok,
        )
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

    async def test_async_reemitted_location_carries_realtime_trip_across_amap_heartbeat_and_restart(self) -> None:
        bus = CompanionExtensionBus()
        received: list[dict] = []
        bus.events.subscribe(
            "device.context_updated",
            lambda payload: received.append(dict(payload)),
            subscriber_id="test_realtime_trip",
        )

        gw = _GatewayCepHarness(self.data_dir, bus)
        pair, pair_status = await gw.call(
            gw.mobile_pair,
            token=gw._cfg["mobile.pairing_token"],
            payload={"user_id": "20001", "device_name": "TripPhone"},
        )
        self.assertEqual(pair_status, 200)
        session_token = pair["data"]["session_token"]

        release_amap = asyncio.Event()
        amap_result = {
            "province": "浙江省",
            "city": "杭州市",
            "district": "西湖区",
            "area_label": "浙江省·杭州市·西湖区",
        }

        async def delayed_reverse_geocode(lat, lon, **_kwargs):
            await release_amap.wait()
            return dict(amap_result)

        with patch.object(mobile_gateway, "reverse_geocode", side_effect=delayed_reverse_geocode):
            resp, status = await gw.call(
                gw.mobile_location,
                token=session_token,
                payload={
                    "latitude": 30.2741,
                    "longitude": 120.1551,
                    "travel": {
                        "active": True,
                        "current_phase": "en_route",
                        "mode": "driving",
                        "destination": "西湖景区",
                        "eta_minutes": 18,
                        "eta_source": "amap_nav",
                        "progress_pct": 45,
                    },
                },
            )
            self.assertEqual(status, 200)
            self.assertTrue(resp["ok"])
            await asyncio.sleep(0.03)
            # Initial synchronous emission carries realtime trip (before AMap finishes)
            self.assertGreaterEqual(len(received), 1)
            self.assertTrue(received[-1]["travel"]["active"])
            self.assertEqual(received[-1]["travel"]["destination"], "西湖景区")
            self.assertEqual(received[-1]["travel"]["eta_minutes"], 18)
            self.assertEqual(received[-1]["travel"]["eta_source"], "amap")
            initial_count = len(received)

            # Release delayed async AMap reverse geocode; re-emitted event MUST preserve realtime trip!
            release_amap.set()
            notify_task = gw._mobile_location_notify_tasks.get("20001")
            if notify_task is not None:
                await notify_task
            await asyncio.sleep(0.05)

        self.assertGreater(len(received), initial_count)
        async_ev = received[-1]
        self.assertEqual((((async_ev["location"].get("place") or {}).get("amap") or {}).get("city")), "杭州市")
        self.assertTrue(async_ev["travel"]["active"])
        self.assertEqual(async_ev["travel"]["mode"], "driving")
        self.assertEqual(async_ev["travel"]["destination"], "西湖景区")
        self.assertEqual(async_ev["travel"]["eta_minutes"], 18)
        self.assertEqual(async_ev["travel"]["eta_source"], "amap")
        self.assertEqual(async_ev["travel"]["progress_pct"], 45.0)

        # Heartbeat re-emission also preserves the same realtime trip
        before_hb = len(received)
        hb_body, hb_status = await gw.call(gw.mobile_location_heartbeat, token=session_token, payload={})
        self.assertEqual(hb_status, 200)
        self.assertTrue(hb_body["ok"])
        await asyncio.sleep(0.05)
        self.assertGreater(len(received), before_hb)
        self.assertTrue(received[-1]["travel"]["active"])
        self.assertEqual(received[-1]["travel"]["destination"], "西湖景区")
        self.assertEqual(received[-1]["travel"]["eta_minutes"], 18)

        # Restart replay & pull snapshot also preserve BOTH persisted AMap AND persisted realtime trip!
        bus2 = CompanionExtensionBus()
        replayed: list[dict] = []
        bus2.events.subscribe(
            "device.context_updated",
            lambda payload: replayed.append(dict(payload)),
            subscriber_id="test_replay_trip",
        )
        restarted = _GatewayCepHarness(self.data_dir, bus2)
        self.assertEqual(restarted._mobile_load_persisted_state(), (1, 1))
        self.assertEqual(restarted._mobile_replay_restored_locations(), 1)
        await asyncio.sleep(0.05)
        self.assertEqual(len(replayed), 1)
        self.assertEqual((((replayed[0]["location"].get("place") or {}).get("amap") or {}).get("city")), "杭州市")
        self.assertTrue(replayed[0]["travel"]["active"])
        self.assertEqual(replayed[0]["travel"]["destination"], "西湖景区")
        self.assertEqual(replayed[0]["travel"]["eta_minutes"], 18)

        pulled_snap = restarted.mobile_device_context_snapshot("20001")
        self.assertTrue(pulled_snap["available"])
        self.assertTrue(pulled_snap["travel"]["active"])
        self.assertEqual(pulled_snap["travel"]["destination"], "西湖景区")

        # Flat-field location report ALSO preserves realtime trip on async AMap re-emission,
        # and a subsequent trip-less report clears stale trip data cleanly!
        gw._mobile_amap_cache.clear()
        release_flat = asyncio.Event()

        async def flat_amap(lat, lon, **_kwargs):
            await release_flat.wait()
            return {"province": "上海市", "city": "上海市", "district": "闵行区", "area_label": "上海市·闵行区"}

        with patch.object(mobile_gateway, "reverse_geocode", side_effect=flat_amap):
            _, flat_status = await gw.call(
                gw.mobile_location,
                token=session_token,
                payload={
                    "latitude": 31.194,
                    "longitude": 121.320,
                    "travel_phase": "en_route",
                    "travel_mode": "rail",
                    "destination": "虹桥站",
                    "eta_minutes": 22,
                    "eta_source": "amap_nav",
                },
            )
            self.assertEqual(flat_status, 200)
            before_flat_async = len(received)
            release_flat.set()
            notify_task = gw._mobile_location_notify_tasks.get("20001")
            if notify_task is not None:
                await notify_task
            await asyncio.sleep(0.05)

        self.assertGreater(len(received), before_flat_async)
        self.assertEqual((((received[-1]["location"].get("place") or {}).get("amap") or {}).get("district")), "闵行区")
        self.assertTrue(received[-1]["travel"]["active"])
        self.assertEqual(received[-1]["travel"]["mode"], "rail")
        self.assertEqual(received[-1]["travel"]["destination"], "虹桥站")
        self.assertEqual(received[-1]["travel"]["eta_minutes"], 22)

        # Next location report WITHOUT trip fields MUST NOT inherit stale trip data from previous report
        gw._mobile_amap_cache.clear()
        release_idle = asyncio.Event()

        async def idle_amap(lat, lon, **_kwargs):
            await release_idle.wait()
            return {"province": "江苏省", "city": "苏州市", "district": "姑苏区", "area_label": "江苏省·苏州市·姑苏区"}

        with patch.object(mobile_gateway, "reverse_geocode", side_effect=idle_amap):
            _, idle_status = await gw.call(
                gw.mobile_location,
                token=session_token,
                payload={"latitude": 31.300, "longitude": 120.620},
            )
            self.assertEqual(idle_status, 200)
            before_idle_async = len(received)
            release_idle.set()
            notify_task = gw._mobile_location_notify_tasks.get("20001")
            if notify_task is not None:
                await notify_task
            await asyncio.sleep(0.05)

        self.assertGreater(len(received), before_idle_async)
        self.assertEqual((((received[-1]["location"].get("place") or {}).get("amap") or {}).get("city")), "苏州市")
        self.assertFalse(received[-1]["travel"]["active"])
        self.assertEqual(received[-1]["travel"]["destination"], "")


if __name__ == "__main__":
    unittest.main()
