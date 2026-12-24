"""First-party model tool for one explicit, event-scoped poke.

旧版把"摸摸/拍一拍"放在主动动作里，只能由系统按概率发起；这里补的是同一件事的
按需入口：对方明确点名要你戳谁时，模型可以真的戳一下，而不是只用文字假装。
它只作用于当前会话，不跨窗口、不解析到其他群，也不替代文字回复。
"""

from companion_v2.conversation.pokes import POKE_TOOL_SCHEMA_MAX_TIMES
from companion_v2.execution.models import encode
from companion_v2.model_gateway.models import ToolSpec


POKE_ACTION = "interaction.poke"

POKE_SPEC = ToolSpec(
    POKE_ACTION,
    "戳一戳（拍一拍）当前会话里的对象：无论对方开口要求，还是聊到兴头上想顺手戳一下或连戳几下都可调用。"
    f"群聊填 target（昵称、群名片或账号，不猜同名），私聊可省；可用 times 指定连戳 1–{POKE_TOOL_SCHEMA_MAX_TIMES} 下。"
    "它不代替文字回复；以返回的实际送达次数（delivered_times）为准自然接话，未知状态不要盲目重试。",
    encode({
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "target": {
                "type": "string",
                "description": "群聊必填：要戳的人的昵称、群名片或账号；私聊可省略。",
            },
            "times": {
                "type": "integer",
                "minimum": 1,
                "maximum": POKE_TOOL_SCHEMA_MAX_TIMES,
                "description": f"可选：连续戳的次数（1–{POKE_TOOL_SCHEMA_MAX_TIMES}，默认 1）。按对方要求或你此刻真实的脾气与心情自主决定戳几下。",
            },
            "reason": {
                "type": "string",
                "description": "可选：简短动机备注，仅进审计，不发给对方。",
            },
        },
        "required": [],
    }),
)


__all__ = ["POKE_ACTION", "POKE_SPEC"]
