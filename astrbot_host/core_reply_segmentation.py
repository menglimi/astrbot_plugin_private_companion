"""Complete native reply segmentation while retaining AstrBot delivery."""

import asyncio
from collections.abc import Mapping
from dataclasses import fields
import logging
import re

from astrbot.core.message.components import Node, Plain, Record
from astrbot.core.message.message_event_result import MessageChain

from companion_v2.conversation.segmentation import SegmentationPolicy, part_gap_seconds
from companion_v2.conversation.segment_control import (
    LLM_SEGMENT_MARKER,
    control_token_ranges,
    controlled_parts,
)
from companion_v2.conversation.stream_segments import TextSegmentStream
from companion_v2.conversation.text_processing import InternalExpressionProtocolFilter
from companion_v2.conversation.voice_markup import strip_turn_instructions
from companion_v2.conversation.voice_reply import (
    AuthoredSpeech, VoiceReplyPolicy, strip_breeze_body_cues, strip_voice_markup,
)
from companion_v2.sources.privacy import redact_text
from .core_reply import (
    CORE_REPLY_CONTEXT_EXTRA,
    _is_core_reply_result,
    is_core_delivery_guard_active,
    is_core_reply_stream,
    managed_core_delivery,
    sent_core_text,
)
from .core_reply_presentation import (
    core_reply_presentation, has_reply_body, mark_presented, note_removed_text, present_text_parts,
    strip_internal_expression_message, strip_plaintext_tool_calls,
)
from .core_reply_voice import (
    _cleanup_voice_policy,
    cancel_core_voice_segment_prefetch,
    capture_core_voice_message,
    init_core_voice_segment_prefetch,
    remember_core_voice_instructions,
)


logger = logging.getLogger(__name__)
MARKED = "_companion_v2_segmented"
NATIVE_PROMPT = (
    "群聊正文按语意自然停顿；一两句通常就够，不为凑段数扩写。只有清楚的主题转折才拆开长文。"
    "连续标点（例如 ...？、？！）保持在同一条消息里，不要生成以孤立标点开头的气泡；称呼或短分句跟随完整回应。"
    "需要主动指定独立气泡时，边界只用完整标记 {{split_marker}} 单独占一行。"
    "标记不是正文；不要放进代码、引用或链接。直接输出聊天正文，不输出 JSON 或 claims。"
)
PRIVATE_PROMPT = (
    "普通私聊正文按自然停顿组织，完整接住对方的话；不要为凑条数扩写或拆散一句话、称呼与回应、因果解释。"
    "先看完整条回复再安排边界，避免前几条很短、最后一条收进大量剩余内容。"
    "连续标点（例如 ...？、？！）保持在同一条消息里，不要生成以孤立标点开头的气泡。"
    "需要指定独立气泡时，边界只用完整标记 {{split_marker}} 单独占一行。"
    "标记不是正文；不要放进代码、引用或链接。直接输出聊天正文，不输出 JSON 或内部字段。"
)


def segmentation_instruction(event, request=None):
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    segment = (core.get("_reply_segmentation") or core.get("_group_segmentation")
               if isinstance(core, dict) else None)
    if not segment or not segment["policy"].enabled:
        return ""
    policy = segment["policy"]
    request_streaming = (getattr(request, "enable_streaming", False) is True
                         or getattr(request, "stream", False) is True)
    if (request_streaming
            or getattr(event, "get_extra", lambda *_: None)("enable_streaming") is True):
        return ""
    prepared = core.get("prepared") or {}
    if not policy.llm_controlled:
        return ""
    prompt = re.sub(r"\{\{\s*split_marker\s*\}\}", lambda _: LLM_SEGMENT_MARKER,
                    policy.prompt or (NATIVE_PROMPT if prepared.get("channel") == "group" else PRIVATE_PROMPT),
                    flags=re.I)
    return prompt


def _parts(policy, text):
    if not text.strip():
        return (text,) if text else ()
    parts, _ = controlled_parts(text)
    if not parts:
        return ()
    return policy.parts(text) if len(text) <= 65536 else ("".join(parts),)


def _extract_non_ws_prefix(text, count, clean_leading_ws=0):
    if count <= 0:
        return ""
    seen = 0
    for index, char in enumerate(text):
        if not char.isspace():
            seen += 1
            if seen > count:
                return text[:max(0, index - clean_leading_ws)]
    return ""


