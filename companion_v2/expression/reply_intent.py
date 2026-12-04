"""Optional reaction intent authored alongside the native text reply."""

import html
import json
import re

from companion_v2.conversation.text_processing import (
    REACTION_EXPRESSION_TAG_NAME, strip_internal_expression_protocol,
)
from companion_v2.conversation.trailing_meta import extract_trailing_meta
from companion_v2.conversation.voice_markup import VOICE_PROTOCOL_GT, VOICE_PROTOCOL_LT


_BLOCK = re.compile(
    rf"(?is){VOICE_PROTOCOL_LT}\s*{REACTION_EXPRESSION_TAG_NAME}\b[^>]*?{VOICE_PROTOCOL_GT}(.*?)"
    rf"{VOICE_PROTOCOL_LT}\s*/\s*{REACTION_EXPRESSION_TAG_NAME}\s*{VOICE_PROTOCOL_GT}"
)
INSTRUCTION = "正文先完整回应用户。图库表情遵循本轮的呈现指引。"
TURN_INSTRUCTION = """本轮图库表情可用。图片能自然补足语气时，可在完整正文末尾的 <pc_meta>{"reaction":{"intent":"交流用途、态度和当前语境","appropriate":true}}</pc_meta>（或兼容旧标签 <pc_reaction_expression>{"intent":"交流用途、态度和当前语境"}</pc_reaction_expression>）中声明检索意图；不适合附图时可将 reaction.appropriate 设为 false 或直接省略。严肃、敏感、冲突、用户要求纯文字或没有合适表达时，直接写正文。
自动附图由程序检索，用户明确要求查找图库时再用 reaction.search。先拿到工具结果，再写一次完整回复。工具已经发图时无需附加意图。没有可用结果时直接完成正文，按实际结果描述发图情况。"""


def extract_reply_reaction_meta(text):
    """Extract ``(clean_text, intent, appropriate, decided)`` from ``<pc_meta>`` or legacy tags.

    ``appropriate`` is ``True`` / ``False`` only when explicitly declared by the
    Main LLM in ``<pc_meta>``; ``None`` otherwise (e.g. legacy tags).
    ``decided`` is ``True`` whenever a valid reaction decision was authored.
    """
    if not isinstance(text, str):
        return text, "", None, False
    clean, meta = extract_trailing_meta(text)
    if meta.reaction is not None:
        appropriate = meta.reaction.get("appropriate")
        intent = "" if appropriate is False else str(meta.reaction.get("intent") or "")
        return clean, intent, appropriate, True
    return clean, "", None, False


def extract_reply_intent(text):
    """Keep the prose even if an optional internal block is malformed."""
    if not isinstance(text, str):
        return text, ""
    clean, intent, _appropriate, _decided = extract_reply_reaction_meta(text)
    return clean, intent


def authored_reply_decision(text):
    """Distinguish a deliberate no-image decision from a missing protocol."""
    if not isinstance(text, str):
        return False
    _clean, _intent, _appropriate, decided = extract_reply_reaction_meta(text)
    return decided


def reply_context_intent(input_text, reply_text):
    """Use the actual role reply as semantic material when no intent was authored."""
    if not isinstance(reply_text, str) or not reply_text.strip():
        return ""
    reply = reply_text.strip()[:1000]
    original = input_text.strip()[:400] if isinstance(input_text, str) else ""
    return ("角色本轮实际回应：" + reply + ("\n用户原话：" + original if original else "")
            + "\n表情用于补充角色回应的态度，不机械复刻用户情绪。")
