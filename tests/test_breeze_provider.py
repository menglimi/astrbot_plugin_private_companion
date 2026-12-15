"""Breeze TTS Provider 适配器与模板注入的离线测试。

宿主 astrbot 包在 pytest 环境里通常不存在，因此这里用伪造的 sys.modules
验证注册分支；模块本身不在顶层导入 astrbot，可以直接 import。
"""

import asyncio
import io
import sys
import types
import wave
from pathlib import Path
from types import SimpleNamespace

import aiohttp
import pytest

from astrbot_host import breeze_provider
from astrbot_host.breeze_audio import BREEZE_FALLBACK_INSTRUCTION, BREEZE_PROVIDER_TYPE
from astrbot_host.breeze_provider import (
    ALLOWED_OUTPUT_FORMATS,
    BREEZE_CLOUD_FIELD_KEYS,
    BREEZE_LOCAL_FIELD_KEYS,
    BREEZE_PROVIDER_TEMPLATE,
    CLOUD_PARAM_KEYS,
    LOCAL_PARAM_KEYS,
    _engine_kind,
    _normalize_output_format,
    _request_params,
    breeze_fields_for_config,
    breeze_label_for_config,
    breeze_template_entries,
    ensure_breeze_provider,
    merge_breeze_template,
)


def test_template_shape_matches_host_default_config_tmpl():
    template = BREEZE_PROVIDER_TEMPLATE
    assert template["type"] == BREEZE_PROVIDER_TYPE == "breezeblue_tts_api"
    assert template["api_key"] == ""
    assert template["api_base"] == "https://api.breeze.blue/v1"
    assert template["breezeblue-tts-voice-id"] == ""
    assert template["model"] == "breeze-tts-2"
    assert template["breezeblue-tts-output-format"] == "wav"
    assert template["breezeblue-tts-language-code"] == "zh"
    # 静态「表演指令」已从 UI 移除；该键只作为逐轮 <pc_instr>…</pc_instr> 说明的运行时通道。
    assert "breezeblue-tts-instructions" not in template
    assert "timeout" not in template  # 合成超时由陪伴插件的「合成超时与保存」接管


def test_merge_is_idempotent_and_shaped_for_the_dashboard():
    templates = []
    assert merge_breeze_template(templates) is True
    assert len(templates) == 2
    cloud, local = templates
    assert {cloud.get("variant"), local.get("variant")} == {"cloud", "local"}
    assert all(entry["type"] == BREEZE_PROVIDER_TYPE for entry in templates)
    assert cloud["name"] == cloud["label"] == "Breeze TTS(API)"
    assert local["name"] == local["label"] == "Breeze TTS(Local)"
    assert cloud["defaults"]["model"] == "breeze-tts-2"
    keys = [field["key"] for field in cloud["fields"]]
    assert keys == list(BREEZE_CLOUD_FIELD_KEYS)
    api_key = next(field for field in cloud["fields"] if field["key"] == "api_key")
    assert api_key["secret"] is True and api_key["default"] == ""
    assert "timeout" not in {field["key"] for field in cloud["fields"]}
    assert "breezeblue-tts-instructions" not in keys
    snapshot = [dict(item) for item in templates]
    assert merge_breeze_template(templates) is False
    assert templates == snapshot


def test_existing_breeze_entry_is_left_untouched():
    templates = [{"type": BREEZE_PROVIDER_TYPE, "name": "第三方 Breeze", "fields": []}]
    snapshot = [dict(item) for item in templates]
    assert merge_breeze_template(templates) is False
    assert templates == snapshot


def test_merge_accepts_dict_shape_and_rejects_unknown_shapes():
    templates = {}
    assert merge_breeze_template(templates) is True
    assert templates["Breeze TTS(API)"]["type"] == BREEZE_PROVIDER_TYPE
    assert templates["Breeze TTS(Local)"]["api_base"] == "http://127.0.0.1:8000/v1"
    assert merge_breeze_template(templates) is False
    for value in (None, "not-a-template", 42, object()):
        assert merge_breeze_template(value) is False


def test_ensure_returns_unavailable_without_astrbot(monkeypatch):
    for name in list(sys.modules):
        if name == "astrbot" or name.startswith("astrbot."):
            monkeypatch.delitem(sys.modules, name, raising=False)
    # The fork's venv has the AstrBot host installed; block the import so the
    # "host package missing" path is exercised regardless of the environment.
    monkeypatch.setitem(sys.modules, "astrbot", None)
    assert ensure_breeze_provider() == "unavailable"


def test_ensure_does_not_reregister_an_existing_type(monkeypatch):
    state = _install_fake_astrbot(monkeypatch, registered=True)
    assert ensure_breeze_provider() == "already"
    assert state["calls"] == []


def test_ensure_registers_once_with_tts_type_and_template_copy(monkeypatch):
    state = _install_fake_astrbot(monkeypatch)
    assert ensure_breeze_provider() == "registered"
    assert len(state["calls"]) == 1
    call = state["calls"][0]
    assert call["name"] == BREEZE_PROVIDER_TYPE
    assert call["provider_type"] is state["ProviderType"].TTS
    assert call["default_config_tmpl"] is not None
    assert call["default_config_tmpl"] == BREEZE_PROVIDER_TEMPLATE
    assert call["default_config_tmpl"] is not BREEZE_PROVIDER_TEMPLATE
    assert BREEZE_PROVIDER_TYPE in state["provider_cls_map"]
    assert ensure_breeze_provider() == "already"
    assert len(state["calls"]) == 1


def test_ensure_swallows_registration_errors(monkeypatch):
    state = _install_fake_astrbot(monkeypatch, register_raises=True)
    warnings = []

    class _Logger:
        def warning(self, *args, **kwargs):
            warnings.append(args)

    assert ensure_breeze_provider(_Logger()) == "failed"
    assert warnings
    assert state["provider_cls_map"] == {}


def _registered_provider_class(monkeypatch):
    state = _install_fake_astrbot(monkeypatch)
    assert ensure_breeze_provider() == "registered"
    return state["provider_cls_map"][BREEZE_PROVIDER_TYPE].cls_type


def _skip_cloud_credential_check(provider):
    """云端请求形状用例只验证契约：显式跳过空凭据前置校验。

    空 api_key / 音色 ID 在真机上会被前置校验拒绝，校验本身由
    test_get_audio_reports_http_errors_and_missing_key 与
    test_test_endpoint_reuses_the_cloud_precheck 覆盖。
    """
    provider._validate_cloud_config = lambda: None
    return provider


def test_provider_defaults_are_read_from_config(monkeypatch):
    provider_cls = _registered_provider_class(monkeypatch)
    provider = provider_cls({}, {})
    assert provider.api_base == "https://api.breeze.blue/v1"
    assert provider.model_id == "breeze-tts-2"
    assert provider.output_format == "wav"
    assert provider.language_code == "zh"
    custom = provider_cls({"api_base": " http://127.0.0.1:8000/v1/ "}, {})
    assert custom.api_base == "http://127.0.0.1:8000/v1"