def _match_pre_split_parts(body, pre_split, used_count):
    if not pre_split or used_count >= len(pre_split):
        return None, used_count
    entry = pre_split[used_count]
    clean_joined = entry["clean_joined"]
    planned = entry["parts"]
    if body == clean_joined:
        return planned, used_count + 1
    if used_count == 0 and clean_joined and body.endswith(clean_joined):
        prefix = body[:len(body) - len(clean_joined)]
        return (prefix + planned[0], *planned[1:]), used_count + 1
    compact_body = re.sub(r"\s+", "", body)
    compact_clean = re.sub(r"\s+", "", clean_joined)
    if compact_body == compact_clean:
        return planned, used_count + 1
    if used_count == 0 and compact_clean and compact_body.endswith(compact_clean):
        clean_leading_ws = len(clean_joined) - len(clean_joined.lstrip())
        prefix = _extract_non_ws_prefix(
            body, len(compact_body) - len(compact_clean), clean_leading_ws=clean_leading_ws)
        if prefix:
            return (prefix + planned[0], *planned[1:]), used_count + 1
    return None, used_count


def _present_pre_split_parts(body, matched_parts, presentation, *, tool_names=()):
    from companion_v2.conversation.text_processing import strip_internal_expression_protocol

    cleaned_body = strip_internal_expression_protocol(body)
    cleaned_body, _removed = strip_plaintext_tool_calls(cleaned_body, tool_names)
    if presentation is not None:
        text, leaked = presentation.framework_guard(cleaned_body)
        if leaked:
            return (text,)
    output = []
    for segment in matched_parts:
        output.extend(present_text_parts(
            segment, presentation, split=lambda item: (item,), tool_names=tool_names))
    return tuple(output)


def split_message(message, policy, presentation=None, *, scope_kind="private", tool_names=(), pre_split=None):
    """Preserve component order; quote/mention headers occur only once."""
    if presentation is not None:
        source_text = (message if isinstance(message, str) else "".join(
            component.text for component in getattr(message, "chain", ()) if isinstance(component, Plain)))
        source_text, _removed_tool_calls = strip_plaintext_tool_calls(source_text, tool_names)
        if presentation.forbidden_word_guard(source_text, scope_kind=scope_kind):
            return ()

    def parts(text, matched=None):
        if matched is not None:
            return (_present_pre_split_parts(text, matched, presentation, tool_names=tool_names)
                    if presentation is not None else matched)
        return (present_text_parts(text, presentation, lambda body: _parts(policy, body),
                                   tool_names=tool_names)
                if presentation is not None else _parts(policy, text))

    if isinstance(message, str):
        return tuple(mark_presented(part, presentation) if presentation is not None else part
                     for part in parts(message))
    chain = getattr(message, "chain", None)
    if not isinstance(chain, (list, tuple)):
        return (message,)
    groups, current, index, pre_split_index = [], [], 0, 0
    while index < len(chain):
        component = chain[index]
        if not isinstance(component, Plain):
            current.append(component)
            index += 1
            continue
        body = ""
        while index < len(chain) and isinstance(chain[index], Plain):
            body += chain[index].text
            index += 1
        matched, pre_split_index = _match_pre_split_parts(body, pre_split, pre_split_index)
        for number, text in enumerate(parts(body, matched)):
            if number:
                groups.append(current)
                current = []
            current.append(Plain(text))
    if current:
        groups.append(current)
    derive = getattr(message, "derive", None)
    result = []
    for group in groups:
        if presentation is not None and not has_reply_body(group):
            continue
        part = derive(group) if callable(derive) else MessageChain(chain=group)
        setattr(part, MARKED, True)
        if presentation is not None:
            mark_presented(part, presentation)
        result.append(part)
    return tuple(result)


def _strip_breeze_body(chain):
    """Breeze-only: keep Breeze bracket tags out of the visible text that is sent.

    The tags are engine syntax only inside <pc_tts>; one written outside is
    display text for this provider and must not reach the user.  The shared body
    cue set deliberately stays Breeze-free (other engines treat [笑] as prose).
    """
    for index, part in enumerate(chain):
        if isinstance(part, Plain) and type(part.text) is str:
            cleaned = strip_breeze_body_cues(part.text)
            if cleaned != part.text:
                chain[index] = Plain(cleaned)


def _strip_turn_instructions_chain(chain):
    """Drop <pc_instr> notes and the lines they alone occupied from each Plain part."""
    for index, part in enumerate(chain):
        if isinstance(part, Plain) and type(part.text) is str:
            cleaned = strip_turn_instructions(part.text)
            if cleaned != part.text:
                chain[index] = Plain(cleaned)


def _will_voice_deliver(core, prepared):
    if isinstance(core, dict) and core.get("_voice_authored"):
        return True
    policy = prepared.get("voice_reply_policy") if isinstance(prepared, Mapping) else None
    return isinstance(policy, VoiceReplyPolicy) and not policy.uses_model_tags


