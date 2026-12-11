"""Restore group mention positions in the host-owned, persisted user message."""

from collections.abc import Mapping
import logging
import re

from companion_v2.adapters.astrbot.group_mentions import component_kind
from companion_v2.conversation.group_timing import SELF_MENTION
from companion_v2.conversation.participation_prompts import BARE_GROUP_MENTION_GUIDANCE


logger = logging.getLogger(__name__)
BARE_MENTION_SENTINEL_PROMPT = " "


# AstrBot 4.29 embeds the Chinese text in the handler. Newer versions
# localize it separately. Match the complete text to preserve prompt wrappers.
_HOST_EMPTY_MENTION_PROMPTS = {
    (
        "注意，你正在社交媒体上中与用户进行聊天，用户只是通过@来唤醒你，但并未在这条消息中输入内容，他可能会在接下来一条发送他想发送的内容。"
        "你友好地询问用户想要聊些什么或者需要什么帮助，回复要符合人设，不要太过机械化。"
        "请注意，你仅需要输出要回复用户的内容，不要输出其他任何东西"
    ): f"当前发言人单独 @ 了你。{BARE_GROUP_MENTION_GUIDANCE}只输出要发到群里的回复。",
    (
        "Note: You are chatting with a user on social media. The user just mentioned or called your name "
        "without typing a message yet, and will probably send their actual message next. "
        "Greet them warmly in character and ask what they would like to talk about or need help with, "
        "keeping it natural and not robotic. Output only your reply to the user and nothing else."
    ): (
        "The current speaker sent a standalone mention. Check what that same person just said in this "
        "group, using timing, topic and addressee to judge whether the mention continues their message. "
        "Keep each speaker's messages distinct even if others spoke in between. When the connection is "
        "clear and you have yet to respond, answer their earlier message directly. If the connection is "
        "unclear or there is no relevant message, ask briefly in character. Output only the group reply."
    ),
}


def prefer_group_mention_continuation(event, request) -> bool:
    """Replace AstrBot's bare self-mention prompt on group requests only."""
    message = getattr(event, "message_obj", None)
    if not getattr(message, "group_id", None):
        return False
    parts = getattr(message, "message", None) or ()
    if len(parts) != 1 or component_kind(parts[0]) != "At":
        return False
    bot_id = getattr(message, "self_id", None)
    if not bot_id or str(getattr(parts[0], "qq", "")) != str(bot_id):
        return False
    prompt = getattr(request, "prompt", None)
    if not isinstance(prompt, str):
        return False
    for original, replacement in _HOST_EMPTY_MENTION_PROMPTS.items():
        if original in prompt:
            request.prompt = prompt.replace(original, replacement)
            return True
    return False


async def _resolve_session_conversation(event, native_context):
    """Load or create the session conversation so explicit ProviderRequest keeps history."""
    conv_mgr = getattr(native_context, "conversation_manager", None)
    umo = getattr(event, "unified_msg_origin", None)
    if conv_mgr is None or not isinstance(umo, str) or not umo:
        return None
    get_curr = getattr(conv_mgr, "get_curr_conversation_id", None)
    get_conv = getattr(conv_mgr, "get_conversation", None)
    new_conv = getattr(conv_mgr, "new_conversation", None)
    if not (callable(get_curr) and callable(get_conv)):
        return None
    try:
        cid = await get_curr(umo)
        if not cid and callable(new_conv):
            platform_getter = getattr(event, "get_platform_id", None)
            platform_id = platform_getter() if callable(platform_getter) else None
            cid = await new_conv(umo, platform_id)
        conversation = await get_conv(umo, cid) if cid else None
        if conversation is None and callable(new_conv):
            platform_getter = getattr(event, "get_platform_id", None)
            platform_id = platform_getter() if callable(platform_getter) else None
            cid = await new_conv(umo, platform_id)
            conversation = await get_conv(umo, cid) if cid else None
        return conversation
    except Exception as error:
        logger.warning("[CompanionV2] 裸 @ 会话读取降级 error_type=%s", type(error).__name__)
        return None