def test_get_audio_posts_contract_and_writes_temp_file(monkeypatch):
    provider_cls = _registered_provider_class(monkeypatch)
    provider = _skip_cloud_credential_check(provider_cls(
        {"api_key": "", "api_base": "https://example.test/v1/",
         "breezeblue-tts-voice-id": "voice/1",
         "model": "breeze-tts-2", "breezeblue-tts-output-format": "wav",
         "breezeblue-tts-language-code": "ja"}, {}))
    session = _FakeSession(status=200, body=b"RIFFfake-audio")
    provider.client = session
    path = asyncio.run(provider.get_audio("你好"))
    try:
        post = session.posts[0]
        assert post["url"] == "https://example.test/v1/text-to-speech/voice%2F1"
        assert post["params"] == {"output_format": "wav"}
        assert post["json"] == {"text": "你好", "model_id": "breeze-tts-2", "language_code": "ja"}
        # 空 api_key 不发空鉴权头；带密钥时的请求头由真实配置提供。
        assert "xi-api-key" not in post["headers"]
        assert post["allow_redirects"] is False
        assert Path(path).read_bytes() == b"RIFFfake-audio"
        assert Path(path).suffix == ".wav"
    finally:
        Path(path).unlink(missing_ok=True)


def _install_fake_host_temp_path(monkeypatch, directory):
    """伪造 astrbot 的临时目录助手，验证音频落在宿主白名单目录内。"""
    for name in ("astrbot", "astrbot.core", "astrbot.core.utils"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    path_module = types.ModuleType("astrbot.core.utils.astrbot_path")
    path_module.get_astrbot_temp_path = lambda: str(directory)
    monkeypatch.setitem(sys.modules, "astrbot.core.utils.astrbot_path", path_module)


def test_breeze_temp_prefix_is_cleaned_up_after_read():
    """Breeze 落在宿主临时目录的一次性音频，由宿主读完即删。"""
    from astrbot_host.voice import _ONE_SHOT_TTS_TEMP_PREFIXES

    assert "breeze_tts_" in _ONE_SHOT_TTS_TEMP_PREFIXES


def test_audio_file_lands_in_host_temp_dir(monkeypatch, tmp_path):
    """宿主只读取自己的临时目录，写进系统临时目录会被判定为不可读。"""
    provider_cls = _registered_provider_class(monkeypatch)
    _install_fake_host_temp_path(monkeypatch, tmp_path)
    provider = provider_cls({"api_key": "k", "breezeblue-tts-voice-id": "v"}, {})
    provider.client = _FakeSession(status=200, body=b"RIFFfake-audio")
    path = asyncio.run(provider.get_audio("你好"))
    try:
        assert Path(path).parent == Path(tmp_path)
        assert Path(path).name.startswith("breeze_tts_")
        assert Path(path).read_bytes() == b"RIFFfake-audio"
    finally:
        Path(path).unlink(missing_ok=True)


def test_get_audio_reports_http_errors_and_missing_key(monkeypatch):
    provider_cls = _registered_provider_class(monkeypatch)
    provider = provider_cls({"api_key": "fixture-value", "breezeblue-tts-voice-id": "v"}, {})
    provider.client = _FakeSession(status=401, body=b"unauthorized fixture-value")
    try:
        asyncio.run(provider.get_audio("hi"))
    except RuntimeError as error:
        assert "401" in str(error) and "unauthorized" in str(error)
        assert "fixture-value" not in str(error)
    else:
        raise AssertionError("非 200 响应必须抛错")
    bare = provider_cls({}, {})
    try:
        asyncio.run(bare.get_audio("hi"))
    except ValueError as error:
        assert "API Key" in str(error)
    else:
        raise AssertionError("缺 api_key 时必须抛可读错误")


def test_test_endpoint_reuses_the_cloud_precheck(monkeypatch):
    # test() 曾只校验 api_key：缺 voice_id 时「测试通过、合成必失败」。
    provider_cls = _registered_provider_class(monkeypatch)
    bare = provider_cls({"api_key": "key"}, {})
    try:
        asyncio.run(bare.test())
    except ValueError as error:
        assert "音色 ID" in str(error) and "breezeblue-tts-voice-id" in str(error)
    else:
        raise AssertionError("云端缺 voice_id 时 test() 必须与 get_audio 一样报错")
    no_key = provider_cls({"breezeblue-tts-voice-id": "v"}, {})
    try:
        asyncio.run(no_key.test())
    except ValueError as error:
        assert "API Key" in str(error)
    else:
        raise AssertionError("云端缺 api_key 时 test() 必须报错")


def test_test_endpoint_uses_models_route(monkeypatch):
    provider_cls = _registered_provider_class(monkeypatch)
    provider = provider_cls({"api_key": "key", "breezeblue-tts-voice-id": "v"}, {})
    session = _FakeSession(status=200, body=b"[]")
    provider.client = session
    asyncio.run(provider.test())
    assert session.gets[0]["url"] == "https://api.breeze.blue/v1/models"
    provider.client = _FakeSession(status=403, body=b"forbidden")
    try:
        asyncio.run(provider.test())
    except RuntimeError as error:
        assert "403" in str(error)
    else:
        raise AssertionError("非 200 自检必须抛错")


def test_engine_kind_detects_local_and_cloud_addresses():
    for api_base in (
        "http://127.0.0.1:8000/v1",
        "http://127.0.0.1:8000/v1/",
        "127.0.0.1:8000/v1",
        "http://localhost:8000/v1",
        "http://[::1]:8000/v1",
        "http://192.168.1.5:8000/v1",
        "http://10.0.0.7/v1",
        "http://172.20.3.4:8000",
        "http://mac-mini.local:8000/v1",
    ):
        assert _engine_kind(api_base) == "local", api_base
    for api_base in (
        "https://api.breeze.blue/v1",
        "https://breeze.example.com/v1",
        "http://172.32.0.1/v1",
        "",
        None,
        "not a url",
    ):
        assert _engine_kind(api_base) == "cloud", api_base


def test_cloud_params_send_only_explicit_values_and_never_local_keys():
    config = {
        "breezeblue-tts-guidance-scale": "3.5",
        "breezeblue-tts-speed": "1.2",
        "breezeblue-tts-volume": "0.8",
        "breezeblue-tts-use-speaker-boost": True,
        # 本地参数配置了也不能进云端请求体
        "breezeblue-tts-cfg-scale": "2.5",
        "breezeblue-tts-temperature": "0.75",
    }
    params = _request_params(config, "cloud")
    assert params == {
        "guidance_scale": 3.5,
        "speed": 1.2,
        "volume": 0.8,
        "use_speaker_boost": True,
    }
    assert _request_params({}, "cloud") == {}
    assert _request_params({"breezeblue-tts-guidance-scale": ""}, "cloud") == {}
    assert _request_params({"breezeblue-tts-use-speaker-boost": False}, "cloud") == {}


def test_local_params_send_only_explicit_values_and_never_cloud_keys():
    config = {
        "breezeblue-tts-cfg-scale": "2",
        "breezeblue-tts-temperature": "0.75",
        "breezeblue-tts-seed": "47",
        "breezeblue-tts-ref-audio": "/tmp/ref.wav",
        # 云端参数配置了也不能进本地请求体
        "breezeblue-tts-guidance-scale": "3.5",
        "breezeblue-tts-volume": "0.8",
        "breezeblue-tts-use-speaker-boost": True,
    }
    params = _request_params(config, "local")
    assert params == {
        "cfg_scale": 2.0,
        "temperature": 0.75,
        "seed": 47,
        "ref_audio": "/tmp/ref.wav",
    }
    assert _request_params({}, "local") == {}


def test_local_param_values_are_coerced_and_bad_values_are_dropped():
    assert _request_params({"breezeblue-tts-temperature": "0.7"}, "local") == {"temperature": 0.7}
    assert _request_params({"breezeblue-tts-top-k": "40"}, "local") == {"top_k": 40}
    # 坏值不发送，交给引擎默认值
    assert _request_params({"breezeblue-tts-temperature": "abc"}, "local") == {}
    assert _request_params({"breezeblue-tts-top-k": "不是数字"}, "local") == {}
    # 裸原生键写法也可识别
    assert _request_params({"cfg_scale": 2}, "local") == {"cfg_scale": 2.0}

def test_template_and_fields_cover_cloud_and_local_params():
    template = BREEZE_PROVIDER_TEMPLATE
    for name in CLOUD_PARAM_KEYS + LOCAL_PARAM_KEYS:
        key = "breezeblue-tts-" + name.replace("_", "-")
        assert key in template, key
        # 未配置的默认值：数值/字符串为空串，布尔为 False
        assert template[key] in ("", False), key
    fields = {field["key"]: field for field in breeze_provider.BREEZE_PROVIDER_FIELDS}
    for name in CLOUD_PARAM_KEYS:
        field = fields["breezeblue-tts-" + name.replace("_", "-")]
        assert field["group"] == "advanced", name
        assert field["label"] and field["hint"], name
    for name in LOCAL_PARAM_KEYS:
        field = fields["breezeblue-tts-" + name.replace("_", "-")]
        # 页面的分组渲染只认 connection/voice/advanced；本地参数也归到「高级参数」，
        # 否则 group="local" 的字段会被前端整体跳过、用户看不到。
        assert field["group"] == "advanced", name
        assert field["label"] and field["hint"], name
    # 用户可见性回归：本地模板必须有引导强度（cfg_scale）与 seed，云端模板必须有引导强度
    entries = {entry["variant"]: entry for entry in breeze_provider.breeze_template_entries()}
    local_entry = entries["local"]
    local_keys = [field["key"] for field in local_entry["fields"]]
    assert "breezeblue-tts-cfg-scale" in local_keys
    assert "breezeblue-tts-seed" in local_keys
    cloud_entry = entries["cloud"]
    cloud_keys = [field["key"] for field in cloud_entry["fields"]]
    assert "breezeblue-tts-guidance-scale" in cloud_keys
    for entry in (local_entry, cloud_entry):
        assert {field["group"] for field in entry["fields"]} <= {"connection", "voice", "advanced"}
    # 模板默认值必须与字段声明一致（页面新建连接时即取 defaults）
    entry = breeze_provider._breeze_template_entry()
    for field in entry["fields"]:
        assert field["default"] == template[field["key"]]


def test_get_audio_local_engine_sends_native_params_only(monkeypatch):
    provider_cls = _registered_provider_class(monkeypatch)
    provider = provider_cls(
        {
            "api_base": "http://127.0.0.1:8000/v1",
            "breezeblue-tts-voice-id": "",
            "breezeblue-tts-output-format": "wav",
            "breezeblue-tts-cfg-scale": "2",
            "breezeblue-tts-temperature": "0.75",
            "breezeblue-tts-guidance-scale": "3.5",
        },
        {},
    )
    assert provider.engine_kind == "local"
    session = _FakeSession(status=200, body=b"RIFFlocal")
    provider.client = session
    path = asyncio.run(provider.get_audio("你好"))
    try:
        post = session.posts[0]
        assert post["url"] == "http://127.0.0.1:8000/v1/text-to-speech/default"
        body = post["json"]
        assert body["text"] == "你好"
        assert body["cfg_scale"] == 2.0
        assert body["temperature"] == 0.75
        for absent in ("guidance_scale", "volume", "use_speaker_boost"):
            assert absent not in body, absent
        assert "xi-api-key" not in post["headers"]  # 本地引擎无鉴权，空 key 不发空头
        assert Path(path).suffix == ".wav"
    finally:
        Path(path).unlink(missing_ok=True)


def test_get_audio_cloud_engine_sends_official_params_only(monkeypatch):
    provider_cls = _registered_provider_class(monkeypatch)
    provider = _skip_cloud_credential_check(provider_cls(
        {
            "api_key": "",
            "breezeblue-tts-voice-id": "",
            "breezeblue-tts-guidance-scale": "3.5",
            "breezeblue-tts-volume": "0.8",
            "breezeblue-tts-use-speaker-boost": True,
            "breezeblue-tts-cfg-scale": "2",
        },
        {},
    ))
    assert provider.engine_kind == "cloud"
    session = _FakeSession(status=200, body=b"ID3cloud")
    provider.client = session
    path = asyncio.run(provider.get_audio("hi"))
    try:
        body = session.posts[0]["json"]
        # 云端 TtsRequest 是 additionalProperties:false：控制参数只能整包放进
        # voice_settings，平铺在 body 顶层会被服务端 422 拒绝。
        assert body["voice_settings"] == {
            "guidance_scale": 3.5,
            "volume": 0.8,
            "use_speaker_boost": True,
        }
        for absent in ("guidance_scale", "volume", "use_speaker_boost",
                       "cfg_scale", "temperature", "top_p", "seed", "segment"):
            assert absent not in body, absent
    finally:
        Path(path).unlink(missing_ok=True)


def test_cloud_body_has_no_voice_settings_when_nothing_is_configured(monkeypatch):
    # 一个控制参数都没配时，请求体保持改动前的形状：不出现空 voice_settings。
    provider_cls = _registered_provider_class(monkeypatch)
    provider = _skip_cloud_credential_check(
        provider_cls({"api_key": "", "breezeblue-tts-voice-id": ""}, {}))
    session = _FakeSession(status=200, body=b"ID3cloud")
    provider.client = session
    path = asyncio.run(provider.get_audio("hi"))
    try:
        body = session.posts[0]["json"]
        assert "voice_settings" not in body
        assert set(body) == {"text", "model_id", "language_code"}
    finally:
        Path(path).unlink(missing_ok=True)


def test_cloud_voice_settings_holds_only_explicitly_configured_keys(monkeypatch):
    # 只配 guidance_scale + speed 时，voice_settings 恰好这两键，
    # 未配置的 volume / use_speaker_boost 不得出现。
    provider_cls = _registered_provider_class(monkeypatch)
    provider = _skip_cloud_credential_check(provider_cls(
        {
            "api_key": "",
            "breezeblue-tts-voice-id": "",
            "breezeblue-tts-guidance-scale": "3.5",
            "breezeblue-tts-speed": "1.2",
        },
        {},
    ))
    session = _FakeSession(status=200, body=b"ID3cloud")
    provider.client = session
    path = asyncio.run(provider.get_audio("hi"))
    try:
        body = session.posts[0]["json"]
        assert body["voice_settings"] == {"guidance_scale": 3.5, "speed": 1.2}
        for absent in ("guidance_scale", "speed", "volume", "use_speaker_boost"):
            assert absent not in body, absent
    finally:
        Path(path).unlink(missing_ok=True)


def test_local_engine_needs_no_api_key_or_voice_id(monkeypatch):
    provider_cls = _registered_provider_class(monkeypatch)
    provider = provider_cls({"api_base": "http://localhost:8000/v1"}, {})
    session = _FakeSession(status=200, body=b"OK")
    provider.client = session
    path = asyncio.run(provider.get_audio("hi"))
    try:
        assert session.posts[0]["url"].endswith("/text-to-speech/default")
    finally:
        Path(path).unlink(missing_ok=True)
    asyncio.run(provider.test())  # 本地自检同样不需要 key


def test_output_format_is_limited_to_host_recognized_set():
    # 宿主 voice 只认 wav/mp3/ogg/flac；aac/opus/pcm 会落到 unknown 且不可播。
    for value in ("mp3", "wav", "ogg", "flac", "MP3"):
        assert _normalize_output_format(value) in ALLOWED_OUTPUT_FORMATS
    for value in ("aac", "opus", "pcm", "m4a", "nonsense"):
        assert _normalize_output_format(value) == "wav"
    field = next(item for item in breeze_provider.BREEZE_PROVIDER_FIELDS
                 if item["key"] == "breezeblue-tts-output-format")
    assert tuple(field["options"]) == ALLOWED_OUTPUT_FORMATS
    assert "aac" not in field["hint"] and "pcm" not in field["hint"]
    assert all(value in field["hint"] for value in ALLOWED_OUTPUT_FORMATS)


def test_output_format_options_are_normalized_to_value_label_objects():
    # 前端按 option.value / option.label 渲染；纯字符串会显示成 undefined。
    expected = [{"value": value, "label": value} for value in ALLOWED_OUTPUT_FORMATS]
    for entry in breeze_template_entries():
        field = next(item for item in entry["fields"]
                     if item["key"] == "breezeblue-tts-output-format")
        assert all(isinstance(option, dict) for option in field["options"])
        assert all(option["label"] for option in field["options"])
        assert [option["value"] for option in field["options"]] == list(ALLOWED_OUTPUT_FORMATS)
        assert field["options"] == expected
    # 「编辑既有连接」与两个新建模板共用 _field_entry，必须同样是对象数组。
    for config in ({"api_base": "https://api.breeze.blue/v1"},
                   {"api_base": "http://127.0.0.1:8000/v1"}):
        field = next(item for item in breeze_fields_for_config(config)
                     if item["key"] == "breezeblue-tts-output-format")
        assert all(isinstance(option, dict) for option in field["options"])
        assert field["options"] == expected


def test_legacy_instructions_key_is_known_but_not_rendered():
    # 老配置残留的静态值不再出现在任何模板/编辑字段里，也不被当成未知扩展字段。
    assert "breezeblue-tts-instructions" not in BREEZE_CLOUD_FIELD_KEYS
    assert "breezeblue-tts-instructions" not in BREEZE_LOCAL_FIELD_KEYS
    assert "breezeblue-tts-instructions" in breeze_provider.breeze_field_keys()
    for entry in breeze_template_entries():
        assert "breezeblue-tts-instructions" not in {field["key"] for field in entry["fields"]}
    for api_base in ("https://api.breeze.blue/v1", "http://127.0.0.1:8000/v1"):
        fields = breeze_fields_for_config({"api_base": api_base,
                                           "breezeblue-tts-instructions": "整体温柔、亲近。"})
        assert "breezeblue-tts-instructions" not in {field["key"] for field in fields}


def test_fallback_instruction_is_off_by_default(monkeypatch):
    """默认关闭：本轮没有 <pc_instr>…</pc_instr> 说明时 instructions 保持为空，不发该键。"""
    provider_cls = _registered_provider_class(monkeypatch)
    provider = provider_cls({"api_key": ""}, {})
    assert provider.instructions == ""
    assert "instructions" not in provider._payload("你好")


def test_fallback_instruction_fills_empty_instructions_when_enabled(monkeypatch):
    """开关打开且本轮无 <pc_instr>…</pc_instr> 说明：云端/本地都补内置兜底指令。"""
    provider_cls = _registered_provider_class(monkeypatch)
    for config, engine in (
        ({"api_key": "", "breezeblue-tts-fallback-instruction": True}, "cloud"),
        ({"api_base": "http://127.0.0.1:8000/v1",
          "breezeblue-tts-fallback-instruction": True}, "local"),
    ):
        provider = provider_cls(config, {})
        assert provider.engine_kind == engine
        assert provider.instructions == BREEZE_FALLBACK_INSTRUCTION
        # 兜底指令是普通 instructions：云端进 _payload，本地 JSON/multipart 也读同一字段。
        assert provider._payload("你好")["instructions"] == BREEZE_FALLBACK_INSTRUCTION


def test_model_instruction_wins_over_fallback(monkeypatch):
    """开关打开但本轮模型写了 <pc_instr>…</pc_instr> 说明：以模型指令为准，不被兜底覆盖。"""
    provider_cls = _registered_provider_class(monkeypatch)
    provider = provider_cls(
        {
            "api_key": "",
            "breezeblue-tts-fallback-instruction": True,
            "breezeblue-tts-instructions": "压低声音，语速偏慢。",
        },
        {},
    )
    assert provider.instructions == "压低声音，语速偏慢。"
    assert provider._payload("你好")["instructions"] == "压低声音，语速偏慢。"


def test_fallback_instruction_field_is_advanced_on_both_templates():
    """开关字段：高级参数组、云端/本地模板都有、默认 False。"""
    field = next(item for item in breeze_provider.BREEZE_PROVIDER_FIELDS
                 if item["key"] == "breezeblue-tts-fallback-instruction")
    assert field["group"] == "advanced"
    assert field["type"] == "bool"
    assert field["label"] and field["hint"]
    assert "breezeblue-tts-fallback-instruction" in BREEZE_CLOUD_FIELD_KEYS
    assert "breezeblue-tts-fallback-instruction" in BREEZE_LOCAL_FIELD_KEYS
    assert BREEZE_PROVIDER_TEMPLATE["breezeblue-tts-fallback-instruction"] is False
    for entry in breeze_template_entries():
        keyed = {item["key"]: item for item in entry["fields"]}
        assert keyed["breezeblue-tts-fallback-instruction"]["default"] is False
        assert entry["defaults"]["breezeblue-tts-fallback-instruction"] is False


def test_terminate_closes_override_clone_sessions(monkeypatch):
    provider_cls = _registered_provider_class(monkeypatch)
    prototype = provider_cls({"api_key": "k", "breezeblue-tts-voice-id": "v"}, {})
    prototype.client = _FakeSession()
    prototype_session = prototype.client
    clone = provider_cls({"api_key": "k", "breezeblue-tts-voice-id": "v",
                          "breezeblue-tts-instructions": "轻一点。"}, {})
    clone.client = _FakeSession()
    clone_session = clone.client
    prototype._tts_override_clones = {("", "", "轻一点。"): clone}
    asyncio.run(prototype.terminate())
    assert getattr(prototype_session, "closed", False) is True
    assert getattr(clone_session, "closed", False) is True
    assert clone.client is None and prototype.client is None
    assert prototype._tts_override_clones == {}


class _FakeResponse:
    def __init__(self, status, body, headers=None):
        self.status = status
        self.headers = dict(headers or {})
        self._body = body

    @property
    def content(self):
        return self

    async def iter_chunked(self, size):
        for offset in range(0, len(self._body), size):
            yield self._body[offset:offset + size]

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc_info):
        return False


