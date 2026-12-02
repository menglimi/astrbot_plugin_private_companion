"""Authorize controls only from the current, original human message.

This module does not resolve identities, sessions or notice freshness: callers must
check those separately. No history, model rationale or notice prose is authority.
Accepted answers: ``选择 2`` / exact option label, ``填写 original text``;
multiple questions require ``Q1: 2; Q2: label`` (one-based display ordinals).
"""
from __future__ import annotations

import re


_COMMANDS = {
    "continue": {"继续", "继续任务", "继续执行", "接着做", "接着执行", "让它继续", "让它继续吧", "帮我继续", "continue", "resume", "please continue", "continue task"},
    "allow-once": {"同意", "同意一次", "允许", "允许一次", "批准", "批准一次", "同意执行", "可以执行", "approve", "allow", "allow once", "approve once", "yes, approve"},
    "reject": {"拒绝", "不同意", "不批准", "不允许", "拒绝审批", "reject", "deny", "decline"},
    "cancel": {"取消", "取消问答", "取消选择", "取消本次", "cancel", "cancel question"},
}


def _fail():
    raise ValueError("控制操作必须由本轮真实用户明确指定；选择请使用“选择 2”，多题使用“Q1: 2; Q2: 1”，自填使用“填写 原文”。")


def _command(text, action):
    # Only harmless terminal punctuation/particles; do not search a substring.
    command = text.strip().casefold().rstrip("。.!！").strip()
    if command.endswith("吧"):
        command = command[:-1]
    if command not in _COMMANDS[action]:
        _fail()


def _questions(notice):
    if type(notice) is not dict or notice.get("interactionType") != "input_request":
        _fail()
    actions = notice.get("actions")
    if type(actions) is not list:
        _fail()
    submits = [a for a in actions if type(a) is dict and a.get("actionId") == "submit"]
    if len(submits) != 1:
        _fail()
    form = submits[0].get("input")
    ui = form.get("uiSchema") if type(form) is dict else None
    if type(ui) is not dict or ui.get("component") != "inputRequest" or type(ui.get("version")) is not int or ui["version"] != 1:
        _fail()
    questions = ui.get("questions")
    if type(questions) is not list or not 1 <= len(questions) <= 32:
        _fail()
    ids = set()
    for question in questions:
        if type(question) is not dict:
            _fail()
        qid = question.get("id")
        options = question.get("options")
        if type(qid) is not str or not qid or qid in ids or type(options) is not list:
            _fail()
        ids.add(qid)
        if type(question.get("multiple")) is not bool or type(question.get("allowCustom")) is not bool:
            _fail()
        option_ids, labels = set(), set()
        for option in options:
            if type(option) is not dict:
                _fail()
            oid, label = option.get("id"), option.get("label")
            if (type(oid) is not str or not oid or oid in option_ids
                    or type(label) is not str or not label.strip() or label in labels):
                _fail()
            option_ids.add(oid)
            labels.add(label)
    return questions


def _clauses(text, count):
    """Q numbers identify positions in the displayed native form, never IDs."""
    text = text.strip()
    if count == 1 and not re.match(r"(?i)^Q\d+\s*[:：]", text):
        return [text]
    # Requiring delimiters prevents interpreting task numbers or unrelated prose
    # as selections. Embedded Q markers in custom text are intentionally refused.
    pieces = re.split(r"[;；\n]", text)
    mapped = {}
    for piece in pieces:
        match = re.fullmatch(r"\s*[Qq]([1-9][0-9]*)\s*[:：]\s*(\S(?:.*\S)?)\s*", piece)
        if not match:
            _fail()
        ordinal = int(match[1])
        if ordinal in mapped or not 1 <= ordinal <= count:
            _fail()
        mapped[ordinal] = match[2]
    if len(mapped) != count:
        _fail()
    return [mapped[i] for i in range(1, count + 1)]


def _selected_text(text, options, selected):
    text = re.sub(r"^(?:选择|选|select\b|choose\b)\s*[:：]?\s*", "", text, flags=re.I).strip()
    labels = {option["label"]: option["id"] for option in options}
    # A full exact label wins over numeric parsing (an option may be named '2').
    if text in labels:
        return selected == [labels[text]]
    tokens = re.split(r"\s*[,，、+]\s*", text)
    if not tokens or any(not token for token in tokens) or len(set(tokens)) != len(tokens):
        return False
    if all(re.fullmatch(r"[1-9][0-9]*", token) for token in tokens):
        indices = [int(token) for token in tokens]
        if any(index > len(options) for index in indices):
            return False
        actual = [options[index - 1]["id"] for index in indices]
    elif all(token in labels for token in tokens):
        actual = [labels[token] for token in tokens]
    else:
        return False
    return len(actual) == len(selected) and set(actual) == set(selected)


def _answer(text, question, answer):
    if type(answer) is not dict or set(answer) - {"optionIds", "customText"}:
        _fail()
    selected = answer.get("optionIds", [])
    custom = answer.get("customText", "")
    if (type(selected) is not list or any(type(x) is not str for x in selected)
            or len(selected) != len(set(selected)) or type(custom) is not str):
        _fail()
    options = question["options"]
    if set(selected) - {o["id"] for o in options}:
        _fail()
    if custom and custom not in text:
        _fail()
    custom = custom.strip()
    if (not selected and not custom or custom and not question["allowCustom"]
            or not question["multiple"] and (len(selected) > 1 or selected and custom)):
        _fail()
    if custom:
        # Multi-choice can combine selections and free text with an explicit
        # separator, e.g. '选择 1,2 | 填写 original'. Custom content stays literal.
        if selected:
            pieces = text.split("|", 1)
            if len(pieces) != 2 or not _selected_text(pieces[0].strip(), options, selected):
                _fail()
            text = pieces[1].strip()
        match = re.fullmatch(r"(?:填写|自填|custom\b)\s*[:：]?\s*(.+)", text, flags=re.I | re.S)
        if not match or match[1].strip() != custom:
            _fail()
    elif not _selected_text(text, options, selected):
        _fail()


def authorize_control(text: str, action: str, notice: dict | None = None,
                      input_data: dict | None = None) -> None:
    """Return None when original text explicitly authorizes this exact action.

    Raises ValueError on unknown actions, ambiguous commands or answers not
    grounded in the supplied original text and native inputRequest v1 form.
    This does not grant permission to act on a stale or foreign notice.
    """
    if type(text) is not str or not text.strip() or len(text) > 32768 or type(action) is not str:
        _fail()
    if action in _COMMANDS:
        if input_data is not None:
            _fail()
        _command(text, action)
        return
    if action != "submit":
        _fail()
    questions = _questions(notice)
    if type(input_data) is not dict or set(input_data) != {"answers"}:
        _fail()
    answers = input_data["answers"]
    if type(answers) is not dict or set(answers) != {q["id"] for q in questions}:
        _fail()
    for question, clause in zip(questions, _clauses(text, len(questions))):
        _answer(clause, question, answers[question["id"]])
