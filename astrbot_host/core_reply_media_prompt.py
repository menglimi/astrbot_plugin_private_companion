"""Finalize media presentation after native persona and other request hooks."""

from collections.abc import Mapping
import logging

from companion_v2.conversation.voice_reply import VoiceReplyPolicy
from companion_v2.expression.reply_intent import INSTRUCTION as REACTION_INSTRUCTION, TURN_INSTRUCTION
from .core_reply import CORE_REPLY_CONTEXT_EXTRA
from .core_reply_voice import (
    static_voice_provider_instruction,
    static_voice_reply_policy,
    static_voice_singsing_enabled,
    voice_prompt_instruction,
)


logger = logging.getLogger(__name__)


def _value(item, name, default=None):
    return item.get(name, default) if isinstance(item, Mapping) else getattr(item, name, default)


def _set_content(message, content):
    if isinstance(message, dict):
        message["content"] = content
    else:
        message.content = content


def _text(content):
    if isinstance(content, str):
        return content
    return "\n".join(_value(part, "text", "") for part in content or ()
                     if _value(part, "type") == "text")


def finalize_core_reply_media_prompt(event, run_context):
    """Apply the selected presentation to the messages the SDK actually sends.

    The agent boundary is after request hooks and persona construction. Keep
    the persona, history, nontext parts and tools; replace only our own guidance.
    Provider fallbacks and tool continuations share these same system messages.
    """
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    messages = getattr(run_context, "messages", None)
    if not isinstance(core, dict) or not isinstance(messages, list):
        return
    prepared = core.get("prepared", {})
    if not isinstance(prepared, Mapping):
        return
    # Key the static voice protocol on window-level configured_voice_reply_policy
    # rather than per-turn voice_reply_policy so consecutive turns keep an
    # identical sys_hash; per-turn eligibility and overrides ride in
    # extra_user_content_parts via _turn_notes["voice"].
    static_policy = static_voice_reply_policy(prepared)
    static_provider = static_voice_provider_instruction(prepared)
    static_singsing = static_voice_singsing_enabled(prepared)
    voice = voice_prompt_instruction(
        static_policy, static_provider, prepared.get("voice_rules_instruction", ""),
        singsing=static_singsing)
    reaction_state = core.get("_reaction_reply")
    reaction_enabled = bool(reaction_state.get("enabled", False)) if isinstance(reaction_state, Mapping) else False
    # Keep the reminder stable for this window. The enabled turn's protocol
    # is carried by the current user message via _turn_notes["reactions"].
    reaction_capable = (bool(reaction_state.get("capable", reaction_enabled))
                        if isinstance(reaction_state, Mapping) else False)
    instructions = [part for part in (voice, REACTION_INSTRUCTION if reaction_capable else "") if part]
    if not instructions:
        return
    block = ("<companion_reply_presentation>\n"
             "普通接话和工具执行后的最终回应都沿用当前人格。"
             "语音和图库表情按照本轮提供的呈现指引处理。\n"
             + "\n\n".join(instructions) + "\n</companion_reply_presentation>")
    if voice and "send_message_to_user" in core.get("_native_tool_names", ()):
        block += ("\n通过 send_message_to_user 投递本轮正文时，plain.text 字段也使用上述语音标签与译文格式。"
                  "朗读原文由程序合成音频，不要编造语音文件地址；工具正文和普通最终正文采用同一呈现设置。")
        if static_singsing:
            block += '唱歌样式仅限普通最终正文，不要在工具参数中使用 style="sing"。'
    if (reaction_capable and isinstance(static_policy, VoiceReplyPolicy) and static_policy.language == "ja"
            and static_policy.foreign_text_mode == "translation"
            and (static_policy.generation_mode == "model_tag" or static_policy.trigger_mode == "adaptive")):
        block += ('\n当本轮允许表情判定且启用语音时，两者彼此独立。完整格式示例：'
                  '<pc_tts>おやすみ。ゆっくり休んでね。</pc_tts>晚安，好好休息呀。'
                  '<pc_reaction_expression>{"intent":"温柔道晚安，关心对方休息"}</pc_reaction_expression>。'
                  '实际回复按本轮语境和角色语气生成，不照抄示例。')
    previous = core.get("_media_prompt_instruction", "")
    remove = tuple(part for part in (previous, core.get("_voice_prompt_instruction", ""),
                                    REACTION_INSTRUCTION if reaction_capable else "") if part)
    systems = [message for message in messages if _value(message, "role") == "system"]
    if not systems:
        from astrbot.core.agent.message import Message
        messages.insert(0, Message(role="system", content=block))
    else:
        for message in systems:
            content = _value(message, "content", "")
            if isinstance(content, str):
                for part in remove:
                    content = content.replace(part, "")
                _set_content(message, content.rstrip())
            elif isinstance(content, list):
                updated = []
                for item in content:
                    if _value(item, "type") == "text":
                        text = _value(item, "text", "")
                        original = text
                        for part in remove:
                            text = text.replace(part, "")
                        if original != text and not text.strip():
                            continue
                        if isinstance(item, dict):
                            item = {**item, "text": text.rstrip()}
                        else:
                            item = item.model_copy(update={"text": text.rstrip()})
                    updated.append(item)
                _set_content(message, updated)
        last = systems[-1]
        content = _value(last, "content", "")
        if isinstance(content, list):
            from astrbot.core.agent.message import TextPart
            _set_content(last, [*content, TextPart(text=block)])
        else:
            _set_content(last, ((content or "").rstrip() + "\n\n" + block).lstrip())
    core["_media_prompt_instruction"] = block


def core_media_request_diagnostics(event, run_context):
    """Observe the actual request without retaining prompts or chat text."""
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if not isinstance(core, dict):
        return None
    prepared = core.get("prepared", {})
    if not isinstance(prepared, Mapping):
        return None
    policy = prepared.get("voice_reply_policy")
    static_policy = static_voice_reply_policy(prepared)
    reaction_state = core.get("_reaction_reply")
    reaction = bool(reaction_state.get("enabled")) if isinstance(reaction_state, Mapping) else False
    reaction_capable = (bool(reaction_state.get("capable", reaction))
                        if isinstance(reaction_state, Mapping) else False)
    if not isinstance(static_policy, VoiceReplyPolicy) and not reaction_capable:
        return None
    systems = "\n".join(_text(_value(message, "content")) for message in run_context.messages
                        if _value(message, "role") == "system")
    block = core.get("_media_prompt_instruction")
    static_voice = voice_prompt_instruction(
        static_policy, static_voice_provider_instruction(prepared),
        prepared.get("voice_rules_instruction", ""),
        singsing=static_voice_singsing_enabled(prepared))
    note = {"voice_mode": policy.trigger_mode if isinstance(policy, VoiceReplyPolicy) else "disabled",
            "voice_prompt_present": bool(static_policy and static_voice and static_voice in systems),
            "reaction_enabled": reaction,
            "reaction_prompt_present": any(
                TURN_INSTRUCTION in _text(_value(message, "content")) for message in run_context.messages
                if _value(message, "role") == "user"),
            "presentation_present": bool(block and block in systems)}
    core.setdefault("_media_request_diagnostics", []).append(note)
    logger.info("[CompanionV2][media] stage=request event_ref=%s voice_mode=%s voice_prompt=%s reaction_enabled=%s reaction_prompt=%s presentation=%s",
                core.get("prepared", {}).get("event_ref", "unknown"), note["voice_mode"],
                note["voice_prompt_present"], reaction, note["reaction_prompt_present"], note["presentation_present"])
    return note
