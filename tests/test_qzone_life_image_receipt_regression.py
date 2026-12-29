"""Regression tests for QZone life image recovery from oversized native receipts."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import io
import os
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace
import unittest
import zlib

from PIL import Image

from astrbot_host.native_extensions.image_native.types import NativeImageError
from companion_v2.conversation.external_tools import ExternalToolResponse
from companion_v2.execution.models import ProviderBinding, ScopeRef, TaskContext, TaskError, TaskSpec, digest
from companion_v2.foundation.refs import AudienceRef, ScopeKind, SourceRef, SubjectKind, SubjectRef, VersionRef
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding
from companion_v2.qzone.images import MAX_IMAGE_BYTES
from companion_v2.qzone.life_images import KIND, QzoneLifeImageGenerator
from companion_v2.sources.models import SourceRecord
from companion_v2.storage.runtime import StorageRuntime


NOW = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)
EXPIRES = NOW + timedelta(minutes=10)


def _png_bytes(width: int, height: int, *, noisy: bool = False) -> bytes:
    img = Image.new("RGB", (width, height), (90, 120, 150))
    if noisy:
        img = Image.frombytes("RGB", (width, height), os.urandom(width * height * 3))
    buf = io.BytesIO()
    img.save(buf, format="PNG", compress_level=0)
    return buf.getvalue()


def _animated_gif_bytes() -> bytes:
    f1 = Image.new("RGB", (32, 32), (255, 0, 0))
    f2 = Image.new("RGB", (32, 32), (0, 255, 0))
    buf = io.BytesIO()
    f1.save(buf, format="GIF", save_all=True, append_images=[f2], duration=100, loop=0)
    return buf.getvalue()


def _fake_png_header(width: int, height: int) -> bytes:
    ihdr_data = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    ihdr = struct.pack(">I", len(ihdr_data)) + b"IHDR" + ihdr_data + struct.pack(">I", zlib.crc32(b"IHDR" + ihdr_data) & 0xFFFFFFFF)
    idat_payload = zlib.compress(b"\x00\x00\x00\x00")
    idat = struct.pack(">I", len(idat_payload)) + b"IDAT" + idat_payload + struct.pack(">I", zlib.crc32(b"IDAT" + idat_payload) & 0xFFFFFFFF)
    iend = struct.pack(">I", 0) + b"IEND" + struct.pack(">I", zlib.crc32(b"IEND") & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + ihdr + idat + iend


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
    ref = SourceRef("src-qzone", "image.native", ctx.scope, VersionRef("v1", 1), NOW, EXPIRES)
    return SourceRecord(ref, ctx.audience, digest("ok"), "{}")


def _run_for(spec: TaskSpec):
    return SimpleNamespace(
        task=SimpleNamespace(task_id=spec.task_id, spec=spec),
        validate=lambda: None,
        record_operation=lambda _op_id: None,
    )


class QzoneLifeImageReceiptTests(unittest.IsolatedAsyncioTestCase):
    async def test_recovers_over_5mib_and_over_12mib_originals_within_qzone_limit(self):
        for dims, noisy in (((2400, 1200), True), ((2200, 2000), True)):
            raw = _png_bytes(*dims, noisy=noisy)
            if dims == (2200, 2000):
                self.assertGreater(len(raw), MAX_IMAGE_BYTES)
            else:
                self.assertGreater(len(raw), 5 * 1024 * 1024)
            with self.subTest(dims=dims, size=len(raw)), TemporaryDirectory(prefix="v2-qzone-life-") as tmp:
                runtime = StorageRuntime.open(data_root=Path(tmp) / "v2", installation_id="inst-1")
                try:
                    ctx = _context()
                    spec = TaskSpec("qzone-task-1", ctx, KIND, "qzone-life-img-1", "qzone-task-1", NOW, EXPIRES)
                    gen = QzoneLifeImageGenerator(runtime)
                    gen.app = SimpleNamespace(now=lambda: NOW)
                    gen._pending[spec.task_id] = ("evening street lights", None, False, "")

                    class _Port:
                        async def generate_role_image(self, *_a, **_kw):
                            return ExternalToolResponse(
                                "qzone-life-img-1", ctx.key, "arg-h", _binding(), "succeeded", "committed",
                                source=_source_record(ctx), error_code="host_image_limit",
                                operation_id="op-qzone", receipt_ref="rcpt-qzone",
                            )

                        def read_qzone_life_image(self, *_a, **_kw):
                            return (
                                {
                                    "operation_id": "op-qzone",
                                    "frame_count": 1,
                                    "sha256": hashlib.sha256(raw).hexdigest(),
                                    "media_type": "image/png",
                                    "width": dims[0],
                                    "height": dims[1],
                                },
                                raw,
                            )

                    gen.port = _Port()
                    res = await gen._generate(_run_for(spec))
                    self.assertEqual(res.status, "succeeded")
                    self.assertEqual(res.effect, "committed")
                    self.assertEqual(res.receipt_ref, "rcpt-qzone")
                    self.assertLessEqual(len(gen._results[spec.task_id].content), MAX_IMAGE_BYTES)
                finally:
                    runtime.close()

    async def test_missing_reader_or_native_error_returns_uncertain_preserving_receipt_ref(self):
        with TemporaryDirectory(prefix="v2-qzone-err-") as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp) / "v2", installation_id="inst-1")
            try:
                ctx = _context()
                spec = TaskSpec("qzone-task-2", ctx, KIND, "qzone-life-img-2", "qzone-task-2", NOW, EXPIRES)

                class _PortNoReader:
                    async def generate_role_image(self, *_a, **_kw):
                        return ExternalToolResponse(
                            "qzone-life-img-2", ctx.key, "arg-h", _binding(), "succeeded", "committed",
                            source=_source_record(ctx), error_code="host_image_limit",
                            operation_id="op-nr", receipt_ref="rcpt-nr",
                        )

                gen = QzoneLifeImageGenerator(runtime)
                gen.app = SimpleNamespace(now=lambda: NOW)
                gen._pending[spec.task_id] = ("evening street lights", None, False, "")
                gen.port = _PortNoReader()
                res_nr = await gen._generate(_run_for(spec))
                self.assertEqual(res_nr.status, "uncertain")
                self.assertEqual(res_nr.receipt_ref, "rcpt-nr")

                class _PortNativeError:
                    async def generate_role_image(self, *_a, **_kw):
                        return ExternalToolResponse(
                            "qzone-life-img-2", ctx.key, "arg-h", _binding(), "succeeded", "committed",
                            source=_source_record(ctx), error_code="host_image_limit",
                            operation_id="op-ne", receipt_ref="rcpt-ne",
                        )

                    def read_qzone_life_image(self, *_a, **_kw):
                        raise NativeImageError("artifact missing")

                gen.port = _PortNativeError()
                res_ne = await gen._generate(_run_for(spec))
                self.assertEqual(res_ne.status, "uncertain")
                self.assertEqual(res_ne.receipt_ref, "rcpt-ne")
            finally:
                runtime.close()

    async def test_animated_or_tampered_receipt_raises_qzone_image_invalid(self):
        raw = _png_bytes(64, 64)
        with TemporaryDirectory(prefix="v2-qzone-tamper-") as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp) / "v2", installation_id="inst-1")
            try:
                ctx = _context()
                spec = TaskSpec("qzone-task-3", ctx, KIND, "qzone-life-img-3", "qzone-task-3", NOW, EXPIRES)
                for bad_meta in (
                    {"operation_id": "op-t", "frame_count": 2, "sha256": hashlib.sha256(raw).hexdigest(),
                     "media_type": "image/png", "width": 64, "height": 64},
                    {"operation_id": "op-t", "frame_count": 1, "sha256": "0" * 64,
                     "media_type": "image/png", "width": 64, "height": 64},
                    {"operation_id": "op-t", "frame_count": 1, "sha256": hashlib.sha256(raw).hexdigest()},
                    {"operation_id": "op-t", "frame_count": True, "sha256": hashlib.sha256(raw).hexdigest(),
                     "media_type": "image/png", "width": 64, "height": 64},
                ):
                    with self.subTest(bad_meta=bad_meta):
                        gen = QzoneLifeImageGenerator(runtime)
                        gen.app = SimpleNamespace(now=lambda: NOW)
                        gen._pending[spec.task_id] = ("sunset", None, False, "")

                        class _PortBad:
                            async def generate_role_image(self, *_a, **_kw):
                                return ExternalToolResponse(
                                    "qzone-life-img-3", ctx.key, "arg-h", _binding(), "succeeded", "committed",
                                    source=_source_record(ctx), error_code="host_image_limit",
                                    operation_id="op-t", receipt_ref="rcpt-t",
                                )

                            def read_qzone_life_image(self, *_a, **_kw):
                                return (bad_meta, raw)

                        gen.port = _PortBad()
                        with self.assertRaises(TaskError) as caught:
                            await gen._generate(_run_for(spec))
                        self.assertEqual(caught.exception.code, "qzone_image_invalid")
            finally:
                runtime.close()

    async def test_recovery_runs_off_event_loop_and_rejects_spoofed_animated_corrupt_or_bomb_bytes(self):
        loop_tid = threading.get_ident()
        raw_ok = _png_bytes(128, 128)
        worker_tids: list[int] = []
        with TemporaryDirectory(prefix="v2-qzone-thread-check-") as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp) / "v2", installation_id="inst-1")
            try:
                ctx = _context()
                spec = TaskSpec("qzone-task-4", ctx, KIND, "qzone-life-img-4", "qzone-task-4", NOW, EXPIRES)
                gen = QzoneLifeImageGenerator(runtime)
                gen.app = SimpleNamespace(now=lambda: NOW)
                gen._pending[spec.task_id] = ("sunny balcony", None, False, "")

                class _PortThreadCheck:
                    async def generate_role_image(self, *_a, **_kw):
                        return ExternalToolResponse(
                            "qzone-life-img-4", ctx.key, "arg-h", _binding(), "succeeded", "committed",
                            source=_source_record(ctx), error_code="host_image_limit",
                            operation_id="op-thr", receipt_ref="rcpt-thr",
                        )

                    def read_qzone_life_image(self, *_a, **_kw):
                        worker_tids.append(threading.get_ident())
                        return (
                            {
                                "operation_id": "op-thr",
                                "frame_count": 1,
                                "sha256": hashlib.sha256(raw_ok).hexdigest(),
                                "media_type": "image/png",
                                "width": 128,
                                "height": 128,
                            },
                            raw_ok,
                        )

                gen.port = _PortThreadCheck()
                res = await gen._generate(_run_for(spec))
                self.assertEqual(res.status, "succeeded")
                self.assertEqual(len(worker_tids), 1)
                self.assertNotEqual(worker_tids[0], loop_tid)

                for label, bad_bytes, media_type in (
                    ("animated_gif", _animated_gif_bytes(), "image/gif"),
                    ("corrupt", b"not-a-valid-image-payload", "image/png"),
                    ("bomb", _fake_png_header(20000, 20000), "image/png"),
                ):
                    with self.subTest(label=label):
                        gen_bad = QzoneLifeImageGenerator(runtime)
                        gen_bad.app = SimpleNamespace(now=lambda: NOW)
                        gen_bad._pending[spec.task_id] = ("sunset", None, False, "")

                        class _PortSpoofed:
                            async def generate_role_image(self, *_a, **_kw):
                                return ExternalToolResponse(
                                    "qzone-life-img-4", ctx.key, "arg-h", _binding(), "succeeded", "committed",
                                    source=_source_record(ctx), error_code="host_image_limit",
                                    operation_id="op-spoof", receipt_ref="rcpt-spoof",
                                )

                            def read_qzone_life_image(self, *_a, **_kw):
                                return (
                                    {
                                        "operation_id": "op-spoof",
                                        "frame_count": 1,
                                        "sha256": hashlib.sha256(bad_bytes).hexdigest(),
                                        "media_type": media_type,
                                        "width": 32,
                                        "height": 32,
                                    },
                                    bad_bytes,
                                )

                        gen_bad.port = _PortSpoofed()
                        with self.assertRaises(TaskError) as caught:
                            await gen_bad._generate(_run_for(spec))
                        self.assertEqual(caught.exception.code, "qzone_image_invalid")

                # TaskError raised directly by read_qzone_life_image must propagate (never downgraded to uncertain)
                gen_err = QzoneLifeImageGenerator(runtime)
                gen_err.app = SimpleNamespace(now=lambda: NOW)
                gen_err._pending[spec.task_id] = ("sunset", None, False, "")

                class _PortTaskError:
                    async def generate_role_image(self, *_a, **_kw):
                        return ExternalToolResponse(
                            "qzone-life-img-4", ctx.key, "arg-h", _binding(), "succeeded", "committed",
                            source=_source_record(ctx), error_code="host_image_limit",
                            operation_id="op-err", receipt_ref="rcpt-err",
                        )

                    def read_qzone_life_image(self, *_a, **_kw):
                        raise TaskError("qzone_image_invalid", "receipt mismatch in port")

                gen_err.port = _PortTaskError()
                with self.assertRaises(TaskError) as caught_err:
                    await gen_err._generate(_run_for(spec))
                self.assertEqual(caught_err.exception.code, "qzone_image_invalid")
            finally:
                runtime.close()


if __name__ == "__main__":
    unittest.main()
