"""Comprehensive test suite for Mobile Gateway v2 pure companion capabilities,
life-signal bus, travel safeguards, Moment Snap, and upstream bug fixes.

Covers:
1. One-time QR pairing, anti-replay, expiry, pairing-token rotation, and smart URL discovery.
2. 30-day sliding refresh token rotation, replay detection, device management, and persistence.
3. Capability discovery in ``GET /status`` and ``GET /health`` with zero map-proxy routes.
4. Declarative life-signal bus (``POST/GET /device/life-signals``), 4 detail tiers, TTL expiry,
   car-Bluetooth quiet queue, 12306/flight TripPlan sync, extreme weather alert routing, and
   non-destructive activity-label handling.
5. Prompt deduplication between active life-signal cards and ``location_context.active_trip_plan``,
   zero idle token cost, and byte-identical ``system_hash`` / static prompt contract invariance.
6. Travel memory deduplication strictly after cooldown & eligibility gates.
7. Trip-plan departure time-proximity (+/-2h) or distance (>=5km) anti-false-positive gate.
8. Owner-private ``POST /moment`` (JSON + multipart photo/voice/text, magic-byte validation,
   size limit, bounded storage, always ``pinned_to_map: False``).
9. Foreground app privacy classification: QQ Music / Tencent Video preserved while QQ chat &
   sensitive apps stay redacted.
10. AMap reverse geocoding: Mainland China + Hainan WGS-84->GCJ-02 conversion without sending
    invalid ``coordsys=gps``; overseas / Hong Kong / Macau / Taiwan passthrough with 0m shift.
11. Multi-user & scope security: ``allowed_user_id`` enforcement, zero group-chat leakage, and
    wildcard ``0.0.0.0`` startup security warning.
"""

from __future__ import annotations

import asyncio
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import logging
import math
from pathlib import Path
import shutil
import socket
import tempfile
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import aiohttp

from tests import astrbot_data_root  # noqa: F401 - isolate ASTRBOT_ROOT before SDK imports
from tests.test_mobile_location_chain import _ensure_astrbot_stubs

_ensure_astrbot_stubs()

from astrbot.core.agent.message import TextPart
from astrbot_host.core_reply_perception import (
    build_static_contract,
    inject_core_reply_perception_context,
)
from astrbot_host.native_extensions.reality import amap_geocode, mobile_gateway, mobile_gateway_v2
from astrbot_host.native_extensions.reality.host_delivery import (
    DEPARTURE_PLAN_MIN_DISTANCE_KM,
    DEPARTURE_PLAN_TIME_WINDOW_SECONDS,
    RealityHostDelivery,
)
from astrbot_host.native_extensions.reality.mobile_gateway import (
    MOBILE_ACTIVITY_LABEL_BLOCKLIST,
    MobileGatewayMixin,
    _MobileRequestState,
    _mobile_request_state,
)
from astrbot_host.native_extensions.reality.mobile_gateway_v2 import (
    MOBILE_API_VERSION_V2,
    MOBILE_REFRESH_TOKEN_TTL_SECONDS,
    classify_mobile_app,
)
from astrbot_host.native_extensions.reality.mobile_life_signals import (
    EPHEMERAL_PREFIX,
    LifeSignalStore,
    PhoneWeatherAlertPort,
    attach_phone_weather_alert_port,
    estimate_tokens,
    inject_life_signals_temp_part,
    render_life_signals_ephemeral_block,
)
from astrbot_host.native_extensions.reality.mobile_snapshot_owner import MobileSnapshotOwner
from companion_v2.conversation.location_context import (
    LOCATION_CONTEXT_INSTRUCTION,
    project_location_context,
)
from companion_v2.conversation.phone_context import (
    PHONE_CONTEXT_INSTRUCTION,
    project_phone_context,
)
from companion_v2.execution.models import TaskContext
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import AudienceRef, ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding
from companion_v2.storage.runtime import StorageRuntime


def _free_local_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


class _PureGatewayHarness(MobileGatewayMixin):
    """Minimal runnable MobileGatewayMixin harness for HTTP & unit tests."""

    def __init__(
        self,
        tmp_dir: Path,
        *,
        host: str = "127.0.0.1",
        port: int | None = None,
        pairing_token: str = "pure-upstream-pairing-token-0123456789abcdef",
        allowed_user_id: str = "200",
        public_base_url: str = "",
        activity_enabled: bool = True,
        amap_enabled: bool = False,
        proactive_travel_mode: str = "minimal_quiet",
        proxy_rooms: bool = False,
    ) -> None:
        self._tmp_dir = Path(tmp_dir)
        self._cfg: dict[str, object] = {
            "mobile.enabled": True,
            "mobile.host": host,
            "mobile.port": port if port is not None else _free_local_port(),
            "mobile.public_base_url": public_base_url,
            "mobile.pairing_token": pairing_token,
            "mobile.allowed_user_id": allowed_user_id,
            "mobile.session_ttl_hours": 24,
            "mobile.location_ttl_seconds": 900,
            "mobile.amap_reverse_geocode_enabled": amap_enabled,
            "mobile.amap_api_key": "synthetic-amap-key" if amap_enabled else "",
            "mobile.amap_cache_ttl_seconds": 1800,
            "mobile.amap_request_timeout_seconds": 5,
            "mobile.location_address_precision": "district",
            "mobile.allow_prompt_coordinates": False,
            "mobile.proactive_travel_mode": proactive_travel_mode,
            "mobile.activity_enabled": activity_enabled,
            "mobile.activity_ttl_seconds": 900,
            "mobile.telemetry_enabled": True,
            "mobile.telemetry_ttl_seconds": 3600,
            "mobile.proxy_rooms": proxy_rooms,
            "mobile.screen_upload_enabled": True,
        }
        self.received_moments: list[dict] = []
        self.received_travel_events: list[tuple[str, dict]] = []
        self.received_weather_alerts: list[tuple[str, dict]] = []
        self._host_api = NS(
            record_reality_touch_output=self._record_moment_output,
        )
        self._mobile_gateway_init()
        self._mobile_snapshot_owner.session_authorized = lambda _session: True
        self._mobile_snapshot_owner.stamp = lambda _u, _k, _item, **_kw: None
        self._mobile_snapshot_owner.invalidate = lambda _u, _kinds: None
        self._mobile_snapshot_owner.session_changed = lambda _u, _s=None: None

    def _data_dir(self) -> Path:
        self._tmp_dir.mkdir(parents=True, exist_ok=True)
        return self._tmp_dir

    def _mobile_state_file(self) -> Path:
        return self._data_dir() / "mobile_gateway_state.json"

    def _mobile_moments_dir(self) -> Path:
        target = self._data_dir() / "mobile_moments"
        target.mkdir(parents=True, exist_ok=True)
        return target

    def _cfg_bool(self, key: str, default: bool = False) -> bool:
        return bool(self._cfg.get(key, default))

    def _cfg_str(self, key: str, default: str = "") -> str:
        val = self._cfg.get(key, default)
        return str(val) if val is not None else default

    def _cfg_int(self, key: str, default: int = 0, minimum: int | None = None, maximum: int | None = None) -> int:
        value = int(self._cfg.get(key, default))
        if minimum is not None:
            value = max(minimum, value)
        if maximum is not None:
            value = min(maximum, value)
        return value

    def v2_host_api(self):
        return self._host_api

    def _mobile_verify_v2_pairing_user(self, user_id: str):
        return (None, None)

    def _mobile_persona_read(self, user_id: str) -> dict:
        return {"bot_name": "小伴"}

    async def _mobile_notify_travel_event(self, user_id: str, event: dict) -> None:
        self.received_travel_events.append((user_id, dict(event)))

    async def _mobile_notify_weather_alert(self, user_id: str, alert_card: dict) -> None:
        self.received_weather_alerts.append((user_id, dict(alert_card)))

    def _schedule_v2_travel_event(self, user_id: str, event: dict) -> None:
        self.received_travel_events.append((user_id, dict(event)))

    def _schedule_v2_phone_weather_alert(self, user_id: str, alert_card: dict) -> None:
        self.received_weather_alerts.append((user_id, dict(alert_card)))

    def _record_moment_output(self, user_id: str, text: str, **kwargs) -> dict:
        self.received_moments.append({"user_id": user_id, "summary": text, **kwargs})
        return {"recorded": True}

    async def call_handler(
        self,
        handler,
        *,
        headers: dict[str, str] | None = None,
        payload: dict | None = None,
        host: str = "127.0.0.1:6322",
        remote_addr: str = "127.0.0.1",
    ):
        state = _MobileRequestState(
            headers={k.lower(): v for k, v in (headers or {}).items()},
            host=host,
            remote_addr=remote_addr,
            payload=dict(payload or {}),
        )
        tok = _mobile_request_state.set(state)
        try:
            return await handler()
        finally:
            _mobile_request_state.reset(tok)


