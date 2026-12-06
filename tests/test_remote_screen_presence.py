"""Cross-platform tests for collector GET /presence 14-key zero-screenshot schema, privacy scrubbing, and probes."""

from __future__ import annotations

from datetime import datetime, timezone
import io
import json
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from PIL import Image

from tools import remote_screen_collector as collector_mod
from tools.remote_screen_collector import (
    ALLOWED_APP_CATEGORIES,
    ALLOWED_DISPLAY_POWER,
    ALLOWED_MEDIA_STATUSES,
    ALLOWED_PRESENCE_STATES,
    MAX_IDLE_SECONDS,
    MAX_TELEMETRY_TEXT_CHARS,
    MEDIA_RESPONSE_KEYS,
    POWER_RESPONSE_KEYS,
    PRESENCE_PROTOCOL,
    PRESENCE_RESPONSE_KEYS,
    PROTOCOL,
    Collector,
    classify_foreground,
    classify_presence,
    make_server,
    probe_presence,
    scrub_telemetry_text,
)


def _jpeg_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (16, 12), "navy").save(buf, format="JPEG")
    return buf.getvalue()


class ForegroundClassificationTests(unittest.TestCase):
    def test_privacy_markers_take_precedence_over_all_categories(self):
        private_cases = [
            ("1Password.exe", "1Password"),
            ("Bitwarden.exe", "Vault - Bitwarden"),
            ("KeePassXC.exe", "passwords.kdbx - KeePassXC"),
            ("Enpass.exe", "Enpass"),
            ("chrome.exe", "New Incognito Tab - Google Chrome"),
            ("msedge.exe", "Settings - InPrivate - Microsoft Edge"),
            ("firefox.exe", "无痕窗口 - Mozilla Firefox"),
            ("chrome.exe", "隐私浏览 - Google Chrome"),
            ("chrome.exe", "支付宝 - 收银台 - Google Chrome"),
            ("WeChat.exe", "微信支付"),
            ("msedge.exe", "Online Banking Login - Microsoft Edge"),
            ("chrome.exe", "Google Authenticator - Chrome"),
            ("chrome.exe", "OTP Verification - Google Chrome"),
            ("Code.exe", ".env - my-project - Visual Studio Code"),
            ("Code.exe", ".env.production - Visual Studio Code"),
            ("Code.exe", "credentials.json - Visual Studio Code"),
            ("Code.exe", "secrets.yaml - Visual Studio Code"),
            ("Code.exe", "id_rsa - Visual Studio Code"),
            ("Code.exe", "id_ed25519 - Visual Studio Code"),
            ("/usr/bin/keepassxc", "Personal"),
        ]
        for proc, title in private_cases:
            with self.subTest(proc=proc, title=title):
                category, redacted = classify_foreground(proc, title)
                self.assertEqual(category, "private")
                self.assertTrue(redacted)

    def test_otp_boundary_does_not_false_positive_on_hotspot(self):
        category, redacted = classify_foreground("SystemSettings.exe", "Mobile Hotspot Settings")
        self.assertEqual(category, "system")
        self.assertFalse(redacted)

    def test_chat_applications_map_to_chat(self):
        chat_cases = [
            ("QQ.exe", "群聊"),
            ("QQNT.exe", "好友消息"),
            ("WeChat.exe", "Alice"),
            ("Telegram.exe", "Saved Messages"),
            ("Discord.exe", "#general"),
            ("Slack.exe", "engineering"),
            ("Feishu.exe", "工作台"),
            ("DingTalk.exe", "消息"),
            ("chrome.exe", "Discord | #dev - Google Chrome"),
        ]
        for proc, title in chat_cases:
            with self.subTest(proc=proc, title=title):
                category, redacted = classify_foreground(proc, title)
                self.assertEqual(category, "chat")
                self.assertFalse(redacted)

    def test_standard_categories_and_fallbacks(self):
        cases = [
            ("Code.exe", "collector.py - Visual Studio Code", "coding"),
            ("C:\\Program Files\\JetBrains\\PyCharm\\bin\\pycharm64.exe", "repo", "coding"),
            ("WindowsTerminal.exe", "PowerShell", "coding"),
            ("chrome.exe", "GitHub - Google Chrome", "browser"),
            ("msedge.exe", "Python Documentation - Microsoft Edge", "browser"),
            ("firefox", "Mozilla", "browser"),
            ("vlc.exe", "movie.mkv - VLC media player", "video"),
            ("PotPlayerMini64.exe", "episode01.mp4", "video"),
            ("chrome.exe", "哔哩哔哩 (゜-゜)つロ 干杯~ - Google Chrome", "video"),
            ("firefox.exe", "YouTube - Mozilla Firefox", "video"),
            ("Spotify.exe", "Favorites", "music"),
            ("cloudmusic.exe", "网易云音乐", "music"),
            ("chrome.exe", "Spotify - Web Player - Google Chrome", "music"),
            ("steam.exe", "Steam", "game"),
            ("GenshinImpact.exe", "Genshin Impact", "game"),
            ("MyGame-Win64-Shipping.exe", "Play", "game"),
            ("SumatraPDF.exe", "paper.pdf", "reading"),
            ("Obsidian.exe", "Notes - Obsidian", "reading"),
            ("chrome.exe", "2401.00001.pdf - Google Chrome", "reading"),
            ("WINWORD.EXE", "report.docx - Word", "office"),
            ("wps.exe", "年度计划.docx", "office"),
            ("explorer.exe", "File Explorer", "system"),
            ("custom_binary.exe", "Custom Tool", "other"),
            ("", "", "unknown"),
            (None, None, "unknown"),
        ]
        for proc, title, expected in cases:
            with self.subTest(proc=proc, title=title):
                category, redacted = classify_foreground(proc, title)
                self.assertEqual(category, expected)
                self.assertFalse(redacted)
                self.assertIn(category, ALLOWED_APP_CATEGORIES)


