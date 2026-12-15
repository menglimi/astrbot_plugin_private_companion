"""The request history replays Breeze <pc_instr> notes in the asked shape.

The stored conversation keeps the model's raw output, so a performance note comes
back as the next turn's few-shot example.  These tests pin the narrow repair:
assistant text only, an accepted note is moved in front of the speech tags (the
example the model should copy), a stray note is dropped, no <pc_tts> loss, no
user/tool rewrite, and code fences untouched.
"""

from types import SimpleNamespace

import pytest

from tests import test_breeze_turn_instructions  # noqa: F401  # repo offline astrbot stubs
import astrbot.core.agent.message as _stub_message

# The same repair also trims replayed reasoning, which imports ThinkPart; the
# repo's minimal offline stub only defines Message, so complete it here.
if not hasattr(_stub_message, "ThinkPart"):
    _stub_message.ThinkPart = type("ThinkPart", (), {})

from astrbot_host import core_reply_history_guard as guard


@pytest.fixture(autouse=True)
def _companion_turn(monkeypatch):
    # The repair only touches turns this plugin owns; ownership itself is covered
    # elsewhere.  This keeps the test on the normalize path.
    monkeypatch.setattr(guard, "_is_companion_turn", lambda _event: True)


def _run(messages):
    guard.repair_request_history(object(), SimpleNamespace(contexts=messages))
    return messages


def _text(text):
    return {"type": "text", "text": text}


def test_outside_note_is_kept_verbatim():
    raw = "<pc_instr>声音偏低，语速慢一点。</pc_instr>\n<pc_tts>嗯，我在。</pc_tts>"
    messages = _run([{"role": "assistant", "content": [_text(raw)]}])
    assert messages[0]["content"] == [_text(raw)]


def test_nested_note_is_moved_in_front_of_the_speech_tags():
    raw = "<pc_tts><pc_instr>声音偏清亮。</pc_instr>今天好累。</pc_tts>"
    messages = _run([{"role": "assistant", "content": [_text(raw)]}])
    cleaned = messages[0]["content"][0]["text"]
    assert cleaned == "<pc_instr>声音偏清亮。</pc_instr>\n<pc_tts>今天好累。</pc_tts>"
    assert cleaned.count("<pc_instr>") == 1


def test_mid_block_note_is_dropped():
    raw = "<pc_tts>嗯。<pc_instr>声音低一点。</pc_instr>我在。</pc_tts>"
    messages = _run([{"role": "assistant", "content": [_text(raw)]}])
    cleaned = messages[0]["content"][0]["text"]
    assert cleaned == "<pc_tts>嗯。我在。</pc_tts>"
    assert "pc_instr" not in cleaned


def test_unclosed_note_is_dropped_whole():
    raw = "<pc_tts>嗯。<pc_instr>没写完的说明"
    messages = _run([{"role": "assistant", "content": [_text(raw)]}])
    cleaned = messages[0]["content"][0]["text"]
    assert cleaned == "<pc_tts>嗯。"
    assert "pc_instr" not in cleaned


def test_user_message_and_code_block_are_untouched():
    user_raw = "<pc_instr>用户不会这么写，但这条不能被改。</pc_instr>"
    code_raw = "看这段：\n```python\nprint('<pc_instr>x</pc_instr>')\n```\n<pc_tts>这才是朗读。</pc_tts>"
    messages = _run([
        {"role": "user", "content": [_text(user_raw)]},
        {"role": "assistant", "content": [_text(code_raw)]},
        {"role": "assistant", "content": "纯字符串内容也不动 <pc_instr>x</pc_instr>"},
    ])
    assert messages[0]["content"] == [_text(user_raw)]
    assert messages[1]["content"] == [_text(code_raw)]
    assert messages[2]["content"] == "纯字符串内容也不动 <pc_instr>x</pc_instr>"


def test_text_without_pc_instr_keeps_the_same_objects():
    part = _text("<pc_tts>晚安。</pc_tts>")
    message = {"role": "assistant", "content": [part]}
    messages = _run([message])
    assert messages[0] is message
    assert messages[0]["content"][0] is part


def test_note_quoted_in_inline_code_is_untouched():
    inline = "示例：`<pc_instr>x</pc_instr>` 这样写。"
    unclosed = "别写成 `<pc_instr>` 就不管了。\n后面这段必须保留。"
    messages = _run([
        {"role": "assistant", "content": [_text(inline)]},
        {"role": "assistant", "content": [_text(unclosed)]},
    ])
    assert messages[0]["content"] == [_text(inline)]
    assert messages[1]["content"] == [_text(unclosed)]