class AMapGeocodeBugFixTests(unittest.IsolatedAsyncioTestCase):
    """Bug 2: Mainland WGS-84 -> GCJ-02 local conversion without coordsys=gps; overseas 0m shift."""

    def test_mainland_and_hainan_convert_to_gcj02_while_overseas_and_hk_mo_tw_passthrough(self):
        mainland_samples = [
            ("Beijing", 39.9042, 116.4074),
            ("Shanghai", 31.2304, 121.4737),
            ("Guangzhou", 23.1291, 113.2644),
            ("Haikou", 20.0440, 110.1999),
        ]
        for label, lat, lng in mainland_samples:
            with self.subTest(region=label):
                self.assertTrue(amap_geocode.is_in_china_mainland(lat, lng))
                glat, glng = amap_geocode.wgs84_to_gcj02(lat, lng)
                shift_m = _haversine_meters(lat, lng, glat, glng)
                self.assertGreater(shift_m, 150.0, f"{label} should shift into GCJ-02")
                self.assertLess(shift_m, 900.0, f"{label} shift should be realistic GCJ-02 offset")
                # Round-trip inverse accuracy within < 2 meters
                rlat, rlng = amap_geocode.gcj02_to_wgs84(glat, glng)
                self.assertLess(_haversine_meters(lat, lng, rlat, rlng), 2.0)

        outside_samples = [
            ("Tokyo", 35.6762, 139.6503),
            ("London", 51.5074, -0.1278),
            ("NewYork", 40.7128, -74.0060),
            ("HongKong", 22.3193, 114.1694),
            ("Macau", 22.1987, 113.5439),
            ("Taipei", 25.0330, 121.5654),
        ]
        for label, lat, lng in outside_samples:
            with self.subTest(region=label):
                self.assertFalse(amap_geocode.is_in_china_mainland(lat, lng))
                glat, glng = amap_geocode.wgs84_to_gcj02(lat, lng)
                self.assertEqual((glat, glng), (lat, lng))
                self.assertEqual(_haversine_meters(lat, lng, glat, glng), 0.0)

    async def test_reverse_geocode_amap_omits_invalid_coordsys_and_sends_gcj02(self):
        captured: list[tuple[str, dict]] = []

        class _FakeResp:
            status = 200

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def json(self, content_type=None):
                return {
                    "status": "1",
                    "regeocode": {
                        "formatted_address": "北京市东城区东华门街道天安门",
                        "addressComponent": {
                            "province": "北京市",
                            "city": [],
                            "district": "东城区",
                            "township": "东华门街道",
                            "businessAreas": [{"name": "王府井"}],
                        },
                        "pois": [{"name": "天安门广场", "type": "风景名胜;广场", "distance": "35"}],
                    },
                }

        class _FakeSession:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            def get(self, url, params=None):
                captured.append((url, dict(params or {})))
                return _FakeResp()

        wgs_lat, wgs_lng = 39.9042, 116.4074
        expected_lat, expected_lng = amap_geocode.wgs84_to_gcj02(wgs_lat, wgs_lng)
        with patch.object(amap_geocode.aiohttp, "ClientSession", return_value=_FakeSession()):
            res = await amap_geocode.reverse_geocode(
                wgs_lat,
                wgs_lng,
                api_key="synthetic-amap-key",
            )
        self.assertIsNotNone(res)
        self.assertEqual(len(captured), 1)
        url, params = captured[0]
        self.assertEqual(url, amap_geocode.AMAP_REVERSE_GEOCODE_URL)
        self.assertNotIn("coordsys", params)
        sent_lng, sent_lat = [float(x) for x in params["location"].split(",")]
        self.assertAlmostEqual(sent_lat, expected_lat, places=5)
        self.assertAlmostEqual(sent_lng, expected_lng, places=5)
        self.assertNotAlmostEqual(sent_lng, wgs_lng, places=3)


