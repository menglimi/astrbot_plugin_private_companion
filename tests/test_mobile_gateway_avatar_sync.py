"""Regression tests for native `:6322` mobile gateway `/avatar`, `/presence`, and `/persona` avatar sync."""

from __future__ import annotations

import asyncio
import base64
from datetime import datetime, timezone
import hashlib
import io
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch
from urllib.error import URLError
from urllib.request import Request as UrlRequest

import aiohttp
from aiohttp import web
from multidict import CIMultiDict
from PIL import Image, ImageDraw

from astrbot_host import public_avatar as public_avatar_mod
from astrbot_host.native_extensions.reality import mobile_avatar
from astrbot_host.native_extensions.reality.mobile_avatar import (
    MAX_MOBILE_AVATAR_BYTES,
    _RestrictedQQRedirectHandler,
    _build_qq_avatar_opener,
    _download_qq_avatar_bytes,
    decode_mobile_avatar_data_url,
    etag_matches_if_none_match,
    is_qq_default_gray_avatar,
    validate_raster_avatar_bytes,
)
from companion_v2.foundation.refs import ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.role_profile.configuration import (
    GROUP,
    RoleProfileConfigurationOwner,
    configuration_fields,
    target_for,
)
from companion_v2.storage.runtime import StorageRuntime
from companion_v2.together.models import NativeRoomBinding, RoomTicketStore
from tests.test_mobile_gateway_v2_auth_and_persistence import _MobileV2Harness


NOW = datetime(2026, 6, 1, 8, 0, tzinfo=timezone.utc)


def _make_raster_bytes(
    fmt: str = "JPEG",
    *,
    size: tuple[int, int] = (48, 48),
    color: tuple[int, ...] = (52, 138, 96),
) -> bytes:
    mode = "RGBA" if len(color) == 4 and fmt in ("PNG", "WEBP") else "RGB"
    img = Image.new(mode, size, color[: len(mode)])
    draw = ImageDraw.Draw(img)
    accent = (240, 180, 90, 255) if mode == "RGBA" else (240, 180, 90)
    draw.ellipse((8, 8, size[0] - 8, size[1] - 8), fill=accent)
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


def _make_data_url(raw: bytes, mime: str) -> str:
    return f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"


def _make_solid_gray_jpeg(size: tuple[int, int] = (128, 128), shade: int = 192) -> bytes:
    img = Image.new("RGB", size, (shade, shade, shade))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def _make_qq_gray_silhouette_jpeg(size: tuple[int, int] = (160, 160)) -> bytes:
    """Synthetic flat two-tone light/medium gray silhouette matching unset QQ default avatar."""
    img = Image.new("RGB", size, (232, 232, 232))
    draw = ImageDraw.Draw(img)
    draw.ellipse((52, 24, 108, 80), fill=(184, 184, 184))
    draw.pieslice((24, 84, 136, 176), 180, 360, fill=(184, 184, 184))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92)
    return buf.getvalue()


def _make_rich_bw_photo_jpeg(size: tuple[int, int] = (128, 128)) -> bytes:
    """Tonal multi-shade grayscale portrait gradient (must NOT be misclassified as gray placeholder)."""
    img = Image.new("RGB", size)
    pixels = img.load()
    for y in range(size[1]):
        for x in range(size[0]):
            val = int(((x * 2 + y * 3) % 256) * 0.85 + 10)
            pixels[x, y] = (val, val, val)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=95)
    return buf.getvalue()


def _make_white_bg_black_line_smiley_png(size: tuple[int, int] = (160, 160)) -> bytes:
    """Minimalist high-contrast white background + black line smiley (must NEVER be false-positived)."""
    img = Image.new("RGB", size, (255, 255, 255))
    draw = ImageDraw.Draw(img)
    ink = (15, 15, 15)
    draw.ellipse((20, 20, 140, 140), outline=ink, width=6)
    draw.ellipse((52, 56, 66, 70), fill=ink)
    draw.ellipse((94, 56, 108, 70), fill=ink)
    draw.arc((48, 66, 112, 116), start=20, end=160, fill=ink, width=5)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_v2_context(
    *,
    installation_id: str = "inst-avatar",
    platform: str = "aiocqhttp",
    user_id: str = "200",
    account_id: str = "100012345",
    bot_id: str = "bot-a",
    role_id: str = "role-a",
    context_key: str = "ctx-200",
):
    scope = ScopeRef(
        installation_id=installation_id,
        platform=platform,
        kind=ScopeKind.PRIVATE,
        native_scope_id=user_id,
        bot_id=bot_id,
        account_id=account_id,
        conversation_id=f"conv-{user_id}",
        session_id=f"sess-{user_id}",
    )
    role = SubjectRef(installation_id, SubjectKind.BOT, role_id)
    principal = NS(native_account_id=user_id)
    actor = NS(principal=principal, subject=SubjectRef(installation_id, SubjectKind.HUMAN, f"human-{user_id}"))
    return NS(
        key=context_key,
        scope=scope,
        actor=actor,
        role_binding=NS(role=role),
    )


def _save_role_avatar(runtime: StorageRuntime, context, data_url: str) -> None:
    owner = RoleProfileConfigurationOwner(runtime)
    fields = configuration_fields()
    target = target_for(context)
    current = owner.read(target, fields)
    owner.write(
        target,
        fields,
        changes={f"{GROUP}.avatar_data_url": data_url},
        reset=(),
        expected_revision=current.revision,
        observed_at=NOW,
    )


class _FakeAvatarRequest:
    def __init__(
        self,
        *,
        method: str = "GET",
        headers: dict[str, str] | None = None,
        query: dict[str, str] | None = None,
    ):
        self.method = method
        self.headers = dict(headers or {})
        self.query = dict(query or {})
        self.remote = "127.0.0.1"