def prepare_core_result_decoration(event, *, astrbot_config=None):
    """Sanitize control tokens and keep segmented/voiced replies intact across ResultDecorateStage."""
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if not isinstance(core, dict):
        return
    if not core.get("delivery_guard_active") or not _is_core_reply_result(event):
        core.pop("_prepared_decoration", None)
        core.pop("_deferred_t2i", None)
        return
    getter = getattr(event, "get_result", None)
    result = getter() if callable(getter) else None
    chain = getattr(result, "chain", None)
    if result is None or not isinstance(chain, list) or not chain:
        core.pop("_prepared_decoration", None)
        core.pop("_deferred_t2i", None)
        return
    content_type = getattr(getattr(result, "result_content_type", None), "name", None)
    if content_type in {"STREAMING_RESULT", "STREAMING_FINISH"}:
        core.pop("_prepared_decoration", None)
        core.pop("_deferred_t2i", None)
        return

    plain_snapshot = tuple(part.text for part in chain if isinstance(part, Plain))
    previous = core.get("_prepared_decoration")
    if (isinstance(previous, dict) and previous.get("result") is result
            and previous.get("plain_texts") == plain_snapshot):
        return
    core.pop("_prepared_decoration", None)

    prepared = core.get("prepared")
    prepared = prepared if isinstance(prepared, Mapping) else {}
    voice_policy = prepared.get("voice_reply_policy")
    if isinstance(voice_policy, VoiceReplyPolicy):
        cleaned = capture_core_voice_message(event, result)
        if cleaned is not result and isinstance(getattr(cleaned, "chain", None), list):
            chain[:] = cleaned.chain
    elif any(isinstance(part, Plain) and strip_voice_markup(part.text) != part.text for part in chain):
        updated = []
        for part in chain:
            if isinstance(part, Plain):
                cleaned_text = strip_voice_markup(part.text)
                if cleaned_text or not part.text:
                    updated.append(part if cleaned_text == part.text else Plain(cleaned_text))
            else:
                updated.append(part)
        chain[:] = updated

    # Breeze 的 34 个中文方括号标签只在 <pc_tts> 内是引擎指令；模型把它们写到
    # 标签外时，共享的 _BODY_CUES 有意不认（别的引擎当正文），所以只在本轮
    # Provider 是 Breeze 时把最终外发的可见正文再清一遍。朗读侧不能剥：标签
    # 是引擎产生非语言声音的依据，剥掉就没有声音。
    if prepared.get("voice_provider_is_breeze"):
        _strip_breeze_body(chain)

    if not chain:
        return

    seg_state = core.get("_reply_segmentation") or core.get("_group_segmentation")
    seg_policy = seg_state.get("policy") if isinstance(seg_state, dict) else None

    new_chain = []
    runs = []
    has_multi_segments = False
    index = 0
    while index < len(chain):
        component = chain[index]
        if not isinstance(component, Plain):
            new_chain.append(component)
            index += 1
            continue
        start = index
        body_parts = []
        while index < len(chain) and isinstance(chain[index], Plain):
            body_parts.append(chain[index].text)
            index += 1
        raw_body = "".join(body_parts)
        if seg_policy is not None:
            planned = _parts(seg_policy, raw_body)
        else:
            clean_parts, _ = controlled_parts(raw_body)
            joined_clean = "".join(clean_parts)
            planned = (joined_clean,) if clean_parts else (
                () if control_token_ranges(raw_body) or not raw_body else (raw_body,))
        if len(planned) > 1:
            has_multi_segments = True
        if not planned:
            continue
        clean_joined = "".join(planned)
        runs.append({"clean_joined": clean_joined, "parts": tuple(planned)})
        if clean_joined == raw_body:
            new_chain.extend(chain[start:index])
        else:
            new_chain.append(Plain(clean_joined))

    will_voice = _will_voice_deliver(core, prepared)
    owns_delivery = bool((seg_policy is not None and seg_policy.enabled and has_multi_segments) or will_voice)

    if not owns_delivery:
        core.pop("_deferred_t2i", None)
        tool_names = core.get("_native_tool_names", ())
        sanitized_chain = []
        for part in new_chain:
            if isinstance(part, Plain):
                cleaned_text = redact_text(strip_plaintext_tool_calls(part.text, tool_names)[0])
                if cleaned_text or not part.text:
                    sanitized_chain.append(part if cleaned_text == part.text else Plain(cleaned_text))
            else:
                sanitized_chain.append(part)
        chain[:] = sanitized_chain
        return

    chain[:] = new_chain
    from .core_reply_t2i import capture_deferred_core_t2i
    capture_deferred_core_t2i(event, result, astrbot_config=astrbot_config)
    if getattr(result, "use_t2i_", None) is not False:
        result.use_t2i_ = False
    core["_prepared_decoration"] = {
        "result": result,
        "plain_texts": tuple(part.text for part in chain if isinstance(part, Plain)),
        "owns_delivery": True,
        "source_has_node": any(isinstance(part, Node) for part in chain),
        "runs": tuple(runs),
        "unwrapped": False,
    }


