"""Per-turn <pc_instr>…</pc_instr> → Breeze instructions:

phrasing stays hidden, the engine still receives it, every segment is broadcast
the same note, and no other provider is touched.
"""

import asyncio
import logging
import sys
import types

import pytest

try:  # the host checkout is optional; a stub keeps this test offline
    import astrbot  # noqa: F401
    _HAS_ASTRBOT = True
except ImportError:
    _HAS_ASTRBOT = False
    for _name in ("astrbot", "astrbot.api", "astrbot.core", "astrbot.core.message",
                  "astrbot.core.utils", "astrbot.core.utils.astrbot_path"):
        sys.modules.setdefault(_name, types.ModuleType(_name))

    class _StubComponent:
        def __init__(self, *args, **kwargs):
            self.text = kwargs.get("text", args[0] if args else "")
            self.file = kwargs.get("file", "")

    class _StubPlain(_StubComponent):
        type = types.SimpleNamespace(name="Plain")

    _components = types.ModuleType("astrbot.core.message.components")
    _components.At = _components.AtAll = _components.Record = _components.Reply = _StubComponent
    _components.Plain = _StubPlain
    sys.modules.setdefault("astrbot.core.message.components", _components)
    _agent = types.ModuleType("astrbot.core.agent")
    _agent_message = types.ModuleType("astrbot.core.agent.message")
    _agent_message.Message = _StubComponent
    _agent.message = _agent_message
    sys.modules.setdefault("astrbot.core.agent", _agent)
    sys.modules.setdefault("astrbot.core.agent.message", _agent_message)
    _result = types.ModuleType("astrbot.core.message.message_event_result")
    _result.MessageChain = list
    sys.modules.setdefault("astrbot.core.message.message_event_result", _result)
    sys.modules["astrbot.api"].logger = logging.getLogger("astrbot")
    sys.modules["astrbot.core.utils.astrbot_path"].get_astrbot_data_path = lambda: "/tmp"
    sys.modules["astrbot.core.utils.astrbot_path"].get_astrbot_temp_path = lambda: "/tmp"

from astrbot_host.breeze_audio import BREEZE_FALLBACK_INSTRUCTION, BREEZE_PROVIDER_TYPE
from astrbot_host.voice import _provider_with_overrides, _replay_note_for_payload
from companion_v2.conversation.text_processing import InternalExpressionProtocolFilter
from companion_v2.conversation.voice_markup import (
    MAX_PC_INSTRUCTION_CHARS,
    contains_pc_instruction,
    extract_pc_instructions,
    strip_pc_instructions,
    strip_performance_controls,
    strip_turn_instructions,
    visible_speech,
)
from companion_v2.conversation.voice_reply import strip_voice_markup
from companion_v2.system_prompts.catalog import BREEZE_DIRECTION

NOTE = "压低声音，语速偏慢，句尾带一点疲惫。"
# 模板要求：说明在整轮最前面、所有 <pc_tts> 之外，单独占一行。
BLOCK = "<pc_instr>" + NOTE + "</pc_instr>\n<pc_tts>今天真的好累。[叹气]</pc_tts>"
# 块内写法：说明紧跟在 <pc_tts> 开标签之后（真实模型常这么写）——也当整轮说明收下。
INSIDE = "<pc_tts><pc_instr>" + NOTE + "</pc_instr>今天真的好累。[叹气]</pc_tts>"
SPOKEN = "<pc_tts>今天真的好累。[叹气]</pc_tts>"


