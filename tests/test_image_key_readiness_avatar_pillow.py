"""Regression tests for image API key masking, readiness alignment, role profile payload cap,
and Pillow compatibility range.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import re
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from astrbot_host.configuration_api import ConfigurationWebAPI
from astrbot_host.integration_registry import IntegrationRegistry
from astrbot_host.model_api import ModelWebAPI
from astrbot_host.native_extensions import NativeExtensionRegistry
from astrbot_host.native_extensions.image_native.output_configuration import (
    _mask_api_key,
    public_configuration,
    save_configuration,
    settings,
)
from companion_v2.capabilities.models import (
    CapabilityDesiredState,
    CapabilityPackageDescriptor,
)
from companion_v2.capabilities.repositories import CapabilityRepository
from companion_v2.diagnostics.models import CheckStatus, DiagnosticQuery
from companion_v2.foundation.outcome import Outcome
from tests.test_diagnostics import DiagnosticFixture, NOW


class PillowRequirementTests(unittest.TestCase):
    def test_requirements_allows_pillow_11_2_through_14(self):
        root = Path(__file__).resolve().parents[1]
        text = (root / "requirements.txt").read_text(encoding="utf-8")
        match = re.search(r"^\s*Pillow>=([0-9.]+),<([0-9.]+)\s*$", text, flags=re.M)
        self.assertIsNotNone(match, f"Expected Pillow>=11.2,<15 in requirements.txt, got:\n{text}")
        lower = tuple(int(part) for part in match.group(1).split("."))
        upper = tuple(int(part) for part in match.group(2).split("."))
        self.assertLessEqual(lower, (11, 2))
        self.assertEqual(upper, (15,))


class MaskedApiKeyTests(unittest.TestCase):
    def test_mask_api_key_never_leaks_plaintext(self):
        self.assertEqual(_mask_api_key(""), "")
        self.assertEqual(_mask_api_key("   "), "")
        self.assertEqual(_mask_api_key("abc"), "••••")
        self.assertEqual(_mask_api_key("123456"), "••••56")
        self.assertEqual(_mask_api_key("1234567890"), "••••7890")
        self.assertEqual(_mask_api_key("sk-1234567890abcdef"), "sk-••••cdef")
        self.assertEqual(_mask_api_key("xai-abcdefghijkl9999"), "xai-••••9999")
        self.assertNotIn("1234567890", _mask_api_key("sk-1234567890abcdef"))

    def test_public_configuration_emits_masked_hints_and_roundtrips_cleanly(self):
        class FakeConfig(dict):
            def save_config(self):
                pass

        with tempfile.TemporaryDirectory(prefix="img-key-") as tmp:
            fake_provider = SimpleNamespace(
                _closed=False,
                owner=SimpleNamespace(_tasks={}, backend=None),
                task_timeout_seconds=lambda: 180,
                wait_budget_seconds=180,
            )
            plugin = SimpleNamespace(
                data_dir=tmp,
                config=FakeConfig(),
                context=None,
                _native_v2_provider=fake_provider,
            )
            initial = public_configuration(plugin)
            revision = initial["revision"]
            changes = {
                **initial["settings"],
                "enabled": True,
                "backend": "online_api",
                "endpoints": [{
                    "id": "ep-1",
                    "name": "GPT Image",
                    "enabled": True,
                    "platform": "openai",
                    "model": "gpt-image-1",
                    "width": 1024,
                    "height": 1024,
                    "base_url": "https://api.example.invalid/v1",
                    "api_key": "sk-secretvalue9876",
                    "timeout_seconds": 180,
                }],
                "comfyui": {
                    "base_url": "",
                    "api_key": "cf-localtoken4321",
                    "timeout_seconds": 300,
                    "workflows": {},
                },
                "sd_webui": {
                    "base_url": "http://127.0.0.1:7860",
                    "api_key": "sd-localtoken5555",
                    "timeout_seconds": 300,
                    "parameters": {},
                },
            }
            saved = save_configuration(plugin, revision, changes)
            ep = saved["settings"]["endpoints"][0]
            self.assertTrue(ep["api_key_set"])
            self.assertEqual(ep["api_key_hint"], "sk-••••9876")
            self.assertNotIn("api_key", ep)
            self.assertEqual(saved["settings"]["comfyui"]["api_key_hint"], "cf-••••4321")
            self.assertEqual(saved["settings"]["sd_webui"]["api_key_hint"], "sd-••••5555")
            self.assertNotIn("api_key", saved["settings"]["comfyui"])
            self.assertNotIn("api_key", saved["settings"]["sd_webui"])

            # Round-trip public payload (carrying api_key_hint) back into save_configuration
            # without typing a new key: must succeed, retain saved key, and not persist api_key_hint.
            saved2 = save_configuration(plugin, saved["revision"], saved["settings"])
            self.assertEqual(saved2["settings"]["endpoints"][0]["api_key_hint"], "sk-••••9876")
            raw_persisted = settings(plugin)
            self.assertEqual(raw_persisted["endpoints"][0]["api_key"], "sk-secretvalue9876")
            self.assertNotIn("api_key_hint", raw_persisted["endpoints"][0])
            self.assertNotIn("api_key_hint", raw_persisted["comfyui"])


class AutoReconnectAndReadinessTests(unittest.IsolatedAsyncioTestCase):
    async def test_image_output_save_auto_reconnects_when_enabled_and_unregistered(self):
        registered = {"value": False}
        reconnect_calls = []
        lock = asyncio.Lock()

        async def fake_reconnect():
            # Must NOT hold _control_lock during reconnect_native to avoid deadlock.
            self.assertFalse(lock.locked())
            reconnect_calls.append(True)
            registered["value"] = True
            return Outcome.success({"reconnected": True})

        def fake_writer(_revision, changes):
            return {"revision": "b" * 64, "settings": changes}

        controller = SimpleNamespace(_control_lock=lock, reconnect_native=fake_reconnect)
        api = ModelWebAPI(controller)
        body = json.dumps({"revision": "a" * 64, "changes": {"enabled": True}}).encode("utf-8")

        class FakeRequest:
            async def body(self):
                return body

        with (
            patch("astrbot_host.model_api.request", FakeRequest()),
            patch.object(api, "_authorized", return_value=None),
            patch.object(api, "_image_extension_api", return_value=SimpleNamespace(save_output_configuration=fake_writer)),
            patch.object(api, "_image_host_registered", side_effect=lambda: registered["value"]),
            patch.object(api, "_response", side_effect=lambda outcome: outcome),
        ):
            outcome = await api.image_output_save()

        self.assertTrue(outcome.is_success)
        payload = outcome.unwrap()
        self.assertEqual(len(reconnect_calls), 1)
        self.assertTrue(payload["auto_reconnected"])
        self.assertTrue(payload["host_registered"])

    def test_integration_registry_image_readiness_aligns_with_output_enabled_state(self):
        pkg = CapabilityPackageDescriptor(
            extension_id="image",
            package_id="astrbot_plugin_private_companion.image",
            publisher_id="companion_v2",
            package_version="7.5.9",
            artifact_hash="hash-image-1",
            capabilities=("image.generate",),
        )
        decl = SimpleNamespace(
            host_tool_id="image.generate",
            descriptor=SimpleNamespace(
                package=pkg,
                tool=SimpleNamespace(action="image.generate"),
            ),
        )
        state = {"enabled": False, "readiness": "unsupported", "registered": False}

        class FakeNative:
            def __init__(self):
                self._entries = {"image.generate": (decl, None)}

            def current_package(self, extension_id):
                return pkg if extension_id == "image" else None

            def status(self, _extension_id):
                return {"state": "running"}

            def declaration_readiness(self, _tool_id):
                return state["readiness"]

            def image_extension_api(self):
                return SimpleNamespace(
                    output_configuration=lambda: {"settings": {"enabled": state["enabled"]}}
                )

        spec = {"extension_id": "image", "capability_id": "image", "label": "生图与相册"}
        installation = SimpleNamespace(
            desired_state=CapabilityDesiredState.ACTIVE,
            package_id=pkg.package_id,
            package_version=pkg.package_version,
            artifact_hash=pkg.artifact_hash,
            revision=1,
        )
        app = SimpleNamespace(
            state="running",
            runtime=object(),
            external=SimpleNamespace(providers={}),
        )

        with patch.object(CapabilityRepository, "installation", return_value=Outcome.success(installation)):
            # 1) output.enabled=False -> MUST NOT report green "connected"
            disabled = IntegrationRegistry._bundled_extension(spec, app, FakeNative(), False)
            self.assertEqual(disabled["integration_state"], "disabled")
            self.assertIn("总开关", disabled["reason"])

            # 2) output.enabled=True, no ready operations -> waiting
            state["enabled"] = True
            waiting = IntegrationRegistry._bundled_extension(spec, app, FakeNative(), False)
            self.assertEqual(waiting["integration_state"], "waiting")

            # 3) output.enabled=True, ready & registered -> connected
            state["readiness"] = "ready"
            app.external.providers["image.generate"] = SimpleNamespace(descriptor=decl.descriptor)
            ready = IntegrationRegistry._bundled_extension(spec, app, FakeNative(), False)
            self.assertEqual(ready["integration_state"], "connected")


class ImageDiagnosticProbeTests(DiagnosticFixture):
    def test_image_capability_probe_reports_real_readiness_and_remediation(self):
        pkg = CapabilityPackageDescriptor(
            extension_id="image",
            package_id="astrbot_plugin_private_companion.image",
            publisher_id="companion_v2",
            package_version="7.5.9",
            artifact_hash="hash-image-diag",
            capabilities=("image.generate",),
        )
        repo = CapabilityRepository(self.runtime)
        repo.register_descriptor(pkg, registered_at=NOW).unwrap()
        repo.acquire(
            extension_id=pkg.extension_id,
            package_id=pkg.package_id,
            package_version=pkg.package_version,
            expected_revision=0,
            observed_at=NOW,
        ).unwrap()

        decl = SimpleNamespace(
            host_tool_id="image.generate",
            descriptor=SimpleNamespace(package=pkg, tool=SimpleNamespace(action="image.generate")),
        )
        fake_cfg = {"enabled": False, "backend": "online_api", "endpoints": [], "operation_routes": {"generate": []}}
        fake_ops = {"ops": ()}
        fake_ready = {"state": "unsupported"}
        fake_providers = {}

        fake_registry = SimpleNamespace(
            image_extension_api=lambda: SimpleNamespace(
                output_configuration=lambda: {"settings": dict(fake_cfg), "nai": {"available": False}},
                companion_v2_native=lambda: SimpleNamespace(
                    owner=SimpleNamespace(backend=SimpleNamespace(operations=fake_ops["ops"]))
                ),
            ),
            declarations=lambda: (decl,),
            declaration_readiness=lambda _tid: fake_ready["state"],
            application=SimpleNamespace(external=SimpleNamespace(providers=fake_providers)),
        )
        self.diagnostics.register_capability_probe(
            "image",
            lambda ctx, q: NativeExtensionRegistry._image_diagnostic_probe(fake_registry, ctx, q),
        )

        query = DiagnosticQuery(extension_id="image")
        # 1) Disabled backend
        r1 = self.check(query).unwrap().results[0]
        d1 = json.loads(r1.details_json)
        self.assertEqual((r1.status, r1.code), (CheckStatus.WARN, "image_backend_disabled"))
        self.assertFalse(d1["output_enabled"])
        self.assertIn("启用 V2 生图后端", d1["remediation"])

        # 2) Enabled + ready + registered -> PASS
        fake_cfg["enabled"] = True
        fake_ops["ops"] = ("generate",)
        fake_ready["state"] = "ready"
        fake_providers["image.generate"] = SimpleNamespace(descriptor=decl.descriptor)
        r2 = self.check(query).unwrap().results[0]
        d2 = json.loads(r2.details_json)
        self.assertEqual((r2.status, r2.code), (CheckStatus.PASS, "image_capability_ready"))
        self.assertTrue(d2["host_registered"])
        self.assertTrue(d2["runtime_ready"])


class RoleProfilePayloadLimitTests(unittest.IsolatedAsyncioTestCase):
    async def test_role_profile_allows_up_to_96kb_while_other_sections_stay_capped_at_32kb(self):
        controller = SimpleNamespace(_terminated=True)
        api = ConfigurationWebAPI(controller)

        async def post_section(section: str, pad_bytes: int):
            payload = {
                "section": section,
                "operation_key": "op-size-test",
                "edit_token": "a" * 64,
                "changes": {"display_name": "x" * pad_bytes},
            }
            raw = json.dumps(payload).encode("utf-8")

            class FakeRequest:
                username = "admin"
                query = SimpleNamespace(keys=lambda: [], getlist=lambda _k: [])

                async def body(self):
                    return raw

            with patch("astrbot_host.configuration_api.request", FakeRequest()):
                return await api._run("configure")

        # 48 KB role_profile must pass the body-size check (reaches _terminated -> staging_host_terminated)
        res_profile = await post_section("role_profile", 48000)
        self.assertEqual(res_profile["data"]["code"], "staging_host_terminated")

        # 48 KB quota must still fail with configuration_payload_too_large (32 KB cap)
        res_quota = await post_section("quota", 48000)
        self.assertEqual(res_quota["data"]["code"], "configuration_payload_too_large")

        # >96 KB role_profile must still fail with configuration_payload_too_large
        res_huge = await post_section("role_profile", 100000)
        self.assertEqual(res_huge["data"]["code"], "configuration_payload_too_large")


if __name__ == "__main__":
    unittest.main()
