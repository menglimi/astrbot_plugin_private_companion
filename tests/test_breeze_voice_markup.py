"""Breeze non-verbal tags: visible-body cleanup and chunk balancing."""

import re

from companion_v2.conversation.voice_markup import (
    BREEZE_BODY_CUES, _BREEZE_CUE_WORDS, extract_pc_instructions, slice_speech,
    strip_performance_controls, strip_turn_instructions,
)
from companion_v2.conversation.voice_reply import (
    VoiceReplyPolicy, separate_spoken, strip_breeze_body_cues, strip_voice_markup,
)


def test_shared_cleanup_keeps_breeze_cues_by_default():
    # 共享清洗默认保持旧行为：[笑] 对 FishAudio/IndexTTS2 与可见正文都是正文，
    # 不能被 Breeze 的中文标签集合误伤（他[笑]了一下 → 他了一下 是旧 bug）。
    assert strip_performance_controls("他[笑]了一下") == "他[笑]了一下"
    assert strip_performance_controls("[叹气]算了。") == "[叹气]算了。"
    assert strip_performance_controls("[耳语]别出声。") == "[耳语]别出声。"
    # 旧共享集合里的停顿类仍然剥除。
    assert strip_performance_controls("好的[停顿]马上。") == "好的马上。"


def test_breeze_reading_side_strips_chinese_cues():
    assert strip_breeze_body_cues("他[笑]了一下") == "他了一下"
    assert strip_breeze_body_cues("[叹气]算了。") == "算了。"
    assert strip_breeze_body_cues("[咯咯笑]你好。") == "你好。"
    assert strip_breeze_body_cues("[打哈欠]好困。") == "好困。"
    assert strip_breeze_body_cues("[咳嗽]抱歉。") == "抱歉。"
    assert strip_breeze_body_cues("[耳语]别出声。") == "别出声。"
    # 与共享默认集合不同：完整 BREEZE_BODY_CUES 也会把这些剥掉。
    assert strip_performance_controls("[笑]我回来了。", cues=BREEZE_BODY_CUES) == "我回来了。"
    # 共享剥除规则本来就连尖括号暂停标签一并清掉，Breeze 集合不改变这一点。
    assert strip_breeze_body_cues("<pause>[笑]好") == "好"


def test_prose_that_only_looks_like_a_cue_is_kept():
    # 固定剥除表按整词匹配，普通方括号正文和别的引擎写法都不动。
    assert strip_performance_controls("[笑死]哈哈哈") == "[笑死]哈哈哈"
    assert strip_performance_controls("[笑话]哈哈哈") == "[笑话]哈哈哈"
    assert strip_performance_controls("[哭笑不得]") == "[哭笑不得]"
    assert strip_performance_controls("[咳嗽了一声]") == "[咳嗽了一声]"
    assert strip_performance_controls("第[一]章") == "第[一]章"
    assert strip_performance_controls("[笑](动作)") == "[笑](动作)"
    assert strip_performance_controls("(sighs) 算了") == "(sighs) 算了"
    assert strip_performance_controls("数组[0]") == "数组[0]"


def test_speech_span_keeps_breeze_tags_for_tts():
    policy = VoiceReplyPolicy(generation_mode="model_tag", trigger_mode="always")
    visible, spans = separate_spoken("<pc_tts>[叹气]今天好累。</pc_tts>", policy)
    # 可见正文里标签被剥掉，交给合成的是 <pc_tts> 内原文（标签原样保留）。
    assert visible == "今天好累。"
    assert len(spans) == 1
    assert spans[0][1] == "[叹气]今天好累。"


def test_slice_keeps_cue_intact_across_chunks():
    # 切段按可见字符位切，标签不占位，也不会在标签中间被切开。
    assert slice_speech("[叹气]今天好累", 0, 2) == "[叹气]今天"
    # 上游新切片语义：从正文中间开切时，前缀 cue 属于前一段，不再重复。
    assert slice_speech("[叹气]今天好累", 2, 4) == "好累"


def _direction_bracket_tokens():
    """BREEZE_DIRECTION 里被授权的方括号词（非语言标签白名单）。

    整轮表演说明现在走 <pc_instr>…</pc_instr> 尖括号语法，不再是方括号前缀，
    所以方括号词里没有需要豁免的说明语法，全部逐字参与白名单防漂移比对。
    """
    from companion_v2.system_prompts.catalog import BREEZE_DIRECTION

    tokens = re.findall(r"\[[^\[\]\r\n]+\]", BREEZE_DIRECTION)
    return {token[1:-1] for token in tokens}