class PresenceClassificationTests(unittest.TestCase):
    def test_all_seven_states_and_priority_rules(self):
        # 1. locked beats screen_off and active idle time
        self.assertEqual(
            classify_presence(
                locked=True, display_power="off", idle_seconds=0,
                app_category="coding", privacy_redacted=False, media_active=True,
            ),
            "locked",
        )
        # 2. display_power == "off" beats low idle (critical for headless MttVDD monitor-off)
        self.assertEqual(
            classify_presence(
                locked=False, display_power="off", idle_seconds=5,
                app_category="coding", privacy_redacted=False, media_active=True,
            ),
            "screen_off",
        )
        # 3. unknown when idle_seconds is None or bool
        self.assertEqual(
            classify_presence(
                locked=False, display_power="on", idle_seconds=None,
                app_category="coding", privacy_redacted=False, media_active=False,
            ),
            "unknown",
        )
        self.assertEqual(
            classify_presence(
                locked=False, display_power="on", idle_seconds=True,
                app_category="coding", privacy_redacted=False, media_active=False,
            ),
            "unknown",
        )
        # 4. active (< 180s)
        for sec in (0, 12, 179):
            self.assertEqual(
                classify_presence(
                    locked=False, display_power="on", idle_seconds=sec,
                    app_category="coding", privacy_redacted=False, media_active=False,
                ),
                "active",
            )
        # 5. watching_media (180..1799 with media_active or video/music)
        self.assertEqual(
            classify_presence(
                locked=False, display_power="on", idle_seconds=300,
                app_category="other", privacy_redacted=False, media_active=True,
            ),
            "watching_media",
        )
        self.assertEqual(
            classify_presence(
                locked=False, display_power="on", idle_seconds=1799,
                app_category="video", privacy_redacted=False, media_active=False,
            ),
            "watching_media",
        )
        self.assertEqual(
            classify_presence(
                locked=False, display_power="on", idle_seconds=600,
                app_category="music", privacy_redacted=False, media_active=False,
            ),
            "watching_media",
        )
        # reading without active media falls through to idle / afk
        self.assertEqual(
            classify_presence(
                locked=False, display_power="on", idle_seconds=600,
                app_category="reading", privacy_redacted=False, media_active=False,
            ),
            "idle",
        )
        # privacy_redacted suppresses video category heuristic
        self.assertEqual(
            classify_presence(
                locked=False, display_power="on", idle_seconds=600,
                app_category="video", privacy_redacted=True, media_active=False,
            ),
            "idle",
        )
        # 6. idle (180..899) including dim display
        self.assertEqual(
            classify_presence(
                locked=False, display_power="dim", idle_seconds=899,
                app_category="coding", privacy_redacted=False, media_active=False,
            ),
            "idle",
        )
        # 7. afk (>= 900 normal, >= 1800 media)
        self.assertEqual(
            classify_presence(
                locked=False, display_power="on", idle_seconds=900,
                app_category="coding", privacy_redacted=False, media_active=False,
            ),
            "afk",
        )
        self.assertEqual(
            classify_presence(
                locked=False, display_power="on", idle_seconds=1800,
                app_category="video", privacy_redacted=False, media_active=True,
            ),
            "afk",
        )