class _FakeSession:
    def __init__(self, status=200, body=b"", headers=None):
        self.status = status
        self.body = body
        self.headers = dict(headers or {})
        self.posts = []
        self.gets = []

    def post(self, url, **kwargs):
        self.posts.append({"url": url, **kwargs})
        return _FakeResponse(self.status, self.body, self.headers)

    def get(self, url, **kwargs):
        self.gets.append({"url": url, **kwargs})
        return _FakeResponse(self.status, self.body, self.headers)

    async def close(self):
        self.closed = True


def _install_fake_astrbot(monkeypatch, *, registered=False, register_raises=False):
    """伪造 astrbot.core.provider 的最小模块树，不触碰真实宿主包。"""
    calls = []
    provider_cls_map = {}

    class ProviderType:
        TEXT_TO_SPEECH = "text_to_speech"
        TTS = "text_to_speech"

    class TTSProvider:
        def __init__(self, provider_config, provider_settings):
            self.provider_config = provider_config
            self.provider_settings = provider_settings
            self.request_headers = {}
            self.model_name = ""

        def set_model(self, model_name):
            self.model_name = model_name

    def register_provider_adapter(provider_type_name, desc, provider_type=None,
                                  default_config_tmpl=None, provider_display_name=None):
        calls.append({"name": provider_type_name, "desc": desc,
                      "provider_type": provider_type,
                      "default_config_tmpl": default_config_tmpl,
                      "provider_display_name": provider_display_name})
        if register_raises:
            raise ValueError("检测到大模型提供商适配器已经注册")

        def decorator(cls):
            provider_cls_map[provider_type_name] = SimpleNamespace(
                cls_type=cls, provider_type=provider_type,
                default_config_tmpl=default_config_tmpl)
            return cls

        return decorator

    if registered:
        provider_cls_map[BREEZE_PROVIDER_TYPE] = object()

    astrbot = types.ModuleType("astrbot")
    core = types.ModuleType("astrbot.core")
    provider_pkg = types.ModuleType("astrbot.core.provider")
    register_module = types.ModuleType("astrbot.core.provider.register")
    register_module.provider_cls_map = provider_cls_map
    register_module.register_provider_adapter = register_provider_adapter
    provider_module = types.ModuleType("astrbot.core.provider.provider")
    provider_module.TTSProvider = TTSProvider
    entities_module = types.ModuleType("astrbot.core.provider.entities")
    entities_module.ProviderType = ProviderType
    astrbot.core = core
    core.provider = provider_pkg
    provider_pkg.register = register_module
    provider_pkg.provider = provider_module
    provider_pkg.entities = entities_module
    for name, module in (
        ("astrbot", astrbot),
        ("astrbot.core", core),
        ("astrbot.core.provider", provider_pkg),
        ("astrbot.core.provider.register", register_module),
        ("astrbot.core.provider.provider", provider_module),
        ("astrbot.core.provider.entities", entities_module),
    ):
        monkeypatch.setitem(sys.modules, name, module)
    return {"calls": calls, "provider_cls_map": provider_cls_map, "ProviderType": ProviderType}


