"""Unit and endpoint tests for the custom panel brand icon API and storage."""

from __future__ import annotations

import base64
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from astrbot_host.brand_icon_api import (
    BrandIconStore,
    BrandIconWebAPI,
    MAX_ICON_BYTES,
    decode_icon_data_url,
    detect_image_magic,
    process_icon_bytes,
)
from companion_v2.execution.models import TaskError


def _png_bytes(width: int = 32, height: int = 32) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    img = Image.new("RGBA", (width, height), (92, 134, 108, 255))
    img.save(buf, format="PNG")
    return buf.getvalue()


def _jpeg_with_exif_bytes(width: int = 512, height: int = 512) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    img = Image.new("RGB", (width, height), (140, 120, 96))
    exif = img.getexif()
    exif[0x010E] = "Sensitive Camera Note"
    img.save(buf, format="JPEG", exif=exif)
    return buf.getvalue()


def _webp_bytes(width: int = 64, height: int = 64) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    img = Image.new("RGBA", (width, height), (110, 145, 130, 220))
    img.save(buf, format="WEBP")
    return buf.getvalue()


def _animated_gif_bytes() -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    f1 = Image.new("RGBA", (48, 48), (120, 160, 140, 255))
    f2 = Image.new("RGBA", (48, 48), (180, 140, 120, 255))
    f1.save(buf, format="GIF", save_all=True, append_images=[f2], duration=90, loop=0)
    return buf.getvalue()


def _to_data_url(raw: bytes, mime: str) -> str:
    return f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"


class _FakeRequest:
    def __init__(
        self,
        *,
        username: str = "admin",
        plugin_name: str = "astrbot_plugin_private_companion",
        body_bytes: bytes = b"",
        query: dict | None = None,
        headers: dict | None = None,
    ):
        self.username = username
        self.plugin_name = plugin_name
        self._body = body_bytes
        self.query = query or {}
        self.headers = headers or {}

    async def body(self) -> bytes:
        return self._body


