"""The state page reports local readiness without writing or probing providers."""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from astrbot_host.capability_health import read_capability_health
from companion_v2.storage.runtime import StorageRuntime


class CapabilityHealthTests(unittest.TestCase):
    def test_state_overview_distinguishes_ready_degraded_disabled_and_missing(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        runtime = StorageRuntime.open(data_root=Path(directory.name), installation_id="health-test")
        self.addCleanup(runtime.close)
        scope = SimpleNamespace(account_id="test-bot")
        session = SimpleNamespace(
            profile=SimpleNamespace(target=SimpleNamespace(scope=scope)),
            application=SimpleNamespace(runtime=runtime),
            bridge=SimpleNamespace(client=Mock(return_value=object())),
        )
        controller = SimpleNamespace(session=session, _accepting=True)
        laya = Mock()
        laya.readiness_status.return_value = {
            "enabled": True, "decision_fields": {"action": True}, "mode": "local",
            "package_installed": True, "local_runtime_state": "gpu_unavailable",
        }
        api = Mock()
        api._laya_service.return_value = laya
        api._voice_projection.return_value = {
            "effective_voice_enabled": True, "catalog_state": "ready",
            "providers": [], "active_provider_id": "",
        }
        api._image_projection.return_value = {
            "actions": [{"action": "image.generate", "enabled": False}],
        }
        write_epoch = runtime.write_epoch
        with patch("astrbot_host.capability_health.ModelWebAPI", return_value=api):
            rows = read_capability_health(controller, session, object())

        self.assertEqual({item["id"]: item["state"] for item in rows}, {
            "platform": "ready", "voice": "unconfigured", "image": "disabled", "laya": "degraded",
        })
        self.assertIn("CUDA", rows[-1]["detail"])
        self.assertEqual(runtime.write_epoch, write_epoch)
        laya.status.assert_not_called()
