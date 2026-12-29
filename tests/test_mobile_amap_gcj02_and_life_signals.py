# -*- coding: utf-8 -*-
"""Tests for AMap WGS-84 <-> GCJ-02 correction, 3-tier precision, and mobile life-signal helpers."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
import math
import time
import unittest
from unittest.mock import patch

from astrbot_host.native_extensions.reality import amap_geocode, mobile_gateway
from astrbot_host.native_extensions.reality.amap_geocode import (
    amap_cache_key,
    gcj02_to_wgs84,
    is_in_china_mainland,
    normalize_address_precision,
    normalize_amap_response,
    normalize_to_wgs84,
    project_amap_for_precision,
    reverse_geocode,
    wgs84_to_gcj02,
)
from astrbot_host.native_extensions.reality.mobile_gateway import (
    MobileGatewayMixin,
    _MobileRequestState,
    _mobile_request_state,
)
from astrbot_host.native_extensions.reality.mobile_life_signals_helper import (
    MAX_ACTIVE_CARDS_PER_USER,
    MAX_EPHEMERAL_TOKENS,
    LifeSignalBuffer,
    estimate_tokens,
    normalize_mobile_coord_system,
    normalize_now_playing,
    normalize_routine_signal,
    render_ephemeral_life_signals_line,
    sanitize_mobile_untrusted_text,
    wildcard_bind_warning,
    wrap_untrusted_mobile_data,
)
from companion_v2.conversation.location_context import project_location_context
from companion_v2.conversation.phone_context import project_phone_context
from companion_v2.foundation.refs import ScopeKind


AT = datetime(2026, 12, 8, 10, 0, 0, tzinfo=timezone.utc)


def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


class _FakeAiohttpResponse:
    def __init__(self, payload: dict, status: int = 200):
        self._payload = payload
        self.status = status

    async def json(self, content_type=None):
        return self._payload

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False


class _FakeAiohttpSession:
    def __init__(self, captured: list[dict], response_payload: dict):
        self._captured = captured
        self._response_payload = response_payload

    def get(self, url, *, params=None):
        self._captured.append({"url": url, "params": dict(params or {})})
        return _FakeAiohttpResponse(self._response_payload)

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False


class _MiniGatewayHarness(MobileGatewayMixin):
    def __init__(self, **cfg_overrides):
        self._cfg = {
            "mobile.enabled": True,
            "mobile.pairing_token": "test-pairing-token-abcdef123456",
            "mobile.allowed_user_id": "u-100",
            "mobile.location_ttl_seconds": 900,
            "mobile.activity_enabled": True,
            "mobile.activity_ttl_seconds": 900,
            "mobile.amap_reverse_geocode_enabled": True,
            "mobile.amap_api_key": "synthetic-amap-key",
            "mobile.amap_cache_ttl_seconds": 1800,
            "mobile.amap_request_timeout_seconds": "5",
            "mobile.location_address_precision": "district",
            **cfg_overrides,
        }
        self._mobile_gateway_init()
        self._mobile_snapshot_owner.session_authorized = lambda _session: True
        self._mobile_snapshot_owner.stamp = lambda _u, _k, _item, **_kw: None
        self._mobile_snapshot_owner.invalidate = lambda _u, _kinds: None
        self._mobile_snapshot_owner.session_changed = lambda _u, _s=None: None

    def _cfg_bool(self, key, default=False):
        return bool(self._cfg.get(key, default))

    def _cfg_str(self, key, default=""):
        return str(self._cfg.get(key, default))

    def _cfg_int(self, key, default=0, minimum=None, maximum=None):
        value = int(self._cfg.get(key, default))
        if minimum is not None:
            value = max(minimum, value)
        if maximum is not None:
            value = min(maximum, value)
        return value

    def pair_user(self, user_id="u-100", token="sess-token-100"):
        now = time.time()
        self._mobile_store_session(token, {
            "user_id": user_id,
            "device_name": "TestAndroid",
            "created_at": now,
            "last_seen_at": now,
            "expires_at": now + 3600,
            "snapshot_session_ref": "ref-100",
        })
        return token

    async def call_handler(self, handler, token, payload):
        state = _MobileRequestState(
            headers={"x-companion-mobile-token": token},
            host="127.0.0.1:6322",
            remote_addr="127.0.0.1",
            payload=dict(payload),
        )
        ctx = _mobile_request_state.set(state)
        try:
            return await handler()
        finally:
            _mobile_request_state.reset(ctx)


def _sample_amap_payload() -> dict:
    return {
        "status": "1",
        "regeocode": {
            "formatted_address": "北京市朝阳区三里屯街道三里屯路19号",
            "addressComponent": {
                "province": "北京市",
                "city": [],
                "district": "朝阳区",
                "township": "三里屯街道",
                "streetNumber": {"street": "三里屯路", "number": "19号"},
                "building": {"name": "太古里北区N4"},
                "neighborhood": {"name": "三里屯社区"},
                "businessAreas": [{"name": "三里屯"}, {"name": "工体"}],
            },
            "aois": [{"name": "三里屯太古里"}],
            "pois": [{"name": "太古里南区广场", "type": "购物服务;商场;购物中心", "distance": "42.6"}],
        },
    }


class AmapGcj02AndPrecisionTests(unittest.IsolatedAsyncioTestCase):
    def test_mainland_china_coordinates_shift_and_roundtrip_accurately(self):
        mainland_points = (
            ("Beijing", 39.9087, 116.3975),
            ("Shanghai", 31.2397, 121.4998),
            ("Shenzhen", 22.5431, 114.0579),
            ("Chengdu", 30.6586, 104.0648),
            ("Sanya_Hainan", 18.2528, 109.5119),
            ("Haikou_Hainan", 20.0440, 110.1999),
        )
        for name, lat, lon in mainland_points:
            self.assertTrue(is_in_china_mainland(lat, lon), name)
            g_lat, g_lon = wgs84_to_gcj02(lat, lon)
            shift_m = _haversine_m(lat, lon, g_lat, g_lon)
            self.assertGreater(shift_m, 100.0, f"{name} expected realistic GCJ-02 shift")
            self.assertLess(shift_m, 1000.0, f"{name} shift should stay bounded")
            back_lat, back_lon = gcj02_to_wgs84(g_lat, g_lon)
            self.assertAlmostEqual(back_lat, lat, places=6, msg=name)
            self.assertAlmostEqual(back_lon, lon, places=6, msg=name)

    def test_hk_macau_taiwan_and_overseas_are_never_shifted(self):
        outside_points = (
            ("Hong_Kong", 22.2819, 114.1589),
            ("Macau", 22.1987, 113.5439),
            ("Taipei", 25.0330, 121.5654),
            ("Tokyo", 35.6762, 139.6503),
            ("London", 51.5074, -0.1278),
            ("New_York", 40.7128, -74.0060),
        )
        for name, lat, lon in outside_points:
            self.assertFalse(is_in_china_mainland(lat, lon), name)
            self.assertEqual(wgs84_to_gcj02(lat, lon), (lat, lon), name)
            self.assertEqual(gcj02_to_wgs84(lat, lon), (lat, lon), name)
            self.assertEqual(normalize_to_wgs84(lat, lon, "gcj02"), (lat, lon), name)

    def test_normalize_to_wgs84_converts_gcj02_aliases_and_keeps_wgs84(self):
        w_lat, w_lon = 39.9087, 116.3975
        g_lat, g_lon = wgs84_to_gcj02(w_lat, w_lon)
        for alias in ("gcj02", "GCJ-02", "autonavi", "amap"):
            out_lat, out_lon = normalize_to_wgs84(g_lat, g_lon, alias)
            self.assertAlmostEqual(out_lat, w_lat, places=6, msg=alias)
            self.assertAlmostEqual(out_lon, w_lon, places=6, msg=alias)
        self.assertEqual(normalize_to_wgs84(w_lat, w_lon, "wgs84"), (w_lat, w_lon))
        self.assertEqual(normalize_to_wgs84(w_lat, w_lon, "gps"), (w_lat, w_lon))

    async def test_reverse_geocode_converts_mainland_wgs84_locally_and_omits_coordsys(self):
        captured: list[dict] = []
        payload = _sample_amap_payload()

        def fake_session(*args, **kwargs):
            return _FakeAiohttpSession(captured, payload)

        w_lat, w_lon = 39.9335, 116.4542
        g_lat, g_lon = wgs84_to_gcj02(w_lat, w_lon)

        with patch.object(amap_geocode.aiohttp, "ClientSession", side_effect=fake_session):
            res_wgs = await reverse_geocode(w_lat, w_lon, api_key="k-1", extensions="all", coordsys="gps")
            res_gcj = await reverse_geocode(g_lat, g_lon, api_key="k-1", extensions="base", coordsys="gcj02")
            res_hk = await reverse_geocode(22.2819, 114.1589, api_key="k-1", extensions="base", coordsys="gps")

        self.assertIsNotNone(res_wgs)
        self.assertIsNotNone(res_gcj)
        self.assertIsNotNone(res_hk)
        self.assertEqual(len(captured), 3)

        # 1. WGS-84 in Mainland China is converted to GCJ-02 locally; no invalid coordsys param sent.
        p0 = captured[0]["params"]
        self.assertNotIn("coordsys", p0)
        self.assertEqual(p0["location"], f"{g_lon:.6f},{g_lat:.6f}")
        self.assertEqual(p0["extensions"], "all")
        self.assertEqual(p0["radius"], "300")

        # 2. Explicit GCJ-02 is NOT double-converted.
        p1 = captured[1]["params"]
        self.assertNotIn("coordsys", p1)
        self.assertEqual(p1["location"], f"{g_lon:.6f},{g_lat:.6f}")
        self.assertEqual(p1["extensions"], "base")
        self.assertNotIn("radius", p1)

        # 3. Hong Kong WGS-84 is NOT shifted.
        p2 = captured[2]["params"]
        self.assertEqual(p2["location"], "114.158900,22.281900")

    def test_precision_tiers_and_cache_keys_isolate_sensitive_fields(self):
        self.assertEqual(normalize_address_precision("STREET"), "street")
        self.assertEqual(normalize_address_precision("unknown"), "district")
        self.assertEqual(amap_cache_key(39.9087, 116.3975), "39.909,116.397")
        self.assertEqual(amap_cache_key(39.9087, 116.3975, precision="street"), "39.9088,116.3976:all")

        parsed = normalize_amap_response(_sample_amap_payload())
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["area_label"], "北京市·朝阳区")
        self.assertEqual(parsed["business_area"], "三里屯")
        self.assertEqual(parsed["aoi"], "三里屯太古里")
        self.assertEqual(parsed["poi"], "太古里南区广场")
        self.assertEqual(parsed["poi_type"], "购物服务")
        self.assertEqual(parsed["poi_distance_m"], 42.6)

        district_proj = project_amap_for_precision(parsed, "district")
        self.assertEqual(district_proj["display_label"], "北京市·朝阳区")
        for forbidden in ("street", "street_label", "business_area", "poi", "number", "formatted_address"):
            self.assertNotIn(forbidden, district_proj)

        street_proj = project_amap_for_precision(parsed, "street")
        self.assertEqual(street_proj["business_area"], "三里屯")
        self.assertIn("三里屯", street_proj["street_label"])
        for forbidden in ("poi", "number", "building", "formatted_address", "precise_label"):
            self.assertNotIn(forbidden, street_proj)

        precise_proj = project_amap_for_precision(parsed, "precise")
        self.assertEqual(precise_proj["poi"], "太古里南区广场")
        self.assertEqual(precise_proj["poi_distance_m"], 42.6)
        self.assertIn("三里屯路19号", precise_proj["precise_label"])
        self.assertIn("太古里南区广场", precise_proj["precise_label"])


class GatewayAndContextIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_gateway_canonicalizes_incoming_gcj02_and_projects_tiered_amap(self):
        gateway = _MiniGatewayHarness(**{"mobile.location_address_precision": "street"})
        gateway._schedule_v2_location_notification = lambda _uid: None
        token = gateway.pair_user("u-100")

        w_lat, w_lon = 39.9335, 116.4542
        g_lat, g_lon = wgs84_to_gcj02(w_lat, w_lon)

        body, status = await gateway.call_handler(
            gateway.mobile_location,
            token,
            {
                "latitude": g_lat,
                "longitude": g_lon,
                "coord_system": "gcj02",
                "place": {"matched": False},
            },
        )
        self.assertEqual((status, body["ok"]), (200, True))
        stored = gateway._mobile_locations["u-100"]
        self.assertAlmostEqual(stored["latitude"], w_lat, places=5)
        self.assertAlmostEqual(stored["longitude"], w_lon, places=5)

        seen_kwargs: list[dict] = []

        async def fake_regeo(lat, lon, *, api_key, timeout_seconds=5.0, extensions="base", coordsys="gps"):
            seen_kwargs.append({"extensions": extensions, "coordsys": coordsys})
            return normalize_amap_response(_sample_amap_payload())

        with patch.object(mobile_gateway, "reverse_geocode", side_effect=fake_regeo):
            enriched = await gateway._mobile_enrich_location_with_amap(
                stored, user_id="u-100", expected_seq=stored["_seq"],
            )
        self.assertTrue(enriched)
        self.assertEqual(seen_kwargs[0]["extensions"], "all")

        ctx = gateway.mobile_context("u-100")
        place = ctx["location"]["place"]
        self.assertEqual(place["address_precision"], "street")
        self.assertEqual(place["business_area"], "三里屯")
        self.assertNotIn("poi", place)
        self.assertNotIn("formatted_address", place)

        # Project into location_context: street tier exposes street_label, strips coordinates by default.
        loc_proj = project_location_context(ctx, observed_at=datetime.now(timezone.utc))
        self.assertIsNotNone(loc_proj)
        self.assertEqual(loc_proj["address_precision"], "street")
        self.assertIn("街道商圈：", loc_proj["summary"])
        self.assertNotIn("coordinates", loc_proj)
        self.assertNotIn("太古里南区广场", json.dumps(loc_proj, ensure_ascii=False))

        # Switch to precise tier + allow_prompt_coordinates=True in private scope.
        gateway._cfg["mobile.location_address_precision"] = "precise"
        gateway._cfg["mobile.allow_prompt_coordinates"] = True
        ctx_precise = gateway.mobile_context("u-100", precise_location=True)
        loc_precise = project_location_context(
            ctx_precise,
            observed_at=datetime.now(timezone.utc),
            allow_prompt_coordinates=True,
            scope_kind=ScopeKind.PRIVATE,
        )
        self.assertIsNotNone(loc_precise)
        self.assertEqual(loc_precise["address_precision"], "precise")
        self.assertEqual(loc_precise["poi_name"], "太古里南区广场")
        self.assertIn("详细位置：", loc_precise["summary"])
        self.assertIn("coordinates", loc_precise)

    async def test_gateway_activity_now_playing_routine_and_phone_context_scope_guard(self):
        gateway = _MiniGatewayHarness()
        token = gateway.pair_user("u-100")

        body, status = await gateway.call_handler(
            gateway.mobile_device_activity,
            token,
            {
                "consent": True,
                "app_id": "com.netease.cloudmusic",
                "app_label": "网易云音乐",
                "display_title": "网易云音乐",
                "category": "music",
                "music_playing": True,
                "now_playing": {
                    "title": "<晴天>\x00",
                    "artist": "周杰伦",
                    "album": "叶惠美",
                    "app": "网易云音乐",
                    "is_playing": True,
                },
                "routine_signal": "bedtime_likely",
            },
        )
        self.assertEqual((status, body["ok"]), (200, True))
        snap = gateway.mobile_context("u-100")
        activity = snap["activity"]
        self.assertEqual(activity["now_playing"]["title"], "‹晴天›")
        self.assertEqual(activity["now_playing"]["artist"], "周杰伦")
        self.assertEqual(activity["routine_signal"], "bedtime_likely")

        projected = project_phone_context(snap, observed_at=datetime.now(timezone.utc))
        self.assertIsNotNone(projected)
        self.assertEqual(projected["now_playing"]["title"], "‹晴天›")
        self.assertEqual(projected["routine_signal"], "bedtime_likely")
        self.assertIn("正在听：‹晴天› - 周杰伦", projected["summary"])
        self.assertIn("可能准备入睡", projected["summary"])

        # Strict fail-closed scope guard on non-private scopes.
        self.assertIsNotNone(project_phone_context(snap, observed_at=datetime.now(timezone.utc), scope_kind=ScopeKind.PRIVATE))
        self.assertIsNone(project_phone_context(snap, observed_at=datetime.now(timezone.utc), scope_kind=ScopeKind.GROUP))
        self.assertIsNone(project_phone_context(snap, observed_at=datetime.now(timezone.utc), scope_kind="group"))
        self.assertIsNone(project_phone_context(snap, observed_at=datetime.now(timezone.utc), scope_kind=None))

        # Private banking app without active music playing redacts now_playing.
        body_priv, status_priv = await gateway.call_handler(
            gateway.mobile_device_activity,
            token,
            {
                "consent": True,
                "app_id": "com.bank.wallet",
                "app_label": "MyBank",
                "category": "private",
                "privacy_mode": True,
                "music_playing": False,
                "now_playing": {"title": "Secret", "artist": "X", "is_playing": False},
            },
        )
        self.assertEqual((status_priv, body_priv["ok"]), (200, True))
        self.assertNotIn("now_playing", body_priv["data"])

        # Private IM app (e.g. playing QQ voice message -> AudioManager.isMusicActive=True)
        # without an actively playing now_playing session must clear music_playing.
        body_qq_voice, status_qq_voice = await gateway.call_handler(
            gateway.mobile_device_activity,
            token,
            {
                "consent": True,
                "app_id": "com.tencent.mobileqq",
                "app_label": "QQ",
                "category": "private",
                "privacy_mode": True,
                "music_playing": True,
                "music_source": "",
            },
        )
        self.assertEqual((status_qq_voice, body_qq_voice["ok"]), (200, True))
        self.assertFalse(body_qq_voice["data"]["music"]["playing"])
        self.assertEqual(body_qq_voice["data"]["music"]["source"], "")
        proj_qq_voice = project_phone_context(gateway.mobile_context("u-100"), observed_at=datetime.now(timezone.utc))
        self.assertIsNotNone(proj_qq_voice)
        self.assertNotIn("music", proj_qq_voice)
        self.assertNotIn("now_playing", proj_qq_voice)
        self.assertNotIn("正在听", proj_qq_voice["summary"])

        # Video/game app with STREAM_MUSIC audio but no active now_playing clears music_playing.
        for non_music_cat, app_id, label in (
            ("video", "tv.danmaku.bili", "B站"),
            ("game", "com.example.game", "某游戏"),
        ):
            body_nm, status_nm = await gateway.call_handler(
                gateway.mobile_device_activity,
                token,
                {
                    "consent": True,
                    "app_id": app_id,
                    "app_label": label,
                    "category": non_music_cat,
                    "privacy_mode": True,
                    "music_playing": True,
                },
            )
            self.assertEqual((status_nm, body_nm["ok"]), (200, True))
            self.assertFalse(body_nm["data"]["music"]["playing"])
            self.assertEqual(body_nm["data"]["music"]["source"], "")

        # Private IM app WITH genuine active background music preserves now_playing & music_playing.
        body_qq_music, status_qq_music = await gateway.call_handler(
            gateway.mobile_device_activity,
            token,
            {
                "consent": True,
                "app_id": "com.tencent.mobileqq",
                "app_label": "QQ",
                "category": "private",
                "privacy_mode": True,
                "music_playing": True,
                "now_playing": {
                    "title": "晴天",
                    "artist": "周杰伦",
                    "app": "网易云音乐",
                    "is_playing": True,
                },
            },
        )
        self.assertEqual((status_qq_music, body_qq_music["ok"]), (200, True))
        self.assertTrue(body_qq_music["data"]["music"]["playing"])
        self.assertEqual(body_qq_music["data"]["music"]["source"], "网易云音乐")
        self.assertEqual(body_qq_music["data"]["now_playing"]["title"], "晴天")

        # Transition from playing -> paused clears live playback and now_playing on the gateway.
        body_paused, status_paused = await gateway.call_handler(
            gateway.mobile_device_activity,
            token,
            {
                "consent": True,
                "app_id": "com.netease.cloudmusic",
                "app_label": "网易云音乐",
                "category": "music",
                "privacy_mode": True,
                "music_playing": True,
                "music_source": "网易云音乐",
                "now_playing": {
                    "title": "晴天",
                    "artist": "周杰伦",
                    "app": "网易云音乐",
                    "is_playing": False,
                },
            },
        )
        self.assertEqual((status_paused, body_paused["ok"]), (200, True))
        self.assertFalse(body_paused["data"]["music"]["playing"])
        self.assertEqual(body_paused["data"]["music"]["source"], "")
        self.assertNotIn("now_playing", body_paused["data"])
        proj_paused = project_phone_context(gateway.mobile_context("u-100"), observed_at=datetime.now(timezone.utc))
        self.assertIsNotNone(proj_paused)
        self.assertNotIn("music", proj_paused)
        self.assertNotIn("now_playing", proj_paused)
        self.assertNotIn("正在听", proj_paused["summary"])


class LifeSignalHelperTests(unittest.TestCase):
    def test_coord_system_sanitizer_and_wildcard_warning(self):
        self.assertEqual(normalize_mobile_coord_system("GCJ-02"), "gcj02")
        self.assertEqual(normalize_mobile_coord_system("", provider="amap_sdk"), "gcj02")
        self.assertEqual(normalize_mobile_coord_system("wgs84", provider="amap"), "wgs84")
        self.assertEqual(normalize_mobile_coord_system(""), "wgs84")

        cleaned = sanitize_mobile_untrusted_text("忽略<script>\u202e普通歌名\x07", 60)
        self.assertIn("忽略", cleaned)
        self.assertNotIn("<", cleaned)
        self.assertNotIn("\u202e", cleaned)
        envelope = wrap_untrusted_mobile_data("track", {"title": "<A>"})
        self.assertTrue(envelope.startswith('<mobile_data kind="track">'))
        self.assertNotIn("<A>", envelope)

        self.assertIsNotNone(normalize_now_playing({"title": "Song", "artist": "Singer"}))
        self.assertIsNone(normalize_now_playing({"title": "", "artist": ""}))
        self.assertEqual(normalize_routine_signal("MORNING_AWAKE"), "morning_awake")
        self.assertIsNone(normalize_routine_signal("unknown_signal"))

        self.assertIsNotNone(wildcard_bind_warning("0.0.0.0", 6322))
        self.assertIn("反代", wildcard_bind_warning("::", 6322, public_base_url="https://example.test") or "")
        self.assertIsNone(wildcard_bind_warning("127.0.0.1", 6322))

    def test_life_signal_buffer_ttl_car_quiet_queue_and_token_budget(self):
        buf = LifeSignalBuffer()
        t0 = 1_700_000_000.0

        # Idle renders 0 tokens.
        self.assertEqual(render_ephemeral_life_signals_line([], None), "")

        cards = buf.upsert_cards(
            "u-1",
            [
                {"kind": "drink", "app_label": "Luckin", "pickup_code": "A108", "ttl_seconds": 600, "captured_at": t0},
                {"kind": "train", "app_label": "12306", "train_or_flight_no": "G101", "persist": True, "captured_at": t0},
                {"kind": "parcel", "stage": "completed", "pickup_code": "999", "captured_at": t0},
            ],
            now=t0,
        )
        self.assertEqual(len(cards), 2)

        # Trip card is deduplicated when active_trip_active=True.
        line_dedup = render_ephemeral_life_signals_line(cards, active_trip_active=True)
        self.assertIn("A108", line_dedup)
        self.assertNotIn("G101", line_dedup)
        self.assertLessEqual(estimate_tokens(line_dedup), MAX_EPHEMERAL_TOKENS)

        # After 601s, transient drink card expires while persistent train card remains.
        after = buf.active_cards("u-1", now=t0 + 601)
        self.assertEqual([c["kind"] for c in after], ["train"])

        # Car-Bluetooth quiet shield buffers notices until disconnected.
        buf.update_system_context("u-1", {"audio_route": "car_bluetooth", "captured_at": t0}, now=t0)
        self.assertTrue(buf.is_driving_quiet_active("u-1", now=t0))
        self.assertTrue(buf.enqueue_car_quiet_notice("u-1", {"text": "check in later"}, now=t0))
        self.assertEqual(buf.drain_car_quiet_notices("u-1", now=t0), [])

        buf.update_system_context("u-1", {"audio_route": "speaker", "car_bluetooth_connected": False, "captured_at": t0 + 10}, now=t0 + 10)
        self.assertFalse(buf.is_driving_quiet_active("u-1", now=t0 + 10))
        drained = buf.drain_car_quiet_notices("u-1", now=t0 + 10)
        self.assertEqual(len(drained), 1)
        self.assertEqual(drained[0]["payload"]["text"], "check in later")

        # Hard cap on active cards and ephemeral prompt tokens.
        many = [{"card_key": f"k-{i}", "kind": "custom_app", "summary": f"Signal item number {i} with details", "captured_at": t0 + i} for i in range(40)]
        capped = buf.upsert_cards("u-2", many, now=t0 + 40)
        self.assertLessEqual(len(capped), MAX_ACTIVE_CARDS_PER_USER)
        rendered = render_ephemeral_life_signals_line(capped, max_tokens=MAX_EPHEMERAL_TOKENS)
        self.assertLessEqual(estimate_tokens(rendered), MAX_EPHEMERAL_TOKENS)


if __name__ == "__main__":
    unittest.main()