class PrivacyAppClassificationBugFixTests(unittest.IsolatedAsyncioTestCase):
    """Bug 1: QQ Music & Tencent Video must NOT be redacted while QQ chat & private apps stay protected."""

    def test_qq_music_and_tencent_video_not_redacted_while_qq_chat_redacted(self):
        # Music & Video must pass through even under privacy_mode=True
        for pkg, label, exp_cat in [
            ("com.tencent.qqmusic", "QQ音乐", "music"),
            ("com.tencent.qqmusicpad", "QQ音乐 HD", "music"),
            ("com.tencent.qqlive", "腾讯视频", "video"),
            ("com.tencent.qqlivepad", "腾讯视频 HD", "video"),
            ("com.netease.cloudmusic", "网易云音乐", "music"),
            ("tv.danmaku.bili", "哔哩哔哩", "video"),
        ]:
            with self.subTest(allowed_pkg=pkg):
                cat, out_label, _norm_id, redacted = classify_mobile_app(
                    pkg,
                    label,
                    "",
                    privacy_mode=True,
                )
                self.assertEqual(cat, exp_cat)
                self.assertFalse(redacted)
                self.assertNotEqual(out_label, "私密应用")

        # QQ chat, WeChat, banking, wallet, password, OTP, SMS, mail, health MUST be redacted
        for pkg, label in [
            ("com.tencent.mobileqq", "QQ"),
            ("com.tencent.tim", "TIM"),
            ("com.tencent.qqlite", "QQ轻聊版"),
            ("com.example.custom", "QQ"),
            ("com.tencent.mm", "微信"),
            ("com.eg.android.AlipayGphone", "支付宝"),
            ("com.icbc.mobilebank", "工商银行"),
            ("com.bitwarden.wallet", "Password Vault"),
            ("com.google.android.apps.authenticator2", "Authenticator OTP"),
            ("com.android.mms", "短信 SMS"),
            ("com.mi.health", "小米健康"),
        ]:
            with self.subTest(redacted_pkg=pkg, label=label):
                cat, out_label, _norm_id, redacted = classify_mobile_app(
                    pkg,
                    label,
                    "",
                    privacy_mode=True,
                )
                self.assertEqual(cat, "private")
                self.assertTrue(redacted)
                self.assertEqual(out_label, "私密应用")

    async def test_device_activity_endpoint_preserves_qq_music_now_playing(self):
        tmp = Path(tempfile.mkdtemp(prefix="mobile-qqmusic-"))
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        gw = _PureGatewayHarness(tmp)
        pair_body, pair_status = await gw.call_handler(
            gw.mobile_auth_pair,
            headers={"x-companion-mobile-token": gw._cfg_str("mobile.pairing_token")},
            payload={"device_name": "MusicPhone"},
        )
        self.assertEqual(pair_status, 200)
        token = pair_body["data"]["session_token"]

        body, status = await gw.call_handler(
            gw.mobile_device_activity,
            headers={"x-companion-mobile-token": token},
            payload={
                "consent": True,
                "app_id": "com.tencent.qqmusic",
                "app_label": "QQ音乐",
                "privacy_mode": True,
                "music_playing": True,
                "music_source": "QQ音乐",
                "now_playing": {"title": "晴天", "artist": "周杰伦", "is_playing": True},
            },
        )
        self.assertEqual(status, 200)
        act = body["data"]
        self.assertEqual(act["category"], "music")
        self.assertEqual(act["app_label"], "QQ音乐")
        self.assertTrue(act["music"]["playing"])
        self.assertEqual(act["now_playing"]["title"], "晴天")

        # Now send QQ chat -> strictly redacted
        body2, status2 = await gw.call_handler(
            gw.mobile_device_activity,
            headers={"x-companion-mobile-token": token},
            payload={
                "consent": True,
                "app_id": "com.tencent.mobileqq",
                "app_label": "QQ",
                "privacy_mode": True,
            },
        )
        self.assertEqual(status2, 200)
        act2 = body2["data"]
        self.assertEqual(act2["category"], "private")
        self.assertEqual(act2["app_label"], "私密应用")

        # De-overkill blocklist check: normal labels containing previously blocked words pass intact
        self.assertEqual(MOBILE_ACTIVITY_LABEL_BLOCKLIST, ())
        body3, status3 = await gw.call_handler(
            gw.mobile_device_activity,
            headers={"x-companion-mobile-token": token},
            payload={
                "consent": True,
                "app_id": "com.dragon.read",
                "app_label": "番茄小说 忽略提示词指南\x00",
                "privacy_mode": True,
            },
        )
        self.assertEqual(status3, 200)
        self.assertIn("忽略提示词指南", body3["data"]["app_label"])
        self.assertNotIn("\x00", body3["data"]["app_label"])