def unwrap_core_forward_node(event, message):
    """Recover the original chain if ResultDecorateStage wrapped a Companion reply into a forward Node."""
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    dec = core.get("_prepared_decoration") if isinstance(core, dict) else None
    if not isinstance(dec, dict) or not dec.get("owns_delivery") or dec.get("source_has_node") or dec.get("unwrapped"):
        return message
    getter = getattr(event, "get_platform_name", None)
    if not callable(getter) or getter() != "aiocqhttp":
        return message
    chain = getattr(message, "chain", None)
    if not isinstance(chain, (list, tuple)) or len(chain) != 1 or not isinstance(chain[0], Node):
        return message
    node = chain[0]
    content = getattr(node, "content", None)
    if not isinstance(content, list) or not any(isinstance(part, Plain) for part in content):
        return message
    if getattr(node, "name", None) != "AstrBot":
        return message
    self_id_getter = getattr(event, "get_self_id", None)
    expected_uin = self_id_getter() if callable(self_id_getter) else None
    node_uin = getattr(node, "uin", None)
    if expected_uin is not None:
        if node_uin is not None and str(node_uin) != str(expected_uin):
            return message
    elif node_uin is not None:
        return message
    dec["unwrapped"] = True
    derive = getattr(message, "derive", None)
    return derive(list(content)) if callable(derive) else MessageChain(chain=list(content))


def _already_native_parts(event, message):
    getter = getattr(event, "get_result", None)
    result = getter() if callable(getter) else None
    source = getattr(result, "chain", ())
    chain = getattr(message, "chain", ())
    # RespondStage sends one component at a time when native segmentation is
    # enabled. Keep those completed native boundaries and their native delay.
    return (sum(isinstance(part, Plain) for part in source) > 1
            and sum(isinstance(part, Plain) for part in chain) == 1
            and any(part is plain for part in chain for plain in source if isinstance(plain, Plain)))


def _contains_native_voice(event, message):
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if isinstance(core, dict) and core.get("_native_voice_response"):
        return True
    contains_voice = isinstance(message, Record)
    chain = getattr(message, "chain", ())
    contains_voice = contains_voice or (
        isinstance(chain, (list, tuple)) and any(isinstance(part, Record) for part in chain))
    if not contains_voice:
        getter = getattr(event, "get_result", None)
        result = getter() if callable(getter) else None
        source = getattr(result, "chain", ())
        contains_voice = isinstance(source, (list, tuple)) and any(
            isinstance(part, Record) for part in source)
    if contains_voice and isinstance(core, dict):
        core["_native_voice_response"] = True
    return contains_voice