def test_pc_instr_is_extracted_and_stripped_from_display_and_speech():
    assert contains_pc_instruction(BLOCK)
    assert extract_pc_instructions(BLOCK) == (NOTE,)
    # 说明独占的一行整体消失：剩下的文本与「没写说明」完全相同。
    assert strip_pc_instructions(BLOCK).strip() == SPOKEN
    assert strip_turn_instructions(BLOCK) == SPOKEN
    assert "pc_instr" not in visible_speech(BLOCK)
    assert NOTE not in visible_speech(BLOCK)
    assert "pc_instr" not in strip_performance_controls(BLOCK)
    assert NOTE not in strip_performance_controls(BLOCK)
    note, spoken = _replay_note_for_payload(BLOCK, None)
    assert note == NOTE
    assert "pc_instr" not in spoken and NOTE not in spoken
    assert spoken == SPOKEN and "[叹气]" in spoken
    # 外发显示路径：整块剥完只剩朗读正文。
    assert strip_voice_markup(BLOCK) == "今天真的好累。"


def test_empty_pc_instr_is_stripped_but_not_a_note():
    empty = "<pc_instr>   </pc_instr>\n<pc_tts>今天真的好累。</pc_tts>"
    assert extract_pc_instructions(empty) == ()
    assert strip_turn_instructions(empty) == "<pc_tts>今天真的好累。</pc_tts>"
    note, spoken = _replay_note_for_payload(empty, None)
    assert note == "" and spoken == "<pc_tts>今天真的好累。</pc_tts>"


def test_unclosed_pc_instr_swallows_its_tail():
    raw = "开头<pc_instr>没写闭合的说明"
    assert strip_pc_instructions(raw) == "开头"
    assert extract_pc_instructions(raw) == ()
    note, spoken = _replay_note_for_payload(raw, None)
    assert note == "" and spoken == "开头"


def test_text_without_pc_instr_is_byte_identical():
    for source in ("今天天气不错。", "第[一]章", "[笑][叹气]", "见 [1](https://example.com)", ""):
        assert extract_pc_instructions(source) == ()
        assert strip_pc_instructions(source) == source
        assert not contains_pc_instruction(source)


def test_streaming_never_emits_a_pc_instr_fragment():
    for cut in range(len(BLOCK) + 1):
        protocol = InternalExpressionProtocolFilter()
        out = "".join([protocol.feed(BLOCK[:cut]), protocol.finish()])
        assert "pc_instr" not in out, "cut=%d" % cut
        assert NOTE not in out, "cut=%d" % cut
        assert "<pc_instr>" not in out or cut == 0
    protocol = InternalExpressionProtocolFilter()
    out = []
    for char in BLOCK:
        out.append(protocol.feed(char))
        joined = "".join(out)
        assert "pc_instr" not in joined
    out.append(protocol.finish())
    # 流式开头 hold back：说明块之后的换行可以留下，说明本身与残片一个都不许出现。
    assert "".join(out).strip() == "今天真的好累。[叹气]"


def test_streaming_drops_a_trailing_unclosed_pc_instr():
    protocol = InternalExpressionProtocolFilter()
    assert "pc_instr" not in protocol.feed("<pc_instr>写到一半")
    assert protocol.finish() == ""


class _FakeResult:
    def __init__(self, chain):
        self.chain = chain


class _FakeEvent:
    def __init__(self, chain, core):
        self._result = _FakeResult(chain)
        self._core = core

    def get_extra(self, key, default=None):
        from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
        return self._core if key == CORE_REPLY_CONTEXT_EXTRA else default

    def get_result(self):
        return self._result


class _Policy:
    language = "zh"
    timeout_seconds = 5

    def provider_for_language(self, kind, language=None):
        return "tts-provider"


class _CapturingRenderer:
    def __init__(self):
        self.options = None

    async def __call__(self, context, chunk, **options):
        self.options = options
        return {"type": "record", "data": {"file": "base64://AAAA"}}


def _crv():
    return pytest.importorskip("astrbot_host.core_reply_voice")


def test_turn_note_is_lifted_once_and_reused_by_later_segments():
    crv = _crv()
    core = {}
    event = _FakeEvent([crv.Plain(BLOCK)], core)
    assert crv._turn_instructions(event, "") == NOTE
    assert core[crv.TURN_INSTRUCTIONS_KEY] == NOTE
    # 后续分段只拿到可见文本时，仍复用同一条说明。
    assert crv._turn_instructions(event, "<pc_tts>第三段。</pc_tts>") == NOTE
    assert crv._stored_turn_instructions(event) == NOTE