async def prepare_bare_mention_request(event, *, native_context=None):
    """Keep bare self-mentions deliverable without polluting ``event.message_str``.

    AstrBot's ``InternalAgentSubStage`` drops events that have neither text,
    media/reply components, nor an explicit ``provider_request``; writing
    ``<提及自己>`` into ``event.message_str`` would pass that placeholder into
    AstrBot's automatic knowledge-base retrieval query.  Attaching a
    whitespace-prompt ``ProviderRequest`` bound to the session conversation
    admits the turn while letting ``_apply_kb()`` skip retrieval cleanly, and
    :func:`restore_bare_mention_prompt` restores ``<提及自己>`` afterwards in
    ``on_llm_request``.
    """
    setter = getattr(event, "set_extra", None)
    getter = getattr(event, "get_extra", None)
    if not callable(setter):
        return False
    if callable(getter) and getter("provider_request") is not None:
        return True
    try:
        from astrbot.core.provider.entities import ProviderRequest
    except Exception:
        return False
    conversation = await _resolve_session_conversation(event, native_context)
    if conversation is None:
        return False
    umo = getattr(event, "unified_msg_origin", "") or ""
    selected_model = getter("selected_model") if callable(getter) else None
    req = ProviderRequest(
        prompt=BARE_MENTION_SENTINEL_PROMPT,
        session_id=umo,
        image_urls=[],
        audio_urls=[],
        conversation=conversation,
        model=selected_model or None,
    )
    if hasattr(req, "retrieval_query"):
        req.retrieval_query = ""
    setter("provider_request", req)
    return True


def restore_bare_mention_prompt(request, prepared):
    """Restore ``<提及自己>`` after AstrBot's pre-hook KB retrieval has run."""
    if not isinstance(prepared, Mapping):
        return
    if not (prepared.get("group_trigger") or {}).get("bare_mention"):
        return
    prompt = getattr(request, "prompt", None)
    if not isinstance(prompt, str) or not prompt.strip():
        request.prompt = SELF_MENTION
    if hasattr(request, "retrieval_query"):
        current_query = getattr(request, "retrieval_query", None)
        if current_query is None or str(current_query).strip() == SELF_MENTION:
            request.retrieval_query = ""


def restore_group_mentions(event, request, native_input, native_context):
    original = getattr(native_input, "group_message_text", None)
    plain = getattr(native_input, "text", None)
    prompt = getattr(request, "prompt", None)
    if not isinstance(original, str) or not isinstance(plain, str) or not isinstance(prompt, str):
        return
    if original == plain:
        return
    config = {}
    getter = getattr(native_context, "get_config", None)
    if callable(getter):
        config = getter(umo=getattr(event, "unified_msg_origin", None))
    provider = config.get("provider_settings", {}) if isinstance(config, Mapping) else {}
    prefixes = list(config.get("wake_prefix", ())) if getattr(event, "is_at_or_wake_command", False) else []
    prefixes.append(provider.get("wake_prefix", ""))
    variants = [(plain, original), (plain.strip(), original.strip())]
    if not plain.strip():
        variants.append((BARE_MENTION_SENTINEL_PROMPT, original))
    if not plain.strip() and any(
            getattr(getattr(part, "type", None), "value", getattr(part, "type", None))
            in {"Reply", "Image", "Record", "Video", "File", "Forward"}
            for part in getattr(getattr(event, "message_obj", None), "message", ())):
        variants.append(("<attachment>", original))
    # Strip only configured command/provider prefixes. Keep a leading native
    # self mention when the command prefix followed that mention in the source.
    for prefix in prefixes:
        if not isinstance(prefix, str) or not prefix:
            continue
        for before, after in tuple(variants):
            if not before.startswith(prefix):
                continue
            leading = re.match(r"(?:" + re.escape(SELF_MENTION) + r"\s*)*", after).end()
            if after[leading:].startswith(prefix):
                remainder = after[:leading] + after[leading + len(prefix):]
                variants.extend(((before[len(prefix):], remainder),
                                 (before[len(prefix):].strip(), remainder.strip())))
    template = provider.get("prompt_prefix", "")
    for before, after in tuple(variants):
        if template:
            variants.append((template.replace("{{prompt}}", before), template.replace("{{prompt}}", after))
                if "{{prompt}}" in template else (template + before, template + after))
    for before, after in variants:
        if prompt == before:
            request.prompt = after
            return