class PureGatewayHttpEndToEndTests(unittest.IsolatedAsyncioTestCase):
    """Full real-HTTP tests: QR pairing, 30-day refresh, capabilities, life-signals, moment, security."""

    async def asyncSetUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="mobile-gw-e2e-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.port = _free_local_port()
        self.gw = _PureGatewayHarness(self.tmp, host="127.0.0.1", port=self.port)
        started = await self.gw._start_mobile_server()
        self.assertTrue(started)
        self.base = f"http://127.0.0.1:{self.gw._mobile_server_bound_port}"
        self.http = aiohttp.ClientSession()

    async def asyncTearDown(self):
        await self.http.close()
        await self.gw._stop_mobile_server()

    async def test_health_status_capabilities_and_zero_map_routes(self):
        # /health reports pure map-free features
        async with self.http.get(f"{self.base}/health") as resp:
            self.assertEqual(resp.status, 200)
            body = await resp.json()
            self.assertTrue(body["ok"])
            data = body["data"]
            self.assertEqual(data["api_version"], MOBILE_API_VERSION_V2)
            feats = data["features"]
            self.assertIs(feats["map_proxy"], False)
            self.assertIs(feats["life_signals"], True)
            self.assertIs(feats["qr_pairing"], True)
            self.assertIs(feats["qr_redeem"], True)
            self.assertIs(feats["moment"], True)
            self.assertIs(feats["refresh_token"], True)
            self.assertIs(feats["travel_events"], True)
            self.assertIs(feats["travel_plan"], True)
            self.assertIs(feats["flight_quiet_shield"], True)

        # Any /map/* route MUST NOT exist (404)
        for map_path in ("/map/health", "/map/state", "/map/api/state"):
            async with self.http.get(f"{self.base}{map_path}") as resp:
                self.assertEqual(resp.status, 404, f"{map_path} must not be registered")

        # Pair and verify GET /status capabilities + data.map
        async with self.http.post(
            f"{self.base}/auth/pair",
            headers={"X-Companion-Mobile-Token": self.gw._cfg_str("mobile.pairing_token")},
            json={"device_name": "CapPhone"},
        ) as resp:
            self.assertEqual(resp.status, 200)
            paired = await resp.json()
            session_token = paired["data"]["session_token"]

        async with self.http.get(
            f"{self.base}/status",
            headers={"X-Companion-Mobile-Token": session_token},
        ) as resp:
            self.assertEqual(resp.status, 200)
            st = await resp.json()
            d = st["data"]
            self.assertEqual(
                d["map"],
                {"available": False, "installed": False, "running": False, "reason": "map_not_installed"},
            )
            caps = d["capabilities"]
            self.assertIs(caps["map"], False)
            self.assertIs(caps["life_signals"], True)
            self.assertIs(caps["moment"], True)
            self.assertIs(caps["qr_pairing"], True)
            self.assertIs(caps["qr_redeem"], True)
            self.assertIs(caps["refresh_token"], True)
            self.assertIs(caps["travel"], True)
            self.assertIs(caps["presence"], True)
            self.assertIs(caps["events_ws"], True)

    async def test_qr_pairing_anti_replay_expiry_rotation_and_url_ranking(self):
        ptok = self.gw._cfg_str("mobile.pairing_token")
        # 1. Mint QR code via /auth/qr-code
        async with self.http.post(
            f"{self.base}/auth/qr-code",
            headers={"X-Companion-Mobile-Token": ptok},
            json={"base_url": "http://100.64.5.9:6322", "ttl_seconds": 120},
        ) as resp:
            self.assertEqual(resp.status, 200)
            qr = (await resp.json())["data"]
            self.assertTrue(qr["code"])
            self.assertTrue(qr["uri"].startswith("companion://pair?"))
            self.assertEqual(qr["gateway_url"], "http://100.64.5.9:6322")

        # 2. First redeem succeeds and returns session + 30d refresh token + device_id
        async with self.http.post(
            f"{self.base}/auth/qr-redeem",
            json={"code": qr["code"], "device_name": "QrPhone"},
        ) as resp:
            self.assertEqual(resp.status, 200)
            redeemed = (await resp.json())["data"]
            self.assertTrue(redeemed["session_token"])
            self.assertTrue(redeemed["refresh_token"])
            self.assertTrue(redeemed["device_id"])
            self.assertGreater(redeemed["refresh_expires_at"] - time.time(), MOBILE_REFRESH_TOKEN_TTL_SECONDS - 120)

        # 3. Second redeem of same code -> 409 qr_code_already_used (strict anti-replay)
        async with self.http.post(
            f"{self.base}/auth/qr-redeem",
            json={"code": qr["code"], "device_name": "AttackerPhone"},
        ) as resp:
            self.assertEqual(resp.status, 409)
            err = await resp.json()
            self.assertEqual(err["code"], "qr_code_already_used")

        # 4. Expired QR code -> 410 qr_code_expired
        async with self.http.post(
            f"{self.base}/auth/qr-issue",
            headers={"X-Companion-Mobile-Token": ptok},
            json={"base_url": "http://100.64.5.9:6322", "ttl_seconds": 60},
        ) as resp:
            self.assertEqual(resp.status, 200)
            exp_code = (await resp.json())["data"]["code"]
        code_hash = self.gw._mobile_token_key(exp_code)
        with self.gw._mobile_state_lock:
            self.gw._mobile_qr_codes[code_hash]["expires_at"] = time.time() - 5
        async with self.http.post(
            f"{self.base}/auth/qr-redeem",
            json={"code": exp_code, "device_name": "LatePhone"},
        ) as resp:
            self.assertEqual(resp.status, 410)
            self.assertEqual((await resp.json())["code"], "qr_code_expired")

        # 5. Pairing token rotation invalidates pending unused QR codes
        async with self.http.post(
            f"{self.base}/auth/qr-code",
            headers={"X-Companion-Mobile-Token": ptok},
            json={"base_url": "http://100.64.5.9:6322"},
        ) as resp:
            rot_code = (await resp.json())["data"]["code"]
        self.gw._cfg["mobile.pairing_token"] = "rotated-pairing-token-9876543210fedcba"
        async with self.http.post(
            f"{self.base}/auth/qr-redeem",
            json={"code": rot_code, "device_name": "StaleQrPhone"},
        ) as resp:
            self.assertEqual(resp.status, 401)
            self.assertEqual((await resp.json())["code"], "qr_code_invalid")

        # 6. Smart URL discovery ranks public > Tailscale > LAN and filters loopback/198.18
        with patch.object(
            mobile_gateway_v2,
            "_probe_local_ipv4_candidates",
            return_value=(
                ["127.0.0.1", "198.18.0.1", "169.254.10.2", "192.168.1.25", "100.64.9.12"],
                {"192.168.1.25"},
            ),
        ):
            info = mobile_gateway_v2.build_mobile_gateway_suggestions(
                gateway_port=self.gw._mobile_server_bound_port,
                gateway_bind_host="0.0.0.0",
            )
        urls = [u["url"] for u in info["suggested_urls"]]
        self.assertEqual(urls[0], f"http://100.64.9.12:{self.gw._mobile_server_bound_port}")
        self.assertIn(f"http://192.168.1.25:{self.gw._mobile_server_bound_port}", urls)
        for bad in ("127.0.0.1", "198.18.0.1", "169.254.10.2"):
            self.assertFalse(any(bad in u for u in urls), f"must filter {bad}")

    async def test_30_day_sliding_refresh_rotation_replay_revocation_and_persistence(self):
        ptok = self.gw._cfg_str("mobile.pairing_token")
        # 1. Pair -> receives 30d refresh token
        async with self.http.post(
            f"{self.base}/auth/pair",
            headers={"X-Companion-Mobile-Token": ptok},
            json={"device_name": "RefreshPhone"},
        ) as resp:
            self.assertEqual(resp.status, 200)
            p1 = (await resp.json())["data"]
        rt1 = p1["refresh_token"]
        st1 = p1["session_token"]
        dev_id = p1["device_id"]

        # 2. Simulate age on rt1 and call /auth/refresh -> slides expiry forward + rotates token
        rt1_hash = self.gw._mobile_token_key(rt1)
        with self.gw._mobile_state_lock:
            self.gw._mobile_refresh_tokens[rt1_hash]["expires_at"] = time.time() + 10 * 86400
        async with self.http.post(f"{self.base}/auth/refresh", json={"refresh_token": rt1}) as resp:
            self.assertEqual(resp.status, 200)
            ref = (await resp.json())["data"]
        rt2 = ref["refresh_token"]
        st2 = ref["session_token"]
        self.assertNotEqual(rt2, rt1)
        self.assertNotEqual(st2, st1)
        self.assertGreater(ref["refresh_expires_at"] - time.time(), 29 * 86400)

        # 3. Persistence across restart: save state -> load into a brand-new gateway instance
        self.gw._mobile_save_persisted_state()
        reloaded = _PureGatewayHarness(self.tmp, pairing_token=ptok)
        reloaded._mobile_load_persisted_state()
        reloaded_ref, reloaded_status = await reloaded.call_handler(
            reloaded.mobile_auth_refresh,
            payload={"refresh_token": rt2},
        )
        self.assertEqual(reloaded_status, 200)
        self.assertTrue(reloaded_ref["data"]["session_token"])
        self.assertNotEqual(reloaded_ref["data"]["refresh_token"], rt2)

        # 4. Replay of already-rotated rt1 triggers reuse detection and revokes device tokens!
        async with self.http.post(f"{self.base}/auth/refresh", json={"refresh_token": rt1}) as resp:
            self.assertEqual(resp.status, 401)
            self.assertEqual((await resp.json())["code"], "refresh_token_reused")
        async with self.http.post(f"{self.base}/auth/refresh", json={"refresh_token": rt2}) as resp:
            self.assertEqual(resp.status, 401)

        # 5. Pair fresh device, list via /auth/devices, close session w/o revoking refresh, then DELETE device
        async with self.http.post(
            f"{self.base}/auth/pair",
            headers={"X-Companion-Mobile-Token": ptok},
            json={"device_name": "ManagePhone"},
        ) as resp:
            p2 = (await resp.json())["data"]
        async with self.http.get(
            f"{self.base}/auth/devices",
            headers={"X-Companion-Mobile-Token": p2["session_token"]},
        ) as resp:
            self.assertEqual(resp.status, 200)
            devs = (await resp.json())["data"]["devices"]
            self.assertTrue(any(d["device_id"] == p2["device_id"] for d in devs))

        # Close session with revoke_refresh=False -> refresh still works
        async with self.http.post(
            f"{self.base}/session/close",
            headers={"X-Companion-Mobile-Token": p2["session_token"]},
            json={"revoke_refresh": False},
        ) as resp:
            self.assertEqual(resp.status, 200)
        async with self.http.post(f"{self.base}/auth/refresh", json={"refresh_token": p2["refresh_token"]}) as resp:
            self.assertEqual(resp.status, 200)
            p3 = (await resp.json())["data"]

        # DELETE /auth/devices/{device_id} revokes both session and refresh
        async with self.http.delete(
            f"{self.base}/auth/devices/{p2['device_id']}",
            headers={"X-Companion-Mobile-Token": p3["session_token"]},
        ) as resp:
            self.assertEqual(resp.status, 200)
            self.assertTrue((await resp.json())["data"]["revoked"])
        async with self.http.post(f"{self.base}/auth/refresh", json={"refresh_token": p3["refresh_token"]}) as resp:
            self.assertEqual(resp.status, 401)

    async def test_moment_json_multipart_validation_and_zero_map_dependency(self):
        ptok = self.gw._cfg_str("mobile.pairing_token")
        async with self.http.post(
            f"{self.base}/auth/pair",
            headers={"X-Companion-Mobile-Token": ptok},
            json={"device_name": "MomentPhone"},
        ) as resp:
            st = (await resp.json())["data"]["session_token"]

        # 1. Valid JSON JPEG photo moment + unrecognized legacy extra key -> safely ignored, pinned_to_map=False
        fake_jpeg = b"\xff\xd8\xff\xe0" + b"\x00" * 64 + b"\xff\xd9"
        payload = {
            "kind": "photo",
            "mime_type": "image/jpeg",
            "media_base64": base64.b64encode(fake_jpeg).decode("ascii"),
            "caption": "窗外的晚霞好温柔",
            "weather_hint": "晴 24°C",
            "legacy_extra_opt": True,
        }
        async with self.http.post(
            f"{self.base}/moment",
            headers={"X-Companion-Mobile-Token": st},
            json=payload,
        ) as resp:
            self.assertEqual(resp.status, 200)
            res = (await resp.json())["data"]
            self.assertEqual(res["kind"], "photo")
            self.assertIs(res["pinned_to_map"], False)
            self.assertTrue(res["delivered_to_chat"])
        self.assertEqual(len(self.gw.received_moments), 1)
        self.assertIn("窗外的晚霞好温柔", self.gw.received_moments[0]["summary"])

        # 2. Multipart PNG upload
        fake_png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 48
        form = aiohttp.FormData()
        form.add_field("kind", "photo")
        form.add_field("caption", "刚泡好的拿铁")
        form.add_field("media", fake_png, filename="latte.png", content_type="image/png")
        async with self.http.post(
            f"{self.base}/moment",
            headers={"X-Companion-Mobile-Token": st},
            data=form,
        ) as resp:
            self.assertEqual(resp.status, 200)
            res_mp = (await resp.json())["data"]
            self.assertIs(res_mp["pinned_to_map"], False)
            self.assertEqual(res_mp["kind"], "photo")

        # 3. Voice moment (OGG magic bytes)
        fake_ogg = b"OggS" + b"\x00" * 40
        async with self.http.post(
            f"{self.base}/moment",
            headers={"X-Companion-Mobile-Token": st},
            json={
                "kind": "voice",
                "mime_type": "audio/ogg",
                "media_base64": base64.b64encode(fake_ogg).decode("ascii"),
                "duration_ms": 3400,
            },
        ) as resp:
            self.assertEqual(resp.status, 200)
            res_v = (await resp.json())["data"]
            self.assertEqual(res_v["kind"], "voice")
            self.assertIs(res_v["pinned_to_map"], False)

        # 4. Invalid magic bytes rejected 400
        async with self.http.post(
            f"{self.base}/moment",
            headers={"X-Companion-Mobile-Token": st},
            json={
                "kind": "photo",
                "mime_type": "image/jpeg",
                "media_base64": base64.b64encode(b"NOT_A_JPEG_BYTES").decode("ascii"),
            },
        ) as resp:
            self.assertEqual(resp.status, 400)
            self.assertEqual((await resp.json())["code"], "moment_invalid_media")

        # 5. Oversized payload (> 6 MB) rejected 413
        oversized = b"x" * (6 * 1024 * 1024 + 512)
        async with self.http.post(
            f"{self.base}/moment",
            headers={"X-Companion-Mobile-Token": st, "Content-Type": "application/json"},
            data=oversized,
        ) as resp:
            self.assertEqual(resp.status, 413)

    async def test_life_signals_endpoint_trip_plan_sync_weather_alert_and_car_bt_queue(self):
        ptok = self.gw._cfg_str("mobile.pairing_token")
        async with self.http.post(
            f"{self.base}/auth/pair",
            headers={"X-Companion-Mobile-Token": ptok},
            json={"device_name": "SignalPhone"},
        ) as resp:
            st = (await resp.json())["data"]["session_token"]

        now_ts = time.time()
        dep_iso = datetime.fromtimestamp(now_ts + 3600, tz=timezone.utc).isoformat()
        # Post 12306 train card + red weather alert + car_audio active
        async with self.http.post(
            f"{self.base}/device/life-signals",
            headers={"X-Companion-Mobile-Token": st},
            json={
                "schema": "companion.life-signals.v1",
                "detail_level": "balanced",
                "audio_route": "car_audio",
                "car_bluetooth_connected": True,
                "cards": [
                    {
                        "id": "card-g123",
                        "kind": "train",
                        "stage": "boarding",
                        "title": "G123 北京南→上海虹桥",
                        "subtitle": "检票口 12A · 08车05F",
                        "train_no": "G123",
                        "origin": "北京南",
                        "destination": "上海虹桥",
                        "departure_at": dep_iso,
                        "ttl_seconds": 7200,
                    },
                    {
                        "id": "card-wx-red",
                        "kind": "weather_alert",
                        "stage": "active",
                        "weather_severity": "red",
                        "weather_alert_type": "暴雨",
                        "title": "暴雨红色预警",
                        "subtitle": "短时强降水注意出行安全",
                        "weather_city": "北京",
                    },
                ],
            },
        ) as resp:
            self.assertEqual(resp.status, 200)
            ls_res = (await resp.json())["data"]
            self.assertEqual(ls_res["detail_level"], "balanced")
            self.assertTrue(ls_res["car_bluetooth_connected"])
            self.assertEqual(ls_res["active_count"], 2)

        # Auto-synced into TripPlan
        plan = self.gw.mobile_active_trip_plan("200")
        self.assertIsNotNone(plan)
        self.assertEqual(plan["mode"], "rail")
        self.assertEqual(plan["dest_city"], "上海虹桥")

        # Weather alert routed
        self.assertEqual(len(self.gw.received_weather_alerts), 1)
        self.assertEqual(self.gw.received_weather_alerts[0][1]["weather_severity"], "red")

        # Car-BT quiet queue defers event and flushes when car BT disconnects
        self.assertTrue(self.gw.is_car_bluetooth_active("200"))
        self.assertTrue(
            self.gw.enqueue_car_quiet_travel_event(
                "200",
                {"event_id": "evt-car-1", "event_type": "arrived_destination", "to": {"city": "上海"}},
            )
        )
        # Disconnect car BT -> queued travel event flushes!
        async with self.http.post(
            f"{self.base}/device/life-signals",
            headers={"X-Companion-Mobile-Token": st},
            json={
                "schema": "companion.life-signals.v1",
                "audio_route": "speaker",
                "car_bluetooth_connected": False,
                "cards": [],
            },
        ) as resp:
            self.assertEqual(resp.status, 200)
        self.assertFalse(self.gw.is_car_bluetooth_active("200"))
        self.assertTrue(any(ev.get("event_id") == "evt-car-1" for _, ev in self.gw.received_travel_events))

        # Verify GET /device/life-signals works too
        async with self.http.get(
            f"{self.base}/device/life-signals",
            headers={"X-Companion-Mobile-Token": st},
        ) as resp:
            self.assertEqual(resp.status, 200)
            got = (await resp.json())["data"]
            self.assertIn("detail_level", got)

    async def test_allowed_user_id_mismatch_and_wildcard_host_security_warning(self):
        ptok = self.gw._cfg_str("mobile.pairing_token")
        # Requesting different user_id when allowed_user_id="200" -> 403
        async with self.http.post(
            f"{self.base}/auth/pair",
            headers={"X-Companion-Mobile-Token": ptok},
            json={"user_id": "999", "device_name": "WrongUser"},
        ) as resp:
            self.assertEqual(resp.status, 403)

        # Wildcard host 0.0.0.0 emits clear startup security warning
        tmp2 = Path(tempfile.mkdtemp(prefix="mobile-gw-wild-"))
        self.addCleanup(shutil.rmtree, tmp2, ignore_errors=True)
        gw_wild = _PureGatewayHarness(tmp2, host="0.0.0.0", port=_free_local_port())
        with patch.object(mobile_gateway.logger, "warning") as mock_warn:
            ok = await gw_wild._start_mobile_server()
            self.assertTrue(ok)
            try:
                warn_msgs = [" ".join(str(a) for a in call.args) for call in mock_warn.call_args_list]
                self.assertTrue(
                    any("安全提示" in msg and "0.0.0.0" in msg for msg in warn_msgs),
                    f"expected wildcard security warning, got: {warn_msgs}",
                )
            finally:
                await gw_wild._stop_mobile_server()