def test_breeze_tags_match_direction_bidirectionally_and_are_stripped():
    # 防漂移：模板里授权的每个方括号词都必须已在可见正文剥除表里（否则新标签会作为正文泄漏）。
    # Breeze 标签全集只有一个来源。voice_markup._BREEZE_CUE_WORDS 与系统
    # 提示词 BREEZE_DIRECTION 授权的 Breeze 专属词必须双向相等：模板多授权一个
    # （会念出来）或清洗表多收一个（误剥正文）都要失败。
    from companion_v2.conversation.voice_markup import _BODY_CUES
    from companion_v2.system_prompts.catalog import BREEZE_DIRECTION

    authorized = _direction_bracket_tokens()
    # [pause]/[停顿] 这类两边都有的旧共享词不参与 Breeze 专属词的双向比较。
    shared = set(_BODY_CUES)
    assert authorized - shared == set(_BREEZE_CUE_WORDS) - shared, (
        authorized - set(_BREEZE_CUE_WORDS), set(_BREEZE_CUE_WORDS) - authorized)
    assert len(_BREEZE_CUE_WORDS) == len(set(_BREEZE_CUE_WORDS)) == 34
    for tag in _BREEZE_CUE_WORDS:
        assert f"[{tag}]" in BREEZE_DIRECTION, tag
        assert strip_breeze_body_cues(f"嗯[{tag}]我知道了。") == "嗯我知道了。", tag
    # 近似词 / 自造词不得被误剥（闭括号必须紧跟完整标签）。
    for prose in ("[笑死]", "[哭笑不得]", "[唱歌的]", "[停顿号]", "[哭声一片]"):
        assert strip_breeze_body_cues(prose) == prose, prose


def test_breeze_body_cleanup_strips_tags_outside_the_wrapper():
    # 模型写在 <pc_tts> 外的 Breeze 标签不能在聊天正文里显示；普通方括号与代码原样。
    from companion_v2.conversation.voice_reply import strip_breeze_body_cues

    assert strip_breeze_body_cues("[叹气]我回来了。") == "我回来了。"
    assert strip_breeze_body_cues("他[打喷嚏]了一下。") == "他了一下。"
    assert strip_breeze_body_cues("[笑死]哈哈哈") == "[笑死]哈哈哈"
    assert strip_breeze_body_cues("第[一]章") == "第[一]章"
    assert strip_breeze_body_cues("`[叹气]` 是标签") == "`[叹气]` 是标签"


def test_breeze_payload_keeps_inline_tags(monkeypatch):
    # Breeze 官方语义要求标签内联在送引擎的 text 里：朗读侧剥掉就没有非语言声音。
    import asyncio
    from types import SimpleNamespace

    import astrbot_host.voice as voice_module
    from astrbot_host.voice import NativeVoiceReply
    from companion_v2.foundation.refs import ScopeKind

    seen = []

    class _Provider:
        provider_config = {"type": "breezeblue_tts_api", "model": "breeze-tts-2"}

        def synthesize_text(self, text):
            seen.append(text)
            return "/tmp/companion-breeze-payload-test.wav"

    provider = _Provider()

    class _Context:
        async def get_using_tts_provider_async(self, _umo):
            return provider

    monkeypatch.setattr(voice_module, "_read_audio", lambda path, allow_data=False: b"audio")
    task_context = SimpleNamespace(scope=SimpleNamespace(
        kind=ScopeKind.GROUP, platform="fake", session_id="s1"))

    record = asyncio.run(NativeVoiceReply(_Context()).render(task_context, "[打喷嚏]哈哈。"))
    assert record is not None
    assert seen and "[打喷嚏]" in seen[0]


def test_pc_instr_inside_markdown_code_is_left_as_written():
    # Text-only replies go through strip_voice_markup too: code is sample text.
    inline = "Example: `<pc_instr>soft</pc_instr>` in prose."
    unclosed = "Unclosed `<pc_instr>` in backticks.\nImportant paragraph after!"
    fenced = "```\n<pc_instr>x\n```\n后文。"
    for text in (inline, unclosed, fenced):
        assert strip_voice_markup(text) == text
        assert strip_turn_instructions(text) == text
        assert extract_pc_instructions(text) == ()
    assert separate_spoken(unclosed, None)[0] == unclosed
    # A real note next to a code example is still removed; the example is not.
    mixed = "<pc_instr>轻一点。</pc_instr>\n写法是 `<pc_instr>…</pc_instr>`。"
    assert strip_voice_markup(mixed) == "写法是 `<pc_instr>…</pc_instr>`。"
    assert extract_pc_instructions(mixed) == ("轻一点。",)


def test_multiline_pc_instr_never_leaks_into_text_or_speech():
    raw = "<pc_instr>声音偏清亮，\n压低声音，语速偏慢。</pc_instr>\n<pc_tts>今天真的好累。</pc_tts>"
    assert strip_voice_markup(raw) == "今天真的好累。"
    assert strip_turn_instructions(raw) == "<pc_tts>今天真的好累。</pc_tts>"
    assert extract_pc_instructions(raw) == ("声音偏清亮， 压低声音，语速偏慢。",)
    policy = VoiceReplyPolicy(generation_mode="model_tag")
    visible, spoken = separate_spoken(raw, policy)
    assert "pc_instr" not in visible and "压低" not in visible
    assert all("pc_instr" not in str(item) and "压低" not in str(item) for item in spoken)
    # An opener is dangling only when no closer follows it.
    assert strip_turn_instructions("正文。\n<pc_instr>没写完") == "正文。\n"