class ZeroScreenshotAndPrivacyPipelineTests(unittest.TestCase):
    def setUp(self):
        collector_mod._reset_presence_state()
        self.now = datetime(2026, 12, 2, 19, 0, 0, tzinfo=timezone.utc)

    def tearDown(self):
        collector_mod._reset_presence_state()

    def test_zero_screenshot_symbols_removed_and_14_key_schema(self):
        self.assertEqual(len(PRESENCE_RESPONSE_KEYS), 14)
        self.assertNotIn("visual_hash", PRESENCE_RESPONSE_KEYS)
        for removed in ("compute_dhash", "_dhash_distance", "_grab_presence_image"):
            self.assertFalse(hasattr(collector_mod, removed), removed)
        self.assertEqual(MEDIA_RESPONSE_KEYS, frozenset(("status", "title", "artist", "source_app")))
        self.assertEqual(
            POWER_RESPONSE_KEYS,
            frozenset(("has_battery", "on_ac", "battery_percent", "charging", "battery_saver")),
        )

    def test_init_config_writes_safe_opt_in_defaults_without_visual_hash(self):
        with TemporaryDirectory() as tmpdir:
            cfg_path = Path(tmpdir) / "collector.json"
            with patch(
                "sys.argv",
                ["remote_screen_collector.py", "--config", str(cfg_path), "--init", "--device-id", "init-pc"],
            ):
                collector_mod.main()
            written = json.loads(cfg_path.read_text(encoding="utf-8"))
        self.assertEqual(written["device_id"], "init-pc")
        self.assertNotIn("presence_visual_hash", written)
        self.assertFalse(written["presence_share_app_name"])
        self.assertFalse(written["presence_share_window_title"])
        self.assertFalse(written["presence_share_media"])
        self.assertTrue(written["presence_share_power"])

    def test_safe_defaults_withhold_sensitive_fields_but_share_power(self):
        raw = {
            "locked": False,
            "idle_seconds": 10,
            "display_power": "on",
            "app_category": "coding",
            "app_name": "Visual Studio Code",
            "window_title": "collector.py - repo",
            "privacy_redacted": False,
            "media_active": True,
            "media": {"status": "playing", "title": "夜曲", "artist": "周杰伦", "source_app": "cloudmusic.exe"},
            "power": {"has_battery": True, "on_ac": True, "battery_percent": 92, "charging": True, "battery_saver": False},
            "gaps": [],
        }
        with patch("tools.remote_screen_collector.sys.platform", "win32"), patch(
            "tools.remote_screen_collector._probe_windows", return_value=raw,
        ):
            default_res = probe_presence({"device_id": "test-dev"}, now=self.now)
            all_on_res = probe_presence(
                {
                    "device_id": "test-dev",
                    "presence_share_app_name": True,
                    "presence_share_window_title": True,
                    "presence_share_media": True,
                    "presence_share_power": True,
                },
                now=self.now,
            )
            power_off_res = probe_presence({"device_id": "test-dev", "presence_share_power": False}, now=self.now)

        self.assertEqual(set(default_res), PRESENCE_RESPONSE_KEYS)
        self.assertIsNone(default_res["app_name"])
        self.assertIsNone(default_res["window_title"])
        self.assertIsNone(default_res["media"])
        self.assertEqual(set(default_res["power"]), POWER_RESPONSE_KEYS)
        self.assertEqual(default_res["power"]["battery_percent"], 92)

        self.assertEqual(all_on_res["app_name"], "Visual Studio Code")
        self.assertEqual(all_on_res["window_title"], "collector.py - repo")
        self.assertEqual(set(all_on_res["media"]), MEDIA_RESPONSE_KEYS)
        self.assertEqual(all_on_res["media"]["status"], "playing")
        self.assertEqual(all_on_res["media"]["title"], "夜曲")
        self.assertEqual(all_on_res["media"]["artist"], "周杰伦")
        self.assertEqual(all_on_res["media"]["source_app"], "网易云音乐")

        self.assertIsNone(power_off_res["power"])

    def test_ordered_privacy_pipeline_rules(self):
        all_on = {
            "device_id": "priv-pc",
            "presence_share_app_name": True,
            "presence_share_window_title": True,
            "presence_share_media": True,
            "presence_share_power": True,
        }
        # 1. Locked / screen_off clears app_name & window_title; keeps media ONLY if playing.
        for label, locked, dp, m_status, expect_media in (
            ("locked_playing", True, "on", "playing", True),
            ("locked_paused", True, "on", "paused", False),
            ("screen_off_playing", False, "off", "playing", True),
            ("screen_off_stopped", False, "off", "stopped", False),
        ):
            with self.subTest(case=label):
                raw = {
                    "locked": locked,
                    "idle_seconds": 5,
                    "display_power": dp,
                    "app_category": "coding",
                    "app_name": "Visual Studio Code",
                    "window_title": "secret_doc.py",
                    "privacy_redacted": False,
                    "media_active": m_status == "playing",
                    "media": {"status": m_status, "title": "Song", "artist": "Artist", "source_app": "Spotify"},
                    "power": None,
                    "gaps": [],
                }
                with patch("tools.remote_screen_collector.sys.platform", "win32"), patch(
                    "tools.remote_screen_collector._probe_windows", return_value=raw,
                ):
                    res = probe_presence(all_on, now=self.now)
                self.assertIsNone(res["app_name"])
                self.assertIsNone(res["window_title"])
                if expect_media:
                    self.assertIsNotNone(res["media"])
                    self.assertEqual(res["media"]["status"], "playing")
                else:
                    self.assertIsNone(res["media"])

        # 2. Privacy marker (including zero-width obfuscated) wipes app_name and window_title,
        # while keeping unrelated now-playing media independent from foreground window scrubbing.
        cat, red, name, title = collector_mod._apply_foreground_privacy(
            "chrome.exe", "无\u200b痕窗口 - Google Chrome", "Google Chrome",
            share_app_name=True, share_window_title=True,
        )
        self.assertEqual((cat, red, name, title), ("private", True, None, None))

        raw_priv = {
            "locked": False,
            "idle_seconds": 5,
            "display_power": "on",
            "app_category": "private",
            "app_name": "1Password",
            "window_title": "Vault",
            "privacy_redacted": True,
            "media_active": True,
            "media": {"status": "playing", "title": "Song", "artist": "Artist", "source_app": "Spotify"},
            "power": None,
            "gaps": [],
        }
        with patch("tools.remote_screen_collector.sys.platform", "win32"), patch(
            "tools.remote_screen_collector._probe_windows", return_value=raw_priv,
        ):
            priv_res = probe_presence(all_on, now=self.now)
        self.assertTrue(priv_res["privacy_redacted"])
        self.assertEqual(priv_res["app_category"], "private")
        self.assertIsNone(priv_res["app_name"])
        self.assertIsNone(priv_res["window_title"])
        self.assertIsNotNone(priv_res["media"])
        self.assertEqual(priv_res["media"]["title"], "Song")
        self.assertEqual(priv_res["media"]["source_app"], "Spotify")

        # 3. Chat & email apps return app_name ONLY, never window_title.
        for proc, title_in, friendly, expected_cat in (
            ("QQ.exe", "张三 - 聊天窗口", "QQ", "chat"),
            ("WeChat.exe", "项目群(12)", "微信", "chat"),
            ("chrome.exe", "Discord | #private-dm - Google Chrome", "Google Chrome", "chat"),
            ("OUTLOOK.EXE", "Re: 合同报价 - Outlook", "Outlook", "office"),
            ("chrome.exe", "收件箱 - QQ邮箱 - Google Chrome", "Google Chrome", "browser"),
            ("msedge.exe", "Inbox (3) - Gmail - Microsoft Edge", "Microsoft Edge", "browser"),
        ):
            with self.subTest(chat_or_mail=proc, title=title_in):
                cat, red, app_n, win_t = collector_mod._apply_foreground_privacy(
                    proc, title_in, friendly, share_app_name=True, share_window_title=True,
                )
                self.assertEqual(cat, expected_cat)
                self.assertFalse(red)
                self.assertEqual(app_n, friendly)
                self.assertIsNone(win_t)

    def test_scrub_telemetry_text_strips_sensitive_patterns_and_clamps_80(self):
        fake_sk = "sk-" + "a" * 34
        fake_gh = "ghp_" + "b" * 34
        fake_jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.sigValue12345"
        fake_entropy = "Ab12Cd34Ef56Gh78Ij90Kl12Mn34Op56"
        sample = (
            f"Docs https://example.com/a?tok=123 alice@example.com 10.0.0.8:8080 "
            f"C:\\Users\\alice\\secret.txt /home/alice/notes.md \\\\filesrv\\share\\x "
            f"{fake_jwt} Bearer {fake_sk} {fake_gh} {fake_entropy} 4111-2222-3333-4444 "
            "和另外 3 个页面 - Microsoft\u200b Edge"
        )
        cleaned = scrub_telemetry_text(sample, is_window_title=True)
        self.assertEqual(cleaned, "Docs")

        long_title = "项目架构设计文档 " * 20 + " - Visual Studio Code"
        clamped = scrub_telemetry_text(long_title, is_window_title=True)
        self.assertIsNotNone(clamped)
        self.assertLessEqual(len(clamped), MAX_TELEMETRY_TEXT_CHARS)
        self.assertNotIn("Visual Studio Code", clamped)

        # Privacy marker inside SMTC media metadata suppresses media completely.
        self.assertIsNone(
            collector_mod._sanitize_media_info(
                {"status": "playing", "title": "1Password tutorial", "artist": "x", "source_app": "msedge.exe"},
            )
        )
        self.assertEqual(
            collector_mod._friendly_source_app("SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify"),
            "Spotify",
        )
        self.assertEqual(
            collector_mod._friendly_source_app("Wallpaper Engine"),
            "Wallpaper Engine",
        )
        self.assertIsNone(collector_mod._friendly_source_app("308046B0AF4A39CB"))

    def test_friendly_app_name_resolution_order(self):
        # 1. FileDescription preferred when != exe name
        self.assertEqual(
            collector_mod._resolve_friendly_app_name(
                "Code.exe", file_description="Visual Studio Code", product_name="Visual Studio Code",
            ),
            "Visual Studio Code",
        )
        # 2. Fallback to ProductName when FileDescription is empty or equals exe name
        self.assertEqual(
            collector_mod._resolve_friendly_app_name(
                "wallpaper32.exe", file_description="", product_name="Wallpaper Engine",
            ),
            "Wallpaper Engine",
        )
        self.assertEqual(
            collector_mod._resolve_friendly_app_name(
                "LockApp.exe", file_description="LockApp.exe", product_name="Microsoft® Windows® Operating System",
            ),
            "lockapp",
        )
        # 3. Skip generic Windows OS ProductName and fall back to curated map
        self.assertEqual(
            collector_mod._resolve_friendly_app_name(
                "explorer.exe", file_description="", product_name="Microsoft® Windows® Operating System",
            ),
            "文件资源管理器",
        )

    def test_wayland_portal_never_called_on_presence(self):
        raw = {
            "locked": False, "idle_seconds": 10, "display_power": "on",
            "app_category": "coding", "app_name": None, "window_title": None,
            "privacy_redacted": False, "media_active": False, "media": None, "power": None, "gaps": [],
        }
        with patch("tools.remote_screen_collector.sys.platform", "linux"), patch.dict(
            "os.environ", {"WAYLAND_DISPLAY": "wayland-0", "XDG_CURRENT_DESKTOP": "GNOME"}, clear=True,
        ), patch("tools.remote_screen_collector._probe_linux", return_value=raw), patch(
            "tools.remote_screen_collector.portal_image",
        ) as portal:
            result = probe_presence({"device_id": "linux-wayland", "backend": "auto"}, now=self.now)
        self.assertEqual(set(result), PRESENCE_RESPONSE_KEYS)
        self.assertEqual(result["state"], "active")
        portal.assert_not_called()


