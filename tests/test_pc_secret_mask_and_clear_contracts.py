"""Regression tests for shared secret masking, preserve-on-blank, and explicit clear contracts."""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace

import pytest

from companion_v2.decision.store import LayaSettingsError, LayaSettingsStore
from companion_v2.model_gateway.quota import QuotaStationSpec
from companion_v2.secret_mask import mask_proxy_url, mask_secret


def test_mask_secret_and_proxy_url_never_leak_plaintext():
    assert mask_secret("") == ""
    assert mask_secret("   ") == ""
    assert mask_secret("abc") == "••••"
    assert mask_secret(["raw"]) == "••••"
    assert mask_proxy_url("http://user:password@[invalid") == "••••"
    assert mask_secret("abcd12") == "••••12"
    assert mask_secret("sk-1234567890abcd") == "sk-••••abcd"
    assert mask_secret("nap_abcdef123456") == "nap_••••3456"
    assert mask_secret("AIzaSyDUMMY1234567890wxyz") == "AIza••••wxyz"
    assert mask_secret("plainlongsecretvalue9876") == "••••9876"

    assert mask_proxy_url("") == ""
    assert mask_proxy_url("http://127.0.0.1:7890") == "http://127.0.0.1:7890"
    masked = mask_proxy_url("socks5://alice:supersecretpass@proxy.example.com:1080")
    assert masked == "socks5://••••@proxy.example.com:1080"
    assert "alice" not in masked
    assert "supersecretpass" not in masked


def test_laya_store_returns_masked_hints_preserves_on_blank_and_supports_explicit_clear(tmp_path: Path):
    store = LayaSettingsStore(tmp_path)
    initial = store.read()
    assert initial["api_key_set"] is False
    assert initial["api_key_hint"] == ""
    assert initial["fallback_api_key_set"] is False
    assert initial["fallback_api_key_hint"] == ""

    saved = store.update(
        initial["revision"],
        {
            "api_key": "Bearer sk-laya-primary-secret-9876",
            "fallback_api_key": "sk-laya-backup-secret-5432",
        },
    )
    assert saved["api_key_set"] is True
    assert saved["api_key_hint"] == "sk-••••9876"
    assert saved["fallback_api_key_set"] is True
    assert saved["fallback_api_key_hint"] == "sk-••••5432"
    assert "sk-laya-primary-secret-9876" not in str(saved)
    assert "sk-laya-backup-secret-5432" not in str(saved)

    # Blank update preserves both stored keys.
    preserved = store.update(saved["revision"], {"api_key": "", "fallback_api_key": "   "})
    assert preserved["api_key_set"] is True
    assert preserved["api_key_hint"] == "sk-••••9876"
    assert preserved["fallback_api_key_set"] is True
    assert preserved["fallback_api_key_hint"] == "sk-••••5432"

    # Conflicting update + clear is rejected.
    with pytest.raises(LayaSettingsError) as exc_info:
        store.update(preserved["revision"], {"api_key": "sk-conflict-1234", "clear_api_key": True})
    assert exc_info.value.code == "laya_config_invalid"

    # Explicit clear removes keys and never persists clear_* flags.
    cleared = store.update(preserved["revision"], {"clear_api_key": True, "clear_fallback_api_key": True})
    assert cleared["api_key_set"] is False
    assert cleared["api_key_hint"] == ""
    assert cleared["fallback_api_key_set"] is False
    assert cleared["fallback_api_key_hint"] == ""
    raw = store.raw()
    assert raw["api_key"] == ""
    assert raw["fallback_api_key"] == ""
    assert "clear_api_key" not in raw
    assert "clear_fallback_api_key" not in raw


def test_native_extension_settings_expose_hints_preserve_on_blank_and_clear_explicitly(tmp_path: Path):
    from astrbot_host.native_extensions.settings import ExtensionSettings

    settings = ExtensionSettings(tmp_path, "reality")
    settings.update_fields({"mobile": {"amap_api_key": "Bearer amap_secret_token_7788"}})
    public = settings.public()
    assert public["mobile"]["amap_api_key"] == ""
    assert public["mobile"]["amap_api_key_configured"] is True
    assert public["mobile"]["amap_api_key_hint"] == "amap_••••7788"
    assert "amap_secret_token_7788" not in str(public)

    # Blank string preserves stored secret.
    settings.update_fields({"mobile": {"amap_api_key": ""}})
    assert settings["mobile"]["amap_api_key"] == "amap_secret_token_7788"

    # Conflict between new secret and clear flag raises ValueError.
    with pytest.raises(ValueError):
        settings.update_fields({"mobile": {"amap_api_key": "amap_conflict_0000", "clear_amap_api_key": True}})

    # Explicit clear removes secret and does not leak clear_* into persisted JSON.
    settings.update_fields({"mobile": {"clear_amap_api_key": True}})
    assert settings["mobile"]["amap_api_key"] == ""
    assert "clear_amap_api_key" not in settings["mobile"]
    public_after = settings.public()
    assert public_after["mobile"]["amap_api_key_configured"] is False
    assert public_after["mobile"]["amap_api_key_hint"] == ""