def prepare_core_reply_segmentation(event):
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    prepared = core.get("prepared") if isinstance(core, dict) else None
    if (not isinstance(prepared, Mapping) or prepared.get("channel") not in {"group", "private"}
            or (prepared.get("channel") == "group"
                and (prepared.get("group_admission") or {}).get("reason") == "repeat")):
        return
    settings = prepared.get("segmentation_settings")
    if not isinstance(settings, Mapping):
        return
    try:
        policy = SegmentationPolicy(**{field.name: settings[field.name] for field in fields(SegmentationPolicy)
                                       if field.name in settings})
    except (TypeError, ValueError):
        logger.warning("[CompanionV2] 回复分段配置无效，保留宿主发送")
        return
    state = {"policy": policy, "settings": dict(settings), "prepared": prepared,
             "send": event.send, "stopped": False, "sent": 0}

    async def send_parts(message, *args, **kwargs):
        if (not is_core_delivery_guard_active(event, core)
                or getattr(message, "type", None) in {
                    "tool_call", "tool_result", "agent_stats", "reasoning", "break"}):
            return await state["send"](message, *args, **kwargs)
        if state["stopped"] or core.get("silent_suppressed"):
            state["stopped"] = True
            return None
        message = unwrap_core_forward_node(event, message)
        from .core_reply_reaction_delivery import capture_core_reaction_intent
        capture_core_reaction_intent(event, message)
        from .core_reply_voice import (
            cancel_core_voice_segment_prefetch,
            capture_core_voice_message,
            init_core_voice_segment_prefetch,
        )
        message = capture_core_voice_message(event, message)
        from .core_reply_idempotency import mark_native_tool_checked, should_drop_native_tool_response
        already_native_parts = _already_native_parts(event, message)
        if not already_native_parts and should_drop_native_tool_response(event, message):
            return None
        if (prepared.get("channel") == "private" and is_core_reply_stream(event)
                and not core.get("_buffered_stream_delivering")):
            try:
                return await state["send"](mark_native_tool_checked(message), *args, **kwargs)
            except BaseException:
                state["stopped"] = True
                raise
        if _contains_native_voice(event, message):
            try:
                return await state["send"](mark_native_tool_checked(message), *args, **kwargs)
            except BaseException:
                state["stopped"] = True
                raise
        if getattr(message, MARKED, False):
            try:
                return await state["send"](mark_native_tool_checked(message), *args, **kwargs)
            except BaseException:
                state["stopped"] = True
                raise
        if already_native_parts:
            source = getattr(getattr(event, "get_result", lambda: None)(), "chain", ())
            count = max(1, sum(isinstance(part, Plain) for part in source))
            core["voice_segment_index"], core["voice_segment_count"] = state["sent"], count
            core["outbound_first_text_segment"] = 0
            attempts = core["send_attempts"]
            try:
                result = await state["send"](mark_native_tool_checked(message), *args, **kwargs)
                if core["send_attempts"] > attempts:
                    state["sent"] += 1
                return result
            except BaseException:
                state["stopped"] = True
                raise
            finally:
                core.pop("voice_segment_index", None)
                core.pop("voice_segment_count", None)
                core.pop("outbound_first_text_segment", None)
        result = None
        presentation = core_reply_presentation(event)
        dec = core.get("_prepared_decoration")
        pre_split = dec.get("runs") if isinstance(dec, dict) else None
        parts = split_message(message, policy, presentation,
                              scope_kind=prepared.get("channel", "private"),
                              tool_names=core.get("_native_tool_names", ()),
                              pre_split=pre_split)
        if not parts and presentation is not None:
            note_removed_text(event)
        if core.get("_voice_authored") and presentation is not None:
            raw_parts = split_message(message, policy, pre_split=pre_split)
            if len(raw_parts) == len(parts):
                for raw, part in zip(raw_parts, parts):
                    if hasattr(part, "chain"):
                        object.__setattr__(part, "_companion_v2_voice_source", sent_core_text(raw))
        from .core_reply_t2i import collapse_segments_for_t2i, should_collapse_segments_for_t2i
        if should_collapse_segments_for_t2i(event, parts):
            parts = (collapse_segments_for_t2i(message, parts),)
        first_text_segment = next((index for index, part in enumerate(parts)
                                   if sent_core_text(part).strip()), 0)
        init_core_voice_segment_prefetch(core, prepared, parts)
        try:
            for index, part in enumerate(parts):
                if state["stopped"] or core.get("silent_suppressed"):
                    state["stopped"] = True
                    break
                core["voice_segment_index"], core["voice_segment_count"] = index, len(parts)
                core["outbound_first_text_segment"] = first_text_segment
                try:
                    result = await _send_part(event, state, mark_native_tool_checked(part), args, kwargs)
                finally:
                    core.pop("voice_segment_index", None)
                    core.pop("voice_segment_count", None)
                    core.pop("outbound_first_text_segment", None)
                if state["stopped"] or core.get("silent_suppressed"):
                    state["stopped"] = True
                    break
        finally:
            await cancel_core_voice_segment_prefetch(core)
        return result

    state["wrapper"] = send_parts
    core["_reply_segmentation"] = state
    if prepared.get("channel") == "group":
        core["_group_segmentation"] = state
    event.send = send_parts


def prepare_core_reply_streaming_boundary(event):
    """Prepare downstream managed streaming for segmented private replies.

    Upstream SSE streaming stays enabled so long thinking turns keep the relay
    connection alive; downstream delivery handles incremental bubble flushing
    or buffered full-turn post-processing without forcing ``enable_streaming=False``.
    """
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    state = (core.get("_reply_segmentation") if isinstance(core, dict) else None)
    if (not state or state["prepared"].get("channel") != "private"
            or not state["policy"].enabled):
        return
    core["_managed_private_stream"] = True
    getter = getattr(event, "get_extra", None)
    previous = getter("enable_streaming") if callable(getter) else None
    logger.debug("[CompanionV2] 私聊分段由下游托管流式处理 event_ref=%s upstream_streaming=%s streaming_mode=%s",
                 state["prepared"].get("event_ref", "unknown"), previous,
                 getattr(state["policy"], "streaming_mode", "buffered"))


def _group_under_concurrent_pressure(event):
    from .core_reply_tracking import CORE_REPLY_TRACKING_EXTRA
    tracking = event.get_extra(CORE_REPLY_TRACKING_EXTRA)
    if not isinstance(tracking, dict):
        return False
    admission = tracking.get("admission")
    checker = getattr(admission, "has_concurrent_or_newer_core_turn", None)
    if not callable(checker):
        return False
    try:
        return bool(checker(tracking.get("context"), tracking.get("event_id")))
    except Exception:
        return False