class MobileAvatarUnitValidationTests(unittest.TestCase):
    def test_raster_mime_validation_rejects_svg_spoofs_and_oversized_payloads(self) -> None:
        jpeg = _make_raster_bytes("JPEG")
        png = _make_raster_bytes("PNG", color=(30, 120, 200, 180))
        webp = _make_raster_bytes("WEBP", color=(180, 70, 120, 220))
        svg = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><circle cx="32" cy="32" r="28"/></svg>'

        self.assertEqual(decode_mobile_avatar_data_url(_make_data_url(jpeg, "image/jpeg"))[1], "image/jpeg")
        self.assertEqual(decode_mobile_avatar_data_url(_make_data_url(png, "image/png"))[1], "image/png")
        self.assertEqual(decode_mobile_avatar_data_url(_make_data_url(webp, "image/webp"))[1], "image/webp")

        # Direct verification on shared public_avatar decoder (JPEG/PNG/WEBP accepted, SVG/spoof/oversized rejected)
        self.assertEqual(public_avatar_mod.decode_raster_avatar_data_url(_make_data_url(jpeg, "image/jpeg"))[1], "image/jpeg")
        self.assertEqual(public_avatar_mod.decode_raster_avatar_data_url(_make_data_url(png, "image/png"))[1], "image/png")
        self.assertEqual(public_avatar_mod.decode_raster_avatar_data_url(_make_data_url(webp, "image/webp"))[1], "image/webp")
        self.assertIsNone(public_avatar_mod.decode_raster_avatar_data_url(_make_data_url(svg, "image/svg+xml")))
        self.assertIsNone(public_avatar_mod.decode_raster_avatar_data_url(_make_data_url(svg, "image/png")))
        self.assertIsNone(public_avatar_mod.decode_raster_avatar_data_url(_make_data_url(jpeg, "image/jpeg"), max_bytes=len(jpeg) - 1))

        # Case-insensitive ;BASE64 accepted
        upper_b64 = f"data:IMAGE/PNG;BASE64,{base64.b64encode(png).decode('ascii')}"
        self.assertEqual(decode_mobile_avatar_data_url(upper_b64)[1], "image/png")
        self.assertEqual(public_avatar_mod.decode_raster_avatar_data_url(upper_b64)[1], "image/png")

        # Reject SVG declared directly or disguised as PNG/JPEG
        self.assertIsNone(decode_mobile_avatar_data_url(_make_data_url(svg, "image/svg+xml")))
        self.assertIsNone(decode_mobile_avatar_data_url(_make_data_url(svg, "image/png")))
        self.assertIsNone(decode_mobile_avatar_data_url(_make_data_url(svg, "image/jpeg")))

        # Reject MIME mismatch (JPEG bytes declared as image/png)
        self.assertIsNone(decode_mobile_avatar_data_url(_make_data_url(jpeg, "image/png")))

        # Reject GIF / HTML / corrupt / oversized
        self.assertIsNone(decode_mobile_avatar_data_url("data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7"))
        self.assertIsNone(decode_mobile_avatar_data_url(_make_data_url(b"<html><script>alert(1)</script></html>", "image/png")))
        self.assertIsNone(decode_mobile_avatar_data_url("data:image/jpeg;base64,not-valid-base64!!!"))
        self.assertIsNone(validate_raster_avatar_bytes(jpeg, max_bytes=len(jpeg) - 1))
        self.assertIsNone(validate_raster_avatar_bytes(b"\xff\xd8\xff" + b"\x00" * (MAX_MOBILE_AVATAR_BYTES + 16)))

    def test_qq_default_gray_detector_catches_placeholders_without_false_positives(self) -> None:
        self.assertTrue(is_qq_default_gray_avatar(_make_solid_gray_jpeg()))
        self.assertTrue(is_qq_default_gray_avatar(_make_qq_gray_silhouette_jpeg()))
        self.assertFalse(is_qq_default_gray_avatar(_make_raster_bytes("JPEG", color=(52, 138, 96))))
        self.assertFalse(is_qq_default_gray_avatar(_make_rich_bw_photo_jpeg()))
        self.assertFalse(is_qq_default_gray_avatar(_make_white_bg_black_line_smiley_png()))

    def test_qq_download_validates_id_and_restricts_redirects_and_handlers(self) -> None:
        # Entry qq_id validation rejects non-QQ / traversal / URL strings before network
        for bad in ("", "abc", "123", "../etc", "http://127.0.0.1", "12345678901234567890"):
            self.assertEqual(_download_qq_avatar_bytes(bad), (b"", False))

        # Opener excludes ProxyHandler, HTTPHandler, FileHandler, FTPHandler
        opener = _build_qq_avatar_opener()
        handler_names = {type(h).__name__ for h in opener.handlers}
        self.assertIn("HTTPSHandler", handler_names)
        self.assertIn("_RestrictedQQRedirectHandler", handler_names)
        for forbidden in ("ProxyHandler", "HTTPHandler", "FileHandler", "FTPHandler"):
            self.assertNotIn(forbidden, handler_names)

        # Redirect handler allows https://*.qlogo.cn and blocks downgrade / loopback / metadata / external hosts
        handler = _RestrictedQQRedirectHandler()
        base_req = UrlRequest("https://q1.qlogo.cn/g?b=qq&nk=12345678&s=640")
        ok_req = handler.redirect_request(base_req, None, 302, "Found", {}, "https://q2.qlogo.cn/g?b=qq&nk=12345678&s=640")
        self.assertIsNotNone(ok_req)
        self.assertEqual(ok_req.full_url, "https://q2.qlogo.cn/g?b=qq&nk=12345678&s=640")
        for blocked_url in (
            "http://q1.qlogo.cn/g?b=qq&nk=12345678&s=640",
            "https://127.0.0.1/secret",
            "https://169.254.169.254/latest/meta-data/",
            "https://evil.example/avatar.jpg",
            "https://user:pass@q1.qlogo.cn/avatar.jpg",
            "https://q1.qlogo.cn:8443/avatar.jpg",
            "file:///etc/passwd",
        ):
            with self.assertRaises(URLError):
                handler.redirect_request(base_req, None, 302, "Found", {}, blocked_url)

    def test_etag_matching_supports_strong_weak_lists_and_wildcard(self) -> None:
        etag = '"abcdef0123456789abcdef0123456789"'
        self.assertTrue(etag_matches_if_none_match(etag, etag))
        self.assertTrue(etag_matches_if_none_match(f"W/{etag}", etag))
        self.assertTrue(etag_matches_if_none_match(f'"other", {etag}', etag))
        self.assertTrue(etag_matches_if_none_match("*", etag))
        self.assertFalse(etag_matches_if_none_match('"different"', etag))
        self.assertFalse(etag_matches_if_none_match("", etag))


class MobileGatewayAvatarSyncTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="companion-gw-avatar-")
        self.addCleanup(self._tmp.cleanup)
        self.data_dir = Path(self._tmp.name)
        self.runtime = StorageRuntime.open(data_root=self.data_dir / "v2", installation_id="inst-avatar")
        self.addCleanup(self.runtime.close)

    async def _pair_user(self, gw: _MobileV2Harness, user_id: str = "200") -> str:
        """Issue an authenticated session without mutating pairing_scope_hash across users."""
        if gw._cfg.get("mobile.allowed_user_id") == user_id:
            paired, status = await gw.call(
                gw.mobile_pair,
                token=gw._cfg["mobile.pairing_token"],
                payload={"user_id": user_id, "device_name": f"Phone-{user_id}"},
            )
            self.assertEqual(status, 200)
            return paired["data"]["session_token"]
        _host_ctx, problem = gw._mobile_verify_v2_pairing_user(user_id)
        self.assertIsNone(problem)
        creds = gw._mobile_issue_device_credentials(
            user_id,
            device_name=f"Phone-{user_id}",
        )
        self.assertIsNotNone(creds)
        return creds["session_token"]

    async def test_p1_role_avatar_works_without_together_extension_and_refreshes_on_change(self) -> None:
        gw = _MobileV2Harness(self.data_dir)
        gw.native_extension = lambda _name: None  # together completely disabled
        ctx = _make_v2_context(user_id="200", account_id="100012345", bot_id="bot-a", role_id="role-a")
        app = NS(runtime=self.runtime, tasks=NS(now=lambda: NOW))
        gw._host_api.mobile_target_context = lambda uid: (NS(), app, ctx) if uid == "200" else None

        jpeg_v1 = _make_raster_bytes("JPEG", color=(30, 140, 90))
        _save_role_avatar(self.runtime, ctx, _make_data_url(jpeg_v1, "image/jpeg"))
        token = await self._pair_user(gw, "200")

        # Presence & persona both emit versioned /avatar?v=<hash> even with together=None
        pres_body, pres_status = await gw.call(gw.mobile_companion_presence, token=token)
        self.assertEqual(pres_status, 200)
        pres = pres_body["data"]
        self.assertFalse(pres["room_available"])
        self.assertTrue(pres["avatar_url"].startswith("/avatar?v="))
        self.assertEqual(len(pres["avatar_version"]), 64)
        self.assertEqual(pres["avatar_url"], f"/avatar?v={pres['avatar_version'][:12]}")

        persona_body, persona_status = await gw.call(gw.mobile_get_persona, token=token)
        self.assertEqual(persona_status, 200)
        self.assertEqual(persona_body["avatar_url"], pres["avatar_url"])
        self.assertEqual(persona_body["avatar_version"], pres["avatar_version"])

        # GET /avatar?v=<hash> returns 200 image/jpeg (NOT 503!) with strong ETag and private max-age
        req = _FakeAvatarRequest(
            method="GET",
            headers={"Authorization": f"Bearer {token}"},
            query={"v": pres["avatar_version"][:12]},
        )
        resp = await gw._mobile_aiohttp_avatar(req)
        self.assertEqual(resp.status, 200)
        self.assertEqual(resp.content_type, "image/jpeg")
        self.assertEqual(resp.headers["X-Avatar-Source"], "role_profile")
        self.assertEqual(resp.headers["Cache-Control"], "private, max-age=300, must-revalidate")
        self.assertEqual(resp.headers["X-Content-Type-Options"], "nosniff")
        self.assertIn("Authorization", resp.headers["Vary"])
        etag_v1 = resp.headers["ETag"]
        self.assertEqual(hashlib.sha256(resp.body).hexdigest(), pres["avatar_version"])

        # HEAD /avatar matches GET headers and returns empty body
        head_resp = await gw._mobile_aiohttp_avatar(
            _FakeAvatarRequest(
                method="HEAD",
                headers={"Authorization": f"Bearer {token}"},
                query={"v": pres["avatar_version"][:12]},
            )
        )
        self.assertEqual(head_resp.status, 200)
        self.assertEqual(head_resp.headers["Content-Type"], "image/jpeg")
        self.assertEqual(int(head_resp.headers["Content-Length"]), len(resp.body))
        self.assertEqual(head_resp.headers["ETag"], etag_v1)
        self.assertFalse(head_resp.body)

        # If-None-Match -> 304 for both GET and HEAD
        for m in ("GET", "HEAD"):
            not_mod = await gw._mobile_aiohttp_avatar(
                _FakeAvatarRequest(
                    method=m,
                    headers={"Authorization": f"Bearer {token}", "If-None-Match": etag_v1},
                    query={"v": pres["avatar_version"][:12]},
                )
            )
            self.assertEqual(not_mod.status, 304)
            self.assertEqual(not_mod.headers["ETag"], etag_v1)
            self.assertFalse(not_mod.body)

        # Unversioned / stale ?v= uses no-cache must-revalidate
        unversioned = await gw._mobile_aiohttp_avatar(
            _FakeAvatarRequest(method="GET", headers={"Authorization": f"Bearer {token}"})
        )
        self.assertEqual(unversioned.status, 200)
        self.assertEqual(unversioned.headers["Cache-Control"], "private, no-cache, must-revalidate")

        # Updating role avatar immediately changes v=<new_hash> & ETag
        jpeg_v2 = _make_raster_bytes("JPEG", color=(190, 50, 120))
        _save_role_avatar(self.runtime, ctx, _make_data_url(jpeg_v2, "image/jpeg"))
        pres2_body, _ = await gw.call(gw.mobile_companion_presence, token=token)
        persona2_body, _ = await gw.call(gw.mobile_get_persona, token=token)
        self.assertNotEqual(pres2_body["data"]["avatar_version"], pres["avatar_version"])
        self.assertEqual(persona2_body["avatar_url"], pres2_body["data"]["avatar_url"])

        # Request with old ETag returns 200 with new bytes and new ETag
        refreshed = await gw._mobile_aiohttp_avatar(
            _FakeAvatarRequest(
                method="GET",
                headers={"Authorization": f"Bearer {token}", "If-None-Match": etag_v1},
                query={"v": pres2_body["data"]["avatar_version"][:12]},
            )
        )
        self.assertEqual(refreshed.status, 200)
        self.assertNotEqual(refreshed.headers["ETag"], etag_v1)
        self.assertEqual(hashlib.sha256(refreshed.body).hexdigest(), pres2_body["data"]["avatar_version"])

    async def test_p1_supports_png_webp_solid_gray_role_avatar_and_rejects_svg(self) -> None:
        gw = _MobileV2Harness(self.data_dir)
        gw.native_extension = lambda _name: None
        ctx = _make_v2_context(user_id="200", platform="telegram", account_id="999999", bot_id="tg-bot", role_id="role-a")
        app = NS(runtime=self.runtime, tasks=NS(now=lambda: NOW))
        gw._host_api.mobile_target_context = lambda uid: (NS(), app, ctx) if uid == "200" else None
        token = await self._pair_user(gw, "200")

        # PNG & WEBP & user-uploaded solid-gray role avatar all accepted in P1
        png_bytes = _make_raster_bytes("PNG", color=(40, 110, 210, 200))
        webp_bytes = _make_raster_bytes("WEBP", color=(150, 80, 190, 255))
        solid_gray_bytes = _make_solid_gray_jpeg()
        for raw, mime in (
            (png_bytes, "image/png"),
            (webp_bytes, "image/webp"),
            (solid_gray_bytes, "image/jpeg"),
        ):
            payload = {"avatar_data_url": _make_data_url(raw, mime), "avatar_version": hashlib.sha256(raw).hexdigest()}
            with patch.object(public_avatar_mod, "public_avatar", return_value=payload):
                resp = await gw._mobile_aiohttp_avatar(
                    _FakeAvatarRequest(method="GET", headers={"Authorization": f"Bearer {token}"})
                )
            self.assertEqual(resp.status, 200)
            self.assertEqual(resp.content_type, mime)

        # SVG returned by role profile must NEVER be served as raster -> 404 + X-Avatar-Placeholder: 1
        svg_url = _make_data_url(b'<svg xmlns="http://www.w3.org/2000/svg"><rect width="10" height="10"/></svg>', "image/svg+xml")
        with patch.object(public_avatar_mod, "public_avatar", return_value={"avatar_data_url": svg_url, "avatar_version": "0" * 64}):
            resp = await gw._mobile_aiohttp_avatar(
                _FakeAvatarRequest(method="GET", headers={"Authorization": f"Bearer {token}"})
            )
            pres_body, _ = await gw.call(gw.mobile_companion_presence, token=token)
        self.assertEqual(resp.status, 404)
        self.assertEqual(resp.headers.get("X-Avatar-Placeholder"), "1")
        self.assertNotIn("svg", resp.content_type.lower())
        self.assertEqual(pres_body["data"]["avatar_url"], "")
        self.assertEqual(pres_body["data"]["avatar_version"], "")

    async def test_p1_wins_over_p2_and_p2_enforces_exact_bot_id_and_rejects_gray_and_svg(self) -> None:
        gw = _MobileV2Harness(self.data_dir, allowed_user_id="")
        bot1_file = self.data_dir / "bot-111111.jpg"
        bot2_file = self.data_dir / "bot-222222.jpg"
        gray_file = self.data_dir / "bot-333333.jpg"
        svg_file = self.data_dir / "default-avatar.svg"
        bot1_bytes = _make_raster_bytes("JPEG", color=(20, 170, 90))
        bot2_bytes = _make_raster_bytes("JPEG", color=(210, 60, 40))
        bot1_file.write_bytes(bot1_bytes)
        bot2_file.write_bytes(bot2_bytes)
        gray_file.write_bytes(_make_qq_gray_silhouette_jpeg())
        svg_file.write_text('<svg xmlns="http://www.w3.org/2000/svg"></svg>', encoding="utf-8")

        seen_bot_ids: list[str] = []

        async def resolve_avatar_path(bot_id: str = "") -> Path:
            seen_bot_ids.append(bot_id)
            return {
                "111111": bot1_file,
                "222222": bot2_file,
                "333333": gray_file,
            }.get(bot_id, svg_file)

        gw.native_extension = lambda name: NS(resolve_avatar_path=resolve_avatar_path, bot_qq_id="999999") if name == "together" else None

        ctx_u1 = _make_v2_context(user_id="u1", account_id="111111", bot_id="bot-1", role_id="role-1", context_key="ctx-u1")
        ctx_u2 = _make_v2_context(user_id="u2", account_id="222222", bot_id="bot-2", role_id="role-2", context_key="ctx-u2")
        ctx_u3 = _make_v2_context(user_id="u3", account_id="333333", bot_id="bot-3", role_id="role-3", context_key="ctx-u3")
        ctx_u4 = _make_v2_context(user_id="u4", account_id="444444", bot_id="bot-4", role_id="role-4", context_key="ctx-u4")
        ctx_tg = _make_v2_context(user_id="u-tg", platform="telegram", account_id="555555", bot_id="tg-555555", role_id="role-tg", context_key="ctx-u-tg")
        app = NS(runtime=self.runtime, tasks=NS(now=lambda: NOW))
        contexts = {"u1": ctx_u1, "u2": ctx_u2, "u3": ctx_u3, "u4": ctx_u4, "u-tg": ctx_tg}
        gw._host_api.mobile_target_context = lambda uid: (NS(), app, contexts[uid]) if uid in contexts else None

        t1 = await self._pair_user(gw, "u1")
        t2 = await self._pair_user(gw, "u2")
        t3 = await self._pair_user(gw, "u3")
        t4 = await self._pair_user(gw, "u4")
        t_tg = await self._pair_user(gw, "u-tg")

        # Multi-bot isolation: u1 gets bot 111111, u2 gets bot 222222; query ?bot_id=222222 ignored for u1!
        r1 = await gw._mobile_aiohttp_avatar(
            _FakeAvatarRequest(headers={"Authorization": f"Bearer {t1}"}, query={"bot_id": "222222"})
        )
        r2 = await gw._mobile_aiohttp_avatar(
            _FakeAvatarRequest(headers={"Authorization": f"Bearer {t2}"})
        )
        self.assertEqual(r1.status, 200)
        self.assertEqual(r1.body, bot1_bytes)
        self.assertEqual(r1.headers["X-Avatar-Source"], "bot_avatar")
        self.assertEqual(r2.status, 200)
        self.assertEqual(r2.body, bot2_bytes)
        self.assertNotIn("", seen_bot_ids)
        self.assertNotIn("999999", seen_bot_ids)

        # P2 gray QQ default silhouette & non-QQ platform (telegram) rejected -> 404 + X-Avatar-Placeholder: 1 (zero network retry)
        with patch.object(mobile_avatar, "_download_qq_avatar_bytes", side_effect=AssertionError("must not hit network")):
            r3 = await gw._mobile_aiohttp_avatar(_FakeAvatarRequest(headers={"Authorization": f"Bearer {t3}"}))
            r4 = await gw._mobile_aiohttp_avatar(_FakeAvatarRequest(headers={"Authorization": f"Bearer {t4}"}))
            r_tg = await gw._mobile_aiohttp_avatar(_FakeAvatarRequest(headers={"Authorization": f"Bearer {t_tg}"}))
        self.assertEqual(r3.status, 404)
        self.assertEqual(r3.headers["X-Avatar-Placeholder"], "1")
        self.assertEqual(r4.status, 404)
        self.assertEqual(r4.headers["X-Avatar-Placeholder"], "1")
        self.assertNotIn("svg", r4.content_type.lower())
        self.assertEqual(r_tg.status, 404)
        self.assertEqual(r_tg.headers["X-Avatar-Placeholder"], "1")
        self.assertNotIn("555555", seen_bot_ids)

        # Adding P1 role avatar for u1 immediately overrides P2 bot avatar
        role1_bytes = _make_raster_bytes("JPEG", color=(90, 60, 220))
        _save_role_avatar(self.runtime, ctx_u1, _make_data_url(role1_bytes, "image/jpeg"))
        r1_p1 = await gw._mobile_aiohttp_avatar(_FakeAvatarRequest(headers={"Authorization": f"Bearer {t1}"}))
        self.assertEqual(r1_p1.status, 200)
        self.assertEqual(r1_p1.headers["X-Avatar-Source"], "role_profile")
        self.assertNotEqual(r1_p1.body, bot1_bytes)

    async def test_p2_direct_qq_fetch_works_without_together_and_caches_negative_gray(self) -> None:
        gw = _MobileV2Harness(self.data_dir, allowed_user_id="")
        gw.native_extension = lambda _name: None  # together disabled
        ctx_real = _make_v2_context(user_id="u-real", account_id="12345678", bot_id="aiocqhttp:12345678", role_id="role-real", context_key="ctx-u-real")
        ctx_gray = _make_v2_context(user_id="u-gray", account_id="87654321", bot_id="aiocqhttp:87654321", role_id="role-gray", context_key="ctx-u-gray")
        app = NS(runtime=self.runtime, tasks=NS(now=lambda: NOW))
        mapping = {"u-real": ctx_real, "u-gray": ctx_gray}
        gw._host_api.mobile_target_context = lambda uid: (NS(), app, mapping[uid]) if uid in mapping else None

        t_real = await self._pair_user(gw, "u-real")
        t_gray = await self._pair_user(gw, "u-gray")

        real_jpg = _make_raster_bytes("JPEG", color=(25, 165, 110))
        gray_jpg = _make_qq_gray_silhouette_jpeg()
        calls: list[str] = []

        def fake_download(qq_id: str) -> tuple[bytes, bool]:
            calls.append(qq_id)
            if qq_id == "12345678":
                return real_jpg, False
            return gray_jpg, False

        with patch.object(mobile_avatar, "_download_qq_avatar_bytes", side_effect=fake_download):
            r_ok = await gw._mobile_aiohttp_avatar(_FakeAvatarRequest(headers={"Authorization": f"Bearer {t_real}"}))
            # Second call hits disk cache without another network download
            r_ok_2 = await gw._mobile_aiohttp_avatar(_FakeAvatarRequest(headers={"Authorization": f"Bearer {t_real}"}))
            # Gray QQ avatar rejected and negatively cached (second call does not hit network)
            r_g1 = await gw._mobile_aiohttp_avatar(_FakeAvatarRequest(headers={"Authorization": f"Bearer {t_gray}"}))
            r_g2 = await gw._mobile_aiohttp_avatar(_FakeAvatarRequest(headers={"Authorization": f"Bearer {t_gray}"}))

        self.assertEqual(r_ok.status, 200)
        self.assertEqual(r_ok.body, real_jpg)
        self.assertEqual(r_ok_2.status, 200)
        self.assertEqual(r_ok_2.body, real_jpg)
        self.assertEqual(r_g1.status, 404)
        self.assertEqual(r_g1.headers["X-Avatar-Placeholder"], "1")
        self.assertEqual(r_g2.status, 404)
        self.assertEqual(calls, ["12345678", "87654321"])

    async def test_multi_account_multi_role_isolation_and_live_http_server_routes(self) -> None:
        gw = _MobileV2Harness(self.data_dir, allowed_user_id="", port=0)
        gw._cfg["mobile.host"] = "127.0.0.1"
        gw._cfg["mobile.proxy_rooms"] = False  # /avatar MUST work even when proxy_rooms=False
        gw.native_extension = lambda _name: None

        ctx_a = _make_v2_context(user_id="user-a", account_id="acc-a", bot_id="bot-a", role_id="role-alpha", context_key="ctx-user-a")
        ctx_b = _make_v2_context(user_id="user-b", account_id="acc-b", bot_id="bot-b", role_id="role-beta", context_key="ctx-user-b")
        app = NS(runtime=self.runtime, tasks=NS(now=lambda: NOW))
        mapping = {"user-a": ctx_a, "user-b": ctx_b}
        gw._host_api.mobile_target_context = lambda uid: (NS(), app, mapping[uid]) if uid in mapping else None

        _save_role_avatar(self.runtime, ctx_a, _make_data_url(_make_raster_bytes("JPEG", color=(20, 140, 210)), "image/jpeg"))
        _save_role_avatar(self.runtime, ctx_b, _make_data_url(_make_raster_bytes("JPEG", color=(210, 80, 40)), "image/jpeg"))

        tok_a = await self._pair_user(gw, "user-a")
        tok_b = await self._pair_user(gw, "user-b")

        started = await gw._start_mobile_server()
        self.assertTrue(started)
        self.addAsyncCleanup(gw._stop_mobile_server)
        base = f"http://127.0.0.1:{gw._mobile_server_bound_port}"

        async with aiohttp.ClientSession() as client:
            # Unauthenticated GET & HEAD -> 401
            async with client.get(f"{base}/avatar") as r:
                self.assertEqual(r.status, 401)
            async with client.head(f"{base}/avatar") as r:
                self.assertEqual(r.status, 401)

            # User A and User B get distinct avatars & versions on both canonical and legacy paths
            async with client.get(f"{base}/companion/presence", headers={"Authorization": f"Bearer {tok_a}"}) as r:
                self.assertEqual(r.status, 200)
                pres_a = (await r.json())["data"]
            async with client.get(f"{base}/companion/presence", headers={"Authorization": f"Bearer {tok_b}"}) as r:
                self.assertEqual(r.status, 200)
                pres_b = (await r.json())["data"]
            self.assertNotEqual(pres_a["avatar_version"], pres_b["avatar_version"])
            self.assertNotEqual(pres_a["avatar_url"], pres_b["avatar_url"])

            async with client.get(f"{base}{pres_a['avatar_url']}", headers={"Authorization": f"Bearer {tok_a}"}) as r:
                self.assertEqual(r.status, 200)
                body_a = await r.read()
                etag_a = r.headers["ETag"]
            async with client.head(f"{base}{pres_a['avatar_url']}", headers={"Authorization": f"Bearer {tok_a}"}) as r:
                self.assertEqual(r.status, 200)
                self.assertEqual(r.headers["Content-Type"], "image/jpeg")
                self.assertEqual(int(r.headers["Content-Length"]), len(body_a))
                self.assertEqual(r.headers["ETag"], etag_a)
                self.assertEqual(await r.read(), b"")
            async with client.get(f"{base}{pres_b['avatar_url']}", headers={"Authorization": f"Bearer {tok_b}"}) as r:
                self.assertEqual(r.status, 200)
                body_b = await r.read()
            self.assertNotEqual(body_a, body_b)
            self.assertEqual(hashlib.sha256(body_a).hexdigest(), pres_a["avatar_version"])
            self.assertEqual(hashlib.sha256(body_b).hexdigest(), pres_b["avatar_version"])

            # Legacy prefixed path works identically + 304 negotiation
            async with client.get(
                f"{base}/astrbot_plugin_private_companion.reality/mobile/avatar?v={pres_a['avatar_version'][:12]}",
                headers={"Authorization": f"Bearer {tok_a}", "If-None-Match": etag_a},
            ) as r:
                self.assertEqual(r.status, 304)

            # Clear User B avatar -> 404 + X-Avatar-Placeholder: 1 + empty presence/persona avatar_url
            _save_role_avatar(self.runtime, ctx_b, "")
            async with client.get(f"{base}/avatar", headers={"Authorization": f"Bearer {tok_b}"}) as r:
                self.assertEqual(r.status, 404)
                self.assertEqual(r.headers.get("X-Avatar-Placeholder"), "1")
                payload = await r.json()
                self.assertEqual(payload["code"], "avatar_not_configured")
            async with client.head(f"{base}/avatar", headers={"Authorization": f"Bearer {tok_b}"}) as r:
                self.assertEqual(r.status, 404)
                self.assertEqual(r.headers.get("X-Avatar-Placeholder"), "1")
            async with client.get(f"{base}/persona", headers={"Authorization": f"Bearer {tok_b}"}) as r:
                self.assertEqual(r.status, 200)
                p_b = await r.json()
                self.assertEqual(p_b["avatar_url"], "")
                self.assertEqual(p_b["avatar_version"], "")

    async def test_persona_and_qr_issue_offload_sync_work_off_event_loop(self) -> None:
        gw = _MobileV2Harness(self.data_dir)
        token = await self._pair_user(gw, "200")
        loop_thread = threading.get_ident()
        observed: dict[str, int] = {}

        orig_persona_read = gw._mobile_persona_read

        def tracked_persona_read(uid: str):
            observed["persona"] = threading.get_ident()
            return orig_persona_read(uid)

        gw._mobile_persona_read = tracked_persona_read
        body, status = await gw.call(gw.mobile_get_persona, token=token)
        self.assertEqual(status, 200)
        self.assertIn("avatar_url", body)
        self.assertIn("avatar_version", body)
        self.assertNotEqual(observed.get("persona"), loop_thread)

        orig_issue = gw._mobile_issue_qr_code

        def tracked_issue(**kwargs):
            observed["qr"] = threading.get_ident()
            return orig_issue(**kwargs)

        gw._mobile_issue_qr_code = tracked_issue
        with patch.object(
            gw,
            "_mobile_gateway_endpoint_suggestions",
            return_value={
                "suggested_urls": [{"url": "http://192.168.1.10:6322", "virtual": False}],
                "default_url": "http://192.168.1.10:6322",
                "gateway_port": 6322,
                "gateway_bind_host": "0.0.0.0",
                "bind_host_is_loopback": False,
            },
        ):
            qr_body, qr_status = await gw.call(
                gw.mobile_auth_qr_code,
                token=gw._cfg["mobile.pairing_token"],
                payload={"user_id": "200"},
            )
        self.assertEqual(qr_status, 200)
        self.assertTrue(qr_body["ok"])
        self.assertNotEqual(observed.get("qr"), loop_thread)

        # mobile_set_persona offloads persona read and includes avatar_url/avatar_version
        gw._user = lambda uid, create=False: {"user_id": uid}
        gw._save_data_sync = lambda: None
        observed.clear()
        set_body, set_status = await gw.call(
            gw.mobile_set_persona,
            token=token,
            payload={"bot_name": "星野"},
        )
        self.assertEqual(set_status, 200)
        self.assertIn("avatar_url", set_body)
        self.assertIn("avatar_version", set_body)
        self.assertNotEqual(observed.get("persona"), loop_thread)

    async def test_empty_context_key_fails_closed_and_post_await_same_session_guard(self) -> None:
        gw = _MobileV2Harness(self.data_dir)
        gw.native_extension = lambda _name: None
        # Empty context.key while auth pins snapshot_context_key="ctx-200" -> MUST fail closed
        ctx_empty_key = _make_v2_context(user_id="200", account_id="100012345", bot_id="bot-a", role_id="role-a", context_key="")
        app = NS(runtime=self.runtime, tasks=NS(now=lambda: NOW))
        gw._host_api.mobile_target_context = lambda uid: (NS(), app, ctx_empty_key) if uid == "200" else None
        _save_role_avatar(self.runtime, ctx_empty_key, _make_data_url(_make_raster_bytes("JPEG"), "image/jpeg"))
        token = await self._pair_user(gw, "200")

        resp = await gw._mobile_aiohttp_avatar(_FakeAvatarRequest(headers={"Authorization": f"Bearer {token}"}))
        self.assertEqual(resp.status, 404)
        self.assertEqual(resp.headers["X-Avatar-Placeholder"], "1")

        # Mid-flight session revocation during await _mobile_resolve_avatar -> 401 session_replaced on /persona and /presence
        ctx_valid = _make_v2_context(user_id="200", account_id="100012345", bot_id="bot-a", role_id="role-a", context_key="ctx-200")
        gw._host_api.mobile_target_context = lambda uid: (NS(), app, ctx_valid) if uid == "200" else None

        for endpoint in (gw.mobile_get_persona, gw.mobile_companion_presence):
            t_cur = await self._pair_user(gw, "200")

            async def revoke_mid_flight(uid, *, auth=None, allow_network=True, _tok=t_cur):
                with gw._mobile_state_lock:
                    gw._mobile_sessions.pop(gw._mobile_token_key(_tok), None)
                return None

            with patch.object(gw, "_mobile_resolve_avatar", side_effect=revoke_mid_flight):
                body, status = await gw.call(endpoint, token=t_cur)
            self.assertEqual(status, 401)
            self.assertEqual(body.get("code"), "session_replaced")

    async def test_explicit_onebot_whitelist_blocks_qq_official_and_custom_telegram(self) -> None:
        gw = _MobileV2Harness(self.data_dir, allowed_user_id="")
        gw.native_extension = lambda _name: None
        app = NS(runtime=self.runtime, tasks=NS(now=lambda: NOW))

        ctx_tg_custom = _make_v2_context(user_id="u-tg", platform="tg_main", account_id="123456789", bot_id="tg_main:123456789", role_id="r-tg", context_key="ctx-u-tg")
        ctx_qq_off = _make_v2_context(user_id="u-off", platform="qq_official", account_id="102030405", bot_id="qq_official:102030405", role_id="r-off", context_key="ctx-u-off")
        ctx_qq_custom = _make_v2_context(user_id="u-qq", platform="my_qq_inst", account_id="555666777", bot_id="my_qq_inst:555666777", role_id="r-qq", context_key="ctx-u-qq")

        sess_tg = NS(bridge=NS(platform_name=lambda _s: "telegram"))
        sess_off = NS(bridge=NS(platform_name=lambda _s: "qq_official"))
        sess_qq = NS(bridge=NS(platform_name=lambda _s: "aiocqhttp"))
        table = {
            "u-tg": (sess_tg, app, ctx_tg_custom),
            "u-off": (sess_off, app, ctx_qq_off),
            "u-qq": (sess_qq, app, ctx_qq_custom),
        }
        gw._host_api.mobile_target_context = lambda uid: table.get(uid)

        t_tg = await self._pair_user(gw, "u-tg")
        t_off = await self._pair_user(gw, "u-off")
        t_qq = await self._pair_user(gw, "u-qq")

        downloaded: list[str] = []
        qq_jpg = _make_raster_bytes("JPEG", color=(40, 175, 115))

        def fake_dl(qq_id: str) -> tuple[bytes, bool]:
            downloaded.append(qq_id)
            return qq_jpg, False

        with patch.object(mobile_avatar, "_download_qq_avatar_bytes", side_effect=fake_dl):
            r_tg = await gw._mobile_aiohttp_avatar(_FakeAvatarRequest(headers={"Authorization": f"Bearer {t_tg}"}))
            r_off = await gw._mobile_aiohttp_avatar(_FakeAvatarRequest(headers={"Authorization": f"Bearer {t_off}"}))
            r_qq = await gw._mobile_aiohttp_avatar(_FakeAvatarRequest(headers={"Authorization": f"Bearer {t_qq}"}))

        self.assertEqual(r_tg.status, 404)
        self.assertEqual(r_off.status, 404)
        self.assertEqual(r_qq.status, 200)
        self.assertEqual(r_qq.body, qq_jpg)
        self.assertEqual(downloaded, ["555666777"])

    async def test_together_honors_negative_cache_allow_network_and_singleflight(self) -> None:
        gw = _MobileV2Harness(self.data_dir)
        svg_file = self.data_dir / "default-avatar.svg"
        svg_file.write_text('<svg xmlns="http://www.w3.org/2000/svg"></svg>', encoding="utf-8")
        calls: list[str] = []

        async def slow_missing_avatar(bot_id: str = "") -> Path:
            calls.append(bot_id)
            await asyncio.sleep(0.05)
            return svg_file

        gw.native_extension = lambda name: NS(resolve_avatar_path=slow_missing_avatar) if name == "together" else None
        ctx = _make_v2_context(user_id="200", platform="aiocqhttp", account_id="777888999", bot_id="bot-a", role_id="role-a", context_key="ctx-200")
        app = NS(runtime=self.runtime, tasks=NS(now=lambda: NOW))
        gw._host_api.mobile_target_context = lambda uid: (NS(), app, ctx) if uid == "200" else None

        # allow_network=False MUST NOT call together.resolve_avatar_path
        self.assertIsNone(await gw._mobile_resolve_avatar("200", allow_network=False))
        self.assertEqual(calls, [])

        # Concurrent requests share one single-flight lookup, and .svg fallback populates negative cache
        res_a, res_b, res_c = await asyncio.gather(
            gw._mobile_resolve_avatar("200"),
            gw._mobile_resolve_avatar("200"),
            gw._mobile_resolve_avatar("200"),
        )
        self.assertIsNone(res_a)
        self.assertIsNone(res_b)
        self.assertIsNone(res_c)
        self.assertEqual(calls, ["777888999"])

        # Subsequent call hits negative cache -> ZERO repeat together calls
        self.assertIsNone(await gw._mobile_resolve_avatar("200"))
        self.assertEqual(calls, ["777888999"])

    async def test_together_room_join_cookie_and_ticket_serve_avatar_without_401(self) -> None:
        # Spin up a tiny local mock together room upstream serving /join/{ticket}
        async def _serve_join(_req):
            return web.Response(
                text='<html><body><img id="brandAvatar" src="/avatar" /></body></html>',
                content_type="text/html",
                headers={"Referrer-Policy": "no-referrer"},
            )

        upstream_app = web.Application()
        upstream_app.router.add_get("/join/{ticket}", _serve_join)
        upstream_runner = web.AppRunner(upstream_app)
        await upstream_runner.setup()
        upstream_site = web.TCPSite(upstream_runner, "127.0.0.1", 0)
        await upstream_site.start()
        self.addAsyncCleanup(upstream_runner.cleanup)
        upstream_port = upstream_site._server.sockets[0].getsockname()[1]

        ticket_store = RoomTicketStore(ttl_seconds=600)
        binding = NativeRoomBinding(
            scope_key="scope-room-1",
            bot_id="bot-a",
            account_id="100012345",
            persona_id="p1",
            prompt="test",
            platform="aiocqhttp",
        )
        owner_ticket = ticket_store.issue(mode="call", user_id="200", native_v2=binding, room_id="room-1")
        active_room = NS(room_id="room-1", user_id="200", ticket_token=owner_ticket.token, native_v2=binding, integration_closed=False)
        guest_ticket = ticket_store.issue(mode="call", user_id="guest-9", room_id="room-1", invitation_id="inv-1")
        rooms: dict[str, NS] = {"room-1": active_room}
        together_stub = NS(
            ticket_store=ticket_store,
            rooms=rooms,
            room_server=NS(local_base_url=f"http://127.0.0.1:{upstream_port}"),
        )

        gw = _MobileV2Harness(self.data_dir, port=0)
        gw._cfg["mobile.host"] = "127.0.0.1"
        gw._cfg["mobile.proxy_rooms"] = True
        gw.native_extension = lambda name: together_stub if name == "together" else None
        ctx = _make_v2_context(user_id="200", platform="aiocqhttp", account_id="100012345", bot_id="bot-a", role_id="role-a", context_key="ctx-200")
        app = NS(runtime=self.runtime, tasks=NS(now=lambda: NOW))
        gw._host_api.mobile_target_context = lambda uid: (NS(), app, ctx) if uid == "200" else None
        role_jpg = _make_raster_bytes("JPEG", color=(45, 160, 120))
        _save_role_avatar(self.runtime, ctx, _make_data_url(role_jpg, "image/jpeg"))

        self.assertTrue(await gw._start_mobile_server())
        self.addAsyncCleanup(gw._stop_mobile_server)
        base = f"http://127.0.0.1:{gw._mobile_server_bound_port}"

        jar = aiohttp.CookieJar(unsafe=True)
        async with aiohttp.ClientSession(cookie_jar=jar) as browser:
            # 1. Browser opens /join/{guest_ticket} -> receives signed HttpOnly Path=/avatar cookie
            async with browser.get(f"{base}/join/{guest_ticket.token}") as r:
                self.assertEqual(r.status, 200)
                set_cookie = r.headers.get("Set-Cookie", "")
                self.assertIn("companion_together_avatar=", set_cookie)
                self.assertIn("HttpOnly", set_cookie)
                self.assertIn("Path=/avatar", set_cookie)

            # 2. Browser <img src="/avatar"> (GET & HEAD) succeeds with 200 image/jpeg (NO 401 broken image!)
            async with browser.get(f"{base}/avatar") as r:
                self.assertEqual(r.status, 200)
                self.assertEqual(r.content_type, "image/jpeg")
                room_body = await r.read()
                self.assertTrue(room_body)
            async with browser.head(f"{base}/avatar") as r:
                self.assertEqual(r.status, 200)
                self.assertEqual(int(r.headers["Content-Length"]), len(room_body))

            # 2b. Fresh client with explicit ?ticket=<live_ticket> also receives 200
            async with aiohttp.ClientSession() as fresh_client:
                async with fresh_client.get(f"{base}/avatar?ticket={owner_ticket.token}") as r:
                    self.assertEqual(r.status, 200)
                    self.assertEqual(r.content_type, "image/jpeg")

            # 3. Invalid mobile Bearer token must NEVER downgrade to room cookie -> 401
            async with browser.get(f"{base}/avatar", headers={"Authorization": "Bearer invalid-token"}) as r:
                self.assertEqual(r.status, 401)

            # 4. If role has no avatar, Together browser room gets sandboxed SVG placeholder (200 + X-Avatar-Placeholder: 1)
            _save_role_avatar(self.runtime, ctx, "")
            with patch.object(mobile_avatar, "_download_qq_avatar_bytes", return_value=(b"", False)):
                async with browser.get(f"{base}/avatar") as r:
                    self.assertEqual(r.status, 200)
                    self.assertEqual(r.content_type, "image/svg+xml")
                    self.assertEqual(r.headers.get("X-Avatar-Placeholder"), "1")
                    self.assertIn("sandbox", r.headers.get("Content-Security-Policy", ""))

            # 5. Once room closes and tickets are revoked, the cookie immediately becomes 401
            active_room.integration_closed = True
            rooms.clear()
            ticket_store.revoke(owner_ticket.token)
            ticket_store.revoke(guest_ticket.token)
            async with browser.get(f"{base}/avatar") as r:
                self.assertEqual(r.status, 401)

    async def test_multi_header_if_none_match_returns_304(self) -> None:
        gw = _MobileV2Harness(self.data_dir)
        gw.native_extension = lambda _name: None
        ctx = _make_v2_context(user_id="200", account_id="100012345", bot_id="bot-a", role_id="role-a")
        app = NS(runtime=self.runtime, tasks=NS(now=lambda: NOW))
        gw._host_api.mobile_target_context = lambda uid: (NS(), app, ctx) if uid == "200" else None
        _save_role_avatar(self.runtime, ctx, _make_data_url(_make_raster_bytes("JPEG"), "image/jpeg"))
        token = await self._pair_user(gw, "200")

        first = await gw._mobile_aiohttp_avatar(_FakeAvatarRequest(headers={"Authorization": f"Bearer {token}"}))
        self.assertEqual(first.status, 200)
        etag = first.headers["ETag"]

        multi_hdrs = CIMultiDict([
            ("Authorization", f"Bearer {token}"),
            ("If-None-Match", '"unrelated-etag"'),
            ("If-None-Match", etag),
        ])
        req = NS(method="GET", headers=multi_hdrs, query={}, remote="127.0.0.1")
        second = await gw._mobile_aiohttp_avatar(req)
        self.assertEqual(second.status, 304)


if __name__ == "__main__":
    unittest.main()