def _breeze_param_names(keys):
    """模板里的 breezeblue-tts-* 字段 → 引擎请求参数名。"""
    return {
        key[len("breezeblue-tts-"):].replace("-", "_")
        for key in keys
        if key.startswith("breezeblue-tts-")
    }


def test_two_creation_templates_only_carry_their_own_fields():
    cloud, local = breeze_template_entries()
    assert cloud["defaults"]["api_base"] == "https://api.breeze.blue/v1"
    assert local["defaults"]["api_base"] == "http://127.0.0.1:8000/v1"
    cloud_keys = {field["key"] for field in cloud["fields"]}
    local_keys = {field["key"] for field in local["fields"]}
    assert cloud_keys == set(BREEZE_CLOUD_FIELD_KEYS)
    assert local_keys == set(BREEZE_LOCAL_FIELD_KEYS)
    # 云端专属：鉴权、音色与官方参数
    assert {"api_key", "breezeblue-tts-voice-id"} <= cloud_keys
    for name in CLOUD_PARAM_KEYS:
        assert "breezeblue-tts-" + name.replace("_", "-") in cloud_keys
    # 本地模板没有鉴权与音色 ID，只有引擎原生参数
    assert "api_key" not in local_keys
    assert "breezeblue-tts-voice-id" not in local_keys
    local_only = set(LOCAL_PARAM_KEYS) - set(CLOUD_PARAM_KEYS)
    for name in local_only:
        assert "breezeblue-tts-" + name.replace("_", "-") in local_keys
    # 两套模板不交叉：云端不含本地专属参数，本地不含云端参数（speed 也只在云端模板里）。
    assert cloud_keys & {"breezeblue-tts-" + name.replace("_", "-") for name in local_only} == set()
    assert local_keys & {
        "breezeblue-tts-" + name.replace("_", "-") for name in CLOUD_PARAM_KEYS
    } == set()
    # 每个字段的 default 与模板 defaults 一致（新建时直接预填）
    for entry in (cloud, local):
        for field in entry["fields"]:
            assert field["default"] == entry["defaults"][field["key"]]