class BrandIconSecurityAndStoreTests(unittest.TestCase):
    def test_magic_byte_validation_accepts_png_jpeg_webp_gif_only(self):
        self.assertEqual(detect_image_magic(_png_bytes()), ("image/png", "png"))
        self.assertEqual(detect_image_magic(_jpeg_with_exif_bytes(16, 16)), ("image/jpeg", "jpg"))
        self.assertEqual(detect_image_magic(_webp_bytes()), ("image/webp", "webp"))
        self.assertEqual(detect_image_magic(_animated_gif_bytes()), ("image/gif", "gif"))
        # Real JPEGs exported with XMP <?xml metadata inside APP1 must still be recognized.
        xmp_jpeg = b"\xff\xd8\xff\xe1\x00\x30http://ns.adobe.com/xap/1.0/\x00<?xml version='1.0'?>"
        self.assertEqual(detect_image_magic(xmp_jpeg), ("image/jpeg", "jpg"))

    def test_rejects_svg_html_scripts_polyglots_and_oversize(self):
        svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
        xml_svg = b'<?xml version="1.0"?><svg xmlns="http://www.w3.org/2000/svg"/>'
        html = b"<!DOCTYPE html><html><script>alert(1)</script></html>"
        gif_polyglot = b"GIF89a<html><script>alert(1)</script></html>"
        self.assertIsNone(detect_image_magic(svg))
        self.assertIsNone(detect_image_magic(xml_svg))
        self.assertIsNone(detect_image_magic(html))
        self.assertIsNone(detect_image_magic(gif_polyglot))
        self.assertIsNone(detect_image_magic(b""))
        self.assertIsNone(detect_image_magic(b"short"))

        with self.assertRaises(TaskError) as ctx_svg:
            decode_icon_data_url(_to_data_url(svg, "image/svg+xml"))
        self.assertEqual(ctx_svg.exception.code, "brand_icon_type_invalid")

        with self.assertRaises(TaskError) as ctx_spoof:
            decode_icon_data_url(_to_data_url(svg, "image/png"))
        self.assertEqual(ctx_spoof.exception.code, "brand_icon_type_invalid")

        with self.assertRaises(TaskError) as ctx_mismatch:
            decode_icon_data_url(_to_data_url(_png_bytes(), "image/jpeg"))
        self.assertEqual(ctx_mismatch.exception.code, "brand_icon_type_invalid")

        oversized = b"\x89PNG\r\n\x1a\n" + (b"\x00" * (MAX_ICON_BYTES + 16))
        with self.assertRaises(TaskError) as ctx_big:
            decode_icon_data_url(_to_data_url(oversized, "image/png"))
        self.assertEqual(ctx_big.exception.code, "brand_icon_too_large")

    def test_pillow_resizes_large_image_and_strips_exif(self):
        from PIL import Image

        jpeg_raw = _jpeg_with_exif_bytes(512, 512)
        self.assertIn(b"Sensitive Camera Note", jpeg_raw)
        processed, out_mime, out_ext = process_icon_bytes(jpeg_raw, "image/jpeg", "jpg")
        self.assertEqual((out_mime, out_ext), ("image/jpeg", "jpg"))
        self.assertNotIn(b"Sensitive Camera Note", processed)
        with Image.open(io.BytesIO(processed)) as decoded:
            self.assertLessEqual(max(decoded.size), 256)

    def test_store_roundtrip_replaces_old_extension_atomically_in_data_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = BrandIconStore(Path(tmp))
            self.assertFalse(store.read_meta()["custom"])
            self.assertIsNone(store.read_file())

            saved_png = store.save_data_url(_to_data_url(_png_bytes(), "image/png"))
            self.assertTrue(saved_png["custom"])
            self.assertEqual(saved_png["mime"], "image/png")
            self.assertTrue((Path(tmp) / "panel_brand_icon.png").is_file())
            self.assertTrue(saved_png["data_url"].startswith("data:image/png;base64,"))

            saved_webp = store.save_data_url(_to_data_url(_webp_bytes(), "image/webp"))
            self.assertEqual(saved_webp["mime"], "image/webp")
            self.assertTrue((Path(tmp) / "panel_brand_icon.webp").is_file())
            self.assertFalse((Path(tmp) / "panel_brand_icon.png").exists())

            cleared = store.delete()
            self.assertFalse(cleared["custom"])
            self.assertFalse((Path(tmp) / "panel_brand_icon.webp").exists())
            self.assertFalse(store.read_meta()["custom"])

    def test_process_icon_bytes_never_mutates_global_pil_max_image_pixels_and_rejects_oversized_dims(self):
        from concurrent.futures import ThreadPoolExecutor
        from PIL import Image

        sentinel = 123_456_789
        original = Image.MAX_IMAGE_PIXELS
        png = _png_bytes(64, 64)
        observed: list[int | None] = []
        Image.MAX_IMAGE_PIXELS = sentinel
        try:
            def worker(_idx: int):
                processed, out_mime, out_ext = process_icon_bytes(png, "image/png", "png")
                observed.append(Image.MAX_IMAGE_PIXELS)
                return processed, out_mime, out_ext

            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(worker, range(8)))
            self.assertEqual(len(results), 8)
            self.assertTrue(all(val == sentinel for val in observed))
            self.assertEqual(Image.MAX_IMAGE_PIXELS, sentinel)

            # Even when Pillow's global limit is higher, process_icon_bytes must still reject > MAX_IMAGE_PIXELS
            # right after Image.open() without mutating Image.MAX_IMAGE_PIXELS or decoding pixels.
            verify_called = False

            class _FakeGiantProbe:
                size = (6000, 6000)

                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    return False

                def verify(self):
                    nonlocal verify_called
                    verify_called = True

            with patch.object(Image, "open", return_value=_FakeGiantProbe()):
                with self.assertRaises(TaskError) as ctx:
                    process_icon_bytes(png, "image/png", "png")
            self.assertEqual(ctx.exception.code, "brand_icon_invalid")
            self.assertFalse(verify_called, "oversized dimensions must be rejected before probe.verify()")
            self.assertEqual(Image.MAX_IMAGE_PIXELS, sentinel)
        finally:
            Image.MAX_IMAGE_PIXELS = original

    def test_atomic_write_retries_transient_windows_lock_via_win_safe_replace(self):
        import os as _os

        real_replace = _os.replace
        attempts = 0

        def flaky_replace(src, dst):
            nonlocal attempts
            attempts += 1
            if attempts <= 2:
                err = PermissionError(13, "sharing violation")
                err.winerror = 32
                raise err
            return real_replace(src, dst)

        with tempfile.TemporaryDirectory() as tmp:
            store = BrandIconStore(Path(tmp))
            with patch("companion_v2.foundation.subprocess_kit.os.replace", side_effect=flaky_replace), \
                 patch("companion_v2.foundation.subprocess_kit.time.sleep"):
                saved = store.save_data_url(_to_data_url(_png_bytes(32, 32), "image/png"))
            self.assertTrue(saved["custom"])
            self.assertGreaterEqual(attempts, 3)
            leftovers = [p.name for p in Path(tmp).iterdir() if p.name.endswith(".tmp")]
            self.assertEqual(leftovers, [])