async def _send_part(event, state, part, args=(), kwargs=None):
    from .core_reply import private_reply_interrupted

    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if state["stopped"] or core.get("silent_suppressed") or core.get("group_participation", {}).get("mode") == "skip":
        if core.get("silent_suppressed"):
            state["stopped"] = True
        return None
    try:
        if state["sent"] and not _group_under_concurrent_pressure(event):
            gap = part_gap_seconds(state["settings"], sent_core_text(part),
                                   (core["prepared"].get("event_id"), state["sent"]))
            if gap:
                signal = core.get("_private_input_signal")
                if signal is None:
                    await asyncio.sleep(gap)
                else:
                    try:
                        await asyncio.wait_for(signal.wait(), timeout=gap)
                    except TimeoutError:
                        pass
        from .core_reply import _message_has_media
        if private_reply_interrupted(core, has_media=_message_has_media(part)):
            state["stopped"] = True
            return None
        attempts = core["send_attempts"]
        sent_before = state["sent"]
        with managed_core_delivery(event):
            result = await state["send"](part, *args, **(kwargs or {}))
    except BaseException:
        # RespondStage catches send failures per component. A later component
        # must not continue after authorization denial or an unknown send.
        state["stopped"] = True
        from .core_reply import finish_core_reply_presence
        finish_core_reply_presence(event, force=True)
        raise
    if core.get("silent_suppressed") or core.get("reply_interrupted"):
        state["stopped"] = True
        return None
    if core["send_attempts"] > attempts:
        state["sent"] += 1
    elif state["sent"] == sent_before:
        # Group streaming can send through the frozen transport without the
        # outer tracking wrapper, so send_attempts may not move.  A confirmed
        # return still advances the part counter and preserves the gap.
        state["sent"] += 1
    return result


def activate_core_reply_segmentation(event):
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    state = (core.get("_reply_segmentation") or core.get("_group_segmentation")
             if isinstance(core, dict) else None)
    if state:
        state["sent"] = 0
        event.send = state["wrapper"]


def uses_managed_group_stream(event):
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    state = (core.get("_reply_segmentation") or core.get("_group_segmentation")
             if isinstance(core, dict) else None)
    getter = getattr(event, "get_platform_name", None)
    platform = getter() if callable(getter) else getattr(getattr(event, "platform_meta", None), "name", None)
    if not state or state["prepared"].get("channel") != "group":
        return False
    if platform == "telegram":
        # The SDK's streaming edit bypasses send_with_client and its reply headers.
        outbound = state["prepared"].get("outbound_settings") or {}
        return bool(core.get("_behavior_plan") or outbound.get("reply_mention_speaker_enabled")
                    or (outbound.get("reply_quote_enabled") and outbound.get("reply_quote_group_enabled", True)))
    return platform == "aiocqhttp"


def uses_managed_core_stream(event):
    """Whether companion_v2 manages downstream stream delivery for this turn.

    Covers QQ (aiocqhttp) private & group segmented turns, private segmentation
    on any platform, and turns with active voice or reaction policies so
    upstream SSE stays alive while downstream owns tag filtering, bubble
    delivery, voice synthesis and reaction stickers.
    """
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if not isinstance(core, dict):
        return False
    prepared = core.get("prepared")
    if not isinstance(prepared, Mapping):
        return False
    seg_state = core.get("_reply_segmentation") or core.get("_group_segmentation")
    getter = getattr(event, "get_platform_name", None)
    platform = getter() if callable(getter) else getattr(getattr(event, "platform_meta", None), "name", None)
    if seg_state is not None:
        if platform == "aiocqhttp":
            return True
        if prepared.get("channel") == "private" and getattr(seg_state.get("policy"), "enabled", False):
            return True
        if platform == "telegram" and uses_managed_group_stream(event):
            # Telegram group reply headers only exist on the per-part delivery path.
            return True
    if isinstance(prepared.get("voice_reply_policy"), VoiceReplyPolicy):
        return True
    if prepared.get("reaction_reply_enabled"):
        return True
    return False


def core_stream_requires_buffering(event):
    """Whether downstream must collect the full turn before sending.

    Upstream SSE stays enabled in all cases. Downstream buffers only when:
    - segmentation is absent, disabled, or set to ``buffered``; or
    - active voice policy uses ``segment_mode == "whole"`` (synthesizing the
      entire reply into one audio clip); or
    - reaction delivery explicitly requests ``separate_before``.
    In ``incremental`` mode with per-segment voice (``each``/``first``/``last``)
    and/or tail stickers (``separate_after``), bubbles flush immediately.
    """
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if not isinstance(core, dict):
        return False
    prepared = core.get("prepared")
    prepared = prepared if isinstance(prepared, Mapping) else {}
    voice_policy = prepared.get("voice_reply_policy")
    if isinstance(voice_policy, VoiceReplyPolicy):
        if voice_policy.segment_mode == "whole":
            return True
        # Breeze 的标签外正文标签与 <pc_tts> 对齐只在整轮缓冲路径里处理；
        # 增量过滤器不认识它们，所以 Breeze 回合一律缓冲（同上游 e4e9fe13）。
        if prepared.get("voice_provider_is_breeze"):
            return True
    seg_state = core.get("_reply_segmentation") or core.get("_group_segmentation")
    if not isinstance(seg_state, dict):
        return True
    policy = seg_state.get("policy")
    if policy is None or not getattr(policy, "enabled", False):
        return True
    if getattr(policy, "streaming_mode", "buffered") != "incremental":
        return True
    reaction = core.get("_reaction_reply")
    if isinstance(reaction, dict) and reaction.get("enabled"):
        semantic = reaction.get("semantic")
        try:
            mode = semantic.store.settings().get("reactions_delivery_mode") if semantic is not None else None
        except Exception:
            mode = None
        if mode == "separate_before":
            return True
    return False


