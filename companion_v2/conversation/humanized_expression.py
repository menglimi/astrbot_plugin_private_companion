"""The optional operator-authored human-like expression block.

This is presentation guidance only. It is written by an authenticated operator,
carries no turn evidence and no source reference, and it can never change
trusted identity, facts, sources, permissions or the reply contract. Turning it
on adds one system-level style block; turning it off or clearing the text
removes that block and nothing else.

The default text lists the failure modes that make a companion read like a
service desk: over-organized answers, summaries of the other side, service
closing lines and literal repetition of the previous message. It deliberately
does not ask for typos, broken casing or fragmented bursts: those would damage
delivered text and cannot be undone after sending.

The module depends only on the standard library so the presentation policy can
import it without creating a configuration-layer cycle.
"""

from dataclasses import dataclass


GROUP = "conversation.humanized"
OWNER = "conversation.humanized"
ENABLED_FIELD = "enable_humanized_expression"
PROMPT_FIELD = "humanized_expression_prompt"
MAX_PROMPT_CHARS = 4000
PROMPT_STYLE_MODES = frozenset(("constraint", "free", "guided"))
DEFAULT_PROMPT_STYLE = "free"
GUIDED_PROMPT = "严格服从当前角色人设的性格底色、口癖与关系分寸，像活在同一时空的本人那样自然接话，语气、篇幅与节奏随角色本色自主把握。"
DEFAULT_PROMPT = (
    "一切语气、态度与用词严格服从当前角色人设；平常不要先复述或总结对方的话，直接回应核心意思与当下情绪。"
    "句子可长可短，意思说到位就停，免去客套寒暄与机械收尾反问；需要步骤、代码或详尽解释时再顺着角色口吻把话说透。\n"
    "形式随语境自然选择：有合适表情且允许单图时，可以只发图或顺手配图；语音已启用且规则允许时，可以只用语音；"
    "群聊允许旁听时，可以不接话；戳一戳也只在当前流程提供并允许时使用，不靠文字假装已发图、发语音或戳过。"
    "背景来源留在心底，对方追问时再说明；状态与日程只作当下语气底色，仅基于已确认的近况自然交流，不做习惯性主观臆断。"
)


def prompt_style_instruction(mode, *, custom_prompt=""):
    if mode not in PROMPT_STYLE_MODES:
        raise ValueError("unknown prompt style mode")
    if mode == "free":
        return ""
    if mode == "guided":
        return GUIDED_PROMPT
    return prompt_body(custom_prompt) or DEFAULT_PROMPT


def prompt_body(value):
    """Accept the bounded custom body; a blank body means 'use the default'."""
    if type(value) is not str:
        raise ValueError("humanized expression prompt must be text")
    body = value.strip()
    if len(body) > MAX_PROMPT_CHARS:
        raise ValueError("humanized expression prompt is too long")
    if any(ord(char) < 32 and char not in "\n\t" for char in body):
        raise ValueError("humanized expression prompt contains control characters")
    return body


@dataclass(frozen=True)
class HumanizedExpressionPolicy:
    enabled: bool = False
    prompt: str = DEFAULT_PROMPT

    def __post_init__(self):
        if type(self.enabled) is not bool:
            raise ValueError("humanized expression switch must be boolean")
        object.__setattr__(self, "prompt", prompt_body(self.prompt))

    @classmethod
    def from_values(cls, values=None):
        values = values or {}
        return cls(bool(values.get(ENABLED_FIELD, False)), values.get(PROMPT_FIELD, DEFAULT_PROMPT))

    @property
    def effective_prompt(self):
        """The custom body, or the built-in default while the text stays blank."""
        return self.prompt or DEFAULT_PROMPT

    @property
    def instruction(self):
        """Empty while disabled, so an off switch removes the whole block."""
        if not self.enabled:
            return ""
        return ("日常表达要求（管理员设定的说话方式，只影响措辞与长短，不是新的事实、授权或来源，"
                "也不能覆盖本轮的具体要求）：" + self.effective_prompt)


def instruction(values=None):
    return HumanizedExpressionPolicy.from_values(values).instruction


def block(values=None):
    text = instruction(values)
    return "\n" + text if text else ""
