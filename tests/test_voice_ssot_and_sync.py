"""Comprehensive unit tests for TTS Scheme A SSOT, dual-scope voice APIs, and group TTS catalog."""

import asyncio
import base64
import importlib.util
import json
import logging
from pathlib import Path
import sys
import tempfile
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
    if not hasattr(api, "logger"):
        api.logger = logging.getLogger("astrbot.stub")
    web = _pkg("astrbot.api.web")
    if not hasattr(web, "request"):
        web.request = SimpleNamespace(query={}, username="tester")
    if not hasattr(web, "json_response"):
        web.json_response = lambda data=None, **_kwargs: data
    if not hasattr(web, "file_response"):
        web.file_response = lambda path=None, **_kwargs: path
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

from astrbot_host import group_model_api, group_reply_api, model_api  # noqa: E402
from companion_v2.configuration.models import ConfigLayer  # noqa: E402
from companion_v2.foundation.outcome import Outcome  # noqa: E402
from companion_v2.foundation.refs import ScopeKind  # noqa: E402


TOKEN_ROLE = "a" * 64
TOKEN_WIN = "b" * 64


def _base_settings(**overrides):
    data = {
        "voice_enabled": True,
        "voice_language": "ja",
        "voice_provider_id": "SyuanDrama3",
        "voice_zh_provider_id": "",
        "voice_ja_provider_id": "AlmoonDrama3",
        "voice_en_provider_id": "",
        "voice_fallback_provider_ids": "AlmoonDrama3, EdgeTTS_Alt",
        "voice_zh_fallback_provider_ids": "",
        "voice_ja_fallback_provider_ids": "AlmoonDrama3",
        "voice_en_fallback_provider_ids": "",
        "voice_private_zh_provider_id": "",
        "voice_private_ja_provider_id": "",
        "voice_private_en_provider_id": "",
        "voice_group_zh_provider_id": "",
        "voice_group_ja_provider_id": "",
        "voice_group_en_provider_id": "",
        "voice_timeout_seconds": 60,
    }
    data.update(overrides)
    return data


class _FakeRequest:
    def __init__(self, body=None, query=None, username="admin"):
        self._raw = json.dumps(body).encode("utf-8") if body is not None else b"{}"
        self.query = query or {}
        self.username = username

    async def body(self):
        return self._raw