def test_template_field_names_stay_inside_the_request_param_contract():
    # 模板字段名必须与 _request_params 的两套契约兼容，否则选了模板也发不出去。
    cloud, local = breeze_template_entries()
    cloud_names = _breeze_param_names({field["key"] for field in cloud["fields"]})
    local_names = _breeze_param_names({field["key"] for field in local["fields"]})
    # fallback_instruction 是插件侧开关（不是引擎参数），不参与两套参数契约。
    payload_only = {"voice_id", "output_format", "language_code", "instructions",
                    "fallback_instruction"}
    assert cloud_names & set(CLOUD_PARAM_KEYS) == set(CLOUD_PARAM_KEYS)
    assert cloud_names - payload_only <= set(CLOUD_PARAM_KEYS)
    # 两套契约不交叉（本地模板已移除 speed）。
    assert local_names & set(CLOUD_PARAM_KEYS) == set()
    assert local_names - payload_only <= set(LOCAL_PARAM_KEYS)


def test_local_template_has_no_speed_or_mlx_only_fields():
    cloud, local = breeze_template_entries()
    cloud_keys = {field["key"] for field in cloud["fields"]}
    local_keys = {field["key"] for field in local["fields"]}
    # 语速已从本地模板移除；云端模板仍保留官方 speed。
    assert "breezeblue-tts-speed" not in local_keys
    assert "breezeblue-tts-speed" not in local["defaults"]
    assert "breezeblue-tts-speed" in cloud_keys
    # 本地保留的四个采样参数与 seed 都在，且说明写明支持范围。
    hints = {field["key"]: field["hint"] for field in local["fields"]}
    for name in ("temperature", "top_p", "top_k", "max_tokens"):
        key = "breezeblue-tts-" + name.replace("_", "-")
        assert key in local_keys
        assert "仅 mlx 社区版支持" in hints[key], key
    assert "两版都支持" in hints["breezeblue-tts-seed"]


def test_template_hints_match_deployment_shape():
    cloud, local = breeze_template_entries()
    # 云端模板说明不提本地部署。
    assert "本地" not in cloud["hint"] and "mlx" not in cloud["hint"]
    assert "官方开源仓库" not in cloud["hint"]
    # 本地部署说明写清 Windows / macOS 各自的推荐实现。
    assert "Windows" in local["hint"] and "macOS" in local["hint"]
    assert "breezeblue-ai/breeze-tts" in local["hint"] and "mlx" in local["hint"]
    # 两套模板都有兜底表演指令，默认关闭，说明写「推荐开启」。
    for entry in (cloud, local):
        keys = {field["key"] for field in entry["fields"]}
        assert "breezeblue-tts-fallback-instruction" in keys
        fallback = next(item for item in entry["fields"]
                        if item["key"] == "breezeblue-tts-fallback-instruction")
        assert fallback["default"] is False
        assert "推荐开启" in fallback["hint"] and "默认关闭" in fallback["hint"]
    # 引导强度字段写清推荐范围与默认值。
    cloud_hints = {field["key"]: field["hint"] for field in cloud["fields"]}
    local_hints = {field["key"]: field["hint"] for field in local["fields"]}
    assert "推荐范围 2–5" in cloud_hints["breezeblue-tts-guidance-scale"]
    assert "默认 1.0" in cloud_hints["breezeblue-tts-guidance-scale"]
    assert "推荐范围 2–5" in local_hints["breezeblue-tts-cfg-scale"]
    assert "默认 1.0" in local_hints["breezeblue-tts-cfg-scale"]