def test_no_pc_instr_turn_writes_no_cache():
    crv = _crv()
    core = {}
    event = _FakeEvent([crv.Plain("<pc_tts>普通正文。</pc_tts>")], core)
    assert crv._turn_instructions(event, "") == ""
    assert crv.TURN_INSTRUCTIONS_KEY not in core
    assert crv._stored_turn_instructions(event) == ""


def test_render_options_carry_the_same_note_to_each_segment(monkeypatch):
    crv = _crv()
    monkeypatch.setattr(crv, "tts_wait_budget", lambda *args, **kwargs: None)
    core = {crv.TURN_INSTRUCTIONS_KEY: NOTE}
    seen = []
    for index in (0, 1):
        renderer = _CapturingRenderer()
        asyncio.run(crv._render_chunk(
            _FakeEvent([], core), None, "第%d段。" % index, _Policy(),
            kind="FriendMessage", singing=False, renderer=renderer,
            segment_index=index, segment_count=2, whole=False,
        ))
        seen.append(renderer.options.get("instructions"))
    assert seen == [NOTE, NOTE]


def test_segment_render_does_not_invent_instructions(monkeypatch):
    crv = _crv()
    monkeypatch.setattr(crv, "tts_wait_budget", lambda *args, **kwargs: None)
    renderer = _CapturingRenderer()
    asyncio.run(crv._render_chunk(
        _FakeEvent([], {}), None, "第二段。", _Policy(),
        kind="FriendMessage", singing=False, renderer=renderer,
        segment_index=1, segment_count=2, whole=False,
    ))
    assert "instructions" not in renderer.options


def test_switch_on_fills_every_segment_when_the_model_wrote_none(monkeypatch):
    test_breeze_provider = pytest.importorskip("tests.test_breeze_provider")
    provider_cls = test_breeze_provider._registered_provider_class(monkeypatch)
    provider = provider_cls(
        {"api_key": "", "breezeblue-tts-fallback-instruction": True}, {})
    assert provider.instructions == BREEZE_FALLBACK_INSTRUCTION
    for chunk in ("第一段。", "第二段。"):
        note, _spoken = _replay_note_for_payload(chunk, None)
        assert note == ""
        effective = _provider_with_overrides(provider, instructions=note)
        assert effective is provider
        assert effective._payload(chunk)["instructions"] == BREEZE_FALLBACK_INSTRUCTION


def test_switch_off_leaves_every_segment_without_instructions(monkeypatch):
    test_breeze_provider = pytest.importorskip("tests.test_breeze_provider")
    provider_cls = test_breeze_provider._registered_provider_class(monkeypatch)
    provider = provider_cls({"api_key": ""}, {})
    assert provider.instructions == ""
    note, _spoken = _replay_note_for_payload("第一段。", None)
    assert note == ""
    effective = _provider_with_overrides(provider, instructions=note)
    assert effective is provider
    assert "instructions" not in effective._payload("第一段。")


def test_model_note_wins_over_the_switch(monkeypatch):
    test_breeze_provider = pytest.importorskip("tests.test_breeze_provider")
    provider_cls = test_breeze_provider._registered_provider_class(monkeypatch)
    provider = provider_cls(
        {"type": BREEZE_PROVIDER_TYPE, "api_key": "",
         "breezeblue-tts-fallback-instruction": True}, {})
    note, _spoken = _replay_note_for_payload("<pc_tts>正文。</pc_tts>", NOTE)
    assert note == NOTE
    effective = _provider_with_overrides(provider, instructions=note)
    assert effective is not provider
    assert effective._payload("正文。")["instructions"] == NOTE