def test_image_output_network_download_proxy_hint_and_roundtrip(tmp_path: Path):
    from astrbot_host.native_extensions.image_native.output_configuration import (
        _connection,
        _network,
        public_configuration,
    )
    from astrbot_host.native_extensions.image_native.types import NativeImageError

    class _FakeConfig(dict):
        def save_config(self):
            return True

    plugin = SimpleNamespace(
        data_dir=str(tmp_path),
        context=None,
        config=_FakeConfig(
            {
                "native_v2": {
                    "enabled": True,
                    "output": {
                        "enabled": False,
                        "backend": "auto",
                        "network": {
                            "download_proxy": "http://127.0.0.1:7890",
                            "use_environment_proxy": False,
                        },
                        "endpoints": [],
                    },
                }
            }
        ),
    )
    pub = public_configuration(plugin)
    net = pub["settings"]["network"]
    assert "download_proxy" not in net
    assert net["download_proxy_set"] is True
    assert net["download_proxy_hint"] == "http://127.0.0.1:7890"

    # Round-tripping public network payload preserves stored proxy on blank.
    kept = _network({**net, "download_proxy": ""}, {"download_proxy": "http://127.0.0.1:7890"})
    assert kept["download_proxy"] == "http://127.0.0.1:7890"
    assert "download_proxy_hint" not in kept

    # Explicit clear removes proxy.
    cleared = _network({**net, "clear_download_proxy": True}, {"download_proxy": "http://127.0.0.1:7890"})
    assert cleared["download_proxy"] == ""
    with pytest.raises(NativeImageError):
        _network({"clear_download_proxy": True, "download_proxy": "https://example.org"}, {})
    with pytest.raises(NativeImageError):
        _connection({"clear_api_key": True, "api_key": "new"}, {})


def test_tts_fallback_templates_do_not_copy_live_secrets(monkeypatch):
    import sys
    from astrbot_host import model_api

    api = model_api.ModelWebAPI.__new__(model_api.ModelWebAPI)
    provider = {"id": "voice", "type": "demo", "provider_type": "tts", "api_key": "demo-only-value",
                "proxy": "http://user:demo-password@proxy.example.com:8080"}
    monkeypatch.setitem(sys.modules, "astrbot.core.config.default", None)
    monkeypatch.setattr(model_api, "ensure_breeze_provider", lambda logger: "unavailable")
    monkeypatch.setattr(api, "_provider_manager", lambda: SimpleNamespace(providers_config=[provider]))
    payload = api._tts_provider_payload()
    assert "demo-only-value" not in str(payload)
    assert "demo-password" not in str(payload)
    assert payload["items"][0]["secret_hints"]["proxy"] == "http://••••@proxy.example.com:8080"


def test_tts_provider_update_preserves_on_blank_and_supports_explicit_clear():
    from astrbot_host.model_api import ModelWebAPI
    from companion_v2.execution.models import TaskError

    api = ModelWebAPI.__new__(ModelWebAPI)
    schema_bundle = {
        "by_type": {
            "openai_tts_api": {
                "fields": [
                    {"key": "api_key", "type": "string", "label": "API Key", "secret": True},
                    {"key": "api_base", "type": "string", "label": "API Base", "secret": False},
                ]
            }
        }
    }
    current = {
        "id": "tts-main",
        "type": "openai_tts_api",
        "provider_type": "text_to_speech",
        "enable": True,
        "api_key": "sk-tts-secret-4567",
        "api_base": "https://api.example.com/v1",
    }

    preserved = api._normalized_tts_provider_update(current, {"values": {"api_key": ""}}, schema_bundle)
    assert preserved["api_key"] == "sk-tts-secret-4567"

    with pytest.raises(TaskError) as exc_info:
        api._normalized_tts_provider_update(
            current,
            {"values": {"api_key": "sk-tts-new-9999", "clear_api_key": True}},
            schema_bundle,
        )
    assert exc_info.value.code == "tts_provider_invalid"

    cleared = api._normalized_tts_provider_update(current, {"values": {"clear_api_key": True}}, schema_bundle)
    assert cleared["api_key"] == ""
    with pytest.raises(TaskError):
        api._normalized_tts_provider_update(current, {"values": {"clear_api_key": True, "api_key": "new"}}, schema_bundle)


def test_quota_station_public_dict_exposes_masked_hints_only():
    spec = QuotaStationSpec(
        id="st-1",
        name="Relay",
        adapter_id="newapi",
        base_url="https://relay.example.com",
        auth_token="nap_station_secret_1357",
        proxy_url="http://user:pass@proxy.local:8080",
    )
    pub = spec.to_public_dict()
    assert pub["has_token"] is True
    assert pub["token_hint"] == "nap_••••1357"
    assert pub["has_proxy"] is True
    assert pub["proxy_hint"] == "http://••••@proxy.local:8080"
    assert "nap_station_secret_1357" not in str(pub)
    assert "pass" not in str(pub)


def test_modified_companion_v2_modules_have_zero_host_imports():
    root = Path(__file__).resolve().parents[1]
    for rel in ("companion_v2/secret_mask.py", "companion_v2/decision/store.py", "companion_v2/model_gateway/quota.py"):
        tree = ast.parse((root / rel).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith(("astrbot", "astrbot_host")), f"{rel}: {alias.name}"
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith(("astrbot", "astrbot_host")), f"{rel}: {node.module}"