def test_legacy_merged_config_still_splits_by_api_base_and_merges_idempotently():
    # 旧合并配置（两套字段都在）继续按 api_base 分流，缺省字段不报错。
    legacy = {
        "api_base": "http://127.0.0.1:8000/v1",
        "breezeblue-tts-cfg-scale": "2",
        "breezeblue-tts-guidance-scale": "3.5",
        "breezeblue-tts-speed": "1.1",
    }
    assert _request_params(legacy, _engine_kind(legacy["api_base"])) == {"cfg_scale": 2.0}
    cloud = {**legacy, "api_base": "https://api.breeze.blue/v1"}
    assert _request_params(cloud, _engine_kind(cloud["api_base"])) == {"guidance_scale": 3.5, "speed": 1.1}
    # 编辑区：本地连接只展示本地模板字段，但被赋值过的云端参数仍保留可见
    local_fields = {field["key"] for field in breeze_fields_for_config(legacy)}
    assert "breezeblue-tts-cfg-scale" in local_fields
    assert "breezeblue-tts-guidance-scale" in local_fields
    clean_local = {key: value for key, value in legacy.items() if key != "breezeblue-tts-guidance-scale"}
    clean_fields = {field["key"] for field in breeze_fields_for_config(clean_local)}
    assert "breezeblue-tts-guidance-scale" not in clean_fields
    assert breeze_label_for_config(legacy) == "Breeze TTS(Local)"
    assert breeze_label_for_config(cloud) == "Breeze TTS(API)"
    # 旧合并模板已存在时，合并函数保持原样（幂等），不会重复注入两个新模板
    existing = [{"type": BREEZE_PROVIDER_TYPE, "name": "旧合并模板", "fields": []}]
    snapshot = [dict(item) for item in existing]
    assert merge_breeze_template(existing) is False
    assert existing == snapshot


# ---------------------------------------------------------------------------
# 本地引擎的两种实现（官方开源仓库 / 本机 MLX 封装）：自动探测与两条传输路径
# ---------------------------------------------------------------------------

class _BytesWriter:
    """收集 multipart 字节的伪 writer（aiohttp Payload 只要求 write/write_eof）。"""

    def __init__(self):
        self.buffer = bytearray()

    async def write(self, data):
        self.buffer.extend(data)

    async def write_eof(self):
        pass


class _FakeRouteSession(_FakeSession):
    """按路由返回不同响应的 fake 会话：探测 GET /model 与合成 POST 响应不同。"""

    def __init__(self, routes):
        super().__init__()
        self.routes = list(routes)

    def _response(self, method, url):
        for route in self.routes:
            route_method, suffix, status, body = route[:4]
            headers = route[4] if len(route) > 4 else None
            if route_method == method and url.endswith(suffix):
                return _FakeResponse(status, body, headers)
        return _FakeResponse(404, b"not found")

    def get(self, url, **kwargs):
        self.gets.append({"url": url, **kwargs})
        return self._response("GET", url)

    def post(self, url, **kwargs):
        self.posts.append({"url": url, **kwargs})
        return self._response("POST", url)


def _multipart_body(form) -> bytes:
    """把 aiohttp FormData 序列化成 multipart 字节，便于断言字段名与文件部件。"""

    writer = _BytesWriter()

    async def _encode():
        await form().write(writer)

    asyncio.run(_encode())
    return bytes(writer.buffer)


class _ConcurrencyResponse:
    """统计 async with 进入/退出时的并发数，用于验证官方锁是否真的串行化。"""

    def __init__(self, session, inner):
        self._session = session
        self._inner = inner

    async def __aenter__(self):
        self._session.active += 1
        self._session.max_active = max(self._session.max_active, self._session.active)
        # 给另一路请求进入的机会：锁生效时它被挡在锁外，max_active 保持 1。
        await asyncio.sleep(0.02)
        return self

    async def __aexit__(self, *exc_info):
        self._session.active -= 1
        return False

    @property
    def status(self):
        return self._inner.status

    @property
    def headers(self):
        return self._inner.headers

    @property
    def content(self):
        return self._inner.content


class _ConcurrencySession(_FakeRouteSession):
    """记录 POST 请求实际最大并发数的 fake 会话。"""

    def __init__(self, routes):
        super().__init__(routes)
        self.active = 0
        self.max_active = 0

    def post(self, url, **kwargs):
        self.posts.append({"url": url, **kwargs})
        return _ConcurrencyResponse(self, self._response("POST", url))


def test_local_official_engine_probes_model_and_posts_multipart_pcm(monkeypatch):
    """探测命中 GET /model ⇒ 官方仓库：multipart /audio/speech + 裸 PCM 包 wav。"""
    provider_cls = _registered_provider_class(monkeypatch)
    provider = provider_cls(
        {
            "api_base": "http://127.0.0.1:8000/v1",
            "breezeblue-tts-output-format": "mp3",
            "breezeblue-tts-instructions": "轻一点。",
            "breezeblue-tts-cfg-scale": "2",
            "breezeblue-tts-seed": "47",
            "breezeblue-tts-temperature": "0.75",  # 本地高级参数：official 路径也随表单发出
        },
        {},
    )
    pcm = bytes(range(256)) * 4
    session = _FakeRouteSession([
        ("GET", "/model", 200,
         b'{"model": "breeze-tts", "frame_rate": 12.5, "model_digest": "digest-abc"}'),
        ("POST", "/audio/speech", 200, pcm, {"X-Sample-Rate": "24000"}),
    ])
    provider.client = session
    path = asyncio.run(provider.get_audio("你好"))
    try:
        assert provider._local_impl == "official"
        assert [get["url"] for get in session.gets] == [
            "http://127.0.0.1:8000/v1/model"]
        post = session.posts[0]
        assert post["url"] == "http://127.0.0.1:8000/v1/audio/speech"
        assert "xi-api-key" not in post["headers"]  # 官方实现无鉴权，空 key 不发空头
        assert "Content-Type" not in post["headers"]  # multipart 边界由 aiohttp 生成
        assert isinstance(post["data"], aiohttp.FormData)
        assert post["data"].is_multipart is True
        body = _multipart_body(post["data"])
        for field in (
            b'name="text"',
            b'name="instruction"',
            b'name="cfg_scale"',
            b'name="seed"',
            b'name="temperature"',  # 本机 MLX 封装也走 official 路径，本地参数不能丢
        ):
            assert field in body, field
        assert "轻一点。".encode() in body
        assert b"2.0" in body and b"47" in body and b"0.75" in body
        wav = Path(path).read_bytes()
        assert wav[:4] == b"RIFF" and wav[8:12] == b"WAVE"
        with wave.open(io.BytesIO(wav), "rb") as handle:
            assert handle.getnchannels() == 1  # mono
            assert handle.getsampwidth() == 2  # 16-bit
            assert handle.getframerate() == 24000
            # data 长度 = 裸 PCM 长度
            assert handle.readframes(handle.getnframes()) == pcm
        assert Path(path).suffix == ".wav"  # 官方固定 PCM，落盘一律 wav
    finally:
        Path(path).unlink(missing_ok=True)