def _strip_stray_voice_markup_chain(message):
    chain = getattr(message, "chain", None)
    if not isinstance(chain, list):
        return message
    if not any(isinstance(part, Plain) and strip_voice_markup(part.text) != part.text for part in chain):
        return message
    updated = []
    for part in chain:
        if isinstance(part, Plain):
            cleaned_text = strip_voice_markup(part.text)
            if cleaned_text or not part.text:
                updated.append(part if cleaned_text == part.text else Plain(cleaned_text))
        else:
            updated.append(part)
    derive = getattr(message, "derive", None)
    return derive(updated) if callable(derive) else MessageChain(chain=updated)


async def send_managed_core_stream(event, generator):
    """Consume an upstream SSE stream and deliver clean native MessageChains.

    Runs either:
    - buffered full-turn delivery (when ``streaming_mode == "buffered"``,
      segmentation is off/absent, or ``voice.segment_mode == "whole"``); or
    - true low-TTFB incremental bubble-by-bubble delivery with zero-leak
      control-tag filtering, per-segment ``<pc_tts>`` voice synthesis, and
      post-tail ``<pc_reaction_expression>`` sticker delivery.
    """
    from .core_reply import private_reply_interrupted
    from .core_reply_reaction_delivery import capture_core_reaction_intent

    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    state = (core.get("_reply_segmentation") or core.get("_group_segmentation")
             if isinstance(core, dict) else None)
    prepared = core.get("prepared") if isinstance(core, dict) else {}
    prepared = prepared if isinstance(prepared, Mapping) else {}
    previous_guard = core.get("delivery_guard_active") if isinstance(core, dict) else False
    if isinstance(core, dict):
        # Keep delivery_guard_active False while pulling the lazy generator so
        # tool calls running inside the agent loop route through external_tool_send.
        core["delivery_guard_active"] = False
    try:
        if core_stream_requires_buffering(event) or state is None:
            buffered = None
            async for chunk in generator:
                if getattr(chunk, "type", None) in {"tool_call", "tool_result", "agent_stats", "reasoning", "break"}:
                    continue
                if isinstance(chunk, str):
                    chunk = MessageChain(chain=[Plain(chunk)])
                if not isinstance(chunk, MessageChain):
                    continue
                if buffered is None:
                    derive = getattr(chunk, "derive", None)
                    buffered = derive(list(chunk.chain)) if callable(derive) else MessageChain(chain=list(chunk.chain))
                else:
                    buffered.chain.extend(chunk.chain)
            if buffered is None or not buffered.chain:
                return None
            squash = getattr(buffered, "squash_plain", None)
            if callable(squash):
                squash()
            capture_core_reaction_intent(event, buffered)
            # pc_instr 属于内部协议标签，下面的协议清洗会把它删掉；先从原文收下整轮说明。
            # 有语音策略时再按 capture_core_voice_message 自己的语义剥掉说明独占的行，
            # 免得协议清洗只删标签、留下一个空的首行。
            remember_core_voice_instructions(
                event, "".join(part.text for part in buffered.chain if isinstance(part, Plain)))
            if isinstance(_cleanup_voice_policy(prepared), VoiceReplyPolicy):
                _strip_turn_instructions_chain(buffered.chain)
            buffered = strip_internal_expression_message(buffered)
            if buffered is None:
                return None
            buffered = capture_core_voice_message(event, buffered)
            voice_policy = prepared.get("voice_reply_policy")
            if not isinstance(voice_policy, VoiceReplyPolicy):
                buffered = _strip_stray_voice_markup_chain(buffered)
            # 流式回复不经过 prepare_core_result_decoration，Breeze 正文标签只能在这里剥。
            if prepared.get("voice_provider_is_breeze") and isinstance(getattr(buffered, "chain", None), list):
                _strip_breeze_body(buffered.chain)
            if buffered is None or not has_reply_body(getattr(buffered, "chain", ())):
                return None
            # Core streaming can bypass decorators; arm segmentation and the
            # delivery guard strictly around sending the buffered final reply.
            activate_core_reply_segmentation(event)
            if isinstance(core, dict):
                core["_buffered_stream_delivering"] = True
                core["delivery_guard_active"] = True
            try:
                with managed_core_delivery(event):
                    return await event.send(buffered)
            finally:
                if isinstance(core, dict):
                    core.pop("_buffered_stream_delivering", None)
                    core["delivery_guard_active"] = False

        state["sent"] = 0
        policy = state["policy"]
        voice_policy = prepared.get("voice_reply_policy")
        has_active_voice = isinstance(voice_policy, VoiceReplyPolicy)
        text_stream = TextSegmentStream(policy)
        text_sequence = 0
        sent_any_text = False

        def _on_control_block(canonical, _attrs, _body, raw):
            if canonical == "pc_reaction_expression":
                capture_core_reaction_intent(event, raw)
            elif canonical == "pc_instr":
                remember_core_voice_instructions(event, raw)

        protocol = InternalExpressionProtocolFilter(on_block=_on_control_block)

        def _sync_incremental_voice():
            if not has_active_voice:
                return
            spans = protocol.voice_spans()
            if not spans:
                return
            authored_spans = tuple(
                (offset, AuthoredSpeech(spoken, lang=lang) if lang else spoken)
                for offset, spoken, lang, _singing in spans
            )
            existing = core.get("_voice_authored")
            if isinstance(existing, dict) and existing.get("_incremental_stream"):
                existing["visible"] = protocol.visible_text
                existing["spans"] = authored_spans
                existing["singing"] = protocol.voice_singing
            else:
                core["_voice_authored"] = {
                    "_incremental_stream": True,
                    "visible": protocol.visible_text,
                    "spans": authored_spans,
                    "cursor": 0,
                    "used": set(),
                    "singing": protocol.voice_singing,
                }

        async def publish(parts, *, final=False):
            nonlocal text_sequence, sent_any_text
            if not parts:
                return
            _sync_incremental_voice()
            total_parts = len(parts)
            with managed_core_delivery(event):
                for idx, body in enumerate(parts):
                    if state["stopped"] or core.get("silent_suppressed") or private_reply_interrupted(core):
                        state["stopped"] = True
                        break
                    chain = MessageChain(chain=[Plain(body)])
                    setattr(chain, MARKED, True)
                    is_last_bubble = final and idx == total_parts - 1
                    core["voice_segment_index"] = text_sequence
                    core["voice_segment_count"] = (text_sequence + 1) if is_last_bubble else (text_sequence + 2)
                    core["outbound_first_text_segment"] = 0
                    sent_before = state["sent"]
                    try:
                        await _send_part(event, state, chain)
                    finally:
                        core.pop("voice_segment_index", None)
                        core.pop("voice_segment_count", None)
                        core.pop("outbound_first_text_segment", None)
                    if state["sent"] > sent_before:
                        text_sequence += 1
                        sent_any_text = True

        async for chunk in generator:
            if state["stopped"] or core.get("silent_suppressed") or private_reply_interrupted(core):
                state["stopped"] = True
                break
            if getattr(chunk, "type", None) in {"tool_call", "tool_result", "agent_stats", "reasoning", "break"}:
                continue
            components = [Plain(chunk)] if isinstance(chunk, str) else getattr(chunk, "chain", ())
            for component in components:
                if isinstance(component, Plain):
                    visible = protocol.feed(component.text)
                    if visible:
                        await publish(text_stream.feed(visible), final=False)
                else:
                    trailing = protocol.finish()
                    if trailing:
                        await publish(text_stream.feed(trailing), final=False)
                    await publish(text_stream.finish(), final=False)
                    text_stream = TextSegmentStream(policy)
                    with managed_core_delivery(event):
                        await _send_part(event, state, MessageChain(chain=[component]))
        if not (state["stopped"] or core.get("silent_suppressed") or private_reply_interrupted(core)):
            trailing = protocol.finish()
            if trailing:
                await publish(text_stream.feed(trailing), final=False)
            final_parts = text_stream.finish()
            if final_parts:
                await publish(final_parts, final=True)
            # If the last text bubble already flushed before a trailing reaction tag
            # arrived (or fallback reply-context lookup applies), deliver the sticker now.
            if sent_any_text:
                reaction = core.get("_reaction_reply")
                if (isinstance(reaction, dict) and reaction.get("enabled")
                        and not reaction.get("attempted")):
                    if not reaction.get("intent") and reaction.get("reason") != "model_declined":
                        capture_core_reaction_intent(event, protocol.visible_text)
                    if reaction.get("intent"):
                        reaction["deferred_after_text"] = True
                        deliver_deferred = core.get("_deliver_deferred_reaction")
                        if callable(deliver_deferred):
                            with managed_core_delivery(event):
                                await deliver_deferred()
        return None
    finally:
        if isinstance(core, dict):
            core["delivery_guard_active"] = bool(previous_guard)


async def send_group_stream(event, generator):
    """Backward-compatible entry point delegating to :func:`send_managed_core_stream`."""
    return await send_managed_core_stream(event, generator)
