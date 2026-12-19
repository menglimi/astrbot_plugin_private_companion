"""Tests for Windows MAX_PATH long-path storage, zero-image-loss fallback, and download retry."""

from __future__ import annotations

import asyncio
from io import BytesIO
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import aiohttp
from PIL import Image

from astrbot_host.native_extensions.image_native.output_routing import OnlineImageBackend
from astrbot_host.native_extensions.image_native.owner import NativeImageOwner
from astrbot_host.native_extensions.image_native.store import ImageStore
from astrbot_host.native_extensions.image_native.types import (
    BackendResult,
    ImageInvocation,
    NativeImageError,
)
from companion_v2.storage.fs_paths import (
    atomic_write_bytes,
    fs_path,
    read_file_bytes,
    remove_file,
)
from companion_v2.storage.generated_album import materialize_album_image
from companion_v2.storage.image_payloads import load_image, store_image


def _make_png(color=(120, 180, 140)) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (8, 8), color=color).save(buf, format="PNG")
    return buf.getvalue()


class FsPathsTests(unittest.TestCase):
    def test_fs_path_applies_extended_prefix_on_windows_and_unc(self):
        long_drive = "C:\\" + ("nested_dir\\" * 24) + "a" * 64 + ".png"
        self.assertGreater(len(long_drive), 260)
        resolved = fs_path(long_drive, is_nt=True)
        self.assertTrue(resolved.startswith("\\\\?\\"))
        self.assertEqual(fs_path(resolved, is_nt=True), resolved)

        unc = "\\\\fileserver\\share\\" + ("folder\\" * 34) + "img.png"
        resolved_unc = fs_path(unc, is_nt=True)
        self.assertTrue(resolved_unc.startswith("\\\\?\\UNC\\fileserver\\share\\"))

        self.assertEqual(fs_path("/tmp/foo/bar.png", is_nt=False), "/tmp/foo/bar.png")

    def test_atomic_write_and_read_on_deep_path_over_260_chars(self):
        png = _make_png()
        with tempfile.TemporaryDirectory() as tmp:
            deep_dir = Path(tmp)
            for i in range(12):
                deep_dir = deep_dir / f"segment_{i:02d}_long_folder"
            target = deep_dir / ("a" * 64 + ".png")
            self.assertGreater(len(str(target)), 260)
            written = atomic_write_bytes(target, png, prefix=".t-", suffix=".tmp")
            self.assertTrue(written)
            self.assertEqual(read_file_bytes(target), png)
            # Second identical-size write skips atomically
            self.assertFalse(atomic_write_bytes(target, png, prefix=".t-", suffix=".tmp"))
            self.assertTrue(remove_file(target))
            self.assertFalse(remove_file(target))

    def test_atomic_write_retries_transient_winerror_32(self):
        png = _make_png((20, 30, 40))
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "retry.png"
            calls = {"n": 0}
            real_replace = __import__("os").replace

            def flaky_replace(src, dst):
                calls["n"] += 1
                if calls["n"] == 1:
                    err = OSError("sharing violation")
                    err.winerror = 32
                    raise err
                return real_replace(src, dst)

            with mock.patch("companion_v2.storage.fs_paths.os.replace", side_effect=flaky_replace):
                atomic_write_bytes(target, png, retry_delays=(0.0, 0.0))
            self.assertEqual(calls["n"], 2)
            self.assertEqual(read_file_bytes(target), png)