def test_override_clone_cache_is_bounded(monkeypatch):
    """表演说明每轮都不同，克隆缓存必须封顶，否则每轮新增一个常驻会话。"""
    from astrbot_host.voice import _MAX_TTS_OVERRIDE_CLONES

    test_breeze_provider = pytest.importorskip("tests.test_breeze_provider")
    provider_cls = test_breeze_provider._registered_provider_class(monkeypatch)
    provider = provider_cls({"type": BREEZE_PROVIDER_TYPE, "api_key": ""}, {})

    async def scenario():
        first = _provider_with_overrides(provider, instructions="第一轮说明。")
        assert first is not provider
        first.client = test_breeze_provider._FakeSession()
        first_session = first.client
        for index in range(_MAX_TTS_OVERRIDE_CLONES * 3):
            _provider_with_overrides(provider, instructions="第%d轮说明。" % index)
        await asyncio.sleep(0)
        return first, first_session

    first, first_session = asyncio.run(scenario())
    clones = provider._tts_override_clones
    assert len(clones) <= _MAX_TTS_OVERRIDE_CLONES
    assert first not in clones.values()
    assert getattr(first_session, "closed", False) is True


def test_non_breeze_providers_are_unchanged():
    for provider_type in ("fishaudio_tts_api", "indextts2_tts_api"):
        provider = types.SimpleNamespace(
            provider_config={"type": provider_type, "model": "s2.1-pro"},
            provider_settings={})
        assert _provider_with_overrides(provider, instructions=NOTE) is provider
        # pc_instr 对任何 Provider 都只剥不念。
        note, spoken = _replay_note_for_payload(BLOCK, None)
        assert note == NOTE
        assert "pc_instr" not in spoken and NOTE not in spoken


def test_pc_instr_is_zero_width_for_speech_slicing():
    """语句切片必须把 pc_instr 当零宽引擎说明：不崩、不出现在朗读文本里。"""
    from companion_v2.conversation.voice_markup import prepare_s3_pro_speech, slice_speech
    from companion_v2.conversation.voice_reply import speech_chunks

    # 作者稿的朗读跨通常不带 <pc_tts> 外壳，说明在最前面（Breeze 的写作位置）。
    speech = "<pc_instr>" + NOTE + "</pc_instr>今天真的好累。[叹气]"
    visible = visible_speech(speech)
    assert NOTE not in visible and "pc_instr" not in visible
    for end in range(len(visible) + 1):
        piece = slice_speech(speech, 0, end)
        assert "pc_instr" not in piece, "end=%d" % end
        assert NOTE not in piece, "end=%d" % end
        # 末尾的表演标签（如 [叹气]）按设计随最后一片保留，所以按可见文本比较。
        assert visible_speech(piece) == visible[:end], "end=%d got=%r" % (end, piece)
    prepared = prepare_s3_pro_speech(speech)
    assert "pc_instr" not in prepared and NOTE not in prepared
    assert "今天真的好累" in prepared

    # 长语音按 max_speech_chars 切块时同样不能崩、不能把说明念出来。
    long_speech = "<pc_instr>" + NOTE + "</pc_instr>" + "今天真的好累。" * 30
    chunks = speech_chunks(long_speech, 60)
    assert len(chunks) > 1
    for chunk in chunks:
        text = visible_speech(chunk)
        assert text.strip()
        assert "pc_instr" not in text and NOTE not in text


