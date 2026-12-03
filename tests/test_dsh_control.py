"""Isolated original-human-intent tests; no AstrBot SDK, network or database."""
import importlib.util
from pathlib import Path
import unittest

_SPEC = importlib.util.spec_from_file_location(
    "dsh_control_under_test", Path(__file__).resolve().parents[1] / "astrbot_host/dsh/control.py")
_MODULE = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MODULE)
authorize_control = _MODULE.authorize_control


def form(*questions):
    return {"interactionType": "input_request", "actions": [{"actionId": "submit", "input": {
        "uiSchema": {"component": "inputRequest", "version": 1, "questions": list(questions)}}}]}


def question(qid="first", multiple=False, custom=True, labels=("横图", "竖图", "自动")):
    return {"id": qid, "multiple": multiple, "allowCustom": custom,
            "options": [{"id": "o_" + str(i), "label": label} for i, label in enumerate(labels)]}


def data(**answers):
    return {"answers": answers}


def selected(*ids, **extra):
    return {"optionIds": list(ids), **extra}


class ControlTests(unittest.TestCase):
    def assertDenied(self, text, action="submit", notice=None, input_data=None):
        with self.assertRaises(ValueError):
            authorize_control(text, action, notice, input_data)

    def test_explicit_commands(self):
        for action, commands in {
            "continue": ["继续", "继续任务", "让它继续吧", "Please continue!", "resume"],
            "allow-once": ["同意", "允许一次", "批准吧", "allow once"],
            "reject": ["拒绝", "不同意", "deny"],
            "cancel": ["取消", "取消问答", "cancel"],
        }.items():
            for text in commands:
                with self.subTest(action=action, text=text):
                    self.assertIsNone(authorize_control(text, action))

    def test_negation_and_indirect_text_do_not_authorize(self):
        for action, texts in {
            "continue": ["不要继续", "别继续", "不继续", "不要让它继续吧", "请不要继续", "don't continue", "do not continue", "他说继续", "继续吗？", "如果失败就继续", "继续但先等一下"],
            "allow-once": ["不要同意", "不同意", "不允许", "不要批准", "do not approve", "don't allow", "他说同意", "同意吗", "我没说同意", "同意或拒绝都行", "\"同意\""],
            "reject": ["不要拒绝", "他说拒绝", "do not reject"],
            "cancel": ["不要取消", "do not cancel"],
        }.items():
            for text in texts:
                with self.subTest(action=action, text=text):
                    self.assertDenied(text, action)

    def test_unknown_and_invalid_types(self):
        for text, action in [(None, "continue"), ("", "continue"), ("同意", "approve"), ("同意", None)]:
            self.assertDenied(text, action)
        self.assertDenied("同意", "allow-once", input_data={})

    def test_single_option_label_or_ordinal(self):
        notice = form(question())
        for text in ["竖图", "选择 竖图", "选2", "choose 2", "Q1: 2"]:
            self.assertIsNone(authorize_control(text, "submit", notice, data(first=selected("o_1"))))

    def test_wrong_option_and_arbitrary_numbers(self):
        notice = form(question())
        for text in ["选择 1", "可能是2", "任务2完成了", "不要选择2", "不选竖图", "1或2", "选择 4", "选择 0"]:
            self.assertDenied(text, notice=notice, input_data=data(first=selected("o_1")))

    def test_multi_choice_exact_set(self):
        notice = form(question(multiple=True))
        for text in ["选择 1,3", "自动、横图", "choose 3+1"]:
            authorize_control(text, "submit", notice, data(first=selected("o_0", "o_2")))
        for text in ["选择 1", "选择 1,2,3", "选择 1,1", "选择 1和3"]:
            self.assertDenied(text, notice=notice, input_data=data(first=selected("o_0", "o_2")))

    def test_custom_literal(self):
        notice = form(question())
        for text in ["填写 请用16:9", "自填：请用16:9", "custom: 请用16:9"]:
            authorize_control(text, "submit", notice, data(first={"customText": "请用16:9"}))
        for text in ["请用16:9", "填写 请用1:1", "我之前说过请用16:9"]:
            self.assertDenied(text, notice=notice, input_data=data(first={"customText": "请用16:9"}))

    def test_custom_cannot_be_invented_or_substring_of_unrelated_prose(self):
        self.assertDenied("填写 不要部署", notice=form(question()), input_data=data(first={"customText": "部署"}))
        self.assertDenied("填写 原文", notice=form(question(custom=False)), input_data=data(first={"customText": "原文"}))
        self.assertDenied("填写 原文", notice=form(question()), input_data=data(first={"customText": " 原文 "}))

    def test_multi_choice_with_custom(self):
        notice = form(question(multiple=True))
        authorize_control("选择 1,2 | 填写 其他要求", "submit", notice,
                          data(first=selected("o_0", "o_1", customText="其他要求")))
        self.assertDenied("选择 1 | 填写 其他要求", notice=notice,
                          input_data=data(first=selected("o_0", "o_1", customText="其他要求")))

    def test_multiple_questions_require_explicit_q_numbers(self):
        notice = form(question(), question("second"))
        answers = data(first=selected("o_1"), second=selected("o_0"))
        for text in ["Q1: 2; Q2: 1", "Q2：横图；Q1：竖图", "Q1: 2\nQ2: 1"]:
            authorize_control(text, "submit", notice, answers)
        for text in ["2,1", "选择2和1", "Q1: 2", "Q1: 2; Q1: 1", "Q1: 2; Q3: 1", "Q1: 1; Q2: 2"]:
            self.assertDenied(text, notice=notice, input_data=answers)

    def test_native_form_and_answer_structure_rejections(self):
        notice = form(question())
        invalid = [
            {}, {"answers": {}}, data(other=selected("o_0")),
            {**data(first=selected("o_0")), "extra": True},
            data(first={"optionIds": ["o_0"], "extra": "x"}),
            data(first=selected("unknown")), data(first=selected("o_0", "o_0")),
            data(first=selected("o_0", "o_1")),
            data(first=selected("o_0", customText="x")),
            data(first={}), data(first={"optionIds": "o_0"}),
            data(first={"customText": 1}), data(first={"optionIds": [1]}),
        ]
        for answer in invalid:
            with self.subTest(answer=answer):
                self.assertDenied("选择1", notice=notice, input_data=answer)
        for malformed in [None, {}, form(), form(question(), question()),
                          {"interactionType": "approval", "actions": []}]:
            self.assertDenied("选择1", notice=malformed, input_data=data(first=selected("o_0")))

    def test_cross_question_option_ids_rejected(self):
        q2 = question("second")
        q2["options"][0]["id"] = "unique_other"
        self.assertDenied("Q1: 1; Q2: 1", notice=form(question(), q2),
                          input_data=data(first=selected("unique_other"), second=selected("o_0")))

    def test_labels_are_data_not_permission(self):
        notice = form(question(labels=("同意", "不同意")))
        authorize_control("不同意", "submit", notice, data(first=selected("o_1")))
        self.assertDenied("不同意", notice=notice, input_data=data(first=selected("o_0")))
        self.assertDenied("不同意", "allow-once", notice)

    def test_duplicate_malformed_form(self):
        q = question()
        q["options"][1]["id"] = "o_0"
        self.assertDenied("选择1", notice=form(q), input_data=data(first=selected("o_0")))
        q = question()
        q["multiple"] = "false"
        self.assertDenied("选择1", notice=form(q), input_data=data(first=selected("o_0")))


if __name__ == "__main__":
    unittest.main()
