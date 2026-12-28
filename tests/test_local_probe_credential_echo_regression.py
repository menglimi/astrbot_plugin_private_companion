"""Regression: local backend probes must never echo rejected URLs with credentials.

Before the fix, ``probe_comfyui`` / ``probe_sd_webui`` mirrored the raw input
string back in the ``base_url`` field inside the ``except ValueError`` branch of
``validate_local_base_url``. A request such as
``http://alice:supersecretpass@127.0.0.1:8188`` was rejected, yet the rejected
URL (including username and password) was echoed verbatim into the
``POST /image/local/probe`` response.

Rejected URLs fail before any network call. The valid-URL case is exercised by
patching ``_fetch_json_bounded`` so no socket is ever opened; it asserts the
transport-error branch still echoes the *normalized* URL only.
"""

from __future__ import annotations

import json
import unittest
from unittest.mock import AsyncMock, patch

from astrbot_host.native_extensions.image_native import local_probe
from astrbot_host.native_extensions.image_native.local_probe import (
    probe_comfyui,
    probe_sd_webui,
    validate_local_base_url,
)

_SECRET = "supersecretpass"
_USER_PREFIX = "alice:"


def _assert_no_credentials(test: unittest.TestCase, result: dict) -> None:
    blob = json.dumps(result, ensure_ascii=False)
    test.assertFalse(result["ok"], result)
    test.assertIsInstance(result.get("base_url"), str)
    test.assertNotIn(_SECRET, blob)
    test.assertNotIn(_USER_PREFIX, blob)
    test.assertNotIn("alice", blob)


class LocalProbeCredentialEchoRegressionTests(unittest.IsolatedAsyncioTestCase):
    async def test_rejected_credential_url_is_never_echoed_by_probes(self):
        url = "http://alice:supersecretpass@127.0.0.1:8188"
        # Sanity: the validator still rejects credentials (semantics unchanged).
        with self.assertRaises(ValueError):
            validate_local_base_url(url)

        for prober, backend in ((probe_comfyui, "comfyui"), (probe_sd_webui, "sd_webui")):
            with self.subTest(backend=backend):
                result = await prober(url)
                _assert_no_credentials(self, result)
                self.assertEqual(result["backend"], backend)
                self.assertEqual(result["base_url"], "")
                self.assertIn("账号密码", result["error"])
                self.assertTrue(result["advice"])

                # Leading/trailing whitespace or trailing slash must not leak either.
                padded = f"  {url}/  "
                padded_result = await prober(padded)
                _assert_no_credentials(self, padded_result)
                self.assertEqual(padded_result["base_url"], "")

                # Password-only userinfo (``https://:pass@host``) must not leak.
                password_only = "https://:supersecretpass@127.0.0.1:7860"
                password_only_result = await prober(password_only)
                _assert_no_credentials(self, password_only_result)

                # Percent-encoded credentials must not leak in decoded or raw form.
                encoded = "http://alice%3Ainner%40probe:supersecretpass@127.0.0.1:7860"
                encoded_result = await prober(encoded)
                self.assertFalse(encoded_result["ok"])
                self.assertEqual(encoded_result["base_url"], "")
                self.assertNotIn("inner%40probe", json.dumps(encoded_result, ensure_ascii=False))
                self.assertNotIn("inner@probe", json.dumps(encoded_result, ensure_ascii=False))

    async def test_rejected_query_and_fragment_are_not_echoed(self):
        for prober in (probe_comfyui, probe_sd_webui):
            with self.subTest(prober=prober.__name__):
                query = await prober("http://127.0.0.1:8188?token=querysecret123")
                self.assertFalse(query["ok"])
                self.assertNotIn("querysecret123", json.dumps(query, ensure_ascii=False))
                self.assertEqual(query["base_url"], "")
                self.assertIn("查询参数", query["error"])

                fragment = await prober("http://127.0.0.1:7860#fragsecret456")
                self.assertFalse(fragment["ok"])
                self.assertNotIn("fragsecret456", json.dumps(fragment, ensure_ascii=False))
                self.assertEqual(fragment["base_url"], "")

    async def test_empty_and_malformed_urls_still_return_empty_base_url(self):
        for prober in (probe_comfyui, probe_sd_webui):
            with self.subTest(prober=prober.__name__):
                for raw in ("", "   ", "ftp://127.0.0.1:8188", "not-a-url", "http://[::1"):
                    result = await prober(raw)
                    self.assertFalse(result["ok"], raw)
                    self.assertEqual(result["base_url"], "", raw)
                    self.assertTrue(result["error"])
                    self.assertTrue(result["advice"])

    async def test_valid_url_still_uses_normalized_url_on_transport_error(self):
        # Patch the transport so no socket is opened; the transport-error branch
        # must keep echoing ``normalized_url`` (trimmed, trailing slash removed).
        failure = AsyncMock(side_effect=OSError("connection refused"))
        with patch.object(local_probe, "_fetch_json_bounded", failure):
            for prober, backend in ((probe_comfyui, "comfyui"), (probe_sd_webui, "sd_webui")):
                with self.subTest(backend=backend):
                    result = await prober("  http://127.0.0.1:8188/  ", timeout_seconds=1.0)
                    self.assertFalse(result["ok"])
                    self.assertEqual(result["backend"], backend)
                    self.assertEqual(result["base_url"], "http://127.0.0.1:8188")
                    self.assertEqual(result.get("status"), 0)
                    self.assertIn("连接失败", result["error"])
        self.assertTrue(failure.await_count >= 1)


if __name__ == "__main__":
    unittest.main()