def test_leading_note_inside_a_voice_block_is_still_extracted():
    """块内第一项（紧贴 <pc_tts>）也当整轮说明收：真实语音轮的实际写法。"""
    raw = "<pc_tts><pc_instr>" + NOTE + "</pc_instr>[喘息]你别催我。</pc_tts>"
    assert extract_pc_instructions(raw) == (NOTE,)
    assert extract_pc_instructions(INSIDE) == (NOTE,)
    # 剥除语义不变：正文与朗读里都不留标签、不留说明。
    assert strip_pc_instructions(raw) == "<pc_tts>[喘息]你别催我。</pc_tts>"
    assert strip_turn_instructions(raw) == "<pc_tts>[喘息]你别催我。</pc_tts>"
    assert "pc_instr" not in visible_speech(raw) and NOTE not in visible_speech(raw)
    note, spoken = _replay_note_for_payload(raw, None)
    assert note == NOTE
    assert "pc_instr" not in spoken and NOTE not in spoken
    # 开标签后允许折行、缩进（只隔空白）。
    spaced = "<pc_tts>\n  <pc_instr>" + NOTE + "</pc_instr>正文。</pc_tts>"
    assert extract_pc_instructions(spaced) == (NOTE,)
    # 多个块都这样开头：按出现顺序收，空体仍不产生说明。
    two = ("<pc_tts><pc_instr>第一条</pc_instr>甲。</pc_tts>"
           "<pc_tts><pc_instr>第二条</pc_instr>乙。</pc_tts>")
    assert extract_pc_instructions(two) == ("第一条", "第二条")
    assert extract_pc_instructions(
        "<pc_tts><pc_instr>   </pc_instr>正文。</pc_tts>") == ()


def test_inside_note_is_stripped_but_never_extracted():
    """中段/尾部嵌套写法：只剥不取，防泄漏。"""
    mid = "<pc_tts>正文<pc_instr>不该收</pc_instr></pc_tts>"
    assert extract_pc_instructions(mid) == ()
    assert strip_turn_instructions(mid) == "<pc_tts>正文</pc_tts>"
    assert "pc_instr" not in visible_speech(mid) and "不该收" not in visible_speech(mid)
    note, spoken = _replay_note_for_payload(mid, None)
    assert note == ""
    assert "pc_instr" not in spoken and "不该收" not in spoken
    # 旧位置用例：剥除结果与「没写说明」逐字节相同。
    assert strip_turn_instructions(INSIDE) == SPOKEN


def test_outside_note_does_not_change_segmentation_or_chunking():
    """分段不变性：同文本加/不加标签外 <pc_instr>，切分结果逐项相同。"""
    from companion_v2.conversation.segmentation import SegmentationPolicy
    from companion_v2.conversation.voice_reply import (
        VoiceReplyPolicy, separate_spoken, speech_chunks,
    )

    policy = VoiceReplyPolicy(generation_mode="model_tag", trigger_mode="always")
    plain = "<pc_tts>" + "今天真的好累。[叹气]我回来了。先坐一会儿，好吗？" * 12 + "</pc_tts>"
    with_note = "<pc_instr>" + NOTE + "</pc_instr>\n" + plain
    assert strip_turn_instructions(with_note) == plain

    visible_plain, spans_plain = separate_spoken(plain, policy)
    visible_note, spans_note = separate_spoken(with_note, policy)
    assert visible_note == visible_plain
    assert tuple(speech for _, speech in spans_note) == tuple(speech for _, speech in spans_plain)
    segmentation = SegmentationPolicy(threshold=40, max_segments=5)
    parts_plain = segmentation.parts(visible_plain)
    parts_note = segmentation.parts(visible_note)
    assert parts_note == parts_plain
    assert len("".join(parts_note)) == len("".join(parts_plain))
    assert len(parts_note) == len(parts_plain)

    # 长语音强制切块时，标签外说明同样不改变切片数、字数与边界。
    body = "今天真的好累。[叹气]我回来了。" * 30
    chunks_plain = speech_chunks(body, 60)
    chunks_note = speech_chunks("<pc_instr>" + NOTE + "</pc_instr>\n" + body, 60)
    assert len(chunks_note) == len(chunks_plain) > 1
    assert chunks_note == chunks_plain


