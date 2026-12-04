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

    def test_retention_prunes_per_scope_without_evicting_other_roles(self):
        settings(self.root, self.scope, True)
        settings(self.root, self.other, True)
        for index in range(5):
            with capture_turn(self.root, self.other, f"other-{index}", f"other prompt {index}", "", "generate", {}):
                write_submission("sd_webui", {"prompt": f"other prompt {index}"})
        for index in range(45):
            with capture_turn(self.root, self.scope, f"primary-{index}", f"primary prompt {index}", "", "generate", {}):
                write_submission("sd_webui", {"prompt": f"primary prompt {index}"})
        self.assertEqual(len(listing(self.root, self.scope)["items"]), 40)
        self.assertEqual(len(listing(self.root, self.other)["items"]), 5)

    def test_role_scope_captures_both_private_and_group_generations_with_role_isolation(self):
        import asyncio
        import io
        from types import SimpleNamespace
        from PIL import Image
        from astrbot_host.model_api import ModelWebAPI
        from astrbot_host.native_extensions.image_native.adapter import role_scope_key, scope_key
        from astrbot_host.native_extensions.image_native.owner import NativeImageOwner
        from astrbot_host.native_extensions.image_native.types import BackendResult, ImageInvocation
        from astrbot_host.native_extensions.image_prompt_capture import clear

        def make_context(role_id, scope_kind, native_scope_id, actor_id):
            return {
                "actor": {
                    "principal": {"platform": "qq", "account_id": actor_id},
                    "subject": {"installation_id": "inst-1", "kind": "human", "subject_id": actor_id},
                    "binding_id": f"bind-{actor_id}",
                    "binding_revision": 1,
                    "policy_revision": 1,
                },
                "role_binding": {
                    "scope": {
                        "installation_id": "inst-1",
                        "platform": "qq",
                        "kind": scope_kind,
                        "native_scope_id": native_scope_id,
                    },
                    "role": {"installation_id": "inst-1", "kind": "bot", "subject_id": role_id},
                    "revision": 1,
                },
                "audience": {
                    "scope": {
                        "installation_id": "inst-1",
                        "platform": "qq",
                        "kind": scope_kind,
                        "native_scope_id": native_scope_id,
                    },
                },
            }

        private_ctx = make_context("role-alpha", "private", "private-1", "user-1")
        group_ctx = make_context("role-alpha", "group", "group-9", "user-2")
        other_role_ctx = make_context("role-beta", "private", "private-2", "user-1")

        self.assertNotEqual(scope_key(private_ctx), scope_key(group_ctx))
        self.assertEqual(role_scope_key(private_ctx), role_scope_key(group_ctx))
        self.assertNotEqual(role_scope_key(private_ctx), role_scope_key(other_role_ctx))

        session_alpha = SimpleNamespace(profile=SimpleNamespace(target=private_ctx))
        scope_alpha, legacy_alpha = ModelWebAPI._image_capture_scopes(session_alpha)
        session_beta = SimpleNamespace(profile=SimpleNamespace(target=other_role_ctx))
        scope_beta, legacy_beta = ModelWebAPI._image_capture_scopes(session_beta)

        settings(self.root, scope_alpha, True, legacy_scopes=legacy_alpha)

        buf = io.BytesIO()
        Image.new("RGB", (16, 16), (120, 140, 160)).save(buf, format="PNG")
        png_bytes = buf.getvalue()

        class FakeBackend:
            async def execute(self, invocation, references, dispatch):
                await dispatch()
                write_submission("online:openai", {"prompt": invocation.prompt}, model="synthetic")
                return BackendResult(images=(png_bytes,), receipt={})

        owner = NativeImageOwner(self.root / "store", FakeBackend())

        async def run_all():
            for call_id, ctx, prompt in (
                ("call-private", private_ctx, "private window portrait"),
                ("call-group", group_ctx, "group window portrait"),
                ("call-other-role", other_role_ctx, "other role portrait"),
            ):
                inv = ImageInvocation(
                    scope_key(ctx),
                    call_id,
                    call_id,
                    f"origin-{call_id}",
                    "generate",
                    prompt,
                    envelope={"context": ctx},
                )
                await owner.execute(inv, before_dispatch=lambda: True)

        asyncio.run(run_all())

        alpha_list = listing(self.root, scope_alpha, legacy_scopes=legacy_alpha)
        self.assertTrue(alpha_list["enabled"])
        self.assertEqual(len(alpha_list["items"]), 2)
        alpha_prompts = {
            detail(self.root, scope_alpha, item["id"], legacy_scopes=legacy_alpha)["model_prompt"]
            for item in alpha_list["items"]
        }
        self.assertEqual(alpha_prompts, {"private window portrait", "group window portrait"})

        beta_list = listing(self.root, scope_beta, legacy_scopes=legacy_beta)
        self.assertFalse(beta_list["enabled"])
        self.assertEqual(beta_list["items"], [])

        cleared = clear(self.root, scope_alpha, legacy_scopes=legacy_alpha)
        self.assertEqual(cleared["removed"], 2)
        self.assertEqual(listing(self.root, scope_alpha, legacy_scopes=legacy_alpha)["items"], [])


if __name__ == "__main__":
    unittest.main()