class VoiceSsotProjectionAndValidationTests(unittest.TestCase):
    def test_compute_effective_by_language_tracks_sources_and_duplicates(self):
        settings = _base_settings()
        loaded = {"SyuanDrama3", "AlmoonDrama3", "EdgeTTS_Alt"}
        eff = model_api._compute_effective_by_language(settings, loaded)

        # zh inherits default voice_provider_id -> SyuanDrama3
        self.assertEqual(eff["zh"]["provider_id"], "SyuanDrama3")
        self.assertEqual(eff["zh"]["source"], "default")
        self.assertEqual(eff["zh"]["chain"], ["SyuanDrama3", "AlmoonDrama3", "EdgeTTS_Alt"])
        self.assertEqual(eff["zh"]["duplicate_fallbacks"], [])
        self.assertTrue(eff["zh"]["loaded"])

        # ja has explicit language override AlmoonDrama3 which duplicates fallback AlmoonDrama3
        self.assertEqual(eff["ja"]["provider_id"], "AlmoonDrama3")
        self.assertEqual(eff["ja"]["source"], "language")
        self.assertEqual(eff["ja"]["duplicate_fallbacks"], ["AlmoonDrama3"])
        self.assertEqual(eff["ja"]["fallbacks"], ["EdgeTTS_Alt"])
        self.assertEqual(eff["ja"]["chain"], ["AlmoonDrama3", "EdgeTTS_Alt"])

        # When both default and language are empty -> source is session
        blank = _base_settings(voice_provider_id="", voice_en_provider_id="", voice_fallback_provider_ids="")
        eff_blank = model_api._compute_effective_by_language(blank, loaded)
        self.assertEqual(eff_blank["en"]["provider_id"], "")
        self.assertEqual(eff_blank["en"]["source"], "session")
        self.assertEqual(eff_blank["en"]["chain"], [])

        # Symmetric zh & en fallback chains precede universal fallback and flag primary==fallback duplicates
        sym = _base_settings(
            voice_zh_provider_id="FishAudio_CN",
            voice_zh_fallback_provider_ids="FishAudio_CN, ZH_Backup1",
            voice_en_provider_id="",
            voice_en_fallback_provider_ids="EN_Backup1, SyuanDrama3",
        )
        eff_sym = model_api._compute_effective_by_language(
            sym, loaded | {"FishAudio_CN", "ZH_Backup1", "EN_Backup1"}
        )
        self.assertEqual(eff_sym["zh"]["lang_fallbacks"], ["FishAudio_CN", "ZH_Backup1"])
        self.assertEqual(eff_sym["zh"]["duplicate_fallbacks"], ["FishAudio_CN"])
        self.assertEqual(eff_sym["zh"]["fallbacks"], ["ZH_Backup1", "AlmoonDrama3", "EdgeTTS_Alt"])
        self.assertEqual(eff_sym["zh"]["chain"], ["FishAudio_CN", "ZH_Backup1", "AlmoonDrama3", "EdgeTTS_Alt"])
        self.assertEqual(eff_sym["en"]["provider_id"], "SyuanDrama3")
        self.assertEqual(eff_sym["en"]["duplicate_fallbacks"], ["SyuanDrama3"])
        self.assertEqual(eff_sym["en"]["fallbacks"], ["EN_Backup1", "AlmoonDrama3", "EdgeTTS_Alt"])
        self.assertEqual(eff_sym["en"]["chain"], ["SyuanDrama3", "EN_Backup1", "AlmoonDrama3", "EdgeTTS_Alt"])

    def test_validate_voice_save_payload_allows_ssot_fields_resets_and_enforces_limit(self):
        layer, changes, resets = model_api._validate_voice_save_payload({
            "operation_key": "op-1",
            "edit_token": TOKEN_ROLE,
            "layer": "role",
            "changes": {
                "voice_provider_id": "AlmoonDrama3",
                "voice_zh_provider_id": "",
                "voice_ja_provider_id": "",
                "voice_en_provider_id": "",
                "voice_fallback_provider_ids": "SyuanDrama3, EdgeTTS_Alt",
                "voice_zh_fallback_provider_ids": "FishAudio_CN, Breeze_Warm",
                "voice_ja_fallback_provider_ids": "FishAudio_JP",
                "voice_en_fallback_provider_ids": "FishAudio_EN",
                "voice_timeout_seconds": 90,
            },
        })
        self.assertEqual(layer, "role")
        self.assertEqual(resets, [])
        self.assertEqual(changes["voice_provider_id"], "AlmoonDrama3")
        self.assertEqual(changes["voice_zh_fallback_provider_ids"], "FishAudio_CN, Breeze_Warm")
        self.assertEqual(changes["voice_en_fallback_provider_ids"], "FishAudio_EN")

        # Window reset_to_inherit with empty changes is accepted (including zh/en fallback fields)
        layer_w, changes_w, resets_w = model_api._validate_voice_save_payload({
            "operation_key": "op-2",
            "edit_token": TOKEN_WIN,
            "layer": "window",
            "changes": {},
            "reset_to_inherit": [
                "voice_provider_id",
                "voice_ja_provider_id",
                "voice_zh_fallback_provider_ids",
                "voice_en_fallback_provider_ids",
            ],
        })
        self.assertEqual(layer_w, "window")
        self.assertEqual(changes_w, {})
        self.assertEqual(
            resets_w,
            [
                "voice_provider_id",
                "voice_ja_provider_id",
                "voice_zh_fallback_provider_ids",
                "voice_en_fallback_provider_ids",
            ],
        )

        # Rejects > 5 unique fallback providers across general, zh, and en fallback fields
        for field in ("voice_fallback_provider_ids", "voice_zh_fallback_provider_ids", "voice_en_fallback_provider_ids"):
            with self.assertRaises(ValueError):
                model_api._validate_voice_save_payload({
                    "operation_key": f"op-overflow-{field}",
                    "edit_token": TOKEN_ROLE,
                    "changes": {field: "p1, p2, p3, p4, p5, p6"},
                })

        # Rejects overlapping changes & reset_to_inherit
        with self.assertRaises(ValueError):
            model_api._validate_voice_save_payload({
                "operation_key": "op-4",
                "edit_token": TOKEN_WIN,
                "layer": "window",
                "changes": {"voice_provider_id": "p1"},
                "reset_to_inherit": ["voice_provider_id"],
            })

    def test_projection_exposes_ssot_fields_dual_scope_and_shadowed_windows(self):
        role_settings = _base_settings(
            voice_zh_fallback_provider_ids="SyuanDrama3, EdgeTTS_Alt",
            voice_en_fallback_provider_ids="EdgeTTS_Alt",
        )
        win_settings = _base_settings(
            voice_provider_id="WindowSpecialTTS",
            voice_zh_fallback_provider_ids="WindowSpecialTTS",
        )

        class FakeReplyManagement:
            def __init__(self, _app, _target, *, layer=ConfigLayer.WINDOW):
                self.layer = layer

            def status(self, _operator, *, settings_only):
                assert settings_only
                if self.layer is ConfigLayer.ROLE:
                    return Outcome.success({
                        "settings": role_settings,
                        "edit_token": TOKEN_ROLE,
                        "shadowed_window_fields": ["voice_provider_id", "voice_zh_fallback_provider_ids", "unrelated_text_field"],
                        "shadowed_windows": [
                            {
                                "scope_kind": "private",
                                "native_scope_id": "u-1",
                                "is_current_window": True,
                                "fields": ["voice_provider_id", "voice_zh_fallback_provider_ids", "unrelated_text_field"],
                            },
                            {
                                "scope_kind": "group",
                                "native_scope_id": "g-2",
                                "is_current_window": False,
                                "fields": ["unrelated_text_field"],
                            },
                        ],
                        "window_override_fields": [],
                        "provenance": {"voice_provider_id": {"layer": "role", "explicit": True}},
                    })
                return Outcome.success({
                    "settings": win_settings,
                    "edit_token": TOKEN_WIN,
                    "shadowed_window_fields": [],
                    "shadowed_windows": [],
                    "window_override_fields": ["voice_provider_id", "voice_zh_fallback_provider_ids", "unrelated_text_field"],
                    "provenance": {
                        "voice_provider_id": {"layer": "window", "explicit": True},
                        "voice_zh_fallback_provider_ids": {"layer": "window", "explicit": True},
                    },
                })

        class FakeReplyWebAPI:
            def __init__(self, _controller):
                pass

            def _tts_catalog(self):
                return {
                    "state": "ready",
                    "providers": [
                        {"id": "SyuanDrama3", "model": "drama-3", "voice": "可莉"},
                        {"id": "AlmoonDrama3", "model": "drama-3", "voice": "可莉"},
                        {"id": "WindowSpecialTTS", "model": "s3-pro", "voice": "和纱"},
                    ],
                }

        api = model_api.ModelWebAPI(controller=SimpleNamespace())
        scope = SimpleNamespace(kind=ScopeKind.PRIVATE, platform="qq", native_scope_id="u-1")
        session = SimpleNamespace(application=SimpleNamespace(), profile=SimpleNamespace(target=SimpleNamespace(scope=scope)))

        with patch.object(model_api, "ReplyManagement", FakeReplyManagement), \
             patch.object(model_api, "ReplyWebAPI", FakeReplyWebAPI):
            role_proj = api._voice_projection(session, operator="op-1", layer="role")
            win_proj = api._voice_projection(session, operator="op-1", layer="window")

        self.assertEqual(role_proj["layer"], "role")
        self.assertEqual(role_proj["voice_provider_id"], "SyuanDrama3")
        self.assertEqual(role_proj["default_provider_id"], "SyuanDrama3")
        self.assertEqual(role_proj["fallback_chain"], ["AlmoonDrama3", "EdgeTTS_Alt"])
        self.assertEqual(role_proj["zh_fallback_chain"], ["SyuanDrama3", "EdgeTTS_Alt"])
        self.assertEqual(role_proj["ja_fallback_chain"], ["AlmoonDrama3"])
        self.assertEqual(role_proj["en_fallback_chain"], ["EdgeTTS_Alt"])
        self.assertEqual(role_proj["shadowed_window_fields"], ["voice_provider_id", "voice_zh_fallback_provider_ids"])
        self.assertEqual(len(role_proj["shadowed_windows"]), 1)
        self.assertEqual(role_proj["shadowed_windows"][0]["fields"], ["voice_provider_id", "voice_zh_fallback_provider_ids"])
        self.assertEqual(role_proj["effective_by_language"]["zh"]["source"], "default")

        self.assertEqual(win_proj["layer"], "window")
        self.assertEqual(win_proj["voice_provider_id"], "WindowSpecialTTS")
        self.assertEqual(win_proj["window_override_fields"], ["voice_provider_id", "voice_zh_fallback_provider_ids"])
        self.assertEqual(win_proj["role_defaults"]["voice_provider_id"], "SyuanDrama3")
        self.assertEqual(win_proj["role_defaults"]["voice_zh_fallback_provider_ids"], "SyuanDrama3, EdgeTTS_Alt")