def test_official_form_values_send_every_local_param_except_ref_pair():
    """官方 multipart 表单：除 ref_audio/ref_text 外，本地参数全部作为文本字段发出。

    官方 FastAPI 只读取声明过的表单字段，未声明字段静默忽略；mlx 社区版也提供
    GET /model（会被判为 official），需要 temperature/top_p/top_k 等参数，
    所以不能按官方字段名过滤。数值统一转成 str；ref_audio 走文件上传、ref_text 受
    成对规则约束，两者都不在这里作为文本字段发送。
    """
    params = {
        "cfg_scale": 2.0,
        "temperature": 0.75,
        "top_p": 0.9,
        "top_k": 40,
        "max_tokens": 2048,
        "seed": 47,
        "ref_audio": "/tmp/ref.wav",  # 文件上传，不是文本字段
        "ref_text": "参考文本",  # 由成对规则单独决定
    }
    values = breeze_provider._official_form_values(
        "正文", "轻一点。", params, "参考文本")
    assert values["text"] == "正文"
    assert values["instruction"] == "轻一点。"
    assert values["ref_text"] == "参考文本"
    assert "ref_audio" not in values
    for key in (
        "cfg_scale", "temperature", "top_p", "top_k", "max_tokens", "seed",
    ):
        assert values[key] == str(params[key]), key  # 数值/布尔统一 str()
    # 成对规则未通过时（ref_text 为空）不能单独发出 ref_text/ref_audio。
    without_pair = breeze_provider._official_form_values("正文", "", params, "")
    assert "ref_text" not in without_pair
    assert "ref_audio" not in without_pair


def test_local_mlx_engine_keeps_json_transport_when_model_probe_404s(monkeypatch):
    """探测 404 ⇒ MLX 封装：保持原有 JSON /text-to-speech/{voice_id} 路径（回归）。"""
    provider_cls = _registered_provider_class(monkeypatch)
    provider = provider_cls(
        {
            "api_base": "http://127.0.0.1:8000/v1",
            "breezeblue-tts-output-format": "wav",
            "breezeblue-tts-cfg-scale": "2",
        },
        {},
    )
    session = _FakeRouteSession([
        ("GET", "/model", 404, b"not found"),
        ("POST", "/text-to-speech/default", 200, b"RIFFmlx"),
    ])
    provider.client = session
    path = asyncio.run(provider.get_audio("你好"))
    try:
        assert provider._local_impl == "mlx"
        assert session.gets[0]["url"] == "http://127.0.0.1:8000/v1/model"
        post = session.posts[0]
        assert post["url"] == "http://127.0.0.1:8000/v1/text-to-speech/default"
        assert post["json"]["cfg_scale"] == 2.0
        assert post["json"]["text"] == "你好"
        assert post["params"] == {"output_format": "wav"}
        assert Path(path).read_bytes() == b"RIFFmlx"
    finally:
        Path(path).unlink(missing_ok=True)


def test_official_sample_rate_comes_from_x_sample_rate_not_frame_rate(monkeypatch):
    """采样率取响应头 X-Sample-Rate；/model 的 frame_rate(12.5) 是 codec 帧率，不能用。"""
    provider_cls = _registered_provider_class(monkeypatch)
    provider = provider_cls({"api_base": "http://127.0.0.1:8000/v1"}, {})
    pcm = b"\x01\x02" * 100
    session = _FakeRouteSession([
        ("GET", "/model", 200, b'{"frame_rate": 12.5, "model_digest": "d1"}'),
        ("POST", "/audio/speech", 200, pcm, {"X-Sample-Rate": "48000"}),
    ])
    provider.client = session
    path = asyncio.run(provider.get_audio("hi"))
    try:
        with wave.open(io.BytesIO(Path(path).read_bytes()), "rb") as handle:
            assert handle.getframerate() == 48000  # 不是 12.5、也不是 24000
            assert handle.readframes(handle.getnframes()) == pcm
    finally:
        Path(path).unlink(missing_ok=True)


def test_official_missing_or_invalid_x_sample_rate_falls_back_to_24000(monkeypatch):
    """合成响应没有 X-Sample-Rate（或值非法）时，wav 采样率回落 24000。"""
    for bad in (None, "", "abc", 0, -1, False):
        assert breeze_provider._normalize_sample_rate(bad) == 24000
    assert breeze_provider._normalize_sample_rate("48000") == 48000

    provider_cls = _registered_provider_class(monkeypatch)
    pcm = b"\x01\x02" * 100
    for headers in ({}, {"X-Sample-Rate": "not-a-number"}):
        provider = provider_cls({"api_base": "http://127.0.0.1:8000/v1"}, {})
        session = _FakeRouteSession([
            ("GET", "/model", 200, b'{"frame_rate": 12.5, "model_digest": "d1"}'),
            ("POST", "/audio/speech", 200, pcm, headers),
        ])
        provider.client = session
        path = asyncio.run(provider.get_audio("hi"))
        try:
            with wave.open(io.BytesIO(Path(path).read_bytes()), "rb") as handle:
                assert handle.getframerate() == 24000
                assert handle.readframes(handle.getnframes()) == pcm
        finally:
            Path(path).unlink(missing_ok=True)


def test_probe_falls_back_to_mlx_for_200_json_without_official_markers(monkeypatch):
    """GET /model 200 但 JSON 不含 frame_rate/model_digest ⇒ 不能误判 official。"""
    provider_cls = _registered_provider_class(monkeypatch)
    provider = provider_cls(
        {"api_base": "http://127.0.0.1:8000/v1",
         "breezeblue-tts-output-format": "wav"},
        {},
    )
    session = _FakeRouteSession([
        ("GET", "/model", 200, b'{"name": "some-other-service"}'),
        ("POST", "/text-to-speech/default", 200, b"RIFFmlx"),
    ])
    provider.client = session
    path = asyncio.run(provider.get_audio("hi"))
    try:
        assert provider._local_impl == "mlx"
        assert session.posts[0]["url"] == (
            "http://127.0.0.1:8000/v1/text-to-speech/default")
    finally:
        Path(path).unlink(missing_ok=True)


def test_cloud_api_base_never_probes_the_local_impl(monkeypatch):
    """云端 api_base 不触发能力探测：合成与自检都不应出现 GET /model。"""
    provider_cls = _registered_provider_class(monkeypatch)
    provider = _skip_cloud_credential_check(
        provider_cls({"api_key": "", "breezeblue-tts-voice-id": ""}, {}))
    session = _FakeSession(status=200, body=b"ID3cloud")
    provider.client = session
    path = asyncio.run(provider.get_audio("hi"))
    try:
        assert provider._local_impl is None
        assert session.gets == []  # 云端路径一行都不变
        # 空音色 ID 走端点内置的 "default" 占位，路径仍落在 /text-to-speech/ 下。
        assert session.posts[0]["url"].endswith("/text-to-speech/default")
    finally:
        Path(path).unlink(missing_ok=True)
    session2 = _FakeSession(status=200, body=b"[]")
    provider.client = session2
    asyncio.run(provider.test())
    assert [get["url"] for get in session2.gets] == [
        "https://api.breeze.blue/v1/models"]


