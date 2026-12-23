"""Regression tests for ModelWebAPI._voice_projection active TTS language resolution."""

import importlib.util
import sys
import types
from types import SimpleNamespace
import unittest
from unittest.mock import patch


def _ensure_astrbot_stub():
    if "astrbot" not in sys.modules and importlib.util.find_spec("astrbot") is not None:
        return
    def _pkg(name):
        mod = sys.modules.get(name)
        if mod is None:
            mod = types.ModuleType(name)
            mod.__path__ = []
            sys.modules[name] = mod
        return mod
    astrbot = _pkg("astrbot")
    api = _pkg("astrbot.api")
    web = _pkg("astrbot.api.web")
    if not hasattr(web, "request"):
        web.request = SimpleNamespace(query={}, username="tester")
    core = _pkg("astrbot.core")
    utils = _pkg("astrbot.core.utils")
    apath = _pkg("astrbot.core.utils.astrbot_path")
    if not hasattr(apath, "get_astrbot_data_path"):
        apath.get_astrbot_data_path = lambda: "."
    if not hasattr(apath, "get_astrbot_temp_path"):
        apath.get_astrbot_temp_path = lambda: "."
    msg = _pkg("astrbot.core.message")
    comps = _pkg("astrbot.core.message.components")
    for cls_name in ("At", "Face", "Image", "Plain", "Record"):
        if not hasattr(comps, cls_name):
            setattr(comps, cls_name, type(cls_name, (), {}))
    astrbot.api, api.web, astrbot.core, core.utils, utils.astrbot_path = api, web, core, utils, apath
    core.message, msg.components = msg, comps


_ensure_astrbot_stub()

from astrbot_host import model_api  # noqa: E402
from companion_v2.configuration.models import ConfigLayer  # noqa: E402
from companion_v2.foundation.outcome import Outcome  # noqa: E402
from companion_v2.foundation.refs import ScopeKind  # noqa: E402


def _base_settings(**overrides):
    data = {
        "voice_enabled": True,
        "voice_language": "zh",
        "voice_provider_id": "",
        "voice_zh_provider_id": "tts-zh-default",
        "voice_ja_provider_id": "tts-ja-default",
        "voice_en_provider_id": "tts-en-default",
        "voice_private_zh_provider_id": "",
        "voice_private_ja_provider_id": "",
        "voice_private_en_provider_id": "",
        "voice_group_zh_provider_id": "",
        "voice_group_ja_provider_id": "",
        "voice_group_en_provider_id": "",
        "voice_timeout_seconds": 30,
    }
    data.update(overrides)
    return data


class VoiceProjectionActiveLanguageTests(unittest.TestCase):
    def _run_projection(self, role_settings, window_settings=None, scope_kind=ScopeKind.PRIVATE):
        api = model_api.ModelWebAPI(controller=SimpleNamespace())
        target = SimpleNamespace(scope=SimpleNamespace(kind=scope_kind))
        session = SimpleNamespace(application=SimpleNamespace(), profile=SimpleNamespace(target=target))

        class FakeReplyManagement:
            def __init__(self, _app, _target, *, layer=ConfigLayer.WINDOW):
                self.layer = layer

            def status(self, _operator, *, settings_only):
                assert settings_only, "voice projection should not read reply diagnostics"
                if self.layer is ConfigLayer.ROLE:
                    return Outcome.success({"settings": role_settings, "edit_token": "tok-role"})
                if window_settings is None:
                    raise RuntimeError("no window layer")
                return Outcome.success({"settings": window_settings, "edit_token": "tok-win"})

        class FakeReplyWebAPI:
            def __init__(self, _controller):
                pass

            def _tts_catalog(self):
                return {
                    "state": "ready",
                    "providers": [
                        {"id": "tts-zh-default", "model": "model-zh"},
                        {"id": "tts-ja-default", "model": "model-ja"},
                        {"id": "tts-ja-private", "model": "model-ja-priv"},
                        {"id": "tts-en-default", "model": "model-en"},
                    ],
                }

        with patch.object(model_api, "ReplyManagement", FakeReplyManagement), \
             patch.object(model_api, "ReplyWebAPI", FakeReplyWebAPI):
            return api._voice_projection(session, operator="op-1")

    def test_role_japanese_language_reports_ja_and_ja_binding(self):
        role = _base_settings(voice_language="ja")
        payload = self._run_projection(role, window_settings=role)
        self.assertEqual(payload["active_language"], "ja")
        self.assertEqual(payload["voice_language"], "ja")
        self.assertEqual(payload["active_provider_id"], "tts-ja-default")
        self.assertEqual(payload["active_channel"], "private")
        self.assertTrue(payload["effective_voice_enabled"])

    def test_window_override_and_channel_binding_take_precedence(self):
        role = _base_settings(voice_language="zh", voice_private_ja_provider_id="tts-ja-private")
        window = _base_settings(
            voice_language="ja",
            voice_private_ja_provider_id="tts-ja-private",
        )
        payload = self._run_projection(role, window_settings=window, scope_kind=ScopeKind.PRIVATE)
        self.assertEqual(payload["active_language"], "ja")
        self.assertEqual(payload["active_provider_id"], "tts-ja-private")

    def test_window_english_override_and_role_fallback(self):
        role = _base_settings(voice_language="ja")
        window = _base_settings(voice_language="en")
        payload = self._run_projection(role, window_settings=window, scope_kind=ScopeKind.GROUP)
        self.assertEqual(payload["active_language"], "en")
        self.assertEqual(payload["active_provider_id"], "tts-en-default")
        self.assertEqual(payload["active_channel"], "group")

        # When window read fails, falls back gracefully to role settings without error.
        fallback = self._run_projection(role, window_settings=None, scope_kind=ScopeKind.PRIVATE)
        self.assertEqual(fallback["active_language"], "ja")
        self.assertEqual(fallback["active_provider_id"], "tts-ja-default")


if __name__ == "__main__":
    unittest.main()