class BrandIconWebAPITests(unittest.IsolatedAsyncioTestCase):
    async def test_api_meta_upload_binary_etag_and_delete_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            controller = SimpleNamespace(data_root=Path(tmp), _terminated=False)
            api = BrandIconWebAPI(controller)

            # 1. Default meta returns 200 custom=False (zero 404 console noise).
            with patch("astrbot_host.brand_icon_api.request", _FakeRequest()):
                meta_res = await api.meta()
            self.assertEqual(meta_res.status_code, 200)
            self.assertEqual(meta_res.headers.get("x-content-type-options"), "nosniff")
            meta_body = json.loads(meta_res.body.decode("utf-8"))
            self.assertEqual(meta_body["status"], "ok")
            self.assertFalse(meta_body["data"]["custom"])

            # 2. Binary GET returns 404 JSON when unset.
            with patch("astrbot_host.brand_icon_api.request", _FakeRequest()):
                missing_res = await api.image()
            self.assertEqual(missing_res.status_code, 404)
            self.assertEqual(missing_res.headers.get("x-content-type-options"), "nosniff")

            # 3. Upload valid PNG.
            payload = json.dumps({"data_url": _to_data_url(_png_bytes(128, 128), "image/png")}).encode("utf-8")
            with patch("astrbot_host.brand_icon_api.request", _FakeRequest(body_bytes=payload)):
                upload_res = await api.upload()
            self.assertEqual(upload_res.status_code, 200)
            upload_body = json.loads(upload_res.body.decode("utf-8"))
            self.assertEqual(upload_body["status"], "ok")
            self.assertTrue(upload_body["data"]["custom"])
            self.assertEqual(upload_body["data"]["mime"], "image/png")

            # 4. Binary GET streams PNG with nosniff & ETag, and 304 on If-None-Match.
            with patch("astrbot_host.brand_icon_api.request", _FakeRequest(query={"v": "cache1"})):
                img_res = await api.image()
            self.assertEqual(img_res.media_type, "image/png")
            self.assertEqual(img_res.headers.get("x-content-type-options"), "nosniff")
            etag = img_res.headers.get("etag")
            self.assertTrue(etag)

            with patch("astrbot_host.brand_icon_api.request", _FakeRequest(headers={"If-None-Match": etag})):
                not_mod = await api.image()
            self.assertEqual(not_mod.status_code, 304)

            # 5. Reset via DELETE restores default state.
            with patch("astrbot_host.brand_icon_api.request", _FakeRequest()):
                del_res = await api.reset()
            self.assertEqual(del_res.status_code, 200)
            del_body = json.loads(del_res.body.decode("utf-8"))
            self.assertFalse(del_body["data"]["custom"])

            # 6. Unauthenticated / api_key callers are rejected.
            with patch("astrbot_host.brand_icon_api.request", _FakeRequest(username="api_key:bad")):
                denied = await api.meta()
            self.assertEqual(denied["status"], "error")
            self.assertEqual(denied["message"], "dashboard_identity_required")


if __name__ == "__main__":
    unittest.main()