class ZeroImageLossStoreAndOwnerTests(unittest.IsolatedAsyncioTestCase):
    def test_sweep_between_offload_and_publish_falls_back_to_verified_bytes(self):
        png = _make_png((50, 100, 200))
        with tempfile.TemporaryDirectory() as tmp:
            store = ImageStore(Path(tmp), "gen-1", identity_key="id-1")
            op, _ = store.begin({"scope_key": "s", "request_id": "r", "invocation_id": "i",
                                 "origin_key": "o", "operation": "generate"})
            store.state("s", op["id"], "dispatching")
            offload = store._store_media_bytes
            def swept(*args, **kwargs):
                marker = offload(*args, **kwargs)
                store.gc_unreferenced_media(min_age_seconds=0)
                return marker
            with mock.patch.object(store, "_store_media_bytes", side_effect=swept):
                result = store.complete("s", op["id"], (png,), {})
            self.assertEqual(store.artifact("s", result["receipt"]["artifacts"][0]["artifact_id"])[1], png)

    def test_store_complete_falls_back_to_inline_blob_on_disk_oserror(self):
        png = _make_png((200, 100, 50))
        with tempfile.TemporaryDirectory() as tmp:
            store = ImageStore(Path(tmp), "gen-1", identity_key="id-1")
            req = {
                "scope_key": "scope-1",
                "request_id": "req-1",
                "invocation_id": "inv-1",
                "origin_key": "orig-1",
                "operation": "generate",
            }
            op, fresh = store.begin(req)
            self.assertTrue(fresh)
            store.state("scope-1", op["id"], "dispatching")

            err = FileNotFoundError(2, "path not found")
            err.winerror = 3
            with mock.patch.object(store, "_store_media_bytes", side_effect=err):
                completed = store.complete("scope-1", op["id"], (png,), {"backend": "test"})

            self.assertEqual(completed["state"], "succeeded")
            artifact_id = completed["receipt"]["artifacts"][0]["artifact_id"]
            meta, loaded = store.artifact("scope-1", artifact_id, load_content=True)
            self.assertEqual(loaded, png)
            self.assertEqual(meta["artifact_id"], artifact_id)

    async def test_owner_classifies_persist_failure_with_diagnostics(self):
        png = _make_png((10, 20, 30))

        class FakeBackend:
            async def execute(self, invocation, references, dispatch):
                await dispatch()
                return BackendResult((png,), receipt={"backend": "fake"})

        with tempfile.TemporaryDirectory() as tmp:
            owner = NativeImageOwner(Path(tmp), FakeBackend(), generation="gen-1", identity_key="id-1")
            inv = ImageInvocation(
                operation="generate",
                scope_key="scope-1",
                origin_key="orig-1",
                request_id="req-persist-err",
                invocation_id="inv-persist-err",
                prompt="test prompt",
                negative_prompt="",
                envelope={},
            )
            disk_err = OSError(28, "No space left on device")
            with mock.patch.object(owner.store, "complete", side_effect=disk_err):
                op = await owner.execute(inv, before_dispatch=lambda: True)
            self.assertEqual(op["state"], "unknown")
            self.assertEqual(op["error"], "local_artifact_persist_failed")
            diags = op["receipt"].get("diagnostics") or []
            self.assertEqual(len(diags), 1)
            self.assertEqual(diags[0]["stage"], "persist")
            self.assertEqual(diags[0]["error_type"], "OSError")
            self.assertEqual(diags[0]["errno"], 28)

    def test_image_payloads_and_album_work_on_deep_paths(self):
        png = _make_png((90, 90, 200))
        with tempfile.TemporaryDirectory() as tmp:
            deep_root = Path(tmp)
            for i in range(10):
                deep_root = deep_root / f"deep_data_dir_{i:02d}"
            marker = store_image(deep_root, png, mime_type="image/png")
            self.assertEqual(load_image(deep_root, marker), png)

            album_dir = deep_root / "media" / "generated-album" / "role-x"
            album_dir.mkdir(parents=True, exist_ok=True)
            self.assertTrue(materialize_album_image(album_dir, filename="20261201-010203-gen-abcdef123456.png", content=png))
            self.assertFalse(materialize_album_image(album_dir, filename="20261201-010203-gen-abcdef123456.png", content=png))


class _FakeResp:
    def __init__(self, status: int, body: bytes = b"", headers=None):
        self.status = status
        self._body = body
        self.headers = headers or {}
        self.content = self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def iter_chunked(self, _n):
        if self._body:
            yield self._body


class _FakeSession:
    def __init__(self, steps):
        self.steps = list(steps)
        self.urls = []

    def get(self, url, **_kwargs):
        self.urls.append(url)
        nxt = self.steps.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt


class RemoteDownloadRetryTests(unittest.IsolatedAsyncioTestCase):
    def _backend(self):
        backend = OnlineImageBackend({"id": "ep-1", "platform": "openai", "model": "gpt-image-1", "api_base": "https://api.example.com"})
        backend._DOWNLOAD_RETRY_DELAYS = (0.0, 0.0)
        return backend

    async def test_download_retries_transient_503_and_follows_https_redirect(self):
        png = _make_png((50, 220, 90))
        backend = self._backend()
        session = _FakeSession([
            _FakeResp(503),
            _FakeResp(302, headers={"Location": "https://cdn2.example.com/img.png"}),
            _FakeResp(200, body=png),
        ])
        data = await backend._download_remote_image(session, "https://cdn1.example.com/a.png", lambda: True)
        self.assertEqual(data, png)
        self.assertEqual(
            session.urls,
            [
                "https://cdn1.example.com/a.png",
                "https://cdn1.example.com/a.png",
                "https://cdn2.example.com/img.png",
            ],
        )

    async def test_download_retries_client_error(self):
        png = _make_png((15, 25, 35))
        backend = self._backend()
        session = _FakeSession([
            aiohttp.ClientConnectionError("reset"),
            _FakeResp(200, body=png),
        ])
        data = await backend._download_remote_image(session, "https://cdn.example.com/x.png", lambda: True)
        self.assertEqual(data, png)
        self.assertEqual(len(session.urls), 2)

    async def test_download_blocks_ssrf_and_http_downgrade_redirect(self):
        backend = self._backend()
        for bad_loc in ("http://cdn.example.com/downgrade.png", "https://127.0.0.1/secret.png", "https://10.0.0.1/int.png"):
            session = _FakeSession([_FakeResp(302, headers={"Location": bad_loc})])
            with self.assertRaises(NativeImageError) as ctx:
                await backend._download_remote_image(session, "https://cdn.example.com/start.png", lambda: True)
            self.assertEqual(ctx.exception.code, "backend_image_url_invalid")


if __name__ == "__main__":
    unittest.main()