def test_pc_instr_alternate_spellings_are_all_stripped():
    """全角 / HTML 实体 / 空体的说明都剥掉，且不泄漏到可见文本。"""
    variants = (
        "<pc_instr>说明</pc_instr>\n",
        "＜pc_instr＞说明＜/pc_instr＞\n",
        "&lt;pc_instr&gt;说明&lt;/pc_instr&gt;\n",
        "<pc_instr></pc_instr>\n",
    )
    for prefix in variants:
        text = prefix + "<pc_tts>今天真的好累。</pc_tts>"
        stripped = strip_turn_instructions(text)
        assert stripped == "<pc_tts>今天真的好累。</pc_tts>", prefix
        assert "pc_instr" not in stripped and "说明" not in stripped, prefix
    assert extract_pc_instructions(variants[0] + "<pc_tts>正文。</pc_tts>") == ("说明",)
    # 空体与实体写法的空体都不产生说明。
    assert extract_pc_instructions(variants[1] + "<pc_tts>正文。</pc_tts>") == ("说明",)
    assert extract_pc_instructions(variants[3] + "<pc_tts>正文。</pc_tts>") == ()

# ---- PR 追加：Breeze 每轮硬格式提醒（B）与最早原文收割（C）------------------

def _voice_policy(**overrides):
    from companion_v2.conversation.voice_reply import VoiceReplyPolicy
    values = {"generation_mode": "model_tag", "trigger_mode": "always"}
    values.update(overrides)
    return VoiceReplyPolicy(**values)


def _breeze_prepared(**overrides):
    prepared = {
        "voice_reply_policy": _voice_policy(),
        "voice_provider_instruction": BREEZE_DIRECTION,
        "voice_provider_is_breeze": True,
    }
    prepared.update(overrides)
    return prepared


class _FakeReq:
    def __init__(self, system_prompt="基础人格"):
        self.system_prompt = system_prompt


def _inject_turn(prepared):
    from astrbot_host.core_reply import inject_core_reply_prompt
    core = {"prepared": prepared}
    event = _FakeEvent([], core)
    req = _FakeReq()
    inject_core_reply_prompt(event, req)
    return core, req


def test_breeze_model_tag_turn_reminds_format_in_user_tail_only():
    crv = _crv()
    core, req = _inject_turn(_breeze_prepared())
    note = core["_turn_notes"]["voice"]
    assert crv._BREEZE_FORMAT_REMINDER in note
    assert "<pc_instr>" in note and "<pc_tts>" in note
    # 只进本轮用户尾注，不进 system prompt：缓存前缀与 sys_hash 不变。
    # （system prompt 里本来就有 Breeze 方向块，但不会有这条 reminder 的原文。）
    assert crv._BREEZE_FORMAT_REMINDER not in req.system_prompt
    assert core.get("_voice_prompt_instruction")


def test_non_breeze_other_engine_turn_gets_no_reminder():
    crv = _crv()
    from companion_v2.system_prompts.catalog import DRAMA_DIRECTION
    for prepared in (
        _breeze_prepared(voice_provider_instruction=DRAMA_DIRECTION,
                         voice_provider_is_breeze=False),
        _breeze_prepared(voice_provider_instruction="", voice_provider_is_breeze=False),
        _breeze_prepared(voice_provider_instruction=BREEZE_DIRECTION,
                         voice_provider_is_breeze=True,
                         voice_reply_policy=_voice_policy(generation_mode="plain",
                                                          trigger_mode="always")),
        {"voice_reply_policy": None},
        {},
    ):
        core, req = _inject_turn(prepared)
        note = (core.get("_turn_notes") or {}).get("voice") or ""
        assert crv._BREEZE_FORMAT_REMINDER not in note
        assert crv._BREEZE_FORMAT_REMINDER not in req.system_prompt