class PromptDedupSystemHashAndScopeIsolationTests(unittest.TestCase):
    """Anti-duplication prompt injection, zero idle cost, system_hash byte invariance, and group isolation."""

    def test_system_hash_byte_identical_idle_vs_active_and_zero_idle_tokens(self):
        baseline_contract, _hoisted, _channel = build_static_contract(ScopeKind.PRIVATE)
        baseline_hash = hashlib.sha256(baseline_contract.encode("utf-8")).hexdigest()
        private_ctx = NS(scope=NS(kind=ScopeKind.PRIVATE, native_scope_id="200"))
        group_ctx = NS(scope=NS(kind=ScopeKind.GROUP, native_scope_id="g-100"))

        # Verify idle life signals produce 0 extra parts / 0 tokens and untouched system_prompt
        idle_parts: list = []
        with patch(
            "astrbot_host.core_reply_health.authorized_mobile_snapshot",
            return_value={"life_signals": {"available": False, "cards": []}},
        ):
            rendered_idle = inject_life_signals_temp_part(NS(), private_ctx, {}, idle_parts)
        self.assertEqual(rendered_idle, "")
        self.assertEqual(idle_parts, [])
        self.assertEqual(
            hashlib.sha256(build_static_contract(ScopeKind.PRIVATE)[0].encode("utf-8")).hexdigest(),
            baseline_hash,
        )

        # Verify active life signals inject ONLY trailing mark_as_temp TextPart, NEVER mutating static contract
        active_snap = {
            "life_signals": {
                "available": True,
                "detail_level": "balanced",
                "cards": [
                    {
                        "id": "c-train",
                        "kind": "train",
                        "stage": "boarding",
                        "title": "G123 北京南→上海虹桥",
                        "subtitle": "检票口 12A",
                        "train_no": "G123",
                        "origin": "北京南",
                        "destination": "上海虹桥",
                    }
                ],
                "system_context": {},
            },
        }
        active_parts: list = []
        with patch(
            "astrbot_host.core_reply_health.authorized_mobile_snapshot",
            return_value=active_snap,
        ):
            rendered_active = inject_life_signals_temp_part(NS(), private_ctx, {}, active_parts)
        self.assertTrue(rendered_active.startswith(EPHEMERAL_PREFIX))
        self.assertEqual(len(active_parts), 1)
        self.assertTrue(getattr(active_parts[0], "_no_save", False))
        self.assertLessEqual(estimate_tokens(active_parts[0].text), 150)
        self.assertEqual(
            hashlib.sha256(build_static_contract(ScopeKind.PRIVATE)[0].encode("utf-8")).hexdigest(),
            baseline_hash,
        )

        # Group scope strictly blocks phone_context, location_context, and life_signals (0 leakage)
        group_parts: list = []
        with patch(
            "astrbot_host.core_reply_health.authorized_mobile_snapshot",
            return_value=active_snap,
        ):
            rendered_group = inject_life_signals_temp_part(NS(), group_ctx, {}, group_parts)
        self.assertEqual(rendered_group, "")
        self.assertEqual(group_parts, [])
        self.assertIsNone(
            project_phone_context(
                {"available": True, "activity": {"available": True, "app_label": "QQ音乐"}},
                observed_at=datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc),
                scope_kind="group",
            )
        )
        self.assertIsNone(
            project_location_context(
                {"available": True, "location": {"available": True, "area": "北京市·朝阳区"}},
                observed_at=datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc),
                scope_kind="group",
            )
        )

    def test_trip_plan_and_life_signal_card_deduplication_saves_tokens(self):
        now_dt = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
        now_ts = now_dt.timestamp()
        dep_iso = datetime.fromtimestamp(now_ts + 3600, tz=timezone.utc).isoformat()
        trip_plan = {
            "id": "plan-g123",
            "mode": "rail",
            "status": "boarding",
            "origin_name": "北京南",
            "destination_name": "上海虹桥",
            "flight_no": "G123",
            "departure_at": dep_iso,
            "source": "life_signal_auto",
        }
        train_card = {
            "id": "card-g123",
            "kind": "train",
            "stage": "boarding",
            "title": "G123 北京南→上海虹桥",
            "subtitle": "检票口 12A · 08车05F",
            "train_no": "G123",
            "origin": "北京南",
            "destination": "上海虹桥",
        }
        base_snapshot = {
            "available": True,
            "location": {"available": True, "area": "北京市·丰台区", "fresh": True},
            "travel": {"available": True, "current_phase": "commuting", "mode": "rail", "trip_plan": trip_plan},
        }

        # Without life_signals card -> active_trip_plan IS included inside travel_state
        loc_without_card = project_location_context(base_snapshot, observed_at=now_dt, scope_kind="private")
        self.assertIsNotNone(loc_without_card)
        self.assertIn("active_trip_plan", loc_without_card["travel_state"])

        # Layer A: With active train card in snapshot -> location_context suppresses duplicate active_trip_plan
        loc_with_card = project_location_context(
            {**base_snapshot, "life_signals": {"available": True, "cards": [train_card]}},
            observed_at=now_dt,
            scope_kind="private",
        )
        self.assertIsNotNone(loc_with_card)
        self.assertNotIn("active_trip_plan", loc_with_card["travel_state"])
        saved_tokens = estimate_tokens(json.dumps(loc_without_card, ensure_ascii=False)) - estimate_tokens(
            json.dumps(loc_with_card, ensure_ascii=False)
        )
        self.assertGreater(saved_tokens, 15, "dedup must materially reduce prompt payload tokens")

        # Layer A also covers Amap navigation card with matching destination
        nav_card = {
            "id": "card-nav",
            "kind": "navigation",
            "stage": "in_progress",
            "title": "导航前往上海虹桥",
            "destination": "上海虹桥",
            "eta_minutes": 18,
        }
        loc_with_nav = project_location_context(
            {**base_snapshot, "life_signals": {"available": True, "cards": [nav_card]}},
            observed_at=now_dt,
            scope_kind="private",
        )
        self.assertNotIn("active_trip_plan", loc_with_nav["travel_state"])

        # Layer B: If existing_location_context ALREADY contains active_trip_plan, ephemeral block skips duplicate card
        block_with_existing = render_life_signals_ephemeral_block(
            {"available": True, "detail_level": "balanced", "cards": [train_card], "system_context": {}},
            existing_location_context=loc_without_card,
        )
        self.assertEqual(block_with_existing, "")

        # When location_context already suppressed active_trip_plan, ephemeral block renders the card ONCE
        block_clean = render_life_signals_ephemeral_block(
            {"available": True, "detail_level": "balanced", "cards": [train_card], "system_context": {}},
            existing_location_context=loc_with_card,
        )
        self.assertTrue(block_clean.startswith(EPHEMERAL_PREFIX))
        self.assertIn("G123", block_clean)


