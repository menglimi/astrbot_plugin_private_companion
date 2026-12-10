"""Tests for cross-platform (Android/iOS) mobile pairing & protocol discovery."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tests.test_mobile_gateway_v2_auth_and_persistence import _MobileV2Harness


class MobileCrossPlatformPairingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="companion-mobile-xplat-")
        self.addCleanup(self._tmp.cleanup)
        self.data_dir = Path(self._tmp.name)

    async def test_health_declares_supported_platforms(self):
        gw = _MobileV2Harness(self.data_dir, public_base_url="https://companion.example.test")
        body, status = await gw.call(gw.mobile_health)
        self.assertEqual((status, body["ok"]), (200, True))
        self.assertEqual(body["data"]["supported_platforms"], ["android", "ios"])

    async def test_ios_qr_redeem_and_refresh_preserve_platform(self):
        gw = _MobileV2Harness(self.data_dir, public_base_url="https://companion.example.test")
        issued = gw._mobile_issue_qr_code()
        self.assertIn("companion://pair?", issued["qr_uri"])
        self.assertIn("https%3A%2F%2Fcompanion.example.test", issued["qr_uri"])

        redeem_body, redeem_status = await gw.call(
            gw.mobile_auth_qr_redeem,
            payload={
                "code": issued["code"],
                "device_id": "ios-a1b2c3d4",
                "device_name": "iPhone 16 Pro",
                "platform": "ios_native",
            },
        )
        self.assertEqual(redeem_status, 200)
        self.assertEqual(redeem_body["data"]["platform"], "ios")
        refresh_token = redeem_body["data"]["refresh_token"]

        # Persist and reload to verify platform survives restart
        gw2 = _MobileV2Harness(self.data_dir, public_base_url="https://companion.example.test")
        gw2._mobile_load_persisted_state()
        devices = gw2._mobile_list_devices_for_user("200")
        self.assertEqual(len(devices), 1)
        self.assertEqual(devices[0]["platform"], "ios")
        self.assertEqual(devices[0]["device_name"], "iPhone 16 Pro")

        # Refresh keeps platform without requiring client to resend
        ref_body, ref_status = await gw2.call(
            gw2.mobile_auth_refresh,
            payload={"refresh_token": refresh_token, "device_id": "ios-a1b2c3d4"},
        )
        self.assertEqual(ref_status, 200)
        self.assertEqual(ref_body["data"]["platform"], "ios")

        # iOS direct pair without device_name defaults to iOS display name
        i_body, i_status = await gw2.call(
            gw2.mobile_pair,
            token=gw2._mobile_pairing_token(),
            payload={"device_id": "ios-default", "client_platform": "iOS"},
        )
        self.assertEqual(i_status, 200)
        self.assertEqual(i_body["data"]["platform"], "ios")
        all_devices = {d["device_id"]: d for d in gw2._mobile_list_devices_for_user("200")}
        self.assertIn("iOS", all_devices["ios-default"]["device_name"])

    async def test_legacy_android_pair_without_platform_remains_backward_compatible(self):
        gw = _MobileV2Harness(self.data_dir)
        body, status = await gw.call(
            gw.mobile_pair,
            token=gw._mobile_pairing_token(),
            payload={"device_id": "and-001", "device_name": "Pixel 9"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["data"]["platform"], "android")



    def test_qr_png_fallback_and_ios_native_call_allowlist(self):
        from pathlib import Path
        from astrbot_host.native_extensions.reality.mobile_gateway_auth_v2 import _render_qr_png_data_uri

        uri = "companion://pair?code=demo&v=2"
        rendered = _render_qr_png_data_uri(uri)
        # Either empty (when qrcode/Pillow not installed) or a valid PNG data URI
        self.assertTrue(rendered == "" or rendered.startswith("data:image/png;base64,"))
        self.assertEqual(_render_qr_png_data_uri(""), "")

        repo_root = Path(__file__).resolve().parents[1]
        index_html = (repo_root / "pages" / "陪伴小屋" / "index.html").read_text(encoding="utf-8")
        self.assertIn("local-qr-svg.js", index_html)
        gw_src = (repo_root / "astrbot_host" / "native_extensions" / "reality" / "mobile_gateway.py").read_text(encoding="utf-8")
        self.assertGreaterEqual(gw_src.count("'ios_native'"), 3)


if __name__ == "__main__":
    unittest.main()