def test_reminder_is_pure_format_without_performance_copy():
    from astrbot_host.core_reply_voice import _BREEZE_FORMAT_REMINDER as reminder
    assert "<pc_instr>…</pc_instr>" in reminder
    assert "<pc_tts>…</pc_tts>" in reminder
    assert "先在最前面写一行" in reminder and "紧接下一行" in reminder
    assert "不朗读、不显示" in reminder
    # 真实路线自测发现：长回复里模型会自行拆出多个 <pc_tts>（2/10），
    # 分段方式交给既有语音规则与分段设置，reminder 只重申输出形状。
    assert "按本轮语音规则写" in reminder
    # 反例（"写成 <pc_tts><pc_instr>… 不算"）实测会让模型整条说明都不写，已删；
    # 提醒只讲正向形状，不把错误形态摆到模型面前。
    assert "不算" not in reminder
    for banned in ("语速", "情绪", "音量", "音色", "叹息", "[笑]", "风格",
                   "声音", "句子", "例句", "示范"):
        assert banned not in reminder, banned
    # 一句反例之后仍是一条短提醒，不是新段落。
    assert "\n" not in reminder
    assert len(reminder) < 160


def test_early_harvest_keeps_note_after_later_delivery_filter():
    crv = _crv()
    core = {}
    event = _FakeEvent([], core)
    assert crv.remember_core_voice_instructions(event, BLOCK) == NOTE
    # 模拟后续交付链（含第三方插件）把标签清掉：缓存仍在，可见文本无残留。
    visible = strip_turn_instructions(BLOCK)
    assert crv.remember_core_voice_instructions(event, visible) == NOTE
    assert core[crv.TURN_INSTRUCTIONS_KEY] == NOTE
    assert "pc_instr" not in visible and NOTE not in visible


def test_early_harvest_takes_first_note_and_never_overwrites():
    crv = _crv()
    core = {crv.TURN_INSTRUCTIONS_KEY: "旧说明"}
    event = _FakeEvent([], core)
    assert crv.remember_core_voice_instructions(event, BLOCK) == "旧说明"
    assert crv.remember_core_voice_instructions(
        event, "<pc_instr>第二条说明</pc_instr>\n<pc_tts>正文。</pc_tts>") == "旧说明"
    assert core[crv.TURN_INSTRUCTIONS_KEY] == "旧说明"

    fresh = _FakeEvent([], {})
    assert crv.remember_core_voice_instructions(fresh, BLOCK) == NOTE
    assert crv.remember_core_voice_instructions(
        fresh, "<pc_instr>第二条说明</pc_instr>\n<pc_tts>正文。</pc_tts>") == NOTE


def test_early_harvest_swallows_broken_or_missing_context():
    crv = _crv()

    class _BrokenEvent:
        def get_extra(self, key, default=None):
            raise RuntimeError("boom")

    assert crv.remember_core_voice_instructions(_BrokenEvent(), BLOCK) == ""
    assert crv.remember_core_voice_instructions(None, BLOCK) == ""
    assert crv.remember_core_voice_instructions(_FakeEvent([], {}), None) == ""


def test_provider_wrapper_harvests_raw_text_before_cleanup():
    """绑定层在 observe 清洗之前先收说明：第三方过滤器清标签后引擎仍有说明。"""
    crv = _crv()
    from astrbot_host.core_reply_voice_authoring import bind_core_voice_authoring
    prepared = _breeze_prepared(voice_reply_policy=_voice_policy(trigger_mode="adaptive"))
    core = {"prepared": prepared}
    event = _FakeEvent([], core)
    response = types.SimpleNamespace(role="assistant", completion_text=BLOCK,
                                     tools_call_name=(), result_chain=None, is_chunk=False)

    class _Runner:
        def __init__(self):
            self._iter_llm_responses_with_fallback = self._original

        async def _original(self, *args, **kwargs):
            yield response

    runner = _Runner()
    bind_core_voice_authoring(event, runner)
    yielded = []

    async def drain():
        async for item in runner._iter_llm_responses_with_fallback():
            yielded.append(item)

    asyncio.run(drain())
    assert yielded == [response]
    assert core[crv.TURN_INSTRUCTIONS_KEY] == NOTE
    assert "pc_instr" not in (response.completion_text or "")
    assert NOTE not in (response.completion_text or "")
