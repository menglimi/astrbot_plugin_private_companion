"""Breeze direction gating, mirroring the FishAudio direction contract."""

import asyncio
import re

from astrbot_host.breeze_audio import BREEZE_PROVIDER_TYPE, is_breeze, breeze_direction
from astrbot_host.fish_audio import _direction_for, provider_direction
from companion_v2.conversation.voice_reply import VoiceReplyPolicy
from companion_v2.system_prompts.catalog import BREEZE_DIRECTION, DRAMA_DIRECTION


def _policy(mode):
    return VoiceReplyPolicy(generation_mode="model_tag", direction_mode=mode)


class _Provider:
    def __init__(self, provider_type, model="breeze-tts-2"):
        self.provider_config = {"type": provider_type, "model": model}

    def get_model(self):
        return self.provider_config["model"]


class _Context:
    def __init__(self, provider=None, error=None):
        self.provider = provider
        self.error = error

    def get_all_tts_providers(self):
        return [self.provider] if self.provider is not None else []

    async def get_using_tts_provider_async(self, _umo):
        if self.error is not None:
            raise self.error
        return self.provider


def test_provider_type_is_shared_by_online_and_local():
    assert is_breeze(BREEZE_PROVIDER_TYPE)
    assert BREEZE_PROVIDER_TYPE == "breezeblue_tts_api"
    assert not is_breeze("fishaudio_tts_api")
    assert not is_breeze("")


def test_auto_opens_only_for_breeze_provider():
    assert _direction_for(_policy("auto"), BREEZE_PROVIDER_TYPE, "breeze-tts-2") == BREEZE_DIRECTION
    assert _direction_for(_policy("auto"), BREEZE_PROVIDER_TYPE, "breeze-tts-2-multilingual") == BREEZE_DIRECTION
    # feaf5141 gives FishAudio S2 its own auto direction; it must never be the Breeze one.
    assert _direction_for(_policy("auto"), "fishaudio_tts_api", "s2.1-pro") != BREEZE_DIRECTION
    assert _direction_for(_policy("auto"), "openai_tts", "tts-1") == ""


def test_off_silences_every_engine():
    for provider_type, model in ((BREEZE_PROVIDER_TYPE, "breeze-tts-2"),
                                 ("fishaudio_tts_api", "drama-3"),
                                 ("indextts2_tts", "index")):
        assert _direction_for(_policy("off"), provider_type, model) == ""


def test_forced_breeze_never_leaks_to_other_engines():
    assert _direction_for(_policy("breeze"), BREEZE_PROVIDER_TYPE, "breeze-tts-2") == BREEZE_DIRECTION
    assert _direction_for(_policy("breeze"), "fishaudio_tts_api", "drama-3") == ""
    assert _direction_for(_policy("breeze"), "indextts2_tts", "index") == ""


def test_existing_fish_direction_is_unchanged():
    assert _direction_for(_policy("auto"), "fishaudio_tts_api", "drama-3") == DRAMA_DIRECTION
    assert _direction_for(_policy("fishaudio"), "fishaudio_tts_api", "drama-3") == DRAMA_DIRECTION
    assert _direction_for(_policy("fishaudio"), BREEZE_PROVIDER_TYPE, "breeze-tts-2") == ""


def test_dashboard_override_replaces_default():
    override = {"voice_breeze": "本轮只用耳语。", "voice_drama": "自定义 fish"}
    assert breeze_direction(override) == "本轮只用耳语。"
    assert _direction_for(_policy("breeze"), BREEZE_PROVIDER_TYPE, "", override) == "本轮只用耳语。"
    assert breeze_direction(None) == BREEZE_DIRECTION


def _run_direction(context, mode="auto"):
    return asyncio.run(provider_direction(context, _policy(mode), "fake:FriendMessage:1"))


def test_provider_direction_reads_live_breeze_provider():
    assert _run_direction(_Context(_Provider(BREEZE_PROVIDER_TYPE))) == BREEZE_DIRECTION


def test_provider_direction_swallows_errors():
    assert _run_direction(_Context(error=RuntimeError("provider lookup failed"))) == ""
    assert _run_direction(None) == ""


def test_breeze_direction_text_contract():
    # 单一契约：BREEZE_DIRECTION 的硬格式、位置、唯一性、字数、多块标签、
    # 声线锚定与官方标签口径只在这里断言，改文案只改这一处。
    d = BREEZE_DIRECTION
    # 每轮硬格式：先写一行 <pc_instr>，紧接一行 <pc_tts>；写在标签外、整轮最前、单独一行、整轮只一条。
    assert "<pc_instr>" in d
    assert "<pc_tts><pc_instr>" not in d
    assert "每一轮都必须先写一行 <pc_instr>" in d
    assert "表演说明是硬性格式" in d
    assert "写在所有 <pc_tts> 外面、整轮最前面，单独占一行" in d
    assert "不能写在 <pc_tts> 里面" in d
    assert "整轮只写一条" in d
    # 正例必须是真实换行：字面占位符（如「⏎」）与「单独占一行」自相矛盾，会诱导模型单行输出。
    example = d[d.index("正例："):]
    assert "⏎" not in d
    assert "</pc_instr>\n<pc_tts>" in example
    assert "20~80 字" in d and "两三句话" in d
    # 多块 <pc_tts> 允许，数量与分段方式不额外限制。
    assert "整轮可以有多对 <pc_tts>" in d and "不额外限制" in d
    # 声线锚定：开头一小句锚定声线（与上一轮一致），声线与角色保持不变。
    for phrase in ("锚定声线", "与上一轮保持一致", "音色明暗", "年龄感", "发声位置",
                   "角色声线"):
        assert phrase in d, phrase
    for section in ("【位置】", "【写法】", "【禁止】"):
        assert section in d, section
    # 硬格式必须排在 34 个标签之前，避免被长标签表稀释。
    assert d.index("每一轮都必须先写一行") < d.index("官方标签共 34 个")
    # 不出现旧的方括号表演说明前缀；也不出现其它引擎的唱/哼死写法。
    assert not re.search(r"\[\s*表演", d)
    assert "[singing]" not in d and "哼唱" not in d
    assert "[唱歌]" in d and "[停顿]" in d
    # 上游共享语音规则把 [pause] 举例成停顿标签，Breeze 官方是 [停顿]；共享文本
    # 不能改（会影响其它引擎），只能在方向块里紧贴「必须逐字照抄」压住这一条。
    assert "停顿只写[停顿]，别写[pause]。必须逐字照抄" in d
    assert d.index("官方标签共 34 个") < d.index("停顿只写[停顿]，别写[pause]。")


def test_policy_accepts_breeze_mode():
    assert VoiceReplyPolicy().direction_mode == "auto"
    assert VoiceReplyPolicy(direction_mode="breeze").direction_mode == "breeze"
