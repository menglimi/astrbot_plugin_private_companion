from pathlib import Path
import json
import unittest
from tempfile import TemporaryDirectory

from tests import astrbot_data_root  # noqa: F401
from astrbot_host.native_extensions.image_prompt_capture import capture_turn, detail, listing, settings, write_submission


class ImagePromptCaptureTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory(prefix="image-prompt-capture-", dir=astrbot_data_root.ASTRBOT_ROOT)
        self.root = Path(self.temp.name)
        self.scope = "role-private-chat-hash"
        self.other = "another-role-chat-hash"

    def tearDown(self):
        self.temp.cleanup()

    def test_default_off_and_scope_isolation(self):
        self.assertFalse(settings(self.root, self.scope)["enabled"])
        with capture_turn(self.root, self.scope, "call-one", "portrait", "watermark", "generate", {}):
            write_submission("online:openai", {"prompt": "portrait"}, model="image-model")
        self.assertEqual(listing(self.root, self.scope)["items"], [])
        settings(self.root, self.scope, True)
        self.assertTrue(listing(self.root, self.scope)["enabled"])
        self.assertEqual(listing(self.root, self.other)["items"], [])

    def test_exact_final_prompt_is_readable_and_reference_payload_is_never_saved(self):
        settings(self.root, self.scope, True)
        with capture_turn(self.root, self.scope, "call-two", "model text sk-secret123456 C:\\\\private\\\\reference.png", "no watermark", "edit", {"width": 1024}):
            write_submission("online:openai", {"prompt": "final text with exclusions"}, model="synthetic",
                             reference_roles=["identity"], boundary="http_request_body")
        summary = listing(self.root, self.scope)
        self.assertEqual(len(summary["items"]), 1)
        record = detail(self.root, self.scope, summary["items"][0]["id"])
        self.assertIn("model text", record["model_prompt"])
        self.assertIn("[redacted]", record["model_prompt"])
        self.assertIn("[local-path-redacted]", record["model_prompt"])
        self.assertEqual(record["submissions"][0]["prompts"]["prompt"], "final text with exclusions")
        serialized = json.dumps(record, ensure_ascii=False)
        self.assertNotIn("base64", serialized)
        self.assertNotIn("data:image", serialized)
        self.assertIn("[local-path-redacted]", serialized)
        with self.assertRaises(ValueError):
            detail(self.root, self.other, record["id"])

    def test_turn_off_stops_new_capture_without_erasing_old(self):
        settings(self.root, self.scope, True)
        with capture_turn(self.root, self.scope, "call-three", "first", "", "generate", {}):
            write_submission("sd_webui", {"prompt": "first"})
        settings(self.root, self.scope, False)
        with capture_turn(self.root, self.scope, "call-four", "second", "", "generate", {}):
            write_submission("sd_webui", {"prompt": "second"})
        self.assertFalse(listing(self.root, self.scope)["enabled"])
        self.assertEqual(len(listing(self.root, self.scope)["items"]), 1)


if __name__ == "__main__":
    unittest.main()