class VoiceTestBlankLanguageChainTests(unittest.IsolatedAsyncioTestCase):
    async def test_blank_language_resolves_default_and_fails_over_to_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            wav_path = Path(tmp) / "ok.wav"
            wav_path.write_bytes(b"RIFF0000WAVEfmt ")

            class FailingProvider:
                async def get_audio(self, _text):
                    raise RuntimeError("primary overloaded")

            class WorkingProvider:
                async def get_audio(self, _text):
                    return str(wav_path)

            providers = {
                "PrimaryDown": FailingProvider(),
                "BackupOK": WorkingProvider(),
            }
            ctrl = SimpleNamespace(
                _control_lock=asyncio.Lock(),
                context=SimpleNamespace(),
            )
            api = model_api.ModelWebAPI(controller=ctrl)
            projection = {
                "providers": [{"id": "PrimaryDown"}, {"id": "BackupOK"}],
                "languages": [
                    {"k": "zh", "n": "中文", "bind": ""},
                    {"k": "ja", "n": "日语", "bind": ""},
                    {"k": "en", "n": "英语", "bind": ""},
                ],
                "channels": [],
                "voice_provider_id": "PrimaryDown",
                "fallback_provider_ids": "BackupOK",
                "zh_fallback_provider_ids": "",
                "ja_fallback_provider_ids": "",
                "en_fallback_provider_ids": "",
                "timeout_seconds": 10,
            }

            with (
                patch.object(model_api, "_find_tts_provider", side_effect=lambda _ctx, pid: providers.get(pid)),
                patch.object(model_api, "_read_audio", return_value=b"RIFF0000WAVEfmt "),
            ):
                result = await api._probe_voice_candidates(
                    projection=projection,
                    language="zh",
                    provider_id="",
                    authorize_recheck=lambda: None,
                )

            self.assertEqual(result["status"], "ok")
            self.assertEqual(result["provider_id"], "BackupOK")
            self.assertEqual(result["resolved_source"], "default")
            self.assertEqual(result["attempted_providers"], ["PrimaryDown", "BackupOK"])
            self.assertTrue(result["fallback_used"])
            self.assertEqual(base64.b64decode(result["audio_base64"]), b"RIFF0000WAVEfmt ")

            # Draft language-specific zh_fallback_provider_ids is tried BEFORE universal fallback!
            providers["ZhSpecificOK"] = WorkingProvider()
            projection_zh = {
                **projection,
                "providers": [{"id": "PrimaryDown"}, {"id": "ZhSpecificOK"}, {"id": "BackupOK"}],
            }
            with (
                patch.object(model_api, "_find_tts_provider", side_effect=lambda _ctx, pid: providers.get(pid)),
                patch.object(model_api, "_read_audio", return_value=b"RIFF0000WAVEfmt "),
            ):
                result_zh = await api._probe_voice_candidates(
                    projection=projection_zh,
                    language="zh",
                    provider_id="",
                    draft_overrides={"voice_zh_fallback_provider_ids": "ZhSpecificOK"},
                    authorize_recheck=lambda: None,
                )
            self.assertEqual(result_zh["status"], "ok")
            self.assertEqual(result_zh["provider_id"], "ZhSpecificOK")
            self.assertEqual(result_zh["attempted_providers"], ["PrimaryDown", "ZhSpecificOK"])
            self.assertTrue(result_zh["fallback_used"])


class GroupVoiceRoutesAndCatalogTests(unittest.TestCase):
    def test_group_model_api_exposes_voice_routes(self):
        api = group_model_api.GroupModelWebAPI(SimpleNamespace(), "t-group", "role-1")
        paths = {route[0] for route in api.routes("/prefix/model")}
        self.assertIn("/prefix/model/voice", paths)
        self.assertIn("/prefix/model/voice/save", paths)
        self.assertIn("/prefix/model/voice/test", paths)

    def test_group_reply_api_source_attaches_tts_catalog(self):
        src = Path(group_reply_api.__file__).read_text(encoding="utf-8")
        self.assertIn('status["tts"] = ReplyWebAPI(controller)._tts_catalog()', src)


if __name__ == "__main__":
    unittest.main()
