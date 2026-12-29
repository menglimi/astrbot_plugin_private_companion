"""Regression tests for proactive oversized image recovery from native receipts."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import io
import os
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zlib

from PIL import Image

from astrbot_host.native_extensions import NativeExtensionRegistry
from companion_v2.conversation.external_tools import ExternalToolResponse
from companion_v2.conversation.media.models import MAX_IMAGE_BYTES, MAX_IMAGE_PIXELS, fit_static_image_bytes
from companion_v2.execution.models import ProviderBinding, ScopeRef, TaskContext, TaskError, TaskSpec, digest
from companion_v2.foundation.refs import AudienceRef, ScopeKind, SourceRef, SubjectKind, SubjectRef, VersionRef
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding
from companion_v2.proactive.generated_images import ProactiveImages
from companion_v2.sources.models import SourceRecord
from companion_v2.storage.runtime import StorageRuntime


NOW = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)
EXPIRES = NOW + timedelta(minutes=10)


def _png_bytes(width: int, height: int, *, noisy: bool = False) -> bytes:
    img = Image.new("RGB", (width, height), (120, 160, 200))
    if noisy:
        img = Image.frombytes("RGB", (width, height), os.urandom(width * height * 3))
    buf = io.BytesIO()
    img.save(buf, format="PNG", compress_level=0)
    return buf.getvalue()


def _jpeg_bytes(width: int, height: int) -> bytes:
    img = Image.new("RGB", (width, height), (100, 140, 180))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=75)
    return buf.getvalue()


def _fake_png_header(width: int, height: int) -> bytes:
    """Build a minimal valid PNG header with arbitrary dimensions (O(1) bytes)."""
    ihdr_data = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    ihdr = struct.pack(">I", len(ihdr_data)) + b"IHDR" + ihdr_data + struct.pack(">I", zlib.crc32(b"IHDR" + ihdr_data) & 0xFFFFFFFF)
    idat_payload = zlib.compress(b"\x00\x00\x00\x00")
    idat = struct.pack(">I", len(idat_payload)) + b"IDAT" + idat_payload + struct.pack(">I", zlib.crc32(b"IDAT" + idat_payload) & 0xFFFFFFFF)
    iend = struct.pack(">I", 0) + b"IEND" + struct.pack(">I", zlib.crc32(b"IEND") & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + ihdr + idat + iend


def _animated_gif_bytes() -> bytes:
    f1 = Image.new("RGB", (32, 32), (255, 0, 0))
    f2 = Image.new("RGB", (32, 32), (0, 0, 255))
    buf = io.BytesIO()
    f1.save(buf, format="GIF", save_all=True, append_images=[f2], duration=100, loop=0)
    return buf.getvalue()


def _animated_webp_bytes() -> bytes:
    f1 = Image.new("RGB", (32, 32), (255, 0, 0))
    f2 = Image.new("RGB", (32, 32), (0, 255, 0))
    buf = io.BytesIO()
    f1.save(buf, format="WEBP", save_all=True, append_images=[f2], duration=100, loop=0)
    return buf.getvalue()


def _context() -> TaskContext:
    scope = ScopeRef("inst-1", "qq", ScopeKind.PRIVATE, "u-1", "bot-1", "100", "conv-1", "sess-1")
    subject = SubjectRef("inst-1", SubjectKind.HUMAN, "u-1")
    principal = AuthenticatedHostPrincipal("inst-1", "host-1", "qq", "u-1", "bot-1", "100")
    actor = ResolvedIdentity(principal, subject, "b-1", 1, 1)
    binding = RoleBinding(scope, SubjectRef("inst-1", SubjectKind.BOT, "role-1"), 1)
    return TaskContext(actor, binding, AudienceRef(scope, (subject,)))


def _binding() -> ProviderBinding:
    return ProviderBinding("image.native", "image.generate", "1", "provider-1")


def _source_record(ctx: TaskContext) -> SourceRecord:
    ref = SourceRef("src-1", "image.native", ctx.scope, VersionRef("v1", 1), NOW, EXPIRES)
    return SourceRecord(ref, ctx.audience, digest("ok"), "{}")


def _run_for(spec: TaskSpec, _runtime: StorageRuntime):
    return SimpleNamespace(
        task=SimpleNamespace(task_id=spec.task_id, spec=spec),
        supervisor=SimpleNamespace(now=lambda: NOW),
        validate=lambda: None,
        begin_effect=lambda: None,
    )


class _StubQuota:
    def __init__(self):
        self.released = []

    def admit_proactive_message(self, *_a, **_kw):
        return None

    def reserve_proactive_message(self, *_a, **_kw):
        return "slot-1"

    def release_proactive_message(self, slot):
        self.released.append(slot)


class _StubPort:
    def __init__(self, result_factory):
        self._result_factory = result_factory
        self.application = None

    def role_image_route(self, _context):
        return True

    async def generate_role_image(self, run, _prompt, _identity, **kwargs):
        return self._result_factory(run, kwargs)


class ProactiveImageReceiptTests(unittest.IsolatedAsyncioTestCase):
    def _make_images(self, runtime, port, reader):
        images = ProactiveImages(runtime)
        images.port = port
        images.quota = _StubQuota()
        images.read_proactive_image = reader
        return images

    async def test_recovers_over_5mib_image_at_native_resolution_without_crushing_to_1280(self):
        raw = _png_bytes(1400, 1400, noisy=True)
        self.assertGreater(len(raw), MAX_IMAGE_BYTES)
        meta = {
            "operation_id": "op-5mib",
            "frame_count": 1,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "media_type": "image/png",
            "width": 1400,
            "height": 1400,
        }
        with TemporaryDirectory(prefix="v2-proactive-5mib-") as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp) / "v2", installation_id="inst-1")
            try:
                ctx = _context()
                spec = TaskSpec("task-5mib", ctx, "proactive.compose", "req-5mib", "task-5mib", NOW, EXPIRES)
                source_ref = _source_record(ctx)
                result = ExternalToolResponse(
                    "contact-5mib", ctx.key, "arg-h", _binding(), "succeeded", "committed",
                    source=source_ref, error_code="host_image_limit", operation_id="op-5mib", receipt_ref="rcpt-1",
                )
                images = self._make_images(
                    runtime,
                    _StubPort(lambda *_a: result),
                    lambda _spec, _op, _rcpt, contact_id=None: (meta, raw),
                )
                status, payload = await images.generate(
                    _run_for(spec, runtime), "contact-5mib", "sunny afternoon window", "req-5mib", diagnostic=True,
                )
                self.assertEqual(status, {"state": "passed"})
                desc = payload["manifest"]["descriptor"]
                self.assertEqual((desc["width"], desc["height"]), (1400, 1400))
                self.assertLessEqual(desc["byte_count"], MAX_IMAGE_BYTES)
            finally:
                runtime.close()

    async def test_recovers_pixel_and_edge_limit_images_under_5mib(self):
        for dims in ((4500, 4500), (8400, 1200)):
            with self.subTest(dims=dims):
                raw = _jpeg_bytes(*dims)
                self.assertLessEqual(len(raw), MAX_IMAGE_BYTES)
                meta = {
                    "operation_id": "op-dim",
                    "frame_count": 1,
                    "sha256": hashlib.sha256(raw).hexdigest(),
                    "media_type": "image/jpeg",
                    "width": dims[0],
                    "height": dims[1],
                }
                with TemporaryDirectory(prefix="v2-proactive-dim-") as tmp:
                    runtime = StorageRuntime.open(data_root=Path(tmp) / "v2", installation_id="inst-1")
                    try:
                        ctx = _context()
                        spec = TaskSpec("task-dim", ctx, "proactive.compose", "req-dim", "task-dim", NOW, EXPIRES)
                        source_ref = _source_record(ctx)
                        result = ExternalToolResponse(
                            "contact-dim", ctx.key, "arg-h", _binding(), "succeeded", "committed",
                            source=source_ref, error_code="host_image_limit", operation_id="op-dim", receipt_ref="rcpt-dim",
                        )
                        images = self._make_images(
                            runtime,
                            _StubPort(lambda *_a: result),
                            lambda _spec, _op, _rcpt, contact_id=None: (meta, raw),
                        )
                        status, payload = await images.generate(
                            _run_for(spec, runtime), "contact-dim", "mountain view", "req-dim", diagnostic=True,
                        )
                        self.assertEqual(status, {"state": "passed"})
                        desc = payload["manifest"]["descriptor"]
                        self.assertLessEqual(max(desc["width"], desc["height"]), 8192)
                        self.assertLessEqual(desc["width"] * desc["height"], MAX_IMAGE_PIXELS)
                    finally:
                        runtime.close()

    async def test_judge_kind_recovery_uses_idempotency_key_and_handles_missing_source_or_tamper(self):
        raw = _jpeg_bytes(4200, 4200)
        with TemporaryDirectory(prefix="v2-proactive-judge-") as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp) / "v2", installation_id="inst-1")
            try:
                ctx = _context()
                contact_id = "contact-judge-1"
                judge_spec = TaskSpec("judge-task-1", ctx, "proactive.judge", "judge-req-hash",
                                      contact_id, NOW, EXPIRES)
                seen_bindings = []

                class _FakeNativePort:
                    def read_background_original(self, context_doc, *, load_content=True, **binding):
                        seen_bindings.append(binding)
                        return (
                            {
                                "operation_id": "op-judge",
                                "frame_count": 1,
                                "sha256": hashlib.sha256(raw).hexdigest(),
                                "media_type": "image/jpeg",
                                "width": 4200,
                                "height": 4200,
                            },
                            raw,
                        )

                registry = NativeExtensionRegistry(SimpleNamespace(get_all_stars=lambda: ()))
                decl = SimpleNamespace(descriptor=SimpleNamespace(tool=SimpleNamespace(action="image.generate")))
                registry._entries["native.image"] = (decl, SimpleNamespace(port=_FakeNativePort()))
                app = SimpleNamespace(runtime=runtime, proactive=SimpleNamespace(images=ProactiveImages(runtime)))
                registry.attach(app)

                self.assertEqual(app.proactive.images.read_proactive_image, registry.read_proactive_image)
                fetched_meta, fetched_raw = app.proactive.images.read_proactive_image(
                    judge_spec, "op-judge", "rcpt-judge", contact_id=contact_id,
                )
                self.assertEqual(fetched_meta["operation_id"], "op-judge")
                self.assertEqual(fetched_raw, raw)
                self.assertEqual(seen_bindings[0]["invocation_id"], contact_id)
                self.assertEqual(seen_bindings[0]["call_id"], "proactive-image")

                no_source = SimpleNamespace(
                    state="succeeded", effect="committed", images=(), source=None,
                    error_code="host_image_limit", operation_id="op-ns", receipt_ref="rcpt-ns",
                )
                images_ns = self._make_images(
                    runtime,
                    _StubPort(lambda *_a: no_source),
                    lambda _spec, _op, _rcpt, contact_id=None: (
                        {"operation_id": "op-ns", "frame_count": 1, "sha256": hashlib.sha256(raw).hexdigest(),
                         "media_type": "image/jpeg", "width": 4200, "height": 4200},
                        raw,
                    ),
                )
                status_ns, payload_ns = await images_ns.generate(
                    _run_for(judge_spec, runtime), contact_id, "park bench", "judge-req-hash", diagnostic=True,
                )
                self.assertEqual(status_ns, {"state": "failed", "code": "proactive_image_generation_failed"})
                self.assertIsNone(payload_ns)

                for bad_meta in (
                    {"operation_id": "op-bad", "frame_count": 2, "sha256": hashlib.sha256(raw).hexdigest(),
                     "media_type": "image/jpeg", "width": 4200, "height": 4200},
                    {"operation_id": "op-bad", "frame_count": 1, "sha256": "0" * 64,
                     "media_type": "image/jpeg", "width": 4200, "height": 4200},
                ):
                    with self.subTest(bad_meta=bad_meta):
                        bad_res = ExternalToolResponse(
                            contact_id, ctx.key, "arg-h", _binding(), "succeeded", "committed",
                            source=_source_record(ctx),
                            error_code="host_image_limit", operation_id="op-bad", receipt_ref="rcpt-bad",
                        )
                        images_bad = self._make_images(
                            runtime,
                            _StubPort(lambda *_a: bad_res),
                            lambda _spec, _op, _rcpt, contact_id=None, m=bad_meta: (m, raw),
                        )
                        status_bad, _ = await images_bad.generate(
                            _run_for(judge_spec, runtime), contact_id, "park bench", "judge-req-hash", diagnostic=True,
                        )
                        self.assertEqual(status_bad, {"state": "failed", "code": "proactive_image_original_changed"})

                images_none = self._make_images(
                    runtime,
                    _StubPort(lambda *_a: ExternalToolResponse(
                        contact_id, ctx.key, "arg-h", _binding(), "succeeded", "committed",
                        source=_source_record(ctx),
                        error_code="host_image_limit", operation_id="op-none", receipt_ref="rcpt-none",
                    )),
                    None,
                )
                status_none, _ = await images_none.generate(
                    _run_for(judge_spec, runtime), contact_id, "park bench", "judge-req-hash", diagnostic=True,
                )
                self.assertEqual(status_none, {"state": "failed", "code": "host_image_limit"})
            finally:
                runtime.close()

    def test_fit_static_image_bytes_rejects_bomb_and_animated_before_load(self):
        bomb_edge = _fake_png_header(20000, 20000)
        bomb_pixels = _fake_png_header(7000, 7000)  # 49M px: > 40M cap, < Pillow 89.5M default
        anim_gif = _animated_gif_bytes()
        anim_webp = _animated_webp_bytes()

        load_calls = []
        orig_load = Image.Image.load

        def _spy_load(img_self):
            load_calls.append(img_self.size)
            return orig_load(img_self)

        with patch.object(Image, "MAX_IMAGE_PIXELS", None), patch.object(Image.Image, "load", _spy_load):
            for label, payload, mime, allowed in (
                ("bomb_edge", bomb_edge, "image/png", frozenset({"image/png", "image/jpeg", "image/webp"})),
                ("bomb_pixels", bomb_pixels, "image/png", frozenset({"image/png", "image/jpeg", "image/webp"})),
                ("anim_gif", anim_gif, "image/gif", frozenset({"image/png", "image/jpeg", "image/webp", "image/gif"})),
                ("anim_webp", anim_webp, "image/webp", frozenset({"image/png", "image/jpeg", "image/webp"})),
                ("corrupt", b"not-an-image", "image/png", frozenset({"image/png", "image/jpeg", "image/webp"})),
            ):
                with self.subTest(label=label):
                    with self.assertRaises(TaskError) as caught:
                        fit_static_image_bytes(
                            payload,
                            mime,
                            64,
                            64,
                            allowed_mimes=allowed,
                            error_code="test_static_invalid",
                        )
                    self.assertEqual(caught.exception.code, "test_static_invalid")
        self.assertEqual(load_calls, [])

    def test_fit_static_image_bytes_exif_transpose_and_alpha_compositing(self):
        # 1) EXIF Orientation=6 (90 deg CW): stored 120x60 -> upright 60x120
        raw_img = Image.new("RGB", (120, 60), (20, 40, 220))
        for x in range(60):
            for y in range(60):
                raw_img.putpixel((x, y), (220, 20, 20))
        exif = Image.Exif()
        exif[0x0112] = 6
        buf = io.BytesIO()
        raw_img.save(buf, format="JPEG", quality=95, exif=exif)
        fitted, mime, w, h, _digest = fit_static_image_bytes(
            buf.getvalue(), "image/jpeg", 120, 60, allowed_mimes=frozenset({"image/jpeg"}),
        )
        self.assertEqual((mime, w, h), ("image/jpeg", 60, 120))
        with Image.open(io.BytesIO(fitted)) as out_img:
            self.assertEqual(out_img.size, (60, 120))
            # Left half (red) rotated 90 deg CW becomes top half!
            top_px = out_img.getpixel((30, 15))
            bottom_px = out_img.getpixel((30, 105))
            self.assertGreater(top_px[0], 180)
            self.assertGreater(bottom_px[2], 180)

        # 2) RGBA & palette transparency -> JPEG composites onto opaque white (not black!)
        rgba = Image.new("RGBA", (80, 80), (0, 0, 0, 0))
        for x in range(40, 80):
            for y in range(80):
                rgba.putpixel((x, y), (0, 0, 240, 255))
        rgba_buf = io.BytesIO()
        rgba.save(rgba_buf, format="PNG")
        pal = rgba.convert("P", palette=Image.Palette.ADAPTIVE)
        pal_buf = io.BytesIO()
        pal.save(pal_buf, format="PNG", transparency=pal.getpixel((0, 0)))

        for label, payload in (("rgba", rgba_buf.getvalue()), ("palette", pal_buf.getvalue())):
            with self.subTest(label=label):
                out_bytes, out_mime, out_w, out_h, _h = fit_static_image_bytes(
                    payload, "image/png", 80, 80, allowed_mimes=frozenset({"image/jpeg"}),
                )
                self.assertEqual((out_mime, out_w, out_h), ("image/jpeg", 80, 80))
                with Image.open(io.BytesIO(out_bytes)) as jpeg_img:
                    bg_px = jpeg_img.getpixel((10, 40))
                    fg_px = jpeg_img.getpixel((60, 40))
                    self.assertTrue(all(ch >= 240 for ch in bg_px), f"expected white composite, got {bg_px}")
                    self.assertGreater(fg_px[2], 180)

    def test_fit_static_image_bytes_respects_allowed_mimes_and_small_max_edge(self):
        # 1) Downscaling with WebP/PNG only MUST NOT emit JPEG
        rgba_noisy = Image.frombytes("RGBA", (600, 600), os.urandom(600 * 600 * 4))
        buf = io.BytesIO()
        rgba_noisy.save(buf, format="PNG", compress_level=0)
        data, mime, w, h, _h = fit_static_image_bytes(
            buf.getvalue(),
            "image/png",
            600,
            600,
            max_bytes=40_000,
            max_edge=500,
            allowed_mimes=frozenset({"image/webp", "image/png"}),
        )
        self.assertIn(mime, {"image/webp", "image/png"})
        self.assertLessEqual(len(data), 40_000)
        self.assertLessEqual(max(w, h), 500)

        # 2) Downscaling with PNG-only MUST emit PNG even when max_edge < 960
        rgb_noisy = _png_bytes(400, 400, noisy=True)
        data_png, mime_png, w_png, h_png, _h = fit_static_image_bytes(
            rgb_noisy,
            "image/png",
            400,
            400,
            max_bytes=120_000,
            max_edge=300,
            allowed_mimes=frozenset({"image/png"}),
        )
        self.assertEqual(mime_png, "image/png")
        self.assertLessEqual(len(data_png), 120_000)
        self.assertLessEqual(max(w_png, h_png), 300)

        # 3) Downscaling with JPEG and max_edge < 960 generates descending steps below max_edge
        rgb_800 = _png_bytes(800, 800, noisy=True)
        data_jpg, mime_jpg, w_jpg, h_jpg, _h = fit_static_image_bytes(
            rgb_800,
            "image/png",
            800,
            800,
            max_bytes=25_000,
            max_edge=500,
            allowed_mimes=frozenset({"image/jpeg"}),
        )
        self.assertEqual(mime_jpg, "image/jpeg")
        self.assertLessEqual(len(data_jpg), 25_000)
        self.assertLessEqual(max(w_jpg, h_jpg), 500)

    async def test_judge_missing_idempotency_key_bool_frame_count_and_reader_signature(self):
        ctx = _context()
        registry = NativeExtensionRegistry(SimpleNamespace(get_all_stars=lambda: ()))
        empty_judge_spec = SimpleNamespace(
            task_id="judge-empty",
            context=ctx,
            kind="proactive.judge",
            request_ref="req-e",
            idempotency_key="",
        )
        with self.assertRaises(TaskError) as caught:
            registry.read_proactive_image(empty_judge_spec, "op-e", "rcpt-e")
        self.assertEqual(caught.exception.code, "proactive_image_invalid")

        raw = _jpeg_bytes(200, 200)
        with TemporaryDirectory(prefix="v2-proactive-receipt-edge-") as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp) / "v2", installation_id="inst-1")
            try:
                spec = TaskSpec("task-edge-1", ctx, "proactive.compose", "req-edge-1", "task-edge-1", NOW, EXPIRES)
                res = ExternalToolResponse(
                    "contact-edge-1", ctx.key, "arg-h", _binding(), "succeeded", "committed",
                    source=_source_record(ctx), error_code="host_image_limit", operation_id="op-edge-1", receipt_ref="rcpt-edge-1",
                )
                # Boolean True must NOT satisfy frame_count == 1
                images_bool = self._make_images(
                    runtime,
                    _StubPort(lambda *_a: res),
                    lambda _spec, _op, _rcpt, contact_id=None: (
                        {"operation_id": "op-edge-1", "frame_count": True, "sha256": hashlib.sha256(raw).hexdigest(),
                         "media_type": "image/jpeg", "width": 200, "height": 200},
                        raw,
                    ),
                )
                status_bool, _ = await images_bool.generate(
                    _run_for(spec, runtime), "contact-edge-1", "coffee cup", "req-edge-1", diagnostic=True,
                )
                self.assertEqual(status_bool, {"state": "failed", "code": "proactive_image_original_changed"})

                # Internal TypeError inside a contact_id-accepting reader must NOT trigger a second fallback call
                call_count = 0

                def _buggy_reader(_spec, _op, _rcpt, *, contact_id=None):
                    nonlocal call_count
                    call_count += 1
                    raise TypeError("internal reader bug")

                images_bug = self._make_images(runtime, _StubPort(lambda *_a: res), _buggy_reader)
                with self.assertRaises(TypeError):
                    images_bug._recover_original(spec, res, "contact-edge-1")
                self.assertEqual(call_count, 1)

                # Legacy 3-arg reader (without contact_id) still works cleanly
                legacy_calls = 0

                def _legacy_reader(_spec, _op, _rcpt):
                    nonlocal legacy_calls
                    legacy_calls += 1
                    return (
                        {"operation_id": "op-edge-1", "frame_count": 1, "sha256": hashlib.sha256(raw).hexdigest(),
                         "media_type": "image/jpeg", "width": 200, "height": 200},
                        raw,
                    )

                images_legacy = self._make_images(runtime, _StubPort(lambda *_a: res), _legacy_reader)
                captured = images_legacy._recover_original(spec, res, "contact-edge-1")
                self.assertIsNotNone(captured)
                self.assertEqual(legacy_calls, 1)
            finally:
                runtime.close()

    def test_fit_static_image_bytes_rejects_truncated_jpeg_on_fast_path(self):
        noisy = Image.frombytes("RGB", (200, 200), os.urandom(200 * 200 * 3))
        buf = io.BytesIO()
        noisy.save(buf, format="JPEG", quality=90)
        full_jpg = buf.getvalue()
        trunc_jpg = full_jpg[: len(full_jpg) // 2]

        # Sanity: intact in-budget JPEG passes fast-path unchanged
        ok_bytes, ok_mime, ok_w, ok_h, _h = fit_static_image_bytes(
            full_jpg,
            "image/jpeg",
            200,
            200,
            allowed_mimes=frozenset({"image/jpeg"}),
            error_code="test_static_invalid",
        )
        self.assertEqual((ok_bytes, ok_mime, ok_w, ok_h), (full_jpg, "image/jpeg", 200, 200))

        # Truncated JPEG must fail decoding even when header dimensions and size fit fast-path
        with self.assertRaises(TaskError) as caught:
            fit_static_image_bytes(
                trunc_jpg,
                "image/jpeg",
                200,
                200,
                allowed_mimes=frozenset({"image/jpeg"}),
                error_code="test_static_invalid",
            )
        self.assertEqual(caught.exception.code, "test_static_invalid")


if __name__ == "__main__":
    unittest.main()