class PlatformProbeBranchTests(unittest.TestCase):
    def setUp(self):
        collector_mod._reset_presence_state()
        self.now = datetime(2026, 12, 2, 19, 30, 0, tzinfo=timezone.utc)

    def tearDown(self):
        collector_mod._reset_presence_state()

    def test_windows_branch_active_and_clamp(self):
        power = {"has_battery": True, "on_ac": True, "battery_percent": 100, "charging": False, "battery_saver": False}
        with patch("tools.remote_screen_collector.sys.platform", "win32"), patch(
            "tools.remote_screen_collector._probe_windows_idle_seconds", return_value=MAX_IDLE_SECONDS + 500,
        ), patch(
            "tools.remote_screen_collector._probe_windows_locked", return_value=False,
        ), patch(
            "tools.remote_screen_collector._probe_windows_display_power", return_value="on",
        ), patch(
            "tools.remote_screen_collector._probe_windows_media", return_value=(False, None),
        ), patch(
            "tools.remote_screen_collector._probe_windows_foreground",
            return_value=("coding", False, "Visual Studio Code", "main.py"),
        ), patch(
            "tools.remote_screen_collector._probe_windows_power", return_value=power,
        ):
            result = probe_presence(
                {"device_id": "win-pc", "presence_share_app_name": True, "presence_share_window_title": True},
                now=self.now,
            )

        self.assertEqual(set(result), PRESENCE_RESPONSE_KEYS)
        self.assertEqual(result["schema"], PRESENCE_PROTOCOL)
        self.assertEqual(result["device_id"], "win-pc")
        self.assertEqual(result["captured_at"], "2026-12-02T19:30:00+00:00")
        self.assertEqual(result["idle_seconds"], MAX_IDLE_SECONDS)
        self.assertEqual(result["state"], "afk")
        self.assertEqual(result["display_power"], "on")
        self.assertEqual(result["app_category"], "coding")
        self.assertEqual(result["app_name"], "Visual Studio Code")
        self.assertEqual(result["window_title"], "main.py")
        self.assertFalse(result["privacy_redacted"])
        self.assertEqual(result["power"], power)

    def test_windows_branch_mttvdd_screen_off(self):
        media = {"status": "playing", "title": "夜曲", "artist": "周杰伦", "source_app": "网易云音乐"}
        with patch("tools.remote_screen_collector.sys.platform", "win32"), patch(
            "tools.remote_screen_collector._probe_windows_idle_seconds", return_value=8,
        ), patch(
            "tools.remote_screen_collector._probe_windows_locked", return_value=False,
        ), patch(
            "tools.remote_screen_collector._probe_windows_display_power", return_value="off",
        ), patch(
            "tools.remote_screen_collector._probe_windows_media", return_value=(True, media),
        ), patch(
            "tools.remote_screen_collector._probe_windows_foreground", return_value=("video", False, None, None),
        ), patch(
            "tools.remote_screen_collector._probe_windows_power", return_value=None,
        ):
            result = probe_presence(
                {"device_id": "win-vdd", "presence_share_media": True, "presence_share_power": False},
                now=self.now,
            )

        self.assertEqual(result["state"], "screen_off")
        self.assertEqual(result["display_power"], "off")
        self.assertIsNone(result["app_name"])
        self.assertIsNone(result["window_title"])
        self.assertEqual(result["media"]["status"], "playing")

    def test_windows_quns_busy_alone_does_not_set_media_active(self):
        class _FakeShell32:
            def __init__(self, state_val):
                self._val = state_val

                def _fn(ptr):
                    ptr._obj.value = self._val
                    return 0

                self.SHQueryUserNotificationState = _fn

        # QUNS_BUSY (2) -> False; QUNS_RUNNING_D3D_FULL_SCREEN (3) & QUNS_PRESENTATION_MODE (4) -> True.
        for quns_val, expected in ((1, False), (2, False), (3, True), (4, True), (5, False)):
            with self.subTest(quns=quns_val), patch(
                "tools.remote_screen_collector.ctypes.WinDLL", return_value=_FakeShell32(quns_val), create=True,
            ):
                self.assertEqual(collector_mod._probe_windows_fullscreen_hint(), expected)

    def test_windows_power_status_unsigned_byte_decoding(self):
        class _FakeKernel32:
            def __init__(self, ac, flag, pct, saver):
                def _fn(ptr):
                    st = ptr._obj
                    st.ACLineStatus = ac
                    st.BatteryFlag = flag
                    st.BatteryLifePercent = pct
                    st.SystemStatusFlag = saver
                    return 1

                self.GetSystemPowerStatus = _fn

        cases = [
            # Desktop: AC=1, BatteryFlag=0x80 (128, NoBattery), pct=255, saver=0
            ((1, 0x80, 255, 0), {"has_battery": False, "on_ac": True, "battery_percent": None, "charging": None, "battery_saver": False}),
            # Laptop charging: AC=1, BatteryFlag=0x09 (High|Charging), pct=88, saver=0
            ((1, 0x09, 88, 0), {"has_battery": True, "on_ac": True, "battery_percent": 88, "charging": True, "battery_saver": False}),
            # Laptop on battery with Battery Saver ON: AC=0, BatteryFlag=0x02 (Low), pct=19, saver=1
            ((0, 0x02, 19, 1), {"has_battery": True, "on_ac": False, "battery_percent": 19, "charging": False, "battery_saver": True}),
            # All 0xFF unknown -> None
            ((255, 255, 255, 255), None),
        ]
        for args, expected in cases:
            with self.subTest(args=args), patch(
                "tools.remote_screen_collector.ctypes.WinDLL", return_value=_FakeKernel32(*args), create=True,
            ):
                self.assertEqual(collector_mod._probe_windows_power(), expected)

    def test_macos_branch_ioreg_pmset_and_fallback(self):
        ioreg_on = '  "IOPowerManagement" = {"DevicePowerState"=4,"CurrentPowerState"=4}\n'
        ioreg_off = '  "IOPowerManagement" = {"DevicePowerState"=1,"CurrentPowerState"=1}\n'
        pmset_batt = (
            "Now drawing from 'AC Power'\n"
            " -InternalBattery-0 (id=1)\t85%; charging; 0:45 remaining present: true\n"
        )

        def _fake_run(argv, **_kwargs):
            if argv[0] == "ioreg":
                return SimpleNamespace(returncode=0, stdout=ioreg_on)
            if argv[0] == "pmset":
                return SimpleNamespace(returncode=0, stdout=pmset_batt)
            raise AssertionError(f"unexpected argv {argv}")

        with patch("tools.remote_screen_collector.sys.platform", "darwin"), patch(
            "tools.remote_screen_collector._probe_macos_idle_seconds", return_value=15,
        ), patch("tools.remote_screen_collector.subprocess.run", side_effect=_fake_run):
            active = probe_presence({"device_id": "mac-book"}, now=self.now)

        self.assertEqual(set(active), PRESENCE_RESPONSE_KEYS)
        self.assertEqual(active["state"], "active")
        self.assertEqual(active["display_power"], "on")
        self.assertEqual(
            active["power"],
            {"has_battery": True, "on_ac": True, "battery_percent": 85, "charging": True, "battery_saver": None},
        )
        # Desktop Mac (no InternalBattery) & discharging laptop parsing
        self.assertEqual(
            collector_mod._parse_macos_pmset_batt("Now drawing from 'AC Power'\n"),
            {"has_battery": False, "on_ac": True, "battery_percent": None, "charging": None, "battery_saver": None},
        )
        self.assertEqual(
            collector_mod._parse_macos_pmset_batt(
                "Now drawing from 'Battery Power'\n -InternalBattery-0\t42%; discharging; 3:10 remaining\n"
            ),
            {"has_battery": True, "on_ac": False, "battery_percent": 42, "charging": False, "battery_saver": None},
        )

        with patch("tools.remote_screen_collector.sys.platform", "darwin"), patch(
            "tools.remote_screen_collector._probe_macos_idle_seconds", return_value=15,
        ), patch(
            "tools.remote_screen_collector.subprocess.run",
            return_value=SimpleNamespace(returncode=0, stdout=ioreg_off),
        ):
            off = probe_presence({"device_id": "mac-book", "presence_share_power": False}, now=self.now)
        self.assertEqual(off["state"], "screen_off")
        self.assertEqual(off["display_power"], "off")
        self.assertIsNone(off["power"])

        with patch("tools.remote_screen_collector.sys.platform", "darwin"), patch(
            "tools.remote_screen_collector._probe_macos_idle_seconds", side_effect=OSError("no cg"),
        ), patch(
            "tools.remote_screen_collector.subprocess.run", side_effect=OSError("no ioreg"),
        ):
            degraded = probe_presence({"device_id": "mac-book"}, now=self.now)
        self.assertEqual(degraded["state"], "unknown")
        self.assertIsNone(degraded["idle_seconds"])
        self.assertEqual(degraded["display_power"], "unknown")
        self.assertIsNone(degraded["power"])
        self.assertTrue(len(degraded["gaps"]) >= 1)

    def test_linux_branch_dbus_x11_mpris_sysfs_power_and_degradation(self):
        with TemporaryDirectory() as tmpdir:
            ps = Path(tmpdir)
            (ps / "BAT0").mkdir()
            (ps / "BAT0" / "type").write_text("Battery\n", encoding="utf-8")
            (ps / "BAT0" / "capacity").write_text("76\n", encoding="utf-8")
            (ps / "BAT0" / "status").write_text("Discharging\n", encoding="utf-8")
            (ps / "AC0").mkdir()
            (ps / "AC0" / "type").write_text("Mains\n", encoding="utf-8")
            (ps / "AC0" / "online").write_text("0\n", encoding="utf-8")
            sysfs_power = collector_mod._probe_linux_power(ps)
        self.assertEqual(
            sysfs_power,
            {"has_battery": True, "on_ac": False, "battery_percent": 76, "charging": False, "battery_saver": None},
        )

        # D-Bus reports locked + MPRIS playing -> keeps playing media when opted in
        with patch("tools.remote_screen_collector.sys.platform", "linux"), patch(
            "tools.remote_screen_collector._probe_linux_dbus", return_value=(True, 20),
        ), patch(
            "tools.remote_screen_collector._probe_linux_mpris",
            return_value=(True, {"status": "playing", "title": "Track A", "artist": "Artist B", "source_app": "spotify"}),
        ), patch(
            "tools.remote_screen_collector._probe_linux_power", return_value=sysfs_power,
        ), patch("tools.remote_screen_collector._probe_linux_x11_idle_seconds") as x11:
            locked = probe_presence({"device_id": "linux-box", "presence_share_media": True}, now=self.now)
        self.assertEqual(set(locked), PRESENCE_RESPONSE_KEYS)
        self.assertEqual(locked["state"], "locked")
        self.assertEqual(locked["idle_seconds"], 20)
        self.assertEqual(locked["media"]["source_app"], "Spotify")
        self.assertEqual(locked["power"], sysfs_power)
        x11.assert_not_called()

        # D-Bus unavailable -> X11 fallback reports AFK
        with patch("tools.remote_screen_collector.sys.platform", "linux"), patch(
            "tools.remote_screen_collector._probe_linux_dbus", return_value=(None, None),
        ), patch(
            "tools.remote_screen_collector._probe_linux_mpris", return_value=(False, None),
        ), patch(
            "tools.remote_screen_collector._probe_linux_power", return_value=None,
        ), patch("tools.remote_screen_collector._probe_linux_x11_idle_seconds", return_value=1200):
            afk = probe_presence({"device_id": "linux-box"}, now=self.now)
        self.assertEqual(afk["state"], "afk")
        self.assertEqual(afk["idle_seconds"], 1200)

        # Both unavailable -> degrades cleanly to unknown
        with patch("tools.remote_screen_collector.sys.platform", "linux"), patch(
            "tools.remote_screen_collector._probe_linux_dbus", return_value=(None, None),
        ), patch(
            "tools.remote_screen_collector._probe_linux_mpris", return_value=(False, None),
        ), patch(
            "tools.remote_screen_collector._probe_linux_power", return_value=None,
        ), patch("tools.remote_screen_collector._probe_linux_x11_idle_seconds", return_value=None):
            unknown = probe_presence({"device_id": "linux-box"}, now=self.now)
        self.assertEqual(unknown["state"], "unknown")
        self.assertIsNone(unknown["idle_seconds"])
        self.assertEqual(unknown["display_power"], "unknown")
        self.assertEqual(unknown["app_category"], "unknown")
        self.assertTrue(len(unknown["gaps"]) >= 1)

    def test_unknown_platform_degrades_cleanly(self):
        with patch("tools.remote_screen_collector.sys.platform", "freebsd14"):
            result = probe_presence({"device_id": "bsd-box"}, now=self.now)
        self.assertEqual(set(result), PRESENCE_RESPONSE_KEYS)
        self.assertEqual(result["state"], "unknown")
        self.assertIsNone(result["idle_seconds"])
        self.assertEqual(result["display_power"], "unknown")
        self.assertEqual(result["app_category"], "unknown")
        self.assertIsNone(result["app_name"])
        self.assertIsNone(result["window_title"])
        self.assertIsNone(result["media"])
        self.assertIsNone(result["power"])
        self.assertTrue(len(result["gaps"]) >= 1)

    def test_windows_tick_count_32bit_wraparound_and_clamp(self):
        # Wrap around 2^32 boundary: 0xFFFFFF00 -> 0x00001288 is 0x1388 = 5000ms = 5s
        self.assertEqual(collector_mod._tick_delta_seconds(0x00001288, 0xFFFFFF00), 5)
        self.assertEqual(collector_mod._tick_delta_seconds(10000, 10000), 0)
        # Huge wrap delta (~49.7 days) clamps to MAX_IDLE_SECONDS (30 days)
        self.assertEqual(
            collector_mod._tick_delta_seconds(0xFFFFFFFE, 0x00000000),
            MAX_IDLE_SECONDS,
        )

    def test_probe_presence_never_exposes_raw_titles_or_tokens(self):
        secret_token = "tok-" + secrets.token_urlsafe(32)
        cfg = {
            "device_id": "privacy-box",
            "token": secret_token,
            "presence_share_app_name": True,
            "presence_share_window_title": True,
            "presence_share_media": True,
        }
        with patch("tools.remote_screen_collector.sys.platform", "win32"), patch(
            "tools.remote_screen_collector._probe_windows_idle_seconds", return_value=5,
        ), patch(
            "tools.remote_screen_collector._probe_windows_locked", return_value=False,
        ), patch(
            "tools.remote_screen_collector._probe_windows_display_power", return_value="on",
        ), patch(
            "tools.remote_screen_collector._probe_windows_media", return_value=(False, None),
        ), patch(
            "tools.remote_screen_collector._probe_windows_power", return_value=None,
        ), patch(
            "tools.remote_screen_collector._probe_windows_foreground",
            return_value=collector_mod._apply_foreground_privacy(
                "Code.exe", "/home/alice/.env - SuperSecretTitle", "Visual Studio Code",
                share_app_name=True, share_window_title=True,
            ),
        ):
            result = probe_presence(cfg, now=self.now)
        serialized = json.dumps(result, ensure_ascii=False)
        self.assertTrue(result["privacy_redacted"])
        self.assertEqual(result["app_category"], "private")
        self.assertIsNone(result["app_name"])
        self.assertIsNone(result["window_title"])
        self.assertIsNone(result["media"])
        self.assertNotIn("SuperSecretTitle", serialized)
        self.assertNotIn("/home/alice", serialized)
        self.assertNotIn(secret_token, serialized)


class PresenceHttpEndpointTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 2, 19, 45, 0, tzinfo=timezone.utc)
        self.token = secrets.token_urlsafe(48)
        self.config = {
            "token": self.token,
            "device_id": "presence-test-desktop",
            "listen": "127.0.0.1",
            "port": 0,
        }
        self.presence_calls = 0
        self.presence_error = None
        self.presence_payload = {
            "schema": PRESENCE_PROTOCOL,
            "device_id": self.config["device_id"],
            "captured_at": self.now.isoformat(),
            "state": "active",
            "idle_seconds": 7,
            "display_power": "on",
            "app_category": "coding",
            "app_name": "Visual Studio Code",
            "window_title": "collector.py",
            "privacy_redacted": False,
            "media_active": True,
            "media": {
                "status": "playing",
                "title": "夜曲",
                "artist": "周杰伦",
                "source_app": "网易云音乐",
            },
            "power": {
                "has_battery": True,
                "on_ac": True,
                "battery_percent": 100,
                "charging": False,
                "battery_saver": False,
            },
            "gaps": [],
        }
        self.server = make_server(
            self.config,
            capture=lambda _: _jpeg_bytes(),
            presence=self._stub_presence,
            now=lambda: self.now,
        )
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base_url = "http://127.0.0.1:%d" % self.server.server_address[1]

    def _stub_presence(self, config, *, now=None):
        self.presence_calls += 1
        if self.presence_error is not None:
            raise self.presence_error
        return dict(self.presence_payload)

    def test_collector_and_make_server_backward_compatible_signatures(self):
        legacy_collector = Collector(self.config, lambda _: _jpeg_bytes(), lambda: self.now)
        self.assertIs(legacy_collector.presence, probe_presence)

        legacy_server = make_server(self.config, capture=lambda _: _jpeg_bytes(), now=lambda: self.now)
        try:
            self.assertIs(legacy_server.collector.presence, probe_presence)
        finally:
            legacy_server.server_close()

        # Single-argument presence callable (without now kwarg) also works
        one_arg_collector = Collector(
            self.config,
            capture=lambda _: _jpeg_bytes(),
            now=lambda: self.now,
            presence=lambda cfg: dict(self.presence_payload),
        )
        code, payload = one_arg_collector.observe_presence()
        self.assertEqual(code, 200)
        self.assertEqual(set(payload), PRESENCE_RESPONSE_KEYS)

    def test_get_presence_valid_bearer_returns_exact_14_keys_and_headers(self):
        req = Request(
            self.base_url + "/presence",
            headers={"Authorization": "Bearer " + self.token},
        )
        with urlopen(req, timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            self.assertEqual(resp.headers.get_content_type(), "application/json")
            self.assertEqual(resp.headers.get("Cache-Control"), "no-store")
            self.assertEqual(resp.headers.get("Connection"), "close")
            body = json.loads(resp.read().decode("utf-8"))

        self.assertEqual(self.presence_calls, 1)
        self.assertEqual(set(body), PRESENCE_RESPONSE_KEYS)
        self.assertEqual(len(body), 14)
        self.assertNotIn("visual_hash", body)
        self.assertEqual(body["schema"], PRESENCE_PROTOCOL)
        self.assertEqual(body["device_id"], self.config["device_id"])
        self.assertIn(body["state"], ALLOWED_PRESENCE_STATES)
        self.assertIn(body["display_power"], ALLOWED_DISPLAY_POWER)
        self.assertIn(body["app_category"], ALLOWED_APP_CATEGORIES)
        self.assertEqual(set(body["media"]), MEDIA_RESPONSE_KEYS)
        self.assertIn(body["media"]["status"], ALLOWED_MEDIA_STATUSES)
        self.assertEqual(set(body["power"]), POWER_RESPONSE_KEYS)

    def test_get_presence_auth_origin_and_query_string_enforcement(self):
        # Missing token -> 403
        with self.assertRaises(HTTPError) as missing:
            urlopen(Request(self.base_url + "/presence"), timeout=5)
        self.assertEqual(missing.exception.code, 403)

        # Wrong token -> 403
        with self.assertRaises(HTTPError) as wrong:
            urlopen(
                Request(
                    self.base_url + "/presence",
                    headers={"Authorization": "Bearer " + secrets.token_urlsafe(48)},
                ),
                timeout=5,
            )
        self.assertEqual(wrong.exception.code, 403)

        # Browser Origin header rejected even with valid Bearer token -> 403
        with self.assertRaises(HTTPError) as origin:
            urlopen(
                Request(
                    self.base_url + "/presence",
                    headers={
                        "Authorization": "Bearer " + self.token,
                        "Origin": "https://example.invalid",
                    },
                ),
                timeout=5,
            )
        self.assertEqual(origin.exception.code, 403)

        # Query string -> 404
        with self.assertRaises(HTTPError) as query:
            urlopen(
                Request(
                    self.base_url + "/presence?mode=raw",
                    headers={"Authorization": "Bearer " + self.token},
                ),
                timeout=5,
            )
        self.assertEqual(query.exception.code, 404)

        # Trailing slash -> 404
        with self.assertRaises(HTTPError) as slash:
            urlopen(
                Request(
                    self.base_url + "/presence/",
                    headers={"Authorization": "Bearer " + self.token},
                ),
                timeout=5,
            )
        self.assertEqual(slash.exception.code, 404)

        # POST /presence -> 404
        with self.assertRaises(HTTPError) as post_err:
            urlopen(
                Request(
                    self.base_url + "/presence",
                    data=b"{}",
                    method="POST",
                    headers={
                        "Authorization": "Bearer " + self.token,
                        "Content-Type": "application/json",
                    },
                ),
                timeout=5,
            )
        self.assertEqual(post_err.exception.code, 404)
        self.assertEqual(self.presence_calls, 0)

    def test_presence_failure_returns_503_without_breaking_health_or_capture(self):
        self.presence_error = RuntimeError("probe failed")
        with self.assertRaises(HTTPError) as err:
            urlopen(
                Request(
                    self.base_url + "/presence",
                    headers={"Authorization": "Bearer " + self.token},
                ),
                timeout=5,
            )
        self.assertEqual(err.exception.code, 503)

        # /health still works
        with urlopen(
            Request(
                self.base_url + "/health",
                headers={"Authorization": "Bearer " + self.token},
            ),
            timeout=5,
        ) as resp:
            self.assertEqual(resp.status, 200)
            self.assertEqual(
                json.loads(resp.read().decode("utf-8")),
                {"status": "ready", "device_id": self.config["device_id"]},
            )

        # POST /capture still works
        cmd = {
            "schema": PROTOCOL,
            "request_id": "req-compat-1",
            "device_id": self.config["device_id"],
        }
        with urlopen(
            Request(
                self.base_url + "/capture",
                data=json.dumps(cmd).encode("utf-8"),
                method="POST",
                headers={
                    "Authorization": "Bearer " + self.token,
                    "Content-Type": "application/json",
                },
            ),
            timeout=5,
        ) as resp:
            self.assertEqual(resp.status, 200)
            captured = json.loads(resp.read().decode("utf-8"))
        self.assertEqual(captured["schema"], PROTOCOL)
        self.assertEqual(captured["request_id"], "req-compat-1")


if __name__ == "__main__":
    unittest.main()
