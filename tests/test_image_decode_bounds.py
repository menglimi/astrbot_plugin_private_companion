"""Regression tests for bounded Pillow decoding and decompression-bomb rejection."""

from __future__ import annotations

import base64
from io import BytesIO
import struct
import unittest
from unittest.mock import patch
import warnings
import zlib

from PIL import Image

from companion_v2.conversation.media.models import (
    ImageDecodeError,
    open_bounded_image,
    reject_decompression_bomb_warnings,
)
from companion_v2.model_gateway import media_budget
from companion_v2.qzone import media as qzone_media


def _png_bytes(width: int = 32, height: int = 32) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (width, height), (12, 34, 56)).save(buf, format="PNG")
    return buf.getvalue()


def _png_header(width: int, height: int) -> bytes:
    def chunk(tag: bytes, payload: bytes) -> bytes:
        return (
            struct.pack(">I", len(payload))
            + tag
            + payload
            + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IEND", b"")


class ImageDecodeBoundsTests(unittest.TestCase):
    def test_qzone_shrink_rejects_oversized_header_before_decode(self):
        for width, height in ((20_000, 100), (8_000, 8_000)):
            with self.subTest(width=width, height=height):
                bomb = _png_header(width, height)
                with patch.object(Image.Image, "load", side_effect=AssertionError("pixel decode must not run")):
                    self.assertIsNone(qzone_media.shrink(bomb))

    def test_downscale_rejects_oversized_header_before_copy(self):
        for width, height in ((20_000, 100), (8_000, 8_000)):
            with self.subTest(width=width, height=height):
                bomb = _png_header(width, height)
                original = (bomb, "image/png")
                with patch.object(Image.Image, "copy", side_effect=AssertionError("pixel copy must not run")):
                    self.assertEqual(media_budget.downscale_image_bytes(bomb, 640), original)

    def test_decompression_bomb_warning_is_raised_locally_without_global_filter_side_effect(self):
        with warnings.catch_warnings(record=True) as recorded:
            warnings.simplefilter("always")
            with self.assertRaises(Image.DecompressionBombWarning):
                with reject_decompression_bomb_warnings(Image):
                    warnings.warn("bomb", Image.DecompressionBombWarning)
            warnings.warn("after", Image.DecompressionBombWarning)
        self.assertEqual([str(item.message) for item in recorded], ["after"])

    def test_pillow_decompression_bomb_warning_blocks_before_decode(self):
        raw = _png_header(4_000, 3_000)
        original_limit = Image.MAX_IMAGE_PIXELS
        try:
            Image.MAX_IMAGE_PIXELS = 10_000_000
            with patch.object(Image.Image, "load", side_effect=AssertionError("pixel decode must not run")):
                self.assertIsNone(qzone_media.shrink(raw))
            with patch.object(Image.Image, "copy", side_effect=AssertionError("pixel copy must not run")):
                self.assertEqual(media_budget.downscale_image_bytes(raw, 640), (raw, "image/png"))
        finally:
            Image.MAX_IMAGE_PIXELS = original_limit

    def test_layered_budget_evicts_oversized_header_without_copy(self):
        encoded = base64.b64encode(_png_header(8_000, 8_000)).decode("ascii")
        message = {
            "role": "user",
            "content": [
                {"type": "text", "text": "[图片：炸弹]"},
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/png;base64,{encoded}", "description": "炸弹"},
                },
            ],
        }
        with patch.object(Image.Image, "copy", side_effect=AssertionError("pixel copy must not run")):
            output, stats = media_budget.apply_layered_image_budget(
                [message],
                policy=media_budget.LayeredImageBudgetPolicy(enabled=True),
                use_cache=False,
            )
        self.assertEqual(stats.total_images, 1)
        self.assertEqual(stats.hd_images, 0)
        self.assertEqual(stats.evicted_images, 1)
        self.assertEqual(stats.pil_encode_calls, 0)
        parts = output[0]["content"]
        self.assertFalse(any(part.get("type") == "image_url" for part in parts))
        self.assertIn("[图片：炸弹]", "\n".join(part.get("text", "") for part in parts))

    def test_corrupt_bytes_preserve_pillow_decode_error_family(self):
        with self.assertRaises(ImageDecodeError) as caught:
            with open_bounded_image(b"not-an-image"):
                pass
        self.assertIsInstance(caught.exception, OSError)

    def test_normal_small_images_still_work(self):
        raw = _png_bytes()
        encoded = qzone_media.shrink(raw)
        self.assertIsNotNone(encoded)
        with Image.open(BytesIO(base64.b64decode(encoded))) as decoded:
            self.assertEqual(decoded.size, (32, 32))

        downscaled, mime = media_budget.downscale_image_bytes(raw, 16)
        self.assertEqual(mime, "image/jpeg")
        self.assertIsNot(downscaled, raw)
        with Image.open(BytesIO(downscaled)) as decoded:
            self.assertEqual(decoded.size, (16, 16))


if __name__ == "__main__":
    unittest.main()
