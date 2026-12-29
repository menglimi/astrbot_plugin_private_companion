"""语音扩展与实际语音分块、Provider 选择和回退的离线集成测试。"""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from astrbot_host import voice, voice_extensions
from astrbot_host.core_reply_voice import _render_chunk
from companion_v2.conversation.voice_reply import VoiceReplyPolicy
from companion_v2.foundation.refs import ScopeKind

UMO = "qq:FriendMessage:test"
PLUGIN_ID = "test_voice_extension"


def _provider(name, model):
    return SimpleNamespace(
        id=name,
        provider_config={"type": "fishaudio_tts_api", "model": model},
        get_model=lambda: model,
        get_audio=AsyncMock(),
    )


def _render(monkeypatch, *, enabled=True, plugin_id=PLUGIN_ID, shape=True, model="drama-3",
            failover=False, use_default=False, speech="你好呀。"):
    extension = SimpleNamespace(
        eligible_v1=AsyncMock(return_value=True),
        suggest_v1=AsyncMock(return_value={
            "v": 1, "segment_ref": "0:0", "level": 1,
            "drama_cues": ["soft_breath"], "pitch_factor": 1.03,
        }),
    )
    lookup = Mock(return_value=SimpleNamespace(activated=True, star_cls=extension))
    primary = _provider("fish", model)
    providers = {"fish": primary, "backup": _provider("backup", "s2-pro")}
    host = SimpleNamespace(
        get_provider_by_id=providers.get,
        get_all_tts_providers=lambda: list(providers.values()),
        get_using_tts_provider=lambda *a, **kw: primary,
        get_registered_star=lookup,
    )
    event = SimpleNamespace(unified_msg_origin=UMO, get_extra=lambda key, default=None: default)
    task = SimpleNamespace(scope=SimpleNamespace(kind=ScopeKind.PRIVATE, platform="qq", session_id="test"))
    policy = VoiceReplyPolicy(
        generation_mode="model_tag", provider_id="" if use_default else "fish",
        fallback_provider_ids="backup" if failover else "", prosody_enabled=enabled,
        prosody_extension_id=plugin_id, prosody_shape_enabled=shape, prosody_zh_pitch=1.01,
    )
    renderer = voice.NativeVoiceReply(host)
    renderer._synthesize = AsyncMock(side_effect=[None, b"wav"] if failover else [b"wav"])
    process = AsyncMock(return_value=b"processed")
    monkeypatch.setattr(voice, "shape_or_original", process)
    result = asyncio.run(_render_chunk(
        event, task, speech, policy, kind="private", singing=False, renderer=renderer.render,
        segment_index=0, segment_count=1, whole=True,
    ))
    assert result is not None
    sent = [call.args[1] for call in renderer._synthesize.await_args_list]
    return extension, lookup, sent, process


@pytest.mark.parametrize("options", [
    {"enabled": False}, {"plugin_id": ""}, {"model": "s2-pro"}, {"speech": "Hello."},
])
def test_unselected_extensions_never_see_text(monkeypatch, options):
    extension, lookup, sent, _ = _render(monkeypatch, **options)
    lookup.assert_not_called()
    extension.suggest_v1.assert_not_awaited()
    assert sent == [options.get("speech", "你好呀。")]


@pytest.mark.parametrize("use_default", [True, False])
def test_extension_cues_survive_prosody_controls(monkeypatch, use_default):
    extension, lookup, sent, process = _render(monkeypatch, use_default=use_default)
    assert all(args.args == (PLUGIN_ID,) for args in lookup.call_args_list)
    extension.eligible_v1.assert_awaited_once_with(voice_extensions.scope_ref(UMO), 1, "private")
    extension.suggest_v1.assert_awaited_once()
    assert sent == ["[soft breath]你好呀。"]
    assert process.await_args.args[1].pitch == 1.03


def test_extension_cannot_enable_shape(monkeypatch):
    _, _, sent, process = _render(monkeypatch, shape=False)
    assert sent == ["[soft breath]你好呀。"]
    process.assert_not_awaited()


def test_failover_uses_original_pitch_and_no_drama_cues(monkeypatch):
    extension, _, sent, process = _render(monkeypatch, failover=True)
    extension.suggest_v1.assert_awaited_once()
    assert sent == ["[soft breath]你好呀。", "你好呀。"]
    assert process.await_args.args[1].pitch == 1.01


def test_apply_extension_cues_boundaries():
    apply = voice._apply_extension_cues
    assert apply("我……我还可以。继续说。", ["shaky_breath"]) == "我……[shaky breath]我还可以。继续说。"
    assert apply("没有标点的一整句", ["breathing"]) == "[breathing]没有标点的一整句"
    assert apply("你好呀。", ["soft_breath"]) == "[soft breath]你好呀。"
    assert apply("你好呀。", []) == "你好呀。"
    assert apply("第一句。第二句。", ["breathing", "gasp"]) == "[breathing]第一句。[gasp]第二句。"
    assert apply("第一句。第二句。", ["soft_breath", "breathy", "gasp"]) == "[soft breath][breathy]第一句。[gasp]第二句。"
    assert apply("我好想你。晚安", ["soft_breath", "breathy"]) == "[soft breath]我好想你。[breathy]晚安"
    assert apply("晚安，早点睡", ["soft_breath", "breathy"]) == "[soft breath][breathy]晚安，早点睡"
    assert apply("第一句。第二句。第三句。", ["breathing", "gasp"]) == "第一句。[breathing]第二句。[gasp]第三句。"
    assert apply("[轻声。]好。", ["breathy"]) == "[breathy][轻声。]好。"
    assert apply("他说：「你好。」", ["soft_breath"]) == "[soft breath]他说：「你好。」"
    assert apply("他说：「你好。」我也笑了。", ["soft_breath"]) == "他说：「你好。」[soft breath]我也笑了。"
    assert apply('他说:"你好!"我也笑了。', ["soft_breath"]) == '他说:"你好!"[soft breath]我也笑了。'
    assert apply('你好!"真的吗"', ["soft_breath"]) == '你好![soft breath]"真的吗"'
    assert apply("你好！？", ["soft_breath"]) == "[soft breath]你好！？"
    assert apply("嗯……！", ["soft_breath"]) == "[soft breath]嗯……！"
    assert apply("好呀。。", ["soft_breath"]) == "[soft breath]好呀。。"
    assert apply("！？", ["soft_breath"]) == "！？"
    assert apply("你好！？真的吗？", ["soft_breath"]) == "你好！？[soft breath]真的吗？"
    assert apply("Hello!? Really?", ["soft_breath"]) == "Hello!?[soft breath] Really?"
    assert apply("你好呀。[轻声]", ["soft_breath"]) == "[soft breath]你好呀。[轻声]"
    assert apply("……你好。", ["soft_breath"]) == "[soft breath]……你好。"