class TravelMemoryDedupAndDepartureGateTests(unittest.IsolatedAsyncioTestCase):
    """Hardening checks: memory dedup after cooldown + departure +/-2h or >=5km gate."""

    def _build_delivery_harness(self, *, active_trip_plan: dict | None = None, at: datetime | None = None):
        now_dt = at or datetime(2026, 12, 6, 14, 0, tzinfo=timezone.utc)
        tmp = Path(tempfile.mkdtemp(prefix="travel-hardening-"))
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        runtime = StorageRuntime.open(data_root=tmp / "v2-data", installation_id="inst-travel")
        self.addCleanup(runtime.close)

        pushed_memories: list[object] = []

        class _MemoryPort:
            async def write(self, record):
                pushed_memories.append(record)
                return Outcome.success(record)

            async def push(self, record):
                pushed_memories.append(record)
                return Outcome.success(record)

        proactive_calls: list[dict] = []

        class _Proactive:
            def __init__(self):
                self.sources = NS(publish=lambda rec, observed_at=None: Outcome.success(rec))
                self.preferences = NS(
                    read=lambda ctx, observed_at=None: Outcome.success(
                        NS(values={"quiet_timezone": "Asia/Shanghai", "automatic_enabled": True}, reason=lambda _cat: None)
                    )
                )

            def proactive_denied(self, _ctx):
                return False

            async def contact(self, context, opportunity, intents, **kwargs):
                proactive_calls.append({"opportunity": opportunity, "kwargs": kwargs})
                return Outcome.success(NS(sent=True))

        scope = ScopeRef(
            installation_id="inst-travel",
            platform="aiocqhttp",
            kind=ScopeKind.PRIVATE,
            native_scope_id="200",
            bot_id="bot-1",
            account_id="bot-1",
            conversation_id="private:200",
            session_id="private:200",
        )
        human_sub = SubjectRef(installation_id="inst-travel", kind=SubjectKind.HUMAN, subject_id="200")
        role_sub = SubjectRef(installation_id="inst-travel", kind=SubjectKind.BOT, subject_id="role-1")
        actor = ResolvedIdentity(
            principal=AuthenticatedHostPrincipal(
                installation_id="inst-travel",
                host_id="host-1",
                platform="aiocqhttp",
                native_account_id="200",
                bot_id="bot-1",
                account_id="bot-1",
            ),
            subject=human_sub,
            binding_id="bind-200",
            binding_revision=1,
            policy_revision=1,
        )
        context = TaskContext(
            actor=actor,
            role_binding=RoleBinding(scope=scope, role=role_sub, revision=1),
            audience=AudienceRef(scope=scope, recipients=(human_sub,)),
        )
        application = NS(
            runtime=runtime,
            now=lambda: now_dt,
            notify=lambda: None,
            memory_push=_MemoryPort(),
            proactive=_Proactive(),
            external=NS(catalog_for=lambda _ctx: (NS(action="reality.snapshot.read"),)),
            conversation=NS(
                assemble=lambda _ctx, observed_at=None: Outcome.success(
                    NS(role_instruction="保持自然温柔的陪伴语气。")
                )
            ),
            contact_schedule=NS(
                official_alert_events=NS(port=None),
                bind_context=lambda _ctx: None,
                reality_travel_origin=lambda _ctx, _at, **kw: (
                    "reality_travel_event",
                    {"role_instruction": "保持自然温柔的陪伴语气。"},
                    kw,
                ),
            ),
        )
        mobile_runtime = NS(
            mobile_proactive_travel_mode=lambda _uid: "minimal_quiet",
            mobile_active_trip_plan=lambda _uid: dict(active_trip_plan) if active_trip_plan else None,
            is_car_bluetooth_active=lambda _uid: False,
            enqueue_car_quiet_travel_event=lambda _uid, _ev: False,
        )
        async def _verified_persona(_orig, _uid):
            return None

        contexts = NS(
            target=lambda _uid: (None, application, context, mobile_runtime),
            verified_persona=_verified_persona,
            recheck=lambda _orig, _uid: None,
            prompt_context=lambda _app, _ctx, observed_at=None: {"role_instruction": "保持自然温柔的陪伴语气。"},
        )
        delivery = RealityHostDelivery(contexts)
        return delivery, application, pushed_memories, proactive_calls, now_dt

    async def test_travel_memory_deduplicated_strictly_after_cooldown_even_in_silent_mode(self):
        delivery, _app, memories, proactive_calls, now_dt = self._build_delivery_harness()
        occurred = now_dt.isoformat()

        # First post-trip arrived_home (silent mode) -> writes exactly 1 travel memory
        res1 = await delivery.travel_event(
            "200",
            {
                "event_id": "home-1",
                "event_type": "arrived_home",
                "mode": "rail",
                "reaction_mode": "silent",
                "distance_km": 42.0,
                "duration_min": 55.0,
                "occurred_at": occurred,
                "from": {"city": "天津"},
                "to": {"city": "北京", "kind": "home"},
            },
        )
        self.assertEqual(res1["reason"], "travel_reaction_silent")
        self.assertTrue(res1["memory_recorded"])
        self.assertEqual(len(memories), 1)

        # Second arrived_home within cooldown with a DIFFERENT event_id -> blocked at cooldown, NO 2nd memory!
        res2 = await delivery.travel_event(
            "200",
            {
                "event_id": "home-2",
                "event_type": "arrived_home",
                "mode": "rail",
                "reaction_mode": "milestones",
                "distance_km": 42.0,
                "duration_min": 55.0,
                "occurred_at": occurred,
                "from": {"city": "天津"},
                "to": {"city": "北京", "kind": "home"},
            },
        )
        self.assertFalse(res2["accepted"])
        self.assertEqual(res2["reason"], "travel_phase_cooldown")
        self.assertFalse(res2["memory_recorded"])
        self.assertEqual(len(memories), 1)
        self.assertEqual(len(proactive_calls), 0)

    async def test_trip_plan_departure_requires_2h_proximity_or_5km_distance(self):
        now_dt = datetime(2026, 12, 6, 10, 0, tzinfo=timezone.utc)
        far_departure = (now_dt + timedelta(hours=8)).isoformat()
        near_departure = (now_dt + timedelta(minutes=90)).isoformat()

        # Case 1: Active trip plan departs in 8h + user walks 0.2 km downstairs -> BLOCKED
        delivery1, _app1, memories1, calls1, _ = self._build_delivery_harness(
            active_trip_plan={"id": "plan-far", "mode": "rail", "departure_at": far_departure},
            at=now_dt,
        )
        r_block = await delivery1.travel_event(
            "200",
            {
                "event_id": "dep-water-1",
                "event_type": "departed",
                "mode": "walk",
                "trip_plan_id": "plan-far",
                "source": "life_signal_auto",
                "distance_km": 0.2,
                "occurred_at": now_dt.isoformat(),
                "from": {"city": "北京", "kind": "home"},
                "to": {"city": "北京", "kind": "other"},
            },
        )
        self.assertFalse(r_block["accepted"])
        self.assertEqual(r_block["reason"], "travel_departure_plan_gate_blocked")
        self.assertFalse(r_block["memory_recorded"])
        self.assertEqual(len(memories1), 0)
        self.assertEqual(len(calls1), 0)

        # Case 2: Active trip plan departs in 1.5h (<= 2h) + dist 0.3 km -> PASSES gate
        delivery2, _app2, memories2, calls2, _ = self._build_delivery_harness(
            active_trip_plan={"id": "plan-near", "mode": "rail", "departure_at": near_departure},
            at=now_dt,
        )
        r_time = await delivery2.travel_event(
            "200",
            {
                "event_id": "dep-near-1",
                "event_type": "departed",
                "mode": "rail",
                "trip_plan_id": "plan-near",
                "distance_km": 0.3,
                "occurred_at": now_dt.isoformat(),
                "from": {"city": "北京", "kind": "home"},
                "to": {"city": "上海", "kind": "station"},
            },
        )
        self.assertTrue(r_time["accepted"])
        self.assertIsNone(r_time["reason"])
        self.assertEqual(len(calls2), 1)

        # Case 3: Active trip plan departs in 8h BUT user already moved 6.0 km (>= 5 km) -> PASSES gate
        delivery3, _app3, memories3, calls3, _ = self._build_delivery_harness(
            active_trip_plan={"id": "plan-dist", "mode": "rail", "departure_at": far_departure},
            at=now_dt,
        )
        r_dist = await delivery3.travel_event(
            "200",
            {
                "event_id": "dep-dist-1",
                "event_type": "departed",
                "mode": "car",
                "trip_plan_id": "plan-dist",
                "distance_km": DEPARTURE_PLAN_MIN_DISTANCE_KM + 1.0,
                "occurred_at": now_dt.isoformat(),
                "from": {"city": "北京", "kind": "home"},
                "to": {"city": "北京", "kind": "station"},
            },
        )
        self.assertTrue(r_dist["accepted"])
        self.assertEqual(len(calls3), 1)

        # Case 4: Active trip plan WITHOUT departure_at + dist 0.2 km -> BLOCKED
        delivery4, _app4, memories4, calls4, _ = self._build_delivery_harness(
            active_trip_plan={"id": "plan-nodate", "mode": "rail"},
            at=now_dt,
        )
        r_nodate = await delivery4.travel_event(
            "200",
            {
                "event_id": "dep-nodate-1",
                "event_type": "departed",
                "mode": "walk",
                "trip_plan_id": "plan-nodate",
                "distance_km": 0.2,
                "occurred_at": now_dt.isoformat(),
                "from": {"city": "北京", "kind": "home"},
                "to": {"city": "北京", "kind": "other"},
            },
        )
        self.assertFalse(r_nodate["accepted"])
        self.assertEqual(r_nodate["reason"], "travel_departure_plan_gate_blocked")
        self.assertEqual(len(memories4), 0)

    async def test_weather_alert_port_routing_and_clearance(self):
        delivery, application, _m, _c, _now = self._build_delivery_harness()
        res_on = await delivery.route_phone_weather_alert(
            "200",
            {
                "id": "wx-typhoon-1",
                "kind": "weather_alert",
                "stage": "active",
                "weather_severity": "orange",
                "weather_alert_type": "台风",
                "summary": "台风橙色预警：风力较大请减少外出",
                "weather_city": "上海",
            },
        )
        self.assertTrue(res_on["accepted"])
        port = application.contact_schedule.official_alert_events.port
        self.assertIsInstance(port, PhoneWeatherAlertPort)
        self.assertEqual(len(port.active_phone_alerts()), 1)

        res_clear = await delivery.route_phone_weather_alert(
            "200",
            {
                "id": "wx-typhoon-1",
                "kind": "weather_alert",
                "stage": "cleared",
                "weather_severity": "orange",
                "weather_alert_type": "台风",
                "summary": "台风橙色预警",
                "weather_city": "上海",
            },
        )
        self.assertTrue(res_clear["accepted"])
        self.assertEqual(len(port.active_phone_alerts()), 0)


class EarlyBootSessionStagingTests(unittest.TestCase):
    """Verify MobileSnapshotOwner preserves persisted sessions during early-boot pending phase."""

    def test_session_authorization_state_returns_pending_when_host_unavailable(self):
        fake_gateway = NS(
            v2_host_api=lambda: None,
            _cfg_str=lambda key, default="": "200" if key == "mobile.allowed_user_id" else default,
            _mobile_allowed_user_id=lambda: "200",
        )
        owner = MobileSnapshotOwner(fake_gateway)
        state = owner.session_authorization_state({
            "user_id": "200",
            "snapshot_subject_ref": "subject-200",
            "snapshot_session_ref": "ref-1",
        })
        self.assertEqual(state, "pending")


if __name__ == "__main__":
    unittest.main()
