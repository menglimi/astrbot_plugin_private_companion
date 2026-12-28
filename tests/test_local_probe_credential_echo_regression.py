"""Regression tests ensuring local_probe never echoes rejected credential URLs."""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from astrbot_host.native_extensions.image_native.local_probe import probe_comfyui, probe_sd_webui
from tools.build_v2_release import VERSION, native_artifact_hashes, native_artifact_source_files


class LocalProbeCredentialEchoTests(unittest.IsolatedAsyncioTestCase):
    async def test_probe_comfyui_and_sd_webui_do_not_echo_rejected_credential_urls(self):
        dirty_urls = (
            "http://alice:supersecretpass@127.0.0.1:8188",
            "http://127.0.0.1:8188/?token=topsecret999",
            "http://127.0.0.1:8188/#fragsecret777",
        )
        for dirty in dirty_urls:
            for fn in (probe_comfyui, probe_sd_webui):
                with self.subTest(fn=fn.__name__, dirty=dirty):
                    res = await fn(dirty)
                    self.assertFalse(res["ok"])
                    self.assertEqual(res["base_url"], "")
                    serialized = json.dumps(res, ensure_ascii=False)
                    for secret in ("alice", "supersecretpass", "topsecret999", "fragsecret777"):
                        self.assertNotIn(secret, serialized)

    def test_baseline_keeps_package_version_and_matches_image_hash(self):
        root = Path(__file__).resolve().parents[1]
        baseline = json.loads((root / "tools" / "native_capability_baseline.json").read_text(encoding="utf-8"))
        self.assertEqual(baseline["package_version"], VERSION)
        self.assertEqual(baseline["package_version"], "7.6.12")
        computed = native_artifact_hashes(native_artifact_source_files(root))
        self.assertEqual(baseline["artifact_hashes"]["image"], computed["image"])


if __name__ == "__main__":
    unittest.main()