def test_official_ref_audio_is_uploaded_only_when_the_file_exists(monkeypatch, tmp_path):
    """官方实现收 ref_audio 文件：成对配置且文件存在才上传；文件不存在则两者都不发。"""
    provider_cls = _registered_provider_class(monkeypatch)
    ref_path = tmp_path / "ref.wav"
    ref_path.write_bytes(b"RIFFrefdata")
    provider = provider_cls(
        {
            "api_base": "http://127.0.0.1:8000/v1",
            "breezeblue-tts-ref-audio": str(ref_path),
            "breezeblue-tts-ref-text": "参考文本",
        },
        {},
    )
    session = _FakeRouteSession([
        ("GET", "/model", 200, b'{"frame_rate": 12.5, "model_digest": "d1"}'),
        ("POST", "/audio/speech", 200, b"\x00\x00", {"X-Sample-Rate": "16000"}),
    ])
    provider.client = session
    path = asyncio.run(provider.get_audio("hi"))
    try:
        form = session.posts[0]["data"]
        fields = {
            type_options["name"]: (type_options, headers, value)
            for type_options, headers, value in form._fields
        }
        assert set(fields) == {"text", "ref_audio", "ref_text"}
        type_options, headers, value = fields["ref_audio"]
        assert type_options["filename"] == "ref.wav"
        assert headers["Content-Type"] == "audio/wav"
        assert value.closed is True  # 请求结束后关闭，不泄漏文件句柄
        with wave.open(io.BytesIO(Path(path).read_bytes()), "rb") as handle:
            assert handle.getframerate() == 16000
    finally:
        Path(path).unlink(missing_ok=True)

    # 成对配置但音频文件不存在：不能把路径字符串当 ref_audio 发，ref_text 也不能单发。
    missing = provider_cls(
        {
            "api_base": "http://127.0.0.1:8000/v1",
            "breezeblue-tts-ref-audio": str(tmp_path / "nope.wav"),
            "breezeblue-tts-ref-text": "参考文本",
        },
        {},
    )
    session2 = _FakeRouteSession([
        ("GET", "/model", 200, b'{"frame_rate": 12.5, "model_digest": "d1"}'),
        ("POST", "/audio/speech", 200, b"\x00\x00", {"X-Sample-Rate": "24000"}),
    ])
    missing.client = session2
    path2 = asyncio.run(missing.get_audio("hi"))
    try:
        body = _multipart_body(session2.posts[0]["data"])
        assert b"ref_audio" not in body
        assert b"ref_text" not in body
    finally:
        Path(path2).unlink(missing_ok=True)


def test_official_ref_audio_and_ref_text_must_be_paired(monkeypatch, tmp_path):
    """官方要求 ref_audio/ref_text 成对：只配其一时两个都不发（不抛错）。"""
    provider_cls = _registered_provider_class(monkeypatch)
    ref_path = tmp_path / "ref.wav"
    ref_path.write_bytes(b"RIFFref")
    for config in (
        {"breezeblue-tts-ref-text": "只有文本"},
        {"breezeblue-tts-ref-audio": str(ref_path)},
    ):
        provider = provider_cls(
            {"api_base": "http://127.0.0.1:8000/v1", **config}, {})
        session = _FakeRouteSession([
            ("GET", "/model", 200, b'{"frame_rate": 12.5, "model_digest": "d1"}'),
            ("POST", "/audio/speech", 200, b"\x00\x00", {"X-Sample-Rate": "24000"}),
        ])
        provider.client = session
        path = asyncio.run(provider.get_audio("hi"))
        try:
            body = _multipart_body(session.posts[0]["data"])
            assert b"ref_audio" not in body, config
            assert b"ref_text" not in body, config
        finally:
            Path(path).unlink(missing_ok=True)


def test_official_test_endpoint_uses_the_model_route(monkeypatch):
    """官方实现「测试连接」走 GET /model：探测命中即通过，且每实例只探一次。"""
    provider_cls = _registered_provider_class(monkeypatch)
    provider = provider_cls({"api_base": "http://127.0.0.1:8000/v1"}, {})
    session = _FakeRouteSession(
        [("GET", "/model", 200, b'{"frame_rate": 12.5, "model_digest": "d1"}')])
    provider.client = session
    asyncio.run(provider.test())
    asyncio.run(provider.test())  # 第二次复用缓存的探测结果
    assert [get["url"] for get in session.gets] == [
        "http://127.0.0.1:8000/v1/model"]
    assert session.posts == []


def test_official_synthesis_is_serialized_by_the_per_loop_lock(monkeypatch):
    """官方服务单并发：插件两路并发 chunk 合成时，被模块级按 loop 的锁串行化。"""
    provider_cls = _registered_provider_class(monkeypatch)
    provider = provider_cls({"api_base": "http://127.0.0.1:8000/v1"}, {})
    session = _ConcurrencySession([
        ("GET", "/model", 200, b'{"frame_rate": 12.5, "model_digest": "d1"}'),
        ("POST", "/audio/speech", 200, b"\x00\x00\x01\x00",
         {"X-Sample-Rate": "24000"}),
    ])
    provider.client = session

    async def _two_chunks():
        return await asyncio.gather(
            provider.get_audio("第一段"), provider.get_audio("第二段"))

    paths = asyncio.run(_two_chunks())
    try:
        assert provider._local_impl == "official"
        assert len(session.posts) == 2
        assert session.max_active == 1  # 锁把两路 official 请求排成先后
    finally:
        for path in paths:
            Path(path).unlink(missing_ok=True)


def test_mlx_and_cloud_synthesis_are_not_serialized(monkeypatch):
    """mlx 与云端路径不加官方锁：两路并发可以同时进行。"""
    provider_cls = _registered_provider_class(monkeypatch)

    async def _two(call):
        return await asyncio.gather(call("a"), call("b"))

    mlx = provider_cls({"api_base": "http://127.0.0.1:8000/v1"}, {})
    mlx_session = _ConcurrencySession([
        ("GET", "/model", 404, b"not found"),
        ("POST", "/text-to-speech/default", 200, b"RIFFmlx"),
    ])
    mlx.client = mlx_session
    mlx_paths = asyncio.run(_two(mlx.get_audio))
    try:
        assert mlx._local_impl == "mlx"
        assert mlx_session.max_active == 2
    finally:
        for path in mlx_paths:
            Path(path).unlink(missing_ok=True)

    cloud = provider_cls({"api_key": "k", "breezeblue-tts-voice-id": "v"}, {})
    cloud_session = _ConcurrencySession([
        ("POST", "/text-to-speech/v", 200, b"ID3cloud"),
    ])
    cloud.client = cloud_session
    cloud_paths = asyncio.run(_two(cloud.get_audio))
    try:
        assert cloud_session.max_active == 2
    finally:
        for path in cloud_paths:
            Path(path).unlink(missing_ok=True)


def test_official_409_keeps_the_body_and_does_not_retry(monkeypatch):
    """官方忙时 409：错误信息保留响应体，且不静默重试。"""
    provider_cls = _registered_provider_class(monkeypatch)
    provider = provider_cls({"api_base": "http://127.0.0.1:8000/v1"}, {})
    busy = b'{"detail": "An inference request is already running"}'
    session = _FakeRouteSession([
        ("GET", "/model", 200, b'{"frame_rate": 12.5, "model_digest": "d1"}'),
        ("POST", "/audio/speech", 409, busy),
    ])
    provider.client = session
    with pytest.raises(RuntimeError) as excinfo:
        asyncio.run(provider.get_audio("hi"))
    message = str(excinfo.value)
    assert "409" in message
    assert "An inference request is already running" in message
    assert len(session.posts) == 1  # 只打一次，不静默重试
