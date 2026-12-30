"""Complete native reply segmentation while retaining AstrBot delivery."""

import ast
import asyncio
from collections import OrderedDict
from collections.abc import Mapping
from contextlib import asynccontextmanager
import copy
from dataclasses import fields, is_dataclass, replace
import inspect
import logging
import re
import textwrap
from typing import Any
import weakref

from astrbot.core.message.components import Node, Plain, Record
from astrbot.core.message.message_event_result import MessageChain

from companion_v2.conversation.segmentation import (
    TRAILING_BUBBLE_COMMA_CHARS,
    SegmentationPolicy,
    part_gap_seconds,
)
try:
    from companion_v2.conversation.segmentation import TRAILING_BUBBLE_PERIOD_CHAR
except ImportError:
    TRAILING_BUBBLE_PERIOD_CHAR = "。"
from companion_v2.conversation.segment_control import (
    LLM_SEGMENT_MARKER,
    control_token_ranges,
    controlled_parts,
)
from companion_v2.conversation.stream_segments import TextSegmentStream
from companion_v2.conversation.text_processing import (
    InternalExpressionProtocolFilter,
    REPLY_TARGET_TAG_NAME,
    parse_reply_target_attrs,
    split_reply_target_blocks,
)
from companion_v2.conversation.voice_markup import (
    BREEZE_BODY_CUES,
    VOICE_PROTOCOL_GT,
    VOICE_PROTOCOL_LT,
    VOICE_TAG_NAME_PATTERN,
    extract_voice_delivery_cue,
    extract_voice_language,
    strip_performance_controls,
    visible_speech,
)
from companion_v2.conversation.voice_reply import (
    AuthoredSpeech,
    TranslationEchoFilter,
    VoiceReplyPolicy,
    VoiceRestatementFilter,
    detected_speech_language,
    speech_delivery_cue,
    strip_breeze_body_cues,
    strip_voice_markup,
    wrap_authored_speech,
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
from .core_reply_steering import (
    SteeringInterruptedError,
    claim_steering_first_bubble,
    evaluate_post_gen_freshness_gate,
    get_steering_handle,
    is_steering_aborted,
    iter_stream_with_steering,
)
from .core_reply_voice import (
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
    from .group_scope_resolver import get_frozen_group_decision
    decision = get_frozen_group_decision(event)
    if decision is not None and not decision.allow_segmentation:
        return ""
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    segment = (core.get("_reply_segmentation") or core.get("_group_segmentation")
               if isinstance(core, dict) else None)
    if not segment or not segment["policy"].enabled:
        return ""
    policy = segment["policy"]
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
        text, host_failed = presentation.model_failure_guard(cleaned_body)
        if host_failed:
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

    from .core_reply_followup_guard import GROUP_MULTITARGET_EXTRA
    bundle = event.get_extra(GROUP_MULTITARGET_EXTRA) if callable(getattr(event, "get_extra", None)) else None
    has_multitarget = bool(
        (isinstance(bundle, Mapping) and bundle.get("slots"))
        or any(isinstance(part, Plain) and _STREAM_REPLY_TARGET_TAG_RE.search(part.text or "") for part in chain)
    )
    if has_multitarget:
        from .core_reply_t2i import capture_deferred_core_t2i
        capture_deferred_core_t2i(event, result, astrbot_config=astrbot_config)
        if getattr(result, "use_t2i_", None) is not False:
            result.use_t2i_ = False
        core["_prepared_decoration"] = {
            "result": result,
            "plain_texts": tuple(part.text for part in chain if isinstance(part, Plain)),
            "owns_delivery": True,
            "source_has_node": any(isinstance(part, Node) for part in chain),
            "runs": (),
            "unwrapped": False,
        }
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


def _unspoken_components(core, part):
    """Keep attachments after a previous bubble delivered the entire reading."""
    plan = core.get("_voice_segment_prefetch")
    if not plan or not plan.get("whole_covered"):
        return part
    kept = [item for item in getattr(part, "chain", ()) if not isinstance(item, Plain)]
    if not kept:
        return None
    derive = getattr(part, "derive", None)
    return derive(kept) if callable(derive) else MessageChain(chain=kept)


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
        message = capture_core_voice_message(event, message)
        from .core_reply_idempotency import (
            evaluate_completed_turn_suppression,
            mark_native_tool_checked,
            should_drop_native_tool_response,
        )
        already_native_parts = _already_native_parts(event, message)
        if not already_native_parts:
            suppress_turn, reaction_only, _reason = evaluate_completed_turn_suppression(event, message)
            if suppress_turn:
                if reaction_only:
                    deliver_reaction = core.get("_deliver_deferred_reaction")
                    if callable(deliver_reaction):
                        await deliver_reaction(*args, **kwargs)
                return None
            if should_drop_native_tool_response(event, message):
                return None
        if (prepared.get("channel") == "private" and is_core_reply_stream(event)
                and not core.get("_buffered_stream_delivering")):
            if not claim_steering_first_bubble(event):
                state["stopped"] = True
                return None
            try:
                return await state["send"](mark_native_tool_checked(message), *args, **kwargs)
            except BaseException:
                state["stopped"] = True
                raise
        if _contains_native_voice(event, message):
            if not claim_steering_first_bubble(event):
                state["stopped"] = True
                return None
            try:
                return await state["send"](mark_native_tool_checked(message), *args, **kwargs)
            except BaseException:
                state["stopped"] = True
                raise
        if getattr(message, MARKED, False):
            if not claim_steering_first_bubble(event):
                state["stopped"] = True
                return None
            try:
                return await state["send"](mark_native_tool_checked(message), *args, **kwargs)
            except BaseException:
                state["stopped"] = True
                raise
        if already_native_parts:
            source = getattr(getattr(event, "get_result", lambda: None)(), "chain", ())
            plain_parts = [part for part in source if isinstance(part, Plain)]
            count = max(1, len(plain_parts))
            if state["sent"] == 0:
                init_core_voice_segment_prefetch(
                    core, prepared, tuple(MessageChain(chain=[part]) for part in plain_parts),
                    event=event, native_parts=True,
                )
            core["voice_segment_index"], core["voice_segment_count"] = state["sent"], count
            core["outbound_first_text_segment"] = 0
            attempts = core["send_attempts"]
            try:
                message = _unspoken_components(core, message)
                if message is None:
                    state["sent"] += 1
                    return None
                if not claim_steering_first_bubble(event):
                    state["stopped"] = True
                    return None
                result = await state["send"](mark_native_tool_checked(message), *args, **kwargs)
                if core["send_attempts"] > attempts:
                    state["sent"] += 1
                return result
            except BaseException:
                state["stopped"] = True
                raise
            finally:
                if state["stopped"] or core.get("reply_interrupted") or state["sent"] >= count:
                    await cancel_core_voice_segment_prefetch(core)
                    from .core_reply_reaction_delivery import cancel_core_reaction_prefetch
                    cancel_core_reaction_prefetch(core)
                core.pop("voice_segment_index", None)
                core.pop("voice_segment_count", None)
                core.pop("outbound_first_text_segment", None)
        result = None
        presentation = core_reply_presentation(event)
        from .core_reply_followup_guard import GROUP_MULTITARGET_EXTRA
        from .core_reply_outbound import resolve_multitarget_route
        bundle = event.get_extra(GROUP_MULTITARGET_EXTRA) if callable(getattr(event, "get_extra", None)) else None
        raw_plain = sent_core_text(message)
        has_multitarget = bool(
            (isinstance(bundle, Mapping) and bundle.get("slots"))
            or (raw_plain and "reply" in raw_plain.casefold() and _STREAM_REPLY_TARGET_TAG_RE.search(raw_plain))
        )
        if has_multitarget and raw_plain:
            routed_blocks = split_reply_target_blocks(raw_plain)
            non_plain = [
                part for part in (getattr(message, "chain", ()) or ())
                if not isinstance(part, Plain)
            ]
            slot_first_sent: set[str] = set()
            planned_items: list[tuple[dict | None, Any]] = []
            recalled_any_block = False
            for block_idx, block in enumerate(routed_blocks):
                route = resolve_multitarget_route(bundle, block.get("attrs"))
                if isinstance(route, Mapping) and route.get("recalled"):
                    recalled_any_block = True
                    continue
                block_msg = MessageChain(chain=[Plain(block.get("text") or "")])
                block_parts = split_message(
                    block_msg, policy, presentation,
                    scope_kind=prepared.get("channel", "private"),
                    tool_names=core.get("_native_tool_names", ()),
                )
                block_parts, block_raw_sources = _apply_non_streaming_bilingual_guard(
                    block_parts,
                    core=core,
                    prepared=prepared,
                    event=event,
                    route=route if isinstance(route, Mapping) else None,
                    block_seq=block_idx,
                )
                if (
                    core.get("_voice_authored")
                    and block_raw_sources is not None
                    and len(block_raw_sources) == len(block_parts)
                ):
                    for raw_text, bpart in zip(block_raw_sources, block_parts):
                        if hasattr(bpart, "chain"):
                            object.__setattr__(bpart, "_companion_v2_voice_source", raw_text)
                for bpart in block_parts:
                    planned_items.append((route, bpart))
            if non_plain:
                if planned_items:
                    first_route, first_part = planned_items[0]
                    derive = getattr(first_part, "derive", None)
                    combined_chain = [*non_plain, *getattr(first_part, "chain", ())]
                    updated_first = derive(combined_chain) if callable(derive) else MessageChain(chain=combined_chain)
                    setattr(updated_first, MARKED, True)
                    if presentation is not None:
                        mark_presented(updated_first, presentation)
                    planned_items[0] = (first_route, updated_first)
                elif not recalled_any_block:
                    fallback_chain = MessageChain(chain=non_plain)
                    setattr(fallback_chain, MARKED, True)
                    planned_items.append((resolve_multitarget_route(bundle, None), fallback_chain))
            if not planned_items:
                if presentation is not None and not recalled_any_block:
                    note_removed_text(event)
                return None
            total_planned = len(planned_items)
            init_core_voice_segment_prefetch(
                core, prepared, tuple(item[1] for item in planned_items), event=event,
            )
            try:
                for index, (route, part) in enumerate(planned_items):
                    if state["stopped"] or core.get("silent_suppressed"):
                        state["stopped"] = True
                        break
                    core["voice_segment_index"], core["voice_segment_count"] = index, total_planned
                    core["outbound_first_text_segment"] = 0
                    if isinstance(route, Mapping):
                        slot_id = str(route.get("slot") or "")
                        is_first_for_slot = bool(route.get("valid") and slot_id and slot_id not in slot_first_sent)
                        core["_multitarget_active_route"] = {**route, "first_for_slot": is_first_for_slot}
                    else:
                        core.pop("_multitarget_active_route", None)
                    sent_before = state["sent"]
                    try:
                        result = await _send_part(event, state, mark_native_tool_checked(part), args, kwargs)
                    finally:
                        core.pop("voice_segment_index", None)
                        core.pop("voice_segment_count", None)
                        core.pop("outbound_first_text_segment", None)
                        core.pop("_multitarget_active_route", None)
                    if state["sent"] > sent_before and isinstance(route, Mapping) and route.get("valid") and route.get("slot"):
                        slot_first_sent.add(str(route["slot"]))
                    if state["stopped"] or core.get("silent_suppressed"):
                        state["stopped"] = True
                        break
            finally:
                await cancel_core_voice_segment_prefetch(core)
                from .core_reply_reaction_delivery import cancel_core_reaction_prefetch
                cancel_core_reaction_prefetch(core)
            return result
        dec = core.get("_prepared_decoration")
        pre_split = dec.get("runs") if isinstance(dec, dict) else None
        parts = split_message(message, policy, presentation,
                              scope_kind=prepared.get("channel", "private"),
                              tool_names=core.get("_native_tool_names", ()),
                              pre_split=pre_split)
        parts, bilingual_raw_sources = _apply_non_streaming_bilingual_guard(
            parts,
            core=core,
            prepared=prepared,
            event=event,
        )
        if not parts and presentation is not None:
            note_removed_text(event)
        if core.get("_voice_authored") and presentation is not None:
            if bilingual_raw_sources is not None and len(bilingual_raw_sources) == len(parts):
                for raw_text, part in zip(bilingual_raw_sources, parts):
                    if hasattr(part, "chain"):
                        object.__setattr__(part, "_companion_v2_voice_source", raw_text)
            else:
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
        init_core_voice_segment_prefetch(core, prepared, parts, event=event)
        group_channel = prepared.get("channel") == "group"
        try:
            for index, part in enumerate(parts):
                if state["stopped"] or core.get("silent_suppressed"):
                    state["stopped"] = True
                    break
                if group_channel and should_drop_native_tool_response(event, part):
                    continue
                part = _unspoken_components(core, part)
                if part is None:
                    continue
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
            from .core_reply_reaction_delivery import cancel_core_reaction_prefetch
            cancel_core_reaction_prefetch(core)
        return result

    state["wrapper"] = send_parts
    core["_reply_segmentation"] = state
    if prepared.get("channel") == "group":
        core["_group_segmentation"] = state
    event.send = send_parts


_GEMINI_UNPATCHED_CACHE: "weakref.WeakKeyDictionary[type, bool]" = weakref.WeakKeyDictionary()


def _node_mentions_function_call(node) -> bool:
    for child in ast.walk(node):
        if isinstance(child, ast.Attribute) and child.attr == "function_call":
            return True
    return False


def _body_terminates_stream_early(stmts) -> bool:
    for stmt in stmts:
        if isinstance(stmt, (ast.Return, ast.Break)):
            return True
        if isinstance(stmt, ast.Assign):
            if (isinstance(stmt.value, ast.Constant) and stmt.value.value is True
                    and any(isinstance(target, ast.Name) and target.id == "finished"
                            for target in stmt.targets)):
                return True
    return False


def _is_unpatched_gemini_provider(provider) -> bool:
    """Detect stock AstrBot ProviderGoogleGenAI lacking batched stream tool calls."""
    if provider is None:
        return False
    cls = type(provider)
    if not any(base.__name__ == "ProviderGoogleGenAI" for base in cls.__mro__):
        return False
    explicit = getattr(provider, "supports_batched_stream_tool_calls", None)
    if explicit is True:
        return False
    if explicit is False:
        return True
    try:
        cached = _GEMINI_UNPATCHED_CACHE.get(cls)
    except TypeError:
        cached = None
    if cached is not None:
        return cached
    unpatched = False
    query_stream = getattr(cls, "_query_stream", None) or getattr(provider, "_query_stream", None)
    if callable(query_stream):
        try:
            source = textwrap.dedent(inspect.getsource(query_stream))
            tree = ast.parse(source)
            for node in ast.walk(tree):
                if (isinstance(node, ast.If)
                        and _node_mentions_function_call(node.test)
                        and _body_terminates_stream_early(node.body)):
                    unpatched = True
                    break
        except (OSError, TypeError, SyntaxError, IndentationError):
            unpatched = False
    try:
        _GEMINI_UNPATCHED_CACHE[cls] = unpatched
    except TypeError:
        pass
    return unpatched


def _resolve_active_provider(astrbot_context, umo=None):
    if astrbot_context is None:
        return None
    getter = getattr(astrbot_context, "get_using_provider", None)
    if not callable(getter):
        return None
    try:
        return getter(umo=umo)
    except TypeError:
        try:
            return getter(umo)
        except Exception:
            try:
                return getter()
            except Exception:
                return None
    except Exception:
        return None


def _host_streaming_response_enabled(astrbot_context, umo=None) -> bool:
    if astrbot_context is None:
        return False
    getter = getattr(astrbot_context, "get_config", None)
    if not callable(getter):
        return False
    try:
        config = getter(umo=umo) if umo is not None else getter()
    except TypeError:
        try:
            config = getter()
        except Exception:
            return False
    except Exception:
        return False
    if not hasattr(config, "get"):
        return False
    provider_settings = config.get("provider_settings")
    if isinstance(provider_settings, Mapping):
        return provider_settings.get("streaming_response") is True
    return False


def _session_has_tools_attached(event, core, prepared) -> bool:
    if isinstance(prepared, Mapping) and type(prepared.get("tools_attached")) is bool:
        return prepared["tools_attached"]
    getter = getattr(event, "get_extra", None)
    req = getter("provider_request") if callable(getter) else None
    req_tools = getattr(req, "func_tool", None)
    if req_tools is not None:
        empty_fn = getattr(req_tools, "empty", None)
        if callable(empty_fn):
            try:
                if not bool(empty_fn()):
                    return True
            except Exception:
                return True
        elif getattr(req_tools, "tools", None):
            return True
    astrbot_context = core.get("astrbot_context") if isinstance(core, Mapping) else None
    get_mgr = getattr(astrbot_context, "get_llm_tool_manager", None)
    manager_inspected = False
    if callable(get_mgr):
        try:
            manager = get_mgr()
        except Exception:
            manager = None
        if manager is not None:
            manager_inspected = True
            full_set_fn = getattr(manager, "get_full_tool_set", None)
            if callable(full_set_fn):
                try:
                    tool_set = full_set_fn()
                    empty_fn = getattr(tool_set, "empty", None)
                    if callable(empty_fn):
                        if not bool(empty_fn()):
                            return True
                    elif getattr(tool_set, "tools", None):
                        return True
                except Exception:
                    return True
            func_list = getattr(manager, "func_list", None)
            if isinstance(func_list, (list, tuple, set)):
                if any(getattr(tool, "active", True) for tool in func_list):
                    return True
            tools_attr = getattr(manager, "tools", None)
            if isinstance(tools_attr, (list, tuple, set, dict)):
                items = tools_attr.values() if isinstance(tools_attr, dict) else tools_attr
                if any(getattr(tool, "active", True) for tool in items):
                    return True
    if isinstance(prepared, Mapping):
        channel = prepared.get("channel")
        if channel == "private":
            profile = prepared.get("private_tool_profile")
            if profile == "none":
                return False
            if profile == "custom" and not prepared.get("private_tool_groups"):
                return False
            if core.get("application") is not None:
                return True
        elif channel == "group":
            if core.get("application") is not None:
                return True
    return not manager_inspected and core.get("application") is not None


def _effective_streaming_preference(core, prepared) -> bool | None:
    """Return explicit window streaming preference (True/False), or None when unconfigured."""
    seg_state = (core.get("_reply_segmentation") or core.get("_group_segmentation")
                 if isinstance(core, Mapping) else None)
    if isinstance(seg_state, Mapping):
        settings = seg_state.get("settings")
        if isinstance(settings, Mapping) and "streaming" in settings and type(settings.get("streaming")) is bool:
            return settings["streaming"]
    if isinstance(prepared, Mapping):
        settings = prepared.get("segmentation_settings")
        if isinstance(settings, Mapping) and "streaming" in settings and type(settings.get("streaming")) is bool:
            return settings["streaming"]
        if type(prepared.get("streaming")) is bool:
            return prepared["streaming"]
        if type(prepared.get("model_streaming")) is bool:
            return prepared["model_streaming"]
    return None


def inspect_provider_streaming_safety(astrbot_context, *, umo=None, tools_attached: bool = True) -> dict:
    """Inspect whether the active provider can safely accept forced streaming with tools."""
    provider = _resolve_active_provider(astrbot_context, umo=umo)
    unpatched_gemini = _is_unpatched_gemini_provider(provider)
    host_streaming = _host_streaming_response_enabled(astrbot_context, umo=umo)
    guarded = bool(unpatched_gemini and tools_attached and not host_streaming)
    hint = ""
    if unpatched_gemini and tools_attached:
        if host_streaming:
            hint = "当前会话使用旧版 Gemini 流式适配器并开启了宿主全局流式；已尊重宿主设置。"
        else:
            hint = "当前会话使用尚未修复多工具流式合批的 Gemini 适配器，已保留非流式请求以免工具调用被截断。"
    return {
        "provider_type": type(provider).__name__ if provider is not None else "",
        "unpatched_gemini": unpatched_gemini,
        "tools_attached": bool(tools_attached),
        "host_streaming_response": host_streaming,
        "safe_to_bridge": not guarded,
        "guarded": guarded,
        "hint": hint,
    }


def streaming_boundary_status(event) -> dict | None:
    """Return the streaming boundary diagnostic snapshot recorded on *event*, if any."""
    getter = getattr(event, "get_extra", None)
    core = getter(CORE_REPLY_CONTEXT_EXTRA) if callable(getter) else None
    status = core.get("_streaming_boundary") if isinstance(core, Mapping) else None
    return dict(status) if isinstance(status, Mapping) else None


def _has_active_voice_for_turn(prepared) -> bool:
    return isinstance(prepared, Mapping) and isinstance(prepared.get("voice_reply_policy"), VoiceReplyPolicy)


def _has_active_reaction_for_turn(core, prepared) -> bool:
    reaction = core.get("_reaction_reply") if isinstance(core, Mapping) else None
    if isinstance(reaction, Mapping) and "enabled" in reaction:
        return bool(reaction.get("enabled"))
    return bool(isinstance(prepared, Mapping) and prepared.get("reaction_reply_enabled"))


def _bypass_event_platform_meta_for_managed_stream(event, core) -> bool:
    """Safely enable streaming on ONLY this event's platform_meta without mutating shared adapter metadata."""
    meta = getattr(event, "platform_meta", None)
    if meta is None or getattr(meta, "support_streaming_message", False):
        return False
    if is_dataclass(meta):
        patched = replace(meta, support_streaming_message=True)
    else:
        try:
            patched = copy.copy(meta)
        except Exception:
            return False
        if patched is meta:
            return False
        try:
            setattr(patched, "support_streaming_message", True)
        except Exception:
            return False
    if "_orig_platform_meta" not in core:
        core["_orig_platform_meta"] = meta
    try:
        event.platform_meta = patched
    except Exception:
        return False
    return True


def prepare_core_reply_streaming_boundary(event):
    """Bridge window streaming preference and prepare downstream managed streaming.

    - Bridges effective ``conversation.presentation.streaming`` (or ``model.streaming``)
      to AstrBot's per-event ``enable_streaming=True`` when unset, guarded against
      unpatched stock ``ProviderGoogleGenAI`` + attached tools (AstrBot #11185).
    - Replaces ONLY this event's ``platform_meta`` with ``support_streaming_message=True``
      when Companion manages the downstream stream so stock AstrBot's
      ``unsupported_streaming_strategy == "turn_off"`` never swallows QQ streaming.
    - Leaves ``enable_streaming=False`` untouched when explicitly disabled.
    """
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if not isinstance(core, dict):
        return
    prepared = core.get("prepared")
    if not isinstance(prepared, Mapping):
        return
    from .core_reply_voice import prepare_core_reply_voice
    prepare_core_reply_voice(event)

    state = core.get("_reply_segmentation") or core.get("_group_segmentation")
    if (isinstance(state, Mapping) and prepared.get("channel") == "private"
            and getattr(state.get("policy"), "enabled", False)):
        core["_managed_private_stream"] = True

    getter = getattr(event, "get_extra", None)
    setter = getattr(event, "set_extra", None)
    previous = getter("enable_streaming") if callable(getter) else None
    window_pref = _effective_streaming_preference(core, prepared)
    window_streaming = window_pref is True
    umo = getattr(event, "unified_msg_origin", None)
    astrbot_context = core.get("astrbot_context")
    tools_attached = _session_has_tools_attached(event, core, prepared)
    safety = inspect_provider_streaming_safety(
        astrbot_context, umo=umo, tools_attached=tools_attached
    )
    bridged = False
    mode = "unchanged"
    reason = "host_default"
    if window_pref is True and previous is None:
        if safety["guarded"]:
            mode = "guarded_non_streaming"
            reason = "unpatched_gemini_tools_streaming_guard"
            logger.info(
                "[CompanionV2] 检测到未修复多工具合批的 Gemini 流式适配器，保留非流式请求 event_ref=%s",
                prepared.get("event_ref", "unknown"),
            )
        elif safety["unpatched_gemini"] and safety["tools_attached"] and safety["host_streaming_response"]:
            mode = "host_streaming_respected"
            reason = "unpatched_gemini_tools_host_streaming_on"
        elif callable(setter):
            setter("enable_streaming", True)
            bridged = True
            mode = "bridged"
            reason = "window_streaming_enabled"
    elif window_pref is False and previous is None:
        if callable(setter):
            setter("enable_streaming", False)
            bridged = True
        mode = "window_disabled"
        reason = "window_streaming_disabled"
    elif previous is False:
        mode = "explicit_disabled"
        reason = "event_enable_streaming_false"
    elif previous is True:
        mode = "explicit_enabled"
        reason = "event_enable_streaming_true"

    effective_streaming = getter("enable_streaming") if callable(getter) else previous
    managed = uses_managed_core_stream(event)
    platform_meta_bypassed = False
    should_bypass_meta = (
        managed
        and effective_streaming is not False
        and not safety["guarded"]
        and (effective_streaming is True or safety["host_streaming_response"])
    )
    if should_bypass_meta:
        platform_meta_bypassed = (
            _bypass_event_platform_meta_for_managed_stream(event, core)
            or ("_orig_platform_meta" in core)
        )

    core["_streaming_boundary"] = {
        "window_streaming": window_streaming,
        "previous_enable_streaming": previous,
        "effective_enable_streaming": effective_streaming,
        "bridged": bridged,
        "mode": mode,
        "reason": reason,
        "managed_stream": managed,
        "platform_meta_bypassed": platform_meta_bypassed,
        "gemini_guard_active": bool(safety["unpatched_gemini"] and safety["tools_attached"]),
        "hint": safety["hint"],
    }
    policy = state.get("policy") if isinstance(state, Mapping) else None
    logger.debug(
        "[CompanionV2] 流式边界准备完成 event_ref=%s mode=%s managed=%s meta_bypass=%s streaming_mode=%s",
        prepared.get("event_ref", "unknown"), mode, managed, platform_meta_bypassed,
        getattr(policy, "streaming_mode", "incremental") if policy is not None else "none",
    )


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


class _GroupPartTimeline:
    """Per-group cross-turn send serialization timeline."""

    def __init__(self) -> None:
        self.lock = asyncio.Lock()

    async def wait_gap(self, gap: float) -> None:
        if gap > 0:
            await asyncio.sleep(gap)


_GROUP_PART_TIMELINES: OrderedDict[tuple[int, str], _GroupPartTimeline] = OrderedDict()
_MAX_GROUP_PART_TIMELINES = 256


def _group_part_timeline(event) -> _GroupPartTimeline | None:
    umo = str(getattr(event, "unified_msg_origin", "") or "").strip()
    if not umo:
        return None
    try:
        loop_id = id(asyncio.get_running_loop())
    except RuntimeError:
        loop_id = 0
    key = (loop_id, umo)
    timeline = _GROUP_PART_TIMELINES.get(key)
    if timeline is not None:
        _GROUP_PART_TIMELINES.move_to_end(key)
        return timeline
    timeline = _GroupPartTimeline()
    _GROUP_PART_TIMELINES[key] = timeline
    while len(_GROUP_PART_TIMELINES) > _MAX_GROUP_PART_TIMELINES:
        _GROUP_PART_TIMELINES.popitem(last=False)
    return timeline


@asynccontextmanager
async def _part_pacing(event, core, state, part):
    text = sent_core_text(part)
    if not state["sent"]:
        yield
        return
    gap = (
        0.0
        if _group_under_concurrent_pressure(event)
        else part_gap_seconds(state["settings"], text, (core["prepared"].get("event_id"), state["sent"]))
    )
    if core["prepared"].get("channel") == "group":
        receipt = core.get("_voice_text_receipt")
        timeline = getattr(receipt, "timeline", None) if receipt is not None else None
        if timeline is None:
            timeline = _group_part_timeline(event)
        if timeline is not None and text.strip():
            async with timeline.lock:
                if gap:
                    await timeline.wait_gap(gap)
                yield
            return
    if gap:
        signal = core.get("_private_input_signal")
        if signal is None:
            await asyncio.sleep(gap)
        else:
            try:
                await asyncio.wait_for(signal.wait(), timeout=gap)
            except TimeoutError:
                pass
    yield


def _is_group_turn_directly_addressed(prepared: Mapping[str, Any] | None) -> bool:
    if not isinstance(prepared, Mapping):
        return True
    trigger = prepared.get("group_trigger")
    if isinstance(trigger, Mapping):
        if trigger.get("mentioned") or trigger.get("quoted_bot") or trigger.get("native_wakeup"):
            return True
    admission = prepared.get("group_admission")
    if isinstance(admission, Mapping):
        reason = str(admission.get("reason") or "").strip().lower()
        if reason in {"mention", "direct_word", "native_wakeup", "mention_all", "quoted_reply", "native_quote"}:
            return True
    return False


def _collect_new_group_messages_for_freshness(event, prepared: Mapping[str, Any], core: Mapping[str, Any]) -> tuple[list[Any], float]:
    """Collect live new human group messages arrived since turn start + generation elapsed seconds."""
    import time as _time
    from datetime import datetime as _dt, timezone as _tz
    from .core_reply_outbound import (
        GROUP_INBOUND_MONOTONIC_EXTRA,
        GROUP_INBOUND_SEQ_EXTRA,
        _group_scroll_key,
        group_scroll_distance_tracker,
    )

    explicit_new = core.get("_post_gen_new_group_messages") or prepared.get("freshness_new_messages")
    new_msgs: list[Any] = list(explicit_new) if isinstance(explicit_new, (list, tuple)) else []
    getter = getattr(event, "get_extra", None)
    inbound_seq = (
        prepared.get("group_inbound_seq")
        if type(prepared.get("group_inbound_seq")) is int
        else (getter(GROUP_INBOUND_SEQ_EXTRA) if callable(getter) else None)
    )
    if not new_msgs and type(inbound_seq) is int and inbound_seq > 0:
        scroll_key = _group_scroll_key(event, prepared)
        if scroll_key:
            new_msgs = group_scroll_distance_tracker().new_human_messages_since(
                scroll_key,
                inbound_seq=inbound_seq,
                limit=8,
            )

    explicit_elapsed = core.get("_post_gen_elapsed_seconds")
    if isinstance(explicit_elapsed, (int, float)) and not isinstance(explicit_elapsed, bool):
        elapsed = max(0.0, float(explicit_elapsed))
    else:
        started_mono = core.get("_turn_started_monotonic")
        if not isinstance(started_mono, (int, float)):
            started_mono = getter(GROUP_INBOUND_MONOTONIC_EXTRA) if callable(getter) else None
        if isinstance(started_mono, (int, float)):
            elapsed = max(0.0, _time.monotonic() - float(started_mono))
        else:
            native = prepared.get("native_input")
            received_at = getattr(native, "at", None)
            if isinstance(received_at, _dt) and received_at.tzinfo is not None:
                elapsed = max(0.0, (_dt.now(_tz.utc) - received_at).total_seconds())
            else:
                elapsed = 0.0
    return new_msgs, elapsed


def _resolve_freshness_laya_evaluator(prepared: Mapping[str, Any], core: Mapping[str, Any]):
    evaluator = core.get("_freshness_laya_evaluator") or prepared.get("freshness_laya_evaluator")
    if callable(evaluator):
        return evaluator
    decision_service = prepared.get("_laya_bundle_service")
    app = core.get("application") or prepared.get("application")
    if decision_service is None and app is not None:
        decision_service = getattr(app, "decision", None)
    if decision_service is None and app is not None:
        tools = getattr(app, "tools", None)
        decision_service = getattr(tools, "decision", None)
    if decision_service is None and app is not None:
        resolver = getattr(app, "laya_decision_resolver", None)
        if callable(resolver):
            try:
                decision_service = resolver(prepared.get("context"))
            except Exception:
                decision_service = None
    if decision_service is not None:
        classify_fn = getattr(decision_service, "classify_questions", None)
        if callable(classify_fn):
            async def _classify_freshness(state_json: str, questions: dict[str, Any]):
                return await classify_fn(
                    state_json,
                    questions,
                    logical_source="post_gen_freshness_gate",
                )

            _classify_freshness._laya_service = decision_service  # type: ignore[attr-defined]
            return _classify_freshness
    return None


async def run_post_gen_freshness_gate_for_event(
    event,
    draft_reply: str,
    *,
    core: dict[str, Any] | None = None,
    prepared: Mapping[str, Any] | None = None,
    state: dict[str, Any] | None = None,
) -> bool:
    """Run ``evaluate_post_gen_freshness_gate`` pre-TTS & pre-bubble-1; return True to keep sending.

    When the gate rejects a stale draft, marks ``silent_suppressed=True``, cancels any
    pending voice prefetch, and ensures 0 text AND 0 voice are emitted.
    """
    active_core = core if isinstance(core, dict) else (
        event.get_extra(CORE_REPLY_CONTEXT_EXTRA) if callable(getattr(event, "get_extra", None)) else None
    )
    if not isinstance(active_core, dict):
        return True
    if active_core.get("_post_gen_freshness_checked"):
        return not bool(active_core.get("post_gen_freshness_discarded"))
    active_prepared = prepared if isinstance(prepared, Mapping) else active_core.get("prepared")
    if not isinstance(active_prepared, Mapping) or active_prepared.get("channel") != "group":
        return True
    pres = active_prepared.get("presentation_settings")
    pres = pres if isinstance(pres, Mapping) else {}
    enabled = bool(pres.get("group_post_gen_freshness_gate_enabled", False))
    if not enabled or _is_group_turn_directly_addressed(active_prepared):
        return True
    seg_state = state if isinstance(state, dict) else (
        active_core.get("_reply_segmentation") or active_core.get("_group_segmentation")
    )
    first_emitted = bool(isinstance(seg_state, Mapping) and int(seg_state.get("sent") or 0) > 0)
    new_msgs, elapsed = _collect_new_group_messages_for_freshness(event, active_prepared, active_core)
    evaluator = _resolve_freshness_laya_evaluator(active_prepared, active_core)
    trigger_text = str(
        active_prepared.get("text")
        or getattr(active_prepared.get("native_input"), "text", "")
        or getattr(event, "message_str", "")
        or ""
    )
    decision = await evaluate_post_gen_freshness_gate(
        draft_reply=draft_reply,
        new_group_messages=new_msgs,
        generation_elapsed_seconds=elapsed,
        enabled=True,
        scope_kind="group",
        first_bubble_emitted=first_emitted,
        trigger_text=trigger_text,
        laya_evaluator=evaluator,
        state=active_core,
    )
    active_core["_post_gen_freshness_checked"] = True
    active_core["_post_gen_freshness_decision"] = decision
    if not decision.keep:
        active_core["silent_suppressed"] = True
        active_core["post_gen_freshness_discarded"] = True
        if isinstance(seg_state, dict):
            seg_state["stopped"] = True
        try:
            await cancel_core_voice_segment_prefetch(active_core)
        except Exception:
            pass
        rich_task = active_core.get("_rich_send_plan_task")
        if rich_task is not None and callable(getattr(rich_task, "done", None)) and not rich_task.done():
            try:
                rich_task.cancel()
            except Exception:
                pass
        logger.info(
            "[CompanionV2] 群聊发前时效新鲜度复核丢弃过时草稿 reason=%s new_msgs=%d elapsed=%.1fs",
            decision.reason,
            len(new_msgs),
            elapsed,
        )
        return False
    return True


async def _send_part(event, state, part, args=(), kwargs=None):
    from .core_reply import private_reply_interrupted

    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if state["stopped"] or core.get("silent_suppressed") or core.get("group_participation", {}).get("mode") == "skip":
        if core.get("silent_suppressed"):
            state["stopped"] = True
        return None
    if int(state.get("sent") or 0) == 0:
        draft_text = part if isinstance(part, str) else sent_core_text(part)
        if not await run_post_gen_freshness_gate_for_event(event, draft_text, core=core, state=state):
            state["stopped"] = True
            return None
        if core.get("_rich_send_plan_task") is not None and core.get("_rich_send_plan") is None:
            from .core_reply_outbound import await_core_reply_rich_send_plan
            await await_core_reply_rich_send_plan(event, core=core)
    try:
        from .core_reply import _message_has_media
        async with _part_pacing(event, core, state, part):
            if private_reply_interrupted(core, has_media=_message_has_media(part)):
                state["stopped"] = True
                return None
            if not claim_steering_first_bubble(event):
                state["stopped"] = True
                return None
            attempts = core["send_attempts"]
            sent_before = state["sent"]
            core["_memory_segment_handled_by_seg"] = True
            try:
                with managed_core_delivery(event):
                    result = await state["send"](part, *args, **(kwargs or {}))
            finally:
                core.pop("_memory_segment_handled_by_seg", None)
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
    delivered = False
    if core["send_attempts"] > attempts:
        state["sent"] += 1
        delivered = True
    elif state["sent"] == sent_before:
        # Group streaming can send through the frozen transport without the
        # outer tracking wrapper, so send_attempts may not move.  A confirmed
        # return still advances the part counter and preserves the gap.
        state["sent"] += 1
        delivered = True
    if delivered:
        sent_text = sent_core_text(part).strip()
        if sent_text:
            from .core_reply_followup_guard import _event_display_name, event_sender_id
            from .core_reply_outbound import record_memory_outgoing_segment
            active_route = core.get("_multitarget_active_route")
            if isinstance(active_route, Mapping):
                target_sender = str(active_route.get("sender_id") or "") if active_route.get("valid") else ""
                target_name = str(active_route.get("display_name") or "") if active_route.get("valid") else ""
                quote_mid = str(active_route.get("quote_msg_id") or "") if active_route.get("valid") else ""
            else:
                prepared_ctx = core.get("prepared") if isinstance(core.get("prepared"), Mapping) else {}
                captured = prepared_ctx.get("native_input")
                target_sender = (
                    str(getattr(getattr(captured, "principal", None), "native_account_id", "") or "")
                    or event_sender_id(event)
                )
                target_name = _event_display_name(event, "")
                quote_mid = str(prepared_ctx.get("event_id") or "")
            record_memory_outgoing_segment(
                event,
                target_sender_id=target_sender,
                target_sender_name=target_name,
                quote_msg_id=quote_mid,
                text=sent_text,
            )
    return result


def activate_core_reply_segmentation(event):
    from .core_reply import _is_core_reply_result, is_core_reply_delivery_closed
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if not _is_core_reply_result(event) or is_core_reply_delivery_closed(event):
        return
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
    if not (state and state["prepared"].get("channel") == "group" and platform == "aiocqhttp"):
        return False
    policy = state.get("policy")
    if getattr(policy, "enabled", False):
        return True
    prepared = state.get("prepared")
    return _has_active_voice_for_turn(prepared) or _has_active_reaction_for_turn(core, prepared)


def uses_managed_core_stream(event):
    """Whether companion_v2 manages downstream stream delivery for this turn.

    Covers QQ (aiocqhttp) private & group segmented turns, private segmentation
    on any platform, and turns with active voice or reaction policies so
    upstream SSE stays alive while downstream owns tag filtering, bubble
    delivery, voice synthesis and reaction stickers. When segmentation is
    disabled and neither voice nor reaction is active for this turn, native
    AstrBot ``send_streaming`` passes straight through without buffering.
    """
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if not isinstance(core, dict):
        return False
    prepared = core.get("prepared")
    if not isinstance(prepared, Mapping):
        return False
    from .core_reply_followup_guard import GROUP_MULTITARGET_EXTRA
    bundle = event.get_extra(GROUP_MULTITARGET_EXTRA) if callable(getattr(event, "get_extra", None)) else None
    if isinstance(bundle, Mapping) and bundle.get("slots"):
        return True
    seg_state = core.get("_reply_segmentation") or core.get("_group_segmentation")
    policy = seg_state.get("policy") if isinstance(seg_state, Mapping) else None
    seg_enabled = bool(getattr(policy, "enabled", False))
    getter = getattr(event, "get_platform_name", None)
    platform = getter() if callable(getter) else getattr(getattr(event, "platform_meta", None), "name", None)
    if seg_enabled:
        if platform == "aiocqhttp":
            return True
        if prepared.get("channel") == "private":
            return True
    if _has_active_voice_for_turn(prepared):
        return True
    if _has_active_reaction_for_turn(core, prepared):
        return True
    return False


def core_stream_requires_buffering(event):
    """Whether downstream must collect the full turn before sending.

    Upstream SSE stays enabled in all cases. Downstream buffers only when:
    - segmentation is absent, disabled, or set to ``buffered``; or
    - active voice policy requires hiding text (``delivery_mode == "voice_only"``),
      placing a whole-reply audio clip before text (``segment_mode == "whole"``
      with ``position == "before_text"``), or explicitly requests synchronous
      inline voice via ``prepared["voice_inline_sync"]``; or
    - reaction delivery explicitly requests ``separate_before``.

    In ``incremental`` mode with ``voice_and_text`` (including
    ``segment_mode == "whole"``, foreign-language translation display, and
    FishAudio/IndexTTS2/Breeze performance direction cues) and/or
    ``separate_after`` reaction stickers, visible text bubbles flush
    immediately while voice spans and reaction intent are collected for clean
    post-text background delivery.
    """
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if not isinstance(core, dict):
        return False
    prepared = core.get("prepared")
    prepared = prepared if isinstance(prepared, Mapping) else {}
    voice_policy = prepared.get("voice_reply_policy")
    if isinstance(voice_policy, VoiceReplyPolicy):
        if prepared.get("voice_inline_sync"):
            return True
        if voice_policy.delivery_mode == "voice_only":
            return True
        if voice_policy.segment_mode == "whole" and voice_policy.position == "before_text":
            return True
    seg_state = core.get("_reply_segmentation") or core.get("_group_segmentation")
    if not isinstance(seg_state, dict):
        return True
    policy = seg_state.get("policy")
    if policy is None or not getattr(policy, "enabled", False):
        return True
    if getattr(policy, "streaming_mode", "incremental") != "incremental":
        return True
    reaction = core.get("_reaction_reply")
    if isinstance(reaction, dict) and reaction.get("enabled"):
        from .core_reply_reaction_delivery import reaction_delivery_mode
        if reaction_delivery_mode(reaction) == "separate_before":
            return True
    # Unmentioned group first-bubble pre-TTS buffer: hold draft until freshness gate
    # & voluntary silence checks complete so stale/silent drafts emit 0 text AND 0 voice.
    # Mentioned/quoted replies bypass buffering for snappy low-TTFB responsiveness.
    pres = prepared.get("presentation_settings")
    pres = pres if isinstance(pres, Mapping) else {}
    from companion_v2.conversation.group_view_rhythm import should_buffer_unmentioned_group_first_bubble
    if should_buffer_unmentioned_group_first_bubble(
        channel=str(prepared.get("channel") or ""),
        freshness_gate_enabled=bool(pres.get("group_post_gen_freshness_gate_enabled", False)),
        voluntary_silence_enabled=bool(pres.get("group_voluntary_silence_enabled", False)),
        is_directly_addressed=_is_group_turn_directly_addressed(prepared),
    ):
        return True
    return False


_STREAM_REPLY_TARGET_TAG_RE = re.compile(
    rf"(?<!<){VOICE_PROTOCOL_LT}\s*(?P<close>/)?\s*(?P<name>{REPLY_TARGET_TAG_NAME})"
    rf"(?=$|[^A-Za-z0-9_-])(?P<attrs>[^<>＜＞]*?)(?P<self>/)?\s*{VOICE_PROTOCOL_GT}",
    re.I | re.S,
)
_STREAM_VOICE_OR_REPLY_TAG_RE = re.compile(
    rf"(?<!<){VOICE_PROTOCOL_LT}\s*(?P<close>/)?\s*"
    rf"(?:(?P<voice_name>{VOICE_TAG_NAME_PATTERN})|(?P<reply_name>{REPLY_TARGET_TAG_NAME}))"
    rf"(?=$|[^A-Za-z0-9_-])(?P<attrs>[^<>＜＞]*?)(?P<self>/)?\s*{VOICE_PROTOCOL_GT}",
    re.I | re.S,
)
_STREAM_STYLE_SING_RE = re.compile(r"""(?:^|\s)style\s*=\s*(?:"sing"|'sing'|sing\b)""", re.I)
_STREAM_HAN_RE = re.compile(r"[\u4e00-\u9fff]")
_STREAM_KANA_RE = re.compile(r"[\u3040-\u30ff\u31f0-\u31ff]")
_STREAM_CUE_OPEN_CHARS = frozenset(("[", "［", "<", "＜"))
_STREAM_CUE_MAX_HOLD = 80
_STREAM_HTML_LT_RE = re.compile(r"(?:&lt;|&#0*60;|&#x0*3c;)", re.I)
_STREAM_HTML_GT_RE = re.compile(r"(?:&gt;|&#0*62;|&#x0*3e;)", re.I)
_STREAM_HTML_LT_PARTIAL_RE = re.compile(
    r"&(?:l|lt|#0*6?|#0*60|#x0*3?|#x0*3c)?\Z",
    re.I,
)
_FENCE_LEADING_RE = re.compile(r"^[ \t]*(?:>[ \t]*)*")
_FENCE_PREFIX_RE = re.compile(r"^[ \t]*(?:>[ \t]*)*(?:`*|~*)\Z")
_FENCE_OPEN_RE = re.compile(r"^[ \t]*(?:>[ \t]*)*(`{3,}|~{3,})([^\r\n]*)\Z")
_FENCE_CLOSE_RE = re.compile(r"^[ \t]*(?:>[ \t]*)*(`{3,}|~{3,})[ \t]*\Z")
_FENCE_LINE_MAX_HOLD = 128
_STREAM_UNCLOSED_CONTROL_TAIL_RE = re.compile(
    r"(?:[<＜]\s*/?\s*(?:pc_(?:tts|meta|reply|reaction(?:_expression)?)|voice|audio|speak|speech)\b[^>\n]*|"
    r"[\[［][^\]］\n]{1,48})\Z",
    re.I,
)


class _StreamingCueStripper:
    """Chunk-boundary-safe stripper for inline voice/body direction cues."""

    def __init__(self, cleaner, *, trim_leading_space_after_strip: bool = False):
        self._cleaner = cleaner
        self._pending = ""
        self._trim_leading_space = bool(trim_leading_space_after_strip)
        self._emitted_non_ws = False

    def feed(self, text: str) -> str:
        if not text:
            return ""
        buf = self._pending + text
        self._pending = ""
        out = []
        idx = 0
        n = len(buf)
        while idx < n:
            ch = buf[idx]
            if ch == "&":
                open_match = _STREAM_HTML_LT_RE.match(buf, idx)
                if open_match is None:
                    if n - idx <= 10 and _STREAM_HTML_LT_PARTIAL_RE.fullmatch(buf[idx:]) is not None:
                        self._pending = buf[idx:]
                        break
                    self._append_plain(out, "&")
                    idx += 1
                    continue
                nl = buf.find("\n", open_match.end())
                search_end = nl if nl >= 0 else n
                close_match = _STREAM_HTML_GT_RE.search(buf, open_match.end(), search_end)
                if close_match is not None:
                    seg = buf[idx:close_match.end()]
                    self._append_cleaned(out, seg)
                    idx = close_match.end()
                    continue
                if nl < 0 and n - idx <= _STREAM_CUE_MAX_HOLD:
                    self._pending = buf[idx:]
                    break
                self._append_cleaned(out, buf[idx:open_match.end()])
                idx = open_match.end()
                continue
            if ch in _STREAM_CUE_OPEN_CHARS:
                close_char = "]" if ch == "[" else "］" if ch == "［" else ">" if ch == "<" else "＞"
                close_pos = buf.find(close_char, idx + 1)
                nl = buf.find("\n", idx + 1)
                if close_pos >= 0 and (nl < 0 or close_pos < nl):
                    if ch == "[":
                        # Preserve negative lookahead `(?!\]|\s*\()` so streaming never tears
                        # Markdown links like `[pause](https://...)` or double brackets `[[sigh]]`.
                        if close_pos + 1 < n and buf[close_pos + 1] == "]":
                            seg = buf[idx:close_pos + 2]
                            self._append_cleaned(out, seg)
                            idx = close_pos + 2
                            continue
                        look = close_pos + 1
                        while look < n and buf[look] in " \t":
                            look += 1
                        if look == n and n - idx <= _STREAM_CUE_MAX_HOLD:
                            self._pending = buf[idx:]
                            break
                        if look < n and buf[look] == "(":
                            seg = buf[idx:look + 1]
                            self._append_cleaned(out, seg)
                            idx = look + 1
                            continue
                    seg = buf[idx:close_pos + 1]
                    self._append_cleaned(out, seg)
                    idx = close_pos + 1
                    continue
                if nl < 0 and n - idx <= _STREAM_CUE_MAX_HOLD:
                    self._pending = buf[idx:]
                    break
                # Unclosed delimiter past newline or max hold: emit opener as text.
                self._append_cleaned(out, ch)
                idx += 1
                continue
            next_idx = idx + 1
            while next_idx < n and buf[next_idx] not in _STREAM_CUE_OPEN_CHARS and buf[next_idx] != "&":
                next_idx += 1
            self._append_plain(out, buf[idx:next_idx])
            idx = next_idx
        return "".join(out)

    def _append_cleaned(self, out: list[str], segment: str) -> None:
        cleaned = self._cleaner(segment)
        if cleaned:
            self._append_plain(out, cleaned)
        elif not self._emitted_non_ws:
            self._trim_leading_space = True

    def _append_plain(self, out: list[str], text: str) -> None:
        if not text:
            return
        if self._trim_leading_space and not self._emitted_non_ws:
            stripped = text.lstrip(" \t")
            if stripped:
                self._trim_leading_space = False
                self._emitted_non_ws = True
                out.append(stripped)
            return
        if text.strip():
            self._emitted_non_ws = True
        out.append(text)

    def flush(self, *, eof: bool = False) -> str:
        if not self._pending:
            return ""
        pending = self._pending
        self._pending = ""
        if eof and _STREAM_UNCLOSED_CONTROL_TAIL_RE.fullmatch(pending.strip()):
            return ""
        out: list[str] = []
        self._append_cleaned(out, pending)
        return "".join(out)


class _StreamingVoiceProtocolFilter:
    """Stream visible prose while resolving voice tags, translations and direction cues."""

    def __init__(self, voice_policy: VoiceReplyPolicy, *, singsing: bool = False, on_block=None):
        self._policy = voice_policy
        self._singsing = bool(singsing)
        self._translate = bool(
            voice_policy.uses_model_tags
            and voice_policy.language != "zh"
            and voice_policy.foreign_text_mode == "translation"
        )
        breeze = voice_policy.direction_mode == "breeze"
        self._body_cleaner = (
            (lambda txt: strip_performance_controls(txt, singsing=self._singsing, cues=BREEZE_BODY_CUES))
            if breeze
            else (lambda txt: strip_performance_controls(txt, singsing=self._singsing))
        )
        self._inner = InternalExpressionProtocolFilter(
            on_block=on_block,
            preserve_voice_tags=bool(voice_policy.uses_model_tags),
            preserve_reply_target_tags=True,
        )
        self._body_stripper = _StreamingCueStripper(self._body_cleaner)
        self._visible_chunks: list[str] = []
        self._visible_len = 0
        self._voice_open: dict | None = None
        self._voice_spans: list[tuple[int, str, str, bool]] = []
        self._voice_span_targets: list[dict | None] = []
        self._voice_span_block_seqs: list[int] = []
        self._target_block_seq = 0
        self._block_end_offsets: dict[int, int] = {}
        self._voice_singing = False
        self._pending_fallback: dict | None = None
        self._restatement: VoiceRestatementFilter | None = None
        self._translation_echo: TranslationEchoFilter | None = None
        self._target_start = 0
        self._published_floor = 0
        self._last_span_visible_floor = 0
        self._prev_span_had_following_translation = False
        self._suppressed_span_indices: set[int] = set()
        self._floor_clamped_span_indices: set[int] = set()
        self._code_fence: tuple[str, int] | None = None
        self._at_line_start = True
        self._fence_line_buf = ""
        self._reply_target_open: dict | None = None
        self._active_events: list[tuple[str, Any]] | None = None

    @property
    def _in_code_fence(self) -> bool:
        return self._code_fence is not None

    @property
    def active_reply_target(self):
        return self._inner.active_reply_target or self._reply_target_open

    @property
    def visible_text(self) -> str:
        return "".join(self._visible_chunks)

    @property
    def voice_singing(self) -> bool:
        return bool(self._voice_singing or (self._voice_open and self._voice_open.get("singing")))

    @property
    def suppressed_voice_span_indices(self) -> frozenset[int]:
        return frozenset(self._suppressed_span_indices)

    @property
    def floor_clamped_voice_span_indices(self) -> frozenset[int]:
        return frozenset(self._floor_clamped_span_indices)

    def advance_published_floor(self, offset: int) -> None:
        """Advance the minimum visible offset available for late bare-tag anchoring."""
        if isinstance(offset, int) and offset > self._published_floor:
            self._published_floor = min(offset, self._visible_len)

    def voice_spans(self):
        spans = list(self._voice_spans)
        if self._voice_open is not None:
            spoken = "".join(self._voice_open["chunks"])
            if spoken.strip():
                spoken_out = wrap_authored_speech(spoken, lang=self._voice_open["lang"], cue=self._voice_open.get("cue"))
                spans.append((
                    self._voice_open["start"],
                    spoken_out,
                    self._voice_open["lang"],
                    self._voice_open["singing"],
                ))
        return tuple(spans)

    def append_rescued_voice_span(
        self,
        spoken_text: str,
        *,
        lang: str = "ja",
        reply_target: dict | None = None,
        block_seq: int | None = None,
    ) -> int | None:
        """Route untagged foreign speech rescued from visible text onto the voice track."""
        cleaned = str(spoken_text or "").strip()
        if not cleaned:
            return None
        span_index = len(self._voice_spans)
        spoken_out = wrap_authored_speech(cleaned, lang=lang)
        self._voice_spans.append((self._visible_len, spoken_out, lang, False))
        self._voice_span_targets.append(
            dict(reply_target) if isinstance(reply_target, Mapping) else None
        )
        self._voice_span_block_seqs.append(
            int(block_seq if block_seq is not None else self._target_block_seq)
        )
        return span_index

    def voice_span_targets(self) -> tuple[dict | None, ...]:
        targets = list(self._voice_span_targets)
        if self._voice_open is not None:
            spoken = "".join(self._voice_open["chunks"])
            if spoken.strip():
                targets.append(self._voice_open.get("reply_target"))
        return tuple(targets)

    def voice_span_block_seqs(self) -> tuple[int, ...]:
        seqs = list(self._voice_span_block_seqs)
        if self._voice_open is not None:
            spoken = "".join(self._voice_open["chunks"])
            if spoken.strip():
                seqs.append(int(self._voice_open.get("block_seq", self._target_block_seq)))
        return tuple(seqs)

    def block_end_offsets(self) -> dict[int, int]:
        return dict(self._block_end_offsets)

    def _emit_visible(self, out: list[str], text: str) -> None:
        if not text:
            return
        out.append(text)
        if self._active_events is not None:
            self._active_events.append(("text", text))
        self._visible_chunks.append(text)
        self._visible_len += len(text)

    def _emit_body_prose(self, out: list[str], text: str) -> None:
        if not text:
            return
        cleaned = self._body_stripper.feed(text)
        if cleaned:
            self._emit_visible(out, cleaned)

    def _flush_body_stripper(self, out: list[str], *, eof: bool = False) -> None:
        tail = self._body_stripper.flush(eof=eof)
        if tail:
            self._emit_visible(out, tail)

    def _is_opening_fence_line(self, body: str) -> tuple[str, int] | None:
        match = _FENCE_OPEN_RE.fullmatch(body)
        if match is None:
            return None
        marker, info = match.group(1), match.group(2)
        if marker[0] == "`" and "`" in info:
            return None
        return marker[0], len(marker)

    def _is_closing_fence_line(self, body: str) -> bool:
        if self._code_fence is None:
            return False
        match = _FENCE_CLOSE_RE.fullmatch(body)
        if match is None:
            return False
        marker = match.group(1)
        return marker[0] == self._code_fence[0] and len(marker) >= self._code_fence[1]

    def _can_continue_fence_line(self, candidate: str) -> bool:
        if len(candidate) > _FENCE_LINE_MAX_HOLD:
            return False
        if self._code_fence is None:
            if _FENCE_PREFIX_RE.fullmatch(candidate) is not None:
                return True
            return self._is_opening_fence_line(candidate) is not None
        fence_char, fence_len = self._code_fence
        lead = _FENCE_LEADING_RE.match(candidate)
        rest = candidate[lead.end():] if lead is not None else candidate
        if not rest:
            return True
        count = 0
        while count < len(rest) and rest[count] == fence_char:
            count += 1
        if count == 0:
            return False
        after = rest[count:]
        if count < fence_len:
            return after == ""
        return after.strip(" \t") == ""

    def _flush_fence_buf(self, out: list[str], *, eof: bool) -> None:
        if not self._fence_line_buf:
            return
        pending = self._fence_line_buf
        self._fence_line_buf = ""
        if self._code_fence is not None:
            if self._is_closing_fence_line(pending):
                self._emit_visible(out, pending)
                self._code_fence = None
            else:
                self._emit_visible(out, pending)
            if not eof:
                self._at_line_start = False
            return
        self._emit_body_prose(out, pending)
        if not eof:
            self._at_line_start = False

    def _emit_body(self, out: list[str], text: str, *, end_translation: bool = False) -> None:
        restatement = self._restatement
        if restatement is not None:
            text = restatement.feed(text, final=end_translation)
            if end_translation or restatement.done:
                self._restatement = None
        echo = self._translation_echo
        if echo is not None:
            text = echo.feed(text, final=end_translation)
            if echo.rewind:
                self._anchor_span(len(self._voice_spans) - 1, self._visible_len - echo.rewind)
                self._prev_span_had_following_translation = False
            if end_translation or echo.rewind:
                self._translation_echo = None
        if not text:
            return
        for part in text.splitlines(keepends=True):
            has_newline = part.endswith(("\n", "\r"))
            if not self._at_line_start:
                if self._code_fence is not None:
                    self._emit_visible(out, part)
                else:
                    self._emit_body_prose(out, part)
                if has_newline:
                    self._at_line_start = True
                continue

            candidate = self._fence_line_buf + part
            self._fence_line_buf = ""
            if has_newline:
                body = candidate.rstrip("\r\n")
                if self._code_fence is None:
                    opened = self._is_opening_fence_line(body)
                    if opened is not None:
                        # Flush any pending prose/cue buffer BEFORE entering the code fence
                        # so pre-fence text can never be delayed into or past the fence.
                        self._flush_body_stripper(out)
                        self._code_fence = opened
                        self._emit_visible(out, candidate)
                    else:
                        self._emit_body_prose(out, candidate)
                else:
                    self._emit_visible(out, candidate)
                    if self._is_closing_fence_line(body):
                        self._code_fence = None
                self._at_line_start = True
                continue

            if self._can_continue_fence_line(candidate):
                self._fence_line_buf = candidate
                continue

            self._at_line_start = False
            if self._code_fence is not None:
                self._emit_visible(out, candidate)
            else:
                self._emit_body_prose(out, candidate)

    def _flush_body(self, out: list[str], *, eof: bool = False) -> None:
        self._emit_body(out, "", end_translation=True)
        self._flush_fence_buf(out, eof=True)
        self._flush_body_stripper(out, eof=eof)

    def _resolve_pending_fallback(self, out: list[str], *, force: bool = False) -> None:
        pending = self._pending_fallback
        if pending is None:
            return
        post = pending["post"]
        marker_pos = post.find(LLM_SEGMENT_MARKER)
        prefix = post[:marker_pos] if marker_pos >= 0 else post
        has_kana = bool(_STREAM_KANA_RE.search(prefix))
        if _STREAM_HAN_RE.search(prefix) and not has_kana:
            self._pending_fallback = None
            self._flush_body(out)
            index = pending["span_index"]
            self._anchor_span(index, self._visible_len)
            # Never claim the previous tag's translation or a different reply target.
            before = ""
            if not index or self._voice_spans[index - 1][0] < self._target_start:
                before = self.visible_text[self._target_start:]
            elif not self._prev_span_had_following_translation:
                before = self.visible_text[max(self._target_start, self._last_span_visible_floor):]
            if not self._voice_spans[index][3]:
                self._translation_echo = TranslationEchoFilter(before)
            self._last_span_visible_floor = self._visible_len
            self._prev_span_had_following_translation = True
            self._emit_body(out, post.lstrip(" \t"))
            return
        if force or marker_pos >= 0 or has_kana or len(post.strip()) >= 16:
            self._pending_fallback = None
            self._flush_body(out, eof=force)
            # In foreign_text_mode == "translation", never leak raw untranslated
            # foreign <pc_tts> text as the visible Chinese bubble. Keep the authored
            # voice span anchored cleanly (preferring unclaimed preceding Chinese
            # prose) and forward any explicit post-tag text outside the wrapper.
            index = pending["span_index"]
            if not index or self._voice_spans[index - 1][0] < self._target_start:
                orig_floor = self._target_start
                prev_following = False
            else:
                orig_floor = max(self._target_start, self._last_span_visible_floor)
                prev_following = self._prev_span_had_following_translation
            floor = max(orig_floor, self._published_floor)
            floor_clamped = (
                floor > orig_floor
                and LLM_SEGMENT_MARKER not in self.visible_text[orig_floor:self._visible_len]
            )
            before = self.visible_text[floor:]
            anchor_off = self._visible_len
            preceding = None
            if before:
                from companion_v2.conversation.voice_reply import _preceding_chinese_anchor

                speech_for_anchor = wrap_authored_speech(pending["raw"], lang=pending.get("lang"))
                preceding = _preceding_chinese_anchor(
                    before,
                    speech_for_anchor,
                    prev_was_following_translation=prev_following,
                )
                if preceding is not None:
                    anchor_off = floor + preceding
            cleaned_post = post.lstrip(" \t") if post else ""
            if preceding is None and cleaned_post:
                lead_len = len(cleaned_post) - len(cleaned_post.lstrip())
                rest_after_ws = cleaned_post[lead_len:]
                if lead_len > 0 and rest_after_ws and not rest_after_ws.startswith(LLM_SEGMENT_MARKER):
                    self._emit_body(out, cleaned_post[:lead_len], end_translation=False)
                    anchor_off = self._visible_len
                    cleaned_post = rest_after_ws
            self._anchor_span(index, anchor_off)
            if preceding is None:
                self._suppressed_span_indices.add(index)
            if floor_clamped:
                self._floor_clamped_span_indices.add(index)
            self._last_span_visible_floor = self._visible_len
            self._prev_span_had_following_translation = False
            if cleaned_post:
                self._emit_body(out, cleaned_post, end_translation=force)

    def _anchor_span(self, span_index: int, offset: int) -> None:
        if 0 <= span_index < len(self._voice_spans):
            _old_off, spoken, lang, singing = self._voice_spans[span_index]
            self._voice_spans[span_index] = (offset, spoken, lang, singing)

    def _close_active_voice(self, out: list[str], *, at_eof: bool = False) -> None:
        active = self._voice_open
        if active is None:
            return
        self._voice_open = None
        spoken = "".join(active["chunks"])
        lang = active["lang"]
        singing = active["singing"]
        if not self._translate:
            stripper = active.get("stripper")
            if stripper is not None:
                rem = stripper.flush(eof=at_eof)
                if rem:
                    self._emit_visible(out, rem)
        if spoken.strip():
            spoken_vis = visible_speech(spoken).strip()
            spoken_lang = lang or detected_speech_language(spoken_vis)
            # A missing closing tag is a protocol boundary. Complete utterances,
            # including short ones without punctuation, retain normal fallback.
            if at_eof and self._translate and spoken_lang != "zh":
                return
            span_index = len(self._voice_spans)
            spoken_out = wrap_authored_speech(spoken, lang=lang, cue=active.get("cue"))
            self._voice_spans.append((active["start"], spoken_out, lang, singing))
            self._voice_span_targets.append(active.get("reply_target"))
            self._voice_span_block_seqs.append(int(active.get("block_seq", self._target_block_seq)))
            if singing:
                self._voice_singing = True
            if self._translate:
                if spoken_lang == "zh":
                    if spoken_vis:
                        self._anchor_span(span_index, self._visible_len)
                        self._emit_visible(out, spoken_vis)
                        if not at_eof and not singing:
                            self._restatement = VoiceRestatementFilter(spoken)
                    self._last_span_visible_floor = self._visible_len
                    self._prev_span_had_following_translation = False
                else:
                    self._pending_fallback = {
                        "span_index": span_index,
                        "raw": spoken,
                        "lang": lang,
                        "post": "",
                    }
            else:
                self._last_span_visible_floor = self._visible_len
                self._prev_span_had_following_translation = False
                if spoken_vis and not at_eof and not singing:
                    self._restatement = VoiceRestatementFilter(spoken)

    def _consume_inner_output(self, chunk: str, out: list[str]) -> None:
        if not chunk:
            return
        pos = 0
        for match in _STREAM_VOICE_OR_REPLY_TAG_RE.finditer(chunk):
            before = chunk[pos:match.start()]
            if before:
                self._consume_text_segment(before, out)
            raw_tag = match.group(0)
            if self._in_code_fence:
                self._flush_fence_buf(out, eof=False)
                self._emit_visible(out, raw_tag)
                pos = match.end()
                continue
            is_close = bool(match.group("close"))
            is_self = bool(match.group("self"))
            attrs = match.group("attrs") or ""
            if match.group("reply_name"):
                self._close_active_voice(out)
                self._resolve_pending_fallback(out, force=True)
                self._flush_body(out)
                self._target_start = self._visible_len
                self._last_span_visible_floor = self._visible_len
                self._prev_span_had_following_translation = False
                if is_close:
                    self._block_end_offsets[self._target_block_seq] = self._visible_len
                    self._reply_target_open = None
                    self._target_block_seq += 1
                    if self._active_events is not None:
                        self._active_events.append(("target_close", None))
                elif not is_self:
                    self._block_end_offsets[self._target_block_seq] = self._visible_len
                    parsed_attrs = parse_reply_target_attrs(attrs)
                    self._reply_target_open = parsed_attrs
                    self._target_block_seq += 1
                    if self._active_events is not None:
                        self._active_events.append(("target_open", parsed_attrs))
                pos = match.end()
                continue
            if is_close:
                self._close_active_voice(out)
            elif not is_self:
                self._resolve_pending_fallback(out, force=True)
                self._close_active_voice(out)
                self._flush_body(out)
                cue = extract_voice_delivery_cue(attrs)
                self._voice_open = {
                    "start": self._visible_len,
                    "lang": cue.lang,
                    "cue": cue,
                    "singing": bool(_STREAM_STYLE_SING_RE.search(attrs)),
                    "block_seq": self._target_block_seq,
                    "reply_target": (
                        dict(self._reply_target_open)
                        if isinstance(self._reply_target_open, Mapping)
                        else None
                    ),
                    "chunks": [],
                    "stripper": (
                        None
                        if self._translate
                        else _StreamingCueStripper(visible_speech, trim_leading_space_after_strip=False)
                    ),
                }
            pos = match.end()
        tail = chunk[pos:]
        if tail:
            self._consume_text_segment(tail, out)

    def _consume_text_segment(self, text: str, out: list[str]) -> None:
        if self._voice_open is not None:
            self._voice_open["chunks"].append(text)
            if not self._translate:
                stripper = self._voice_open["stripper"]
                cleaned = stripper.feed(text) if stripper is not None else text
                if cleaned:
                    self._emit_visible(out, cleaned)
            return
        if self._pending_fallback is not None:
            self._pending_fallback["post"] += text
            self._resolve_pending_fallback(out, force=False)
            return
        self._emit_body(out, text)

    def feed(self, text: str) -> str:
        if type(text) is not str or not text:
            return ""
        inner_out = self._inner.feed(text)
        if not inner_out:
            return ""
        out: list[str] = []
        self._consume_inner_output(inner_out, out)
        return "".join(out)

    def feed_routed(self, text: str) -> list[tuple[str, Any]]:
        if type(text) is not str or not text:
            return []
        inner_out = self._inner.feed(text)
        if not inner_out:
            return []
        events: list[tuple[str, Any]] = []
        out: list[str] = []
        self._active_events = events
        try:
            self._consume_inner_output(inner_out, out)
        finally:
            self._active_events = None
        return events

    def flush_segment(self) -> str:
        """Flush pending plain text before an inline non-Plain component without ending the stream."""
        out: list[str] = []
        inner_tail = self._inner.flush_segment()
        if inner_tail:
            self._consume_inner_output(inner_tail, out)
        if self._voice_open is not None:
            stripper = self._voice_open.get("stripper")
            if stripper is not None:
                rem = stripper.flush()
                if rem:
                    self._emit_visible(out, rem)
        self._resolve_pending_fallback(out, force=True)
        self._emit_body(out, "", end_translation=True)
        self._flush_fence_buf(out, eof=False)
        self._flush_body_stripper(out)
        self._target_start = self._visible_len
        self._last_span_visible_floor = self._visible_len
        self._prev_span_had_following_translation = False
        return "".join(out)

    def flush_segment_routed(self) -> list[tuple[str, Any]]:
        events: list[tuple[str, Any]] = []
        self._active_events = events
        try:
            self.flush_segment()
        finally:
            self._active_events = None
        return events

    def finish(self) -> str:
        out: list[str] = []
        inner_tail = self._inner.finish()
        if inner_tail:
            self._consume_inner_output(inner_tail, out)
        self._close_active_voice(out, at_eof=True)
        self._resolve_pending_fallback(out, force=True)
        self._flush_body(out, eof=True)
        return "".join(out)

    def finish_routed(self) -> list[tuple[str, Any]]:
        events: list[tuple[str, Any]] = []
        self._active_events = events
        try:
            self.finish()
            self._block_end_offsets[self._target_block_seq] = self._visible_len
            if self._reply_target_open is not None:
                self._reply_target_open = None
                self._target_block_seq += 1
                events.append(("target_close", None))
        finally:
            self._active_events = None
        return events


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


def _whole_spans_need_language_repair(spans, policy) -> bool:
    """Return True when whole-reply spans contain untagged speech in the wrong language."""
    if not isinstance(policy, VoiceReplyPolicy) or policy.language == "zh" or not spans:
        return False
    for item in spans:
        speech = item[1] if isinstance(item, tuple) and len(item) >= 2 else item
        if not isinstance(speech, str) or not speech.strip():
            continue
        if not getattr(speech, "lang", ""):
            detected = detected_speech_language(speech)
            if detected and detected != policy.language:
                return True
    return False


def _resolve_stream_voice_runtime(core: Mapping[str, Any]) -> Mapping[str, Any] | None:
    """Resolve ``{renderer, delivery}`` side-effect-free for post-text voice dispatch."""
    existing = core.get("_voice_async_runtime")
    if isinstance(existing, Mapping) and callable(existing.get("renderer")):
        return existing
    resolver = core.get("voice_runtime_resolver")
    if callable(resolver):
        try:
            resolved = resolver()
        except Exception:
            resolved = None
        if isinstance(resolved, Mapping) and callable(resolved.get("renderer")):
            if isinstance(core, dict):
                core["_voice_async_runtime"] = dict(resolved)
            return resolved
    return existing if isinstance(existing, Mapping) else None


def _select_voice_only_fallback_span_indices(
    spans,
    policy,
    *,
    sent_any_text: bool = False,
    suppressed_indices=None,
    used_indices=None,
    published_final_bubble: bool = False,
    diagnostics=None,
    visible_text: str = "",
    floor_clamped_indices=None,
    authored_cursor: int = 0,
    first_delivered_slot: str = "",
    last_delivered_slot: str = "",
    first_active_slot: str = "",
    last_active_slot: str = "",
    span_slots=(),
    span_block_seqs=(),
    first_published_block_seq: int = -1,
    last_published_block_seq: int = -1,
    last_published_span_indices=(),
    first_bubble_end_offset: int = 0,
    last_bubble_start_offset: int = -1,
    delivered_bubble_count: int = 0,
) -> tuple[int, ...]:
    """Select span indices for voice-only fallback delivery respecting ``segment_mode``."""
    if not spans or not isinstance(policy, VoiceReplyPolicy):
        return ()
    if not sent_any_text:
        if len(spans) <= 1:
            return tuple(range(len(spans)))
        if policy.segment_mode == "first":
            owner0 = span_slots[0] if span_slots else ""
            block0 = span_block_seqs[0] if span_block_seqs else -1
            off0 = spans[0][0] if isinstance(spans[0], tuple) else 0
            grouped = [0]
            for idx in range(1, len(spans)):
                if span_slots and idx < len(span_slots) and span_slots[idx] != owner0:
                    break
                if (
                    block0 >= 0
                    and span_block_seqs
                    and idx < len(span_block_seqs)
                    and span_block_seqs[idx] != block0
                ):
                    break
                sp_off = spans[idx][0] if isinstance(spans[idx], tuple) else off0
                if (
                    isinstance(visible_text, str)
                    and off0 <= sp_off
                    and LLM_SEGMENT_MARKER in visible_text[off0:sp_off]
                ):
                    break
                grouped.append(idx)
            return tuple(grouped)
        if policy.segment_mode == "last":
            last_idx = len(spans) - 1
            owner_last = span_slots[last_idx] if last_idx < len(span_slots) else ""
            block_last = (
                span_block_seqs[last_idx]
                if span_block_seqs and last_idx < len(span_block_seqs)
                else -1
            )
            off_last = (
                spans[last_idx][0]
                if isinstance(spans[last_idx], tuple)
                else len(visible_text)
            )
            grouped = [last_idx]
            for idx in range(last_idx - 1, -1, -1):
                if span_slots and idx < len(span_slots) and span_slots[idx] != owner_last:
                    break
                if (
                    block_last >= 0
                    and span_block_seqs
                    and idx < len(span_block_seqs)
                    and span_block_seqs[idx] != block_last
                ):
                    break
                sp_off = spans[idx][0] if isinstance(spans[idx], tuple) else off_last
                if (
                    isinstance(visible_text, str)
                    and sp_off <= off_last
                    and LLM_SEGMENT_MARKER in visible_text[sp_off:off_last]
                ):
                    break
                grouped.append(idx)
            grouped.reverse()
            return tuple(grouped)
        return tuple(range(len(spans)))
    suppressed = set(suppressed_indices or ())
    used = set(used_indices or ())
    floor_clamped = set(floor_clamped_indices or ())
    # Also treat non-recalled spans whose anchor fell behind the published cursor
    # without being claimed as fallback-eligible defense-in-depth.
    eligible = set(suppressed)
    if authored_cursor > 0:
        for idx, sp in enumerate(spans):
            if idx not in used:
                offset = sp[0] if isinstance(sp, tuple) else 0
                if offset < authored_cursor:
                    eligible.add(idx)
    unclaimed = tuple(
        idx
        for idx in range(len(spans))
        if idx in eligible and idx not in used
    )
    dispatched_states = {"ready", "multimodal_gate_suppressed", "cooldown", "synthesis_failed"}
    already_handled = any(
        isinstance(item, Mapping) and item.get("state") in dispatched_states
        for item in (diagnostics or ())
    )
    if policy.segment_mode == "each":
        return unclaimed
    if policy.segment_mode == "last":
        last_idx = len(spans) - 1
        effective_last_slot = last_active_slot or last_delivered_slot
        last_span_block = (
            span_block_seqs[last_idx]
            if span_block_seqs and last_idx < len(span_block_seqs)
            else -1
        )
        if not already_handled:
            if last_idx in eligible and last_idx not in used:
                last_owner = span_slots[last_idx] if last_idx < len(span_slots) else ""
                slot_ok = (
                    (not effective_last_slot)
                    or (not span_slots)
                    or (last_owner == effective_last_slot)
                )
                earlier_block = (
                    last_span_block >= 0
                    and last_published_block_seq >= 0
                    and last_span_block < last_published_block_seq
                )
                if slot_ok and not earlier_block:
                    is_voice_only_final_block = bool(
                        (
                            last_span_block >= 0
                            and last_published_block_seq >= 0
                            and last_span_block > last_published_block_seq
                        )
                        or (effective_last_slot and last_delivered_slot != effective_last_slot)
                    )
                    last_offset = (
                        spans[last_idx][0]
                        if isinstance(spans[last_idx], tuple)
                        else len(visible_text)
                    )
                    tail_after = visible_text[last_offset:] if isinstance(visible_text, str) else ""
                    tail_visible = tail_after.replace(LLM_SEGMENT_MARKER, "").strip()
                    has_bubble_after_marker = (
                        LLM_SEGMENT_MARKER in tail_after
                        and bool(
                            tail_after.split(LLM_SEGMENT_MARKER, 1)[1]
                            .replace(LLM_SEGMENT_MARKER, "")
                            .strip()
                        )
                    )
                    within_or_after_last_bubble = (
                        last_bubble_start_offset < 0 or last_offset >= last_bubble_start_offset
                    )
                    if is_voice_only_final_block or (
                        within_or_after_last_bubble
                        and (not tail_visible or not has_bubble_after_marker)
                    ):
                        same_bubble: list[int] = []
                        if (
                            not published_final_bubble
                            and not is_voice_only_final_block
                            and last_published_span_indices
                            and (
                                last_bubble_start_offset < 0
                                or LLM_SEGMENT_MARKER not in (
                                    visible_text[last_bubble_start_offset:last_offset]
                                    if isinstance(visible_text, str)
                                    else ""
                                )
                            )
                        ):
                            for i in sorted(set(last_published_span_indices)):
                                if not (0 <= i < len(spans)):
                                    continue
                                if (
                                    effective_last_slot
                                    and span_slots
                                    and not (i < len(span_slots) and span_slots[i] == effective_last_slot)
                                ):
                                    continue
                                if (
                                    last_span_block >= 0
                                    and span_block_seqs
                                    and i < len(span_block_seqs)
                                    and span_block_seqs[i] != last_span_block
                                ):
                                    continue
                                same_bubble.append(i)
                        # Include all same-slot/same-block/same-bubble eligible unclaimed spans
                        # up to last_idx so 2+ trailing bare spans in the final bubble are not dropped.
                        for idx in range(last_idx + 1):
                            if idx != last_idx and not (idx in eligible and idx not in used):
                                continue
                            if (
                                effective_last_slot
                                and span_slots
                                and not (idx < len(span_slots) and span_slots[idx] == effective_last_slot)
                            ):
                                continue
                            if (
                                last_span_block >= 0
                                and span_block_seqs
                                and idx < len(span_block_seqs)
                                and span_block_seqs[idx] != last_span_block
                            ):
                                continue
                            sp_off = spans[idx][0] if isinstance(spans[idx], tuple) else last_offset
                            if (
                                not is_voice_only_final_block
                                and last_bubble_start_offset >= 0
                                and sp_off < last_bubble_start_offset
                            ):
                                continue
                            if (
                                isinstance(visible_text, str)
                                and sp_off <= last_offset
                                and LLM_SEGMENT_MARKER in visible_text[sp_off:last_offset]
                            ):
                                continue
                            same_bubble.append(idx)
                        if last_idx not in same_bubble:
                            same_bubble.append(last_idx)
                        return tuple(sorted(set(same_bubble)))
            elif not published_final_bubble and last_idx in set(last_published_span_indices or ()):
                last_owner = span_slots[last_idx] if last_idx < len(span_slots) else ""
                earlier_block = (
                    last_span_block >= 0
                    and last_published_block_seq >= 0
                    and last_span_block < last_published_block_seq
                )
                if not earlier_block and (
                    (not effective_last_slot) or (not span_slots) or (last_owner == effective_last_slot)
                ):
                    return tuple(
                        i
                        for i in sorted(set(last_published_span_indices))
                        if 0 <= i < len(spans)
                        and (
                            not effective_last_slot
                            or not span_slots
                            or (i < len(span_slots) and span_slots[i] == effective_last_slot)
                        )
                        and (
                            last_span_block < 0
                            or not span_block_seqs
                            or i >= len(span_block_seqs)
                            or span_block_seqs[i] == last_span_block
                        )
                    )
        return ()
    if policy.segment_mode == "first":
        effective_first_slot = first_active_slot or first_delivered_slot
        first_span_block = span_block_seqs[0] if span_block_seqs else -1
        if not already_handled:
            first_owner = span_slots[0] if span_slots else ""
            slot_ok = (
                (not effective_first_slot)
                or (not span_slots)
                or (first_owner == effective_first_slot)
            )
            later_block = (
                first_span_block >= 0
                and first_published_block_seq >= 0
                and first_span_block > first_published_block_seq
            )
            if not slot_ok or later_block:
                return ()
            is_voice_only_first_block = bool(
                (
                    first_span_block >= 0
                    and first_published_block_seq >= 0
                    and first_span_block < first_published_block_seq
                )
                or (effective_first_slot and first_delivered_slot != effective_first_slot)
            )
            first_offset = spans[0][0] if isinstance(spans[0], tuple) else 0
            head_before = visible_text[:first_offset] if isinstance(visible_text, str) else ""

            def _collect_first_bubble_spans() -> tuple[int, ...]:
                grouped = [0]
                for idx in range(1, len(spans)):
                    if not (idx in eligible and idx not in used):
                        continue
                    if (
                        effective_first_slot
                        and span_slots
                        and not (idx < len(span_slots) and span_slots[idx] == effective_first_slot)
                    ):
                        break
                    if (
                        first_span_block >= 0
                        and span_block_seqs
                        and idx < len(span_block_seqs)
                        and span_block_seqs[idx] != first_span_block
                    ):
                        break
                    sp_off = spans[idx][0] if isinstance(spans[idx], tuple) else first_offset
                    if (
                        isinstance(visible_text, str)
                        and first_offset <= sp_off
                        and LLM_SEGMENT_MARKER in visible_text[first_offset:sp_off]
                    ):
                        break
                    if (
                        not is_voice_only_first_block
                        and first_bubble_end_offset > 0
                        and delivered_bubble_count >= 2
                        and sp_off >= first_bubble_end_offset
                    ):
                        break
                    grouped.append(idx)
                return tuple(grouped)

            if 0 in eligible and 0 not in used:
                if is_voice_only_first_block:
                    return _collect_first_bubble_spans()
                if LLM_SEGMENT_MARKER in head_before and head_before.split(LLM_SEGMENT_MARKER, 1)[0].strip():
                    return ()
                if (
                    first_bubble_end_offset > 0
                    and delivered_bubble_count >= 2
                    and first_offset >= first_bubble_end_offset
                ):
                    return ()
                return _collect_first_bubble_spans()
            if 0 in floor_clamped and 0 not in suppressed:
                if is_voice_only_first_block:
                    return _collect_first_bubble_spans()
                intervening = (
                    visible_text[first_bubble_end_offset:first_offset]
                    if first_bubble_end_offset > 0 and isinstance(visible_text, str)
                    else ""
                )
                if first_bubble_end_offset <= 0 or not intervening.strip():
                    return _collect_first_bubble_spans()
        return ()
    return ()


def _select_voice_only_fallback_spans(
    spans,
    policy,
    *,
    sent_any_text: bool = False,
    suppressed_indices=None,
    used_indices=None,
    published_final_bubble: bool = False,
    diagnostics=None,
    visible_text: str = "",
):
    """Apply ``segment_mode`` selection when delivering voice-only fallback spans."""
    indices = _select_voice_only_fallback_span_indices(
        spans,
        policy,
        sent_any_text=sent_any_text,
        suppressed_indices=suppressed_indices,
        used_indices=used_indices,
        published_final_bubble=published_final_bubble,
        diagnostics=diagnostics,
        visible_text=visible_text,
    )
    return tuple(spans[idx] for idx in indices)


def _resolve_whole_voice_spans(protocol, core, policy=None):
    """Resolve authoritative whole-reply voice spans from live stream or repaired authoring.

    Prefers live ``protocol.voice_spans()`` when non-empty and language-compatible;
    otherwise falls back to ``core["_voice_authored"]["spans"]`` produced by
    stateless voice authoring repair so whole-reply TTS never drops repaired spans.
    """
    raw_spans = protocol.voice_spans() if hasattr(protocol, "voice_spans") else ()
    protocol_spans = tuple(
        (offset, wrap_authored_speech(spoken, lang=lang, cue=speech_delivery_cue(spoken)))
        for offset, spoken, lang, _singing in raw_spans
    )
    authored = core.get("_voice_authored") if isinstance(core, Mapping) else None
    authored_spans = ()
    if isinstance(authored, Mapping) and not authored.get("_incremental_stream"):
        raw_authored = authored.get("spans")
        if raw_authored:
            authored_spans = tuple(raw_authored)
    if protocol_spans and not _whole_spans_need_language_repair(protocol_spans, policy):
        return protocol_spans, raw_spans
    if authored_spans:
        return authored_spans, raw_spans
    return protocol_spans, raw_spans


def _inbound_user_text_for_bilingual_guard(event, prepared) -> str:
    if isinstance(prepared, Mapping):
        for key in ("input_text", "user_text", "text", "message_text"):
            val = prepared.get(key)
            if isinstance(val, str) and val.strip():
                return val
    raw = getattr(event, "message_str", None)
    if isinstance(raw, str) and raw.strip():
        return raw
    getter = getattr(event, "get_message_str", None)
    if callable(getter):
        try:
            val = getter()
            if isinstance(val, str) and val.strip():
                return val
        except Exception:
            pass
    return ""


def _is_bilingual_voice_guard_active(core, prepared, *, route=None) -> bool:
    """Return True only when bilingual ja/translation voice delivery is active for this turn/slot."""
    if not isinstance(prepared, Mapping):
        return False
    vp = prepared.get("voice_reply_policy")
    if (
        not isinstance(vp, VoiceReplyPolicy)
        or vp.language != "ja"
        or vp.foreign_text_mode != "translation"
    ):
        return False
    if prepared.get("voice_reply_enabled") is False:
        return False
    if isinstance(core, Mapping) and core.get("_voice_reply_suppressed"):
        return False
    gate = prepared.get("voice_multimodal_gate")
    if isinstance(gate, Mapping) and gate.get("allow") is False:
        return False
    if isinstance(route, Mapping) and route.get("voice_gate_allow") is False:
        return False
    channel = str(prepared.get("channel") or "private").strip().lower()
    if channel not in {"private", "group"}:
        channel = "private"
    has_authored = bool(isinstance(core, Mapping) and core.get("_voice_authored"))
    if vp.chance(channel) <= 0 and not has_authored:
        return False
    return True


def _apply_non_streaming_bilingual_guard(
    parts,
    *,
    core,
    prepared,
    event,
    route=None,
    block_seq: int = 0,
) -> tuple[tuple[Any, ...], list[str] | None]:
    """Filter untagged foreign voice lines in non-streaming replies with aligned visible offsets."""
    parts_tuple = tuple(parts or ())
    if not parts_tuple or not _is_bilingual_voice_guard_active(core, prepared, route=route):
        return parts_tuple, None
    vp = prepared["voice_reply_policy"]
    user_txt = _inbound_user_text_for_bilingual_guard(event, prepared)
    from companion_v2.conversation.bilingual_track_guard import (
        contains_japanese_kana,
        separate_untagged_bilingual_segment,
    )
    if contains_japanese_kana(user_txt):
        return parts_tuple, None

    plain_texts = [sent_core_text(p) for p in parts_tuple]
    has_vis = any(
        separate_untagged_bilingual_segment(
            t,
            target_lang=vp.language,
            user_has_target_script=False,
            has_visible_sibling=True,
        )[0].strip()
        for t in plain_texts
        if t.strip()
    )
    cleaned_parts: list[Any] = []
    aligned_raw_sources: list[str] = []
    # Track per-part cleaning transitions: (raw_t, vis_t, rescued_ja_wrapped_or_empty)
    part_transitions: list[tuple[str, str, str]] = []
    visible_chunks: list[str] = []
    visible_len = 0
    modified = False

    for p in parts_tuple:
        p_chain = getattr(p, "chain", None)
        raw_t = sent_core_text(p)
        if not isinstance(p_chain, (list, tuple)) or any(not isinstance(c, Plain) for c in p_chain):
            cleaned_parts.append(p)
            aligned_raw_sources.append(raw_t)
            part_transitions.append((raw_t, raw_t, ""))
            if raw_t:
                visible_chunks.append(raw_t)
                visible_len += len(raw_t)
            continue
        vis_t, rescued_ja = separate_untagged_bilingual_segment(
            raw_t,
            target_lang=vp.language,
            user_has_target_script=False,
            has_visible_sibling=has_vis,
        )
        wrapped_ja = wrap_authored_speech(rescued_ja, lang=vp.language) if rescued_ja else ""
        if rescued_ja:
            modified = True
        if vis_t.strip():
            if vis_t != raw_t:
                modified = True
                derive_fn = getattr(p, "derive", None)
                p = derive_fn([Plain(vis_t)]) if callable(derive_fn) else MessageChain(chain=[Plain(vis_t)])
                setattr(p, MARKED, True)
            cleaned_parts.append(p)
            aligned_raw_sources.append(vis_t)
            visible_chunks.append(vis_t)
            visible_len += len(vis_t)
            part_transitions.append((raw_t, vis_t, wrapped_ja))
        else:
            if raw_t.strip():
                modified = True
            part_transitions.append((raw_t, "", wrapped_ja))

    route_slot = (
        str(route.get("slot") or "")
        if isinstance(route, Mapping) and route.get("valid") and route.get("slot")
        else ""
    )
    is_routed_block = bool(route_slot) or block_seq > 0
    has_rescued = any(wrapped for _, _, wrapped in part_transitions)

    if isinstance(core, dict):
        authored = core.get("_voice_authored")
        if isinstance(authored, dict):
            old_visible = str(authored.get("visible") or "")
            existing_spans = list(authored.get("spans") or ())
            raw_slots = authored.get("span_slots")
            raw_seqs = authored.get("span_block_seqs")
            pending_slots = authored.get("_bilingual_span_slots")
            pending_seqs = authored.get("_bilingual_span_seqs")
            if isinstance(raw_slots, (list, tuple)) and len(raw_slots) == len(existing_spans):
                eff_slots = [str(s or "") for s in raw_slots]
                eff_seqs = (
                    [int(q) for q in raw_seqs]
                    if isinstance(raw_seqs, (list, tuple)) and len(raw_seqs) == len(existing_spans)
                    else [0] * len(existing_spans)
                )
            elif isinstance(pending_slots, list) and len(pending_slots) == len(existing_spans):
                eff_slots = list(pending_slots)
                eff_seqs = (
                    list(pending_seqs)
                    if isinstance(pending_seqs, list) and len(pending_seqs) == len(existing_spans)
                    else [0] * len(existing_spans)
                )
            else:
                eff_slots = [""] * len(existing_spans)
                eff_seqs = [0] * len(existing_spans)

            # Locate each part's actual span in old_visible (preserving any inter-part
            # delimiters such as <<PRIVATE_COMPANION_SPLIT>> and other routed blocks).
            scan_start = int(authored.get("_bilingual_scan_cursor") or 0) if is_routed_block else 0
            scan_pos = max(0, min(scan_start, len(old_visible)))
            matched_ranges: list[tuple[int, int, str, str, str]] = []  # (orig_s, orig_e, raw_t, vis_t, wrapped)
            any_matched = False
            for raw_t, vis_t, wrapped in part_transitions:
                if not raw_t:
                    continue
                found = old_visible.find(raw_t, scan_pos)
                if found >= 0:
                    matched_ranges.append((found, found + len(raw_t), raw_t, vis_t, wrapped))
                    scan_pos = found + len(raw_t)
                    any_matched = True
                else:
                    stripped_raw = raw_t.strip()
                    found_s = old_visible.find(stripped_raw, scan_pos) if stripped_raw else -1
                    if found_s >= 0:
                        matched_ranges.append((found_s, found_s + len(stripped_raw), raw_t, vis_t, wrapped))
                        scan_pos = found_s + len(stripped_raw)
                        any_matched = True

            # Tag any pre-existing un-slotted spans falling inside this routed block so
            # multi-target mixed turns preserve every block's <pc_tts> owner_slot.
            if is_routed_block and route_slot and any_matched and existing_spans:
                blk_lo = matched_ranges[0][0]
                blk_hi = matched_ranges[-1][1]
                for sp_idx, (sp_off, _) in enumerate(existing_spans):
                    if not eff_slots[sp_idx] and blk_lo <= sp_off < blk_hi:
                        eff_slots[sp_idx] = route_slot
                        eff_seqs[sp_idx] = int(block_seq)
                authored["_bilingual_span_slots"] = eff_slots
                authored["_bilingual_span_seqs"] = eff_seqs
                if isinstance(raw_slots, (list, tuple)) or all(eff_slots):
                    authored["span_slots"] = tuple(eff_slots)
                    authored["span_block_seqs"] = tuple(eff_seqs)

            if has_rescued:
                if any_matched:
                    # Splice ONLY the matched ranges in place; preserve surrounding blocks
                    # and delimiters verbatim and remap every existing span offset exactly.
                    pieces: list[str] = []
                    cursor = 0
                    # Record (orig_s, orig_e, new_s, new_e) for exact piecewise offset remapping.
                    remap_segs: list[tuple[int, int, int, int]] = []
                    new_len = 0
                    rescued_with_pos: list[tuple[int, str, str, int]] = []
                    last_vis_start: int | None = None
                    trailing_rescued_indices: list[int] = []
                    for orig_s, orig_e, _raw_t, vis_t, wrapped in matched_ranges:
                        if orig_s > cursor:
                            gap = old_visible[cursor:orig_s]
                            pieces.append(gap)
                            new_len += len(gap)
                        new_s = new_len
                        if vis_t:
                            pieces.append(vis_t)
                            new_len += len(vis_t)
                            last_vis_start = new_s
                            trailing_rescued_indices.clear()
                        new_e = new_len
                        remap_segs.append((orig_s, orig_e, new_s, new_e))
                        if wrapped:
                            rescued_with_pos.append((new_s, wrapped, route_slot, int(block_seq)))
                            if not vis_t:
                                trailing_rescued_indices.append(len(rescued_with_pos) - 1)
                        cursor = orig_e
                    if cursor < len(old_visible):
                        tail_gap = old_visible[cursor:]
                        pieces.append(tail_gap)
                        new_len += len(tail_gap)
                    if trailing_rescued_indices and last_vis_start is not None:
                        # Pure foreign line at the end of a block with no trailing visible
                        # bubble in this block: anchor inside the preceding visible bubble.
                        for r_idx in trailing_rescued_indices:
                            _, w_txt, r_sl, r_sq = rescued_with_pos[r_idx]
                            rescued_with_pos[r_idx] = (last_vis_start, w_txt, r_sl, r_sq)
                    new_visible = "".join(pieces)

                    def _remap_exact(old_off: int) -> int:
                        pos = max(0, int(old_off))
                        delta = 0
                        for o_s, o_e, n_s, n_e in remap_segs:
                            if pos < o_s:
                                return max(0, min(pos + delta, len(new_visible)))
                            if pos < o_e:
                                # Inside a replaced span: pin to start of replacement.
                                return max(0, min(n_s, len(new_visible)))
                            delta = n_e - o_e
                        return max(0, min(pos + delta, len(new_visible)))

                    combined_rows: list[tuple[int, int, int, str, str, int]] = []
                    for idx, (sp_off, sp_txt) in enumerate(existing_spans):
                        combined_rows.append((_remap_exact(sp_off), 0, idx, sp_txt, eff_slots[idx], eff_seqs[idx]))
                    for idx, (r_off, r_txt, r_sl, r_sq) in enumerate(rescued_with_pos):
                        combined_rows.append((r_off, 1, idx, r_txt, r_sl, r_sq))
                    combined_rows.sort(key=lambda item: (item[0], item[1], item[2]))
                    authored["visible"] = new_visible
                    authored["spans"] = tuple((row[0], row[3]) for row in combined_rows)
                    merged_slots = [row[4] for row in combined_rows]
                    merged_seqs = [row[5] for row in combined_rows]
                    authored["_bilingual_span_slots"] = merged_slots
                    authored["_bilingual_span_seqs"] = merged_seqs
                    if is_routed_block:
                        authored["_bilingual_scan_cursor"] = remap_segs[-1][3]
                    if (
                        (isinstance(raw_slots, (list, tuple)) and len(raw_slots) > 0)
                        or (any(merged_slots) and all(merged_slots))
                    ):
                        authored["span_slots"] = tuple(merged_slots)
                        authored["span_block_seqs"] = tuple(merged_seqs)
                else:
                    # Existing authored state did not include this block's text yet
                    # (e.g. sequential per-block synthesis): append without overwriting.
                    base_offset = len(old_visible)
                    block_vis = "".join(visible_chunks)
                    new_entries: list[tuple[int, str, str, int]] = []
                    rel_off = 0
                    last_rel_vis: int | None = None
                    trail_idxs: list[int] = []
                    for _raw_t, vis_t, wrapped in part_transitions:
                        if wrapped:
                            new_entries.append((base_offset + rel_off, wrapped, route_slot, int(block_seq)))
                            if not vis_t:
                                trail_idxs.append(len(new_entries) - 1)
                        if vis_t:
                            last_rel_vis = base_offset + rel_off
                            rel_off += len(vis_t)
                            trail_idxs.clear()
                    if trail_idxs and last_rel_vis is not None:
                        for r_idx in trail_idxs:
                            _, w_txt, r_sl, r_sq = new_entries[r_idx]
                            new_entries[r_idx] = (last_rel_vis, w_txt, r_sl, r_sq)
                    authored["visible"] = old_visible + block_vis
                    authored["spans"] = (
                        *existing_spans,
                        *((row[0], row[1]) for row in new_entries),
                    )
                    merged_slots = [*eff_slots, *(row[2] for row in new_entries)]
                    merged_seqs = [*eff_seqs, *(row[3] for row in new_entries)]
                    authored["_bilingual_span_slots"] = merged_slots
                    authored["_bilingual_span_seqs"] = merged_seqs
                    if is_routed_block:
                        authored["_bilingual_scan_cursor"] = len(authored["visible"])
                    if (
                        (isinstance(raw_slots, (list, tuple)) and len(raw_slots) > 0)
                        or (any(merged_slots) and all(merged_slots))
                    ):
                        authored["span_slots"] = tuple(merged_slots)
                        authored["span_block_seqs"] = tuple(merged_seqs)
            elif is_routed_block and any_matched:
                authored["_bilingual_scan_cursor"] = scan_pos
        elif has_rescued:
            full_visible = "".join(visible_chunks)
            fresh_entries: list[tuple[int, str]] = []
            rel_off = 0
            last_rel_vis: int | None = None
            trail_idxs: list[int] = []
            for _raw_t, vis_t, wrapped in part_transitions:
                if wrapped:
                    fresh_entries.append((rel_off, wrapped))
                    if not vis_t:
                        trail_idxs.append(len(fresh_entries) - 1)
                if vis_t:
                    last_rel_vis = rel_off
                    rel_off += len(vis_t)
                    trail_idxs.clear()
            if trail_idxs and last_rel_vis is not None:
                for r_idx in trail_idxs:
                    fresh_entries[r_idx] = (last_rel_vis, fresh_entries[r_idx][1])
            authored_payload: dict[str, Any] = {
                "visible": full_visible,
                "spans": tuple(fresh_entries),
                "cursor": 0,
                "used": set(),
                "singing": False,
            }
            if is_routed_block:
                authored_payload["_bilingual_scan_cursor"] = len(full_visible)
            if route_slot:
                authored_payload["span_slots"] = tuple(route_slot for _ in fresh_entries)
                authored_payload["span_block_seqs"] = tuple(int(block_seq) for _ in fresh_entries)
                authored_payload["_bilingual_span_slots"] = list(authored_payload["span_slots"])
                authored_payload["_bilingual_span_seqs"] = list(authored_payload["span_block_seqs"])
            core["_voice_authored"] = authored_payload

    if not modified:
        return parts_tuple, None
    return tuple(cleaned_parts), aligned_raw_sources


def _separate_bilingual_visible_parts(
    parts,
    *,
    voice_policy,
    user_text: str,
    sent_any_text: bool = False,
    protocol=None,
    active_route=None,
    block_seq: int = 0,
    core=None,
) -> tuple[list[str], list[str]]:
    """Separate untagged foreign voice text from visible Chinese bubbles in translation mode."""
    if (
        not parts
        or not isinstance(voice_policy, VoiceReplyPolicy)
        or voice_policy.language != "ja"
        or voice_policy.foreign_text_mode != "translation"
    ):
        return list(parts), []
    from companion_v2.conversation.bilingual_track_guard import (
        contains_japanese_kana,
        separate_untagged_bilingual_segment,
    )

    user_has_kana = contains_japanese_kana(user_text)
    if user_has_kana:
        return list(parts), []

    # Check whether another bubble in this turn already provides visible non-Japanese prose.
    has_other_visible = bool(sent_any_text)
    if not has_other_visible:
        for item in parts:
            if not isinstance(item, str) or not item.strip():
                continue
            vis_probe, _ = separate_untagged_bilingual_segment(
                item,
                target_lang=voice_policy.language,
                user_has_target_script=False,
                has_visible_sibling=True,
            )
            if vis_probe.strip():
                has_other_visible = True
                break

    filtered: list[str] = []
    rescued: list[str] = []
    for body in parts:
        if not isinstance(body, str) or not body.strip():
            continue
        visible_body, rescued_voice = separate_untagged_bilingual_segment(
            body,
            target_lang=voice_policy.language,
            user_has_target_script=False,
            has_visible_sibling=has_other_visible,
        )
        if rescued_voice:
            rescued.append(rescued_voice)
            appender = getattr(protocol, "append_rescued_voice_span", None)
            if callable(appender):
                appender(
                    rescued_voice,
                    lang=voice_policy.language,
                    reply_target=active_route if isinstance(active_route, Mapping) else None,
                    block_seq=block_seq,
                )
            elif isinstance(core, dict):
                authored = core.get("_voice_authored")
                spoken_wrapped = wrap_authored_speech(rescued_voice, lang=voice_policy.language)
                if isinstance(authored, dict):
                    existing_spans = tuple(authored.get("spans") or ())
                    authored["spans"] = (*existing_spans, (len(str(authored.get("visible") or "")), spoken_wrapped))
                else:
                    core["_voice_authored"] = {
                        "visible": visible_body,
                        "spans": ((0, spoken_wrapped),),
                        "cursor": 0,
                        "used": set(),
                        "singing": False,
                    }
        if visible_body.strip():
            filtered.append(visible_body)
    return filtered, rescued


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
        steering_handle = get_steering_handle(event)
        if core_stream_requires_buffering(event) or state is None:
            buffered = None
            try:
                async for chunk in iter_stream_with_steering(generator, steering_handle):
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
            except SteeringInterruptedError:
                if state is not None:
                    state["stopped"] = True
                if isinstance(core, dict):
                    core["_steering_interrupted"] = True
                    if core.get("_steering_propagate_interrupt"):
                        raise
                return None
            if buffered is None or not buffered.chain:
                return None
            squash = getattr(buffered, "squash_plain", None)
            if callable(squash):
                squash()
            capture_core_reaction_intent(event, buffered)
            from .core_reply_followup_guard import GROUP_MULTITARGET_EXTRA
            buffered_bundle = (
                event.get_extra(GROUP_MULTITARGET_EXTRA)
                if callable(getattr(event, "get_extra", None))
                else None
            )
            buffered = strip_internal_expression_message(
                buffered,
                preserve_reply_target=bool(
                    state is not None and isinstance(buffered_bundle, Mapping) and buffered_bundle.get("slots")
                ),
            )
            if buffered is None:
                return None
            # Run post-generation freshness gate BEFORE TTS extraction & bubble sending
            # so stale drafts emit 0 text AND 0 voice (zero wasted TTS calls!).
            buffered_draft_text = sent_core_text(buffered)
            if not await run_post_gen_freshness_gate_for_event(
                event, buffered_draft_text, core=core, prepared=prepared, state=state
            ):
                if state is not None:
                    state["stopped"] = True
                return None
            buffered = capture_core_voice_message(event, buffered)
            voice_policy = prepared.get("voice_reply_policy")
            if not isinstance(voice_policy, VoiceReplyPolicy):
                buffered = _strip_stray_voice_markup_chain(buffered)
            if buffered is None or not has_reply_body(getattr(buffered, "chain", ())):
                return None
            if not claim_steering_first_bubble(event):
                if state is not None:
                    state["stopped"] = True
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
        async_whole_voice = bool(has_active_voice and voice_policy.segment_mode == "whole")
        singsing = bool(prepared.get("voice_singsing_enabled"))
        text_stream = TextSegmentStream(policy)
        text_sequence = 0
        sent_any_text = False
        sent_visible_slots: set[tuple[str, int]] = set()
        published_final_bubble = False
        pending_held_foreign: list[tuple[str, dict | None, int]] = []

        def _bilingual_slot_key(route_obj: Any, block_seq_val: int) -> tuple[str, int]:
            if isinstance(route_obj, Mapping) and route_obj.get("valid") and route_obj.get("slot"):
                return (str(route_obj.get("slot")), int(block_seq_val))
            return ("", 0)
        from .core_reply_followup_guard import GROUP_MULTITARGET_EXTRA
        from .core_reply_outbound import resolve_multitarget_route
        multitarget_bundle = (
            event.get_extra(GROUP_MULTITARGET_EXTRA)
            if callable(getattr(event, "get_extra", None))
            else None
        )
        active_route = resolve_multitarget_route(multitarget_bundle, None)
        slot_first_sent: set[str] = set()
        slot_deliveries: dict[str, dict[str, Any]] = {}
        slot_delivery_order: list[str] = []
        slot_encounter_order: list[str] = []
        slot_visible_ranges: list[tuple[str, int, int]] = []
        recalled_visible_ranges: list[tuple[int, int]] = []
        tracked_visible_cursor = 0
        published_visible_cursor = 0
        first_bubble_end_offset = 0
        last_bubble_start_offset = -1
        last_bubble_end_offset = 0
        last_published_slot = ""
        current_target_block_seq = 0
        first_published_block_seq = -1
        last_published_block_seq = -1
        first_published_slot_block: tuple[int, str] | None = None
        last_published_slot_block: tuple[int, str] | None = None
        recalled_any_slot = False

        def _on_control_block(canonical, _attrs, _body, raw):
            if canonical == "pc_reaction_expression":
                capture_core_reaction_intent(
                    event,
                    raw,
                    target_slot=getattr(protocol, "active_reply_target", None),
                )
            elif canonical == "pc_instr":
                remember_core_voice_instructions(event, raw)

        if has_active_voice and (voice_policy.uses_model_tags or voice_policy.direction_mode != "off"):
            protocol = _StreamingVoiceProtocolFilter(
                voice_policy,
                singsing=singsing,
                on_block=_on_control_block,
            )
        else:
            protocol = InternalExpressionProtocolFilter(on_block=_on_control_block)

        def _resolve_span_slot_info(target_attrs):
            if not (isinstance(multitarget_bundle, Mapping) and multitarget_bundle.get("slots")):
                return "", False
            if target_attrs is None:
                return "", False
            route = resolve_multitarget_route(multitarget_bundle, target_attrs)
            if not isinstance(route, Mapping):
                return "", False
            if route.get("recalled"):
                return str(route.get("slot") or ""), True
            if route.get("valid"):
                return str(route.get("slot") or ""), False
            return "", False

        def _sync_incremental_voice():
            if not has_active_voice or async_whole_voice:
                return
            spans = protocol.voice_spans()
            if not spans:
                return
            raw_targets = protocol.voice_span_targets() if hasattr(protocol, "voice_span_targets") else ()
            span_slots = []
            recalled_span_indices: set[int] = set()
            for idx in range(len(spans)):
                target_attrs = raw_targets[idx] if idx < len(raw_targets) else None
                slot_id, is_recalled = _resolve_span_slot_info(target_attrs)
                span_slots.append(slot_id)
                if is_recalled:
                    recalled_span_indices.add(idx)
            authored_spans = tuple(
                (offset, wrap_authored_speech(spoken, lang=lang, cue=speech_delivery_cue(spoken)))
                for offset, spoken, lang, _singing in spans
            )
            span_block_seqs = (
                protocol.voice_span_block_seqs()
                if hasattr(protocol, "voice_span_block_seqs")
                else ()
            )
            suppressed_span_indices = frozenset(
                getattr(protocol, "suppressed_voice_span_indices", ())
            )
            block_end_offsets = (
                protocol.block_end_offsets()
                if hasattr(protocol, "block_end_offsets")
                else {}
            )
            existing = core.get("_voice_authored")
            if isinstance(existing, dict) and existing.get("_incremental_stream"):
                existing["visible"] = protocol.visible_text
                existing["spans"] = authored_spans
                existing["span_slots"] = tuple(span_slots)
                existing["span_block_seqs"] = tuple(span_block_seqs)
                existing["suppressed_indices"] = suppressed_span_indices
                existing["block_end_offsets"] = block_end_offsets
                existing["recalled_indices"] = frozenset(recalled_span_indices)
                existing["recalled_visible_ranges"] = tuple(recalled_visible_ranges)
                if published_visible_cursor > existing.get("cursor", 0):
                    existing["cursor"] = published_visible_cursor
                existing["singing"] = protocol.voice_singing
            else:
                core["_voice_authored"] = {
                    "_incremental_stream": True,
                    "visible": protocol.visible_text,
                    "spans": authored_spans,
                    "span_slots": tuple(span_slots),
                    "span_block_seqs": tuple(span_block_seqs),
                    "suppressed_indices": suppressed_span_indices,
                    "block_end_offsets": block_end_offsets,
                    "recalled_indices": frozenset(recalled_span_indices),
                    "recalled_visible_ranges": tuple(recalled_visible_ranges),
                    "cursor": published_visible_cursor,
                    "used": set(),
                    "singing": protocol.voice_singing,
                }

        core["_async_post_text_delivery"] = True
        if async_whole_voice:
            core["_voice_async_whole_deferred"] = True

        async def publish(parts, *, final=False, _fallback_foreign=False):
            nonlocal text_sequence, sent_any_text, published_final_bubble, published_visible_cursor
            nonlocal first_bubble_end_offset, last_bubble_start_offset, last_bubble_end_offset, last_published_slot
            nonlocal first_published_block_seq, last_published_block_seq
            nonlocal first_published_slot_block, last_published_slot_block
            nonlocal active_route, current_target_block_seq
            if not parts:
                return
            from .core_reply_idempotency import evaluate_completed_turn_suppression
            if isinstance(active_route, Mapping) and active_route.get("recalled"):
                return
            if has_active_voice and _is_bilingual_voice_guard_active(core, prepared, route=active_route):
                user_txt_guard = _inbound_user_text_for_bilingual_guard(event, prepared)
                from companion_v2.conversation.bilingual_track_guard import (
                    contains_japanese_kana,
                    separate_untagged_bilingual_segment,
                )
                cur_slot_key = _bilingual_slot_key(active_route, current_target_block_seq)
                if not contains_japanese_kana(user_txt_guard):
                    has_vis_now = (cur_slot_key in sent_visible_slots) or any(
                        separate_untagged_bilingual_segment(
                            item,
                            target_lang=voice_policy.language,
                            user_has_target_script=False,
                            has_visible_sibling=True,
                        )[0].strip()
                        for item in parts
                        if isinstance(item, str) and item.strip()
                    )
                    if not has_vis_now and not final:
                        held_now: list[str] = []
                        pass_now: list[str] = []
                        for item in parts:
                            if not isinstance(item, str) or not item.strip():
                                continue
                            v_probe, r_probe = separate_untagged_bilingual_segment(
                                item,
                                target_lang=voice_policy.language,
                                user_has_target_script=False,
                                has_visible_sibling=True,
                            )
                            if not v_probe.strip() and r_probe:
                                pending_held_foreign.append(
                                    (
                                        item,
                                        active_route if isinstance(active_route, Mapping) else None,
                                        current_target_block_seq,
                                    )
                                )
                                held_now.append(r_probe)
                            else:
                                pass_now.append(item)
                        if held_now:
                            parts = pass_now
                            if not parts:
                                return
                    elif has_vis_now and pending_held_foreign:
                        # Visible sibling arrived for this slot: rescue ONLY this slot's
                        # held pure-Japanese lead bubbles to voice track so other multi-target
                        # slots without visible Chinese siblings are never silenced.
                        appender = getattr(protocol, "append_rescued_voice_span", None)
                        remaining_held: list[tuple[str, dict | None, int]] = []
                        for held_text, held_route, held_seq in pending_held_foreign:
                            if _bilingual_slot_key(held_route, held_seq) != cur_slot_key:
                                remaining_held.append((held_text, held_route, held_seq))
                                continue
                            _, held_voice = separate_untagged_bilingual_segment(
                                held_text,
                                target_lang=voice_policy.language,
                                user_has_target_script=False,
                                has_visible_sibling=True,
                            )
                            if held_voice and callable(appender):
                                appender(
                                    held_voice,
                                    lang=voice_policy.language,
                                    reply_target=held_route,
                                    block_seq=held_seq,
                                )
                        pending_held_foreign[:] = remaining_held
                    elif final and not has_vis_now and pending_held_foreign:
                        # Drain held lead bubbles for the same slot (and any unrelated
                        # unfulfilled slots) under their original (held_route, held_seq)
                        # before publishing the current route's parts.
                        cur_route_snap = active_route if isinstance(active_route, Mapping) else None
                        cur_seq_snap = current_target_block_seq
                        same_route = all(
                            held_route == cur_route_snap and held_seq == cur_seq_snap
                            for _, held_route, held_seq in pending_held_foreign
                        )
                        if same_route:
                            parts = [item[0] for item in pending_held_foreign] + list(parts)
                            pending_held_foreign.clear()
                            _fallback_foreign = True
                        else:
                            grouped_held: list[tuple[Any, int, list[str]]] = []
                            for held_text, held_route, held_seq in [
                                *pending_held_foreign,
                                *((p, cur_route_snap, cur_seq_snap) for p in parts),
                            ]:
                                if grouped_held and grouped_held[-1][0] == held_route and grouped_held[-1][1] == held_seq:
                                    grouped_held[-1][2].append(held_text)
                                else:
                                    grouped_held.append((held_route, held_seq, [held_text]))
                            pending_held_foreign.clear()
                            prev_route, prev_seq = active_route, current_target_block_seq
                            try:
                                for h_route, h_seq, h_texts in grouped_held:
                                    active_route = h_route
                                    current_target_block_seq = h_seq
                                    await publish(h_texts, final=True, _fallback_foreign=True)
                            finally:
                                active_route, current_target_block_seq = prev_route, prev_seq
                            return
                parts, rescued_voice = _separate_bilingual_visible_parts(
                    parts,
                    voice_policy=voice_policy,
                    user_text=user_txt_guard,
                    sent_any_text=(False if _fallback_foreign else (cur_slot_key in sent_visible_slots)),
                    protocol=protocol,
                    active_route=active_route,
                    block_seq=current_target_block_seq,
                    core=core,
                )
                if rescued_voice:
                    logger.info(
                        "[CompanionV2] 双语语音译文轨分离：拦截未包标签日文并转入语音轨 segments=%d",
                        len(rescued_voice),
                    )
                if not parts:
                    _sync_incremental_voice()
                    return
            _sync_incremental_voice()
            total_parts = len(parts)
            with managed_core_delivery(event):
                for idx, body in enumerate(parts):
                    if state["stopped"] or core.get("silent_suppressed") or private_reply_interrupted(core) or is_steering_aborted(event):
                        state["stopped"] = True
                        break
                    chain = MessageChain(chain=[Plain(body)])
                    suppress_turn, reaction_only, _reason = evaluate_completed_turn_suppression(event, chain)
                    if suppress_turn:
                        if reaction_only:
                            deliver_reaction = core.get("_deliver_deferred_reaction")
                            if callable(deliver_reaction):
                                await deliver_reaction()
                        state["stopped"] = True
                        break
                    setattr(chain, MARKED, True)
                    is_last_bubble = final and idx == total_parts - 1
                    core["voice_segment_index"] = text_sequence
                    core["voice_segment_count"] = (text_sequence + 1) if is_last_bubble else (text_sequence + 2)
                    core["outbound_first_text_segment"] = 0
                    core["_voice_active_block_seq"] = current_target_block_seq
                    if isinstance(active_route, Mapping):
                        slot_id = str(active_route.get("slot") or "")
                        is_first_for_slot = bool(
                            active_route.get("valid") and slot_id and slot_id not in slot_first_sent
                        )
                        core["_multitarget_active_route"] = {
                            **active_route,
                            "first_for_slot": is_first_for_slot,
                        }
                    else:
                        core.pop("_multitarget_active_route", None)
                    sent_before = state["sent"]
                    authored_before = core.get("_voice_authored")
                    if isinstance(authored_before, dict):
                        authored_before["last_matched_indices"] = ()
                        authored_before["last_matched_spans"] = ()
                    try:
                        await _send_part(event, state, chain)
                    finally:
                        core.pop("voice_segment_index", None)
                        core.pop("voice_segment_count", None)
                        core.pop("outbound_first_text_segment", None)
                        core.pop("_voice_active_block_seq", None)
                        core.pop("_multitarget_active_route", None)
                    if state["sent"] > sent_before:
                        text_sequence += 1
                        sent_any_text = True
                        if not _fallback_foreign and body.strip():
                            sent_visible_slots.add(_bilingual_slot_key(active_route, current_target_block_seq))
                        if first_published_block_seq < 0:
                            first_published_block_seq = current_target_block_seq
                        last_published_block_seq = current_target_block_seq
                        if is_last_bubble:
                            published_final_bubble = True
                        if body.strip():
                            from .core_reply_voice import _find_authored_span_skipping_ranges
                            stripped_body = body.strip()
                            _vis_full = protocol.visible_text
                            _p_start, _p_end = _find_authored_span_skipping_ranges(
                                _vis_full,
                                stripped_body,
                                published_visible_cursor,
                                recalled_visible_ranges,
                            )
                            _allowed_edge_seps = set()
                            if getattr(policy, "strip_trailing_bubble_comma", True):
                                _allowed_edge_seps.update(TRAILING_BUBBLE_COMMA_CHARS)
                            if getattr(policy, "strip_trailing_bubble_period", False):
                                _allowed_edge_seps.add(TRAILING_BUBBLE_PERIOD_CHAR)
                            if (
                                _p_start >= 0
                                and _allowed_edge_seps
                                and _p_end < len(_vis_full)
                                and _vis_full[_p_end] in _allowed_edge_seps
                                and stripped_body[-1] not in _allowed_edge_seps
                            ):
                                _after_comma = _vis_full[_p_end + 1:].lstrip(" \t\r\n")
                                _cur_block_end = (
                                    protocol.block_end_offsets().get(current_target_block_seq)
                                    if hasattr(protocol, "block_end_offsets")
                                    else None
                                )
                                if (
                                    not _after_comma
                                    or _after_comma.startswith(LLM_SEGMENT_MARKER)
                                    or (
                                        not policy.llm_controlled
                                        and (
                                            _vis_full[_p_end] in {";", "；"}
                                            or (
                                                getattr(policy, "strip_trailing_bubble_period", False)
                                                and _vis_full[_p_end] == TRAILING_BUBBLE_PERIOD_CHAR
                                            )
                                        )
                                    )
                                    or (
                                        isinstance(_cur_block_end, int)
                                        and _p_end + 1 <= _cur_block_end
                                        and not _vis_full[_p_end + 1:_cur_block_end].strip()
                                    )
                                ):
                                    _p_end += 1
                            if _p_start >= 0:
                                last_bubble_start_offset = _p_start
                                last_bubble_end_offset = _p_end
                                if text_sequence == 1:
                                    first_bubble_end_offset = _p_end
                            if _p_end > published_visible_cursor:
                                published_visible_cursor = _p_end
                                advance_floor = getattr(protocol, "advance_published_floor", None)
                                if callable(advance_floor):
                                    advance_floor(published_visible_cursor)
                        if isinstance(active_route, Mapping) and active_route.get("valid") and active_route.get("slot"):
                            sid = str(active_route["slot"])
                            slot_first_sent.add(sid)
                            last_published_slot = sid
                            if first_published_slot_block is None:
                                first_published_slot_block = (current_target_block_seq, sid)
                            last_published_slot_block = (current_target_block_seq, sid)
                            if sid not in slot_encounter_order:
                                slot_encounter_order.append(sid)
                            entry = slot_deliveries.get(sid)
                            if entry is None:
                                entry = {
                                    "slot": sid,
                                    "sender_id": str(active_route.get("sender_id") or ""),
                                    "quote_msg_id": str(active_route.get("quote_msg_id") or ""),
                                    "chunks": [],
                                }
                                slot_deliveries[sid] = entry
                                slot_delivery_order.append(sid)
                            if body.strip():
                                entry["chunks"].append(body.strip())

        async def consume_routed(routed_events):
            nonlocal text_stream, active_route, tracked_visible_cursor, recalled_any_slot
            nonlocal current_target_block_seq
            for ev_kind, payload in routed_events:
                if state["stopped"] or core.get("silent_suppressed") or private_reply_interrupted(core):
                    state["stopped"] = True
                    break
                if ev_kind == "target_open":
                    flushed = text_stream.finish()
                    if flushed:
                        await publish(flushed, final=False)
                    current_target_block_seq += 1
                    text_stream = TextSegmentStream(policy)
                    active_route = resolve_multitarget_route(multitarget_bundle, payload)
                    if isinstance(active_route, Mapping) and active_route.get("recalled"):
                        recalled_any_slot = True
                    elif isinstance(active_route, Mapping) and active_route.get("valid") and active_route.get("slot"):
                        enc_sid = str(active_route["slot"])
                        if enc_sid and enc_sid not in slot_encounter_order:
                            slot_encounter_order.append(enc_sid)
                elif ev_kind == "target_close":
                    flushed = text_stream.finish()
                    if flushed:
                        await publish(flushed, final=False)
                    current_target_block_seq += 1
                    text_stream = TextSegmentStream(policy)
                    active_route = resolve_multitarget_route(multitarget_bundle, None)
                elif ev_kind == "text" and payload:
                    start_off = tracked_visible_cursor
                    tracked_visible_cursor += len(payload)
                    if isinstance(active_route, Mapping) and active_route.get("recalled"):
                        recalled_any_slot = True
                        recalled_visible_ranges.append((start_off, tracked_visible_cursor))
                        continue
                    if isinstance(active_route, Mapping) and active_route.get("valid") and active_route.get("slot"):
                        slot_visible_ranges.append((str(active_route["slot"]), start_off, tracked_visible_cursor))
                    await publish(text_stream.feed(payload), final=False)

        try:
            async for chunk in iter_stream_with_steering(generator, steering_handle):
                if state["stopped"] or core.get("silent_suppressed") or private_reply_interrupted(core) or is_steering_aborted(event):
                    state["stopped"] = True
                    break
                if getattr(chunk, "type", None) in {"tool_call", "tool_result", "agent_stats", "reasoning", "break"}:
                    continue
                components = [Plain(chunk)] if isinstance(chunk, str) else getattr(chunk, "chain", ())
                for component in components:
                    if isinstance(component, Plain):
                        routed = protocol.feed_routed(component.text)
                        if routed:
                            await consume_routed(routed)
                    else:
                        routed_tail = protocol.flush_segment_routed()
                        if routed_tail:
                            await consume_routed(routed_tail)
                        await publish(text_stream.finish(), final=False)
                        text_stream = TextSegmentStream(policy)
                        with managed_core_delivery(event):
                            await _send_part(event, state, MessageChain(chain=[component]))
            if not (state["stopped"] or core.get("silent_suppressed") or private_reply_interrupted(core) or is_steering_aborted(event)):
                routed_tail = protocol.finish_routed()
                if routed_tail:
                    await consume_routed(routed_tail)
                final_parts = text_stream.finish()
                if final_parts:
                    await publish(final_parts, final=True)
                if pending_held_foreign:
                    rescuable_held = [
                        item for item in pending_held_foreign
                        if _bilingual_slot_key(item[1], item[2]) in sent_visible_slots
                    ]
                    fallback_held = [
                        item for item in pending_held_foreign
                        if _bilingual_slot_key(item[1], item[2]) not in sent_visible_slots
                    ]
                    pending_held_foreign.clear()
                    if rescuable_held:
                        from companion_v2.conversation.bilingual_track_guard import (
                            separate_untagged_bilingual_segment,
                        )
                        appender = getattr(protocol, "append_rescued_voice_span", None)
                        for held_text, held_route, held_seq in rescuable_held:
                            _, held_voice = separate_untagged_bilingual_segment(
                                held_text,
                                target_lang=voice_policy.language if isinstance(voice_policy, VoiceReplyPolicy) else "ja",
                                user_has_target_script=False,
                                has_visible_sibling=True,
                            )
                            if held_voice and callable(appender):
                                appender(
                                    held_voice,
                                    lang=voice_policy.language if isinstance(voice_policy, VoiceReplyPolicy) else "ja",
                                    reply_target=held_route,
                                    block_seq=held_seq,
                                )
                        _sync_incremental_voice()
                    if fallback_held:
                        # Restore each held group's original (held_route, held_seq) so
                        # multi-target group slots retain quote/target routing on fallback.
                        grouped_held: list[tuple[Any, int, list[str]]] = []
                        for held_text, held_route, held_seq in fallback_held:
                            if grouped_held and grouped_held[-1][0] == held_route and grouped_held[-1][1] == held_seq:
                                grouped_held[-1][2].append(held_text)
                            else:
                                grouped_held.append((held_route, held_seq, [held_text]))
                        prev_route, prev_seq = active_route, current_target_block_seq
                        try:
                            for g_idx, (h_route, h_seq, h_texts) in enumerate(grouped_held):
                                active_route = h_route
                                current_target_block_seq = h_seq
                                await publish(
                                    h_texts,
                                    final=(g_idx == len(grouped_held) - 1),
                                    _fallback_foreign=True,
                                )
                        finally:
                            active_route, current_target_block_seq = prev_route, prev_seq

                voice_spec = None
                deferred_repair = core.pop("_voice_deferred_repair", None)
                resolved_spans, raw_spans = _resolve_whole_voice_spans(protocol, core, voice_policy)
                raw_targets = protocol.voice_span_targets() if hasattr(protocol, "voice_span_targets") else ()
                raw_block_seqs = (
                    protocol.voice_span_block_seqs()
                    if hasattr(protocol, "voice_span_block_seqs")
                    else ()
                )
                authored_state = core.get("_voice_authored") if isinstance(core, Mapping) else None
                used_indices = authored_state.get("used", ()) if isinstance(authored_state, Mapping) else ()
                last_published_indices = (
                    authored_state.get("last_matched_indices", ())
                    if isinstance(authored_state, Mapping)
                    else ()
                )
                last_matched_spans = (
                    authored_state.get("last_matched_spans", ())
                    if isinstance(authored_state, Mapping)
                    else ()
                )
                suppressed_indices = getattr(protocol, "suppressed_voice_span_indices", ())
                floor_clamped_indices = getattr(protocol, "floor_clamped_voice_span_indices", ())
                protocol_aligned = bool(raw_spans and len(resolved_spans) == len(raw_spans))
                recalled_span_indices: set[int] = set()
                raw_span_slots: list[str] = []
                live_last_matched_map: dict[int, tuple[int, Any]] = {}
                if protocol_aligned:
                    for idx in range(len(raw_spans)):
                        target_attrs = raw_targets[idx] if idx < len(raw_targets) else None
                        slot_id, is_recalled = _resolve_span_slot_info(target_attrs)
                        raw_span_slots.append(slot_id)
                        if is_recalled:
                            recalled_span_indices.add(idx)
                    live_pairs = [
                        (idx, resolved_spans[idx])
                        for idx in range(len(resolved_spans))
                        if idx not in recalled_span_indices
                    ]
                    orig_to_live = {orig: live for live, (orig, _sp) in enumerate(live_pairs)}
                    live_resolved_spans = tuple(sp for _orig, sp in live_pairs)
                    live_suppressed = {orig_to_live[i] for i in suppressed_indices if i in orig_to_live}
                    live_floor_clamped = {orig_to_live[i] for i in floor_clamped_indices if i in orig_to_live}
                    live_used = {orig_to_live[i] for i in used_indices if i in orig_to_live}
                    live_last_published = {orig_to_live[i] for i in last_published_indices if i in orig_to_live}
                    for item in last_matched_spans:
                        if isinstance(item, tuple) and len(item) >= 3 and item[0] in orig_to_live:
                            live_last_matched_map[orig_to_live[item[0]]] = (item[1], item[2])
                    live_span_slots = tuple(raw_span_slots[orig] for orig, _sp in live_pairs)
                    live_span_block_seqs = (
                        tuple(raw_block_seqs[orig] for orig, _sp in live_pairs)
                        if len(raw_block_seqs) == len(raw_spans)
                        else ()
                    )
                    live_raw_spans = tuple(raw_spans[orig] for orig, _sp in live_pairs)
                else:
                    live_resolved_spans = resolved_spans
                    live_suppressed = set(suppressed_indices)
                    live_floor_clamped = set(floor_clamped_indices)
                    live_used = set(used_indices)
                    live_last_published = set(last_published_indices)
                    for item in last_matched_spans:
                        if isinstance(item, tuple) and len(item) >= 3:
                            live_last_matched_map[item[0]] = (item[1], item[2])
                    live_span_slots = ()
                    live_span_block_seqs = ()
                    live_raw_spans = raw_spans

                active_slot_ids = set(slot_delivery_order) | {
                    sid for sid in live_span_slots if sid
                }
                active_slot_order = [
                    sid for sid in slot_encounter_order if sid in active_slot_ids
                ]
                for sid in slot_delivery_order:
                    if sid not in active_slot_order:
                        active_slot_order.append(sid)
                for sid in live_span_slots:
                    if sid and sid not in active_slot_order:
                        active_slot_order.append(sid)
                first_active_slot = active_slot_order[0] if active_slot_order else ""
                last_active_slot = active_slot_order[-1] if active_slot_order else ""
                # Compute chronological first/last active slots from monotonic block sequences
                # stamped on delivered non-recalled bubbles and non-recalled live voice spans,
                # so revisited slots (e.g. S1 -> S2 -> S1) resolve to the true final/first block.
                first_block_candidates: list[tuple[int, int, str]] = []
                last_block_candidates: list[tuple[int, int, str]] = []
                if first_published_slot_block is not None:
                    first_block_candidates.append(
                        (first_published_slot_block[0], 0, first_published_slot_block[1])
                    )
                if last_published_slot_block is not None:
                    last_block_candidates.append(
                        (last_published_slot_block[0], 1, last_published_slot_block[1])
                    )
                if live_span_block_seqs and live_span_slots:
                    for sp_idx, sp_sid in enumerate(live_span_slots):
                        if sp_sid and sp_idx < len(live_span_block_seqs):
                            b_seq = live_span_block_seqs[sp_idx]
                            first_block_candidates.append((b_seq, 1, sp_sid))
                            last_block_candidates.append((b_seq, 0, sp_sid))
                if first_block_candidates:
                    first_active_slot = min(first_block_candidates)[2]
                if last_block_candidates:
                    last_active_slot = max(last_block_candidates)[2]

                authored_cursor_pos = max(
                    published_visible_cursor,
                    int(authored_state.get("cursor", 0) or 0) if isinstance(authored_state, Mapping) else 0,
                )
                selected_fallback_indices = (
                    _select_voice_only_fallback_span_indices(
                        live_resolved_spans,
                        voice_policy,
                        sent_any_text=sent_any_text,
                        suppressed_indices=live_suppressed,
                        used_indices=live_used,
                        published_final_bubble=published_final_bubble,
                        diagnostics=core.get("_voice_reply_diagnostics") if isinstance(core, Mapping) else None,
                        visible_text=protocol.visible_text or "",
                        floor_clamped_indices=live_floor_clamped,
                        authored_cursor=authored_cursor_pos,
                        first_delivered_slot=slot_delivery_order[0] if slot_delivery_order else "",
                        last_delivered_slot=last_published_slot or (slot_delivery_order[-1] if slot_delivery_order else ""),
                        first_active_slot=first_active_slot,
                        last_active_slot=last_active_slot,
                        span_slots=live_span_slots,
                        span_block_seqs=live_span_block_seqs,
                        first_published_block_seq=first_published_block_seq,
                        last_published_block_seq=last_published_block_seq,
                        last_published_span_indices=live_last_published,
                        first_bubble_end_offset=first_bubble_end_offset,
                        last_bubble_start_offset=last_bubble_start_offset,
                        delivered_bubble_count=text_sequence,
                    )
                    if (has_active_voice and not async_whole_voice and live_resolved_spans)
                    else ()
                )
                fallback_spans = tuple(
                    live_last_matched_map[i] if i in live_last_matched_map else live_resolved_spans[i]
                    for i in selected_fallback_indices
                )
                fallback_span_slots = (
                    tuple(live_span_slots[i] for i in selected_fallback_indices)
                    if live_span_slots
                    else ()
                )
                fallback_span_block_seqs = (
                    tuple(live_span_block_seqs[i] for i in selected_fallback_indices)
                    if live_span_block_seqs
                    else ()
                )
                if len(live_raw_spans) == len(live_resolved_spans):
                    _fallback_raw = []
                    for i in selected_fallback_indices:
                        r_off, r_spoken, r_lang, r_sing = live_raw_spans[i]
                        if i in live_last_matched_map:
                            m_off, m_speech = live_last_matched_map[i]
                            m_lang = getattr(m_speech, "lang", "") or r_lang
                            _fallback_raw.append((m_off, m_speech, m_lang, r_sing))
                        else:
                            _fallback_raw.append((r_off, r_spoken, r_lang, r_sing))
                    fallback_raw_spans = tuple(_fallback_raw)
                else:
                    fallback_raw_spans = ()
                needs_voice_only_fallback = bool(fallback_spans)
                if (
                    (async_whole_voice and (sent_any_text or live_resolved_spans or deferred_repair is not None))
                    or needs_voice_only_fallback
                ):
                    runtime = _resolve_stream_voice_runtime(core)
                    renderer = runtime.get("renderer") if isinstance(runtime, Mapping) else None
                    delivery = runtime.get("delivery") if isinstance(runtime, Mapping) else None
                    if callable(renderer):
                        spans = fallback_spans if needs_voice_only_fallback else live_resolved_spans
                        active_raw_spans = fallback_raw_spans if needs_voice_only_fallback else live_raw_spans
                        active_span_slots = fallback_span_slots if needs_voice_only_fallback else live_span_slots
                        active_span_block_seqs = (
                            fallback_span_block_seqs
                            if needs_voice_only_fallback
                            else live_span_block_seqs
                        )
                        repair_fn = None
                        if isinstance(deferred_repair, dict) and (
                            not spans or _whole_spans_need_language_repair(spans, voice_policy)
                        ):
                            async def _run_deferred_voice_repair(
                                target_visible_text=None,
                                _spec=deferred_repair,
                            ):
                                from .core_reply_voice_authoring import run_deferred_voice_authoring_repair
                                plan = await run_deferred_voice_authoring_repair(
                                    event,
                                    _spec,
                                    visible_text=target_visible_text,
                                )
                                return tuple(plan.get("spans") or ()) if isinstance(plan, Mapping) else ()

                            repair_fn = _run_deferred_voice_repair
                        slot_specs = ()
                        built_specs = []
                        slot_meta_map = (
                            multitarget_bundle.get("slot_map")
                            if isinstance(multitarget_bundle, Mapping)
                            and isinstance(multitarget_bundle.get("slot_map"), Mapping)
                            else {}
                        )
                        is_multitarget_turn = bool(
                            isinstance(multitarget_bundle, Mapping) and multitarget_bundle.get("slots")
                        )
                        active_slot_set = set(slot_delivery_order) | {
                            sp_sid
                            for sp_sid in active_span_slots
                            if sp_sid
                            and isinstance(slot_meta_map.get(sp_sid), Mapping)
                            and not slot_meta_map[sp_sid].get("recalled")
                        }
                        candidate_slot_order = [
                            sid for sid in slot_encounter_order if sid in active_slot_set
                        ]
                        for sid in slot_delivery_order:
                            if sid not in candidate_slot_order:
                                candidate_slot_order.append(sid)
                        for sp_sid in active_span_slots:
                            if sp_sid in active_slot_set and sp_sid not in candidate_slot_order:
                                candidate_slot_order.append(sp_sid)
                        if (
                            len(candidate_slot_order) >= 2
                            or (recalled_any_slot and len(candidate_slot_order) == 1)
                            or (is_multitarget_turn and len(candidate_slot_order) == 1)
                        ):
                            for sid in candidate_slot_order:
                                info = slot_deliveries.get(sid)
                                slot_meta = slot_meta_map.get(sid) if isinstance(slot_meta_map, Mapping) else None
                                slot_ranges = [
                                    (s_off, e_off)
                                    for r_sid, s_off, e_off in slot_visible_ranges
                                    if r_sid == sid
                                ]
                                matched_slot_spans = []
                                matched_order_keys = []
                                slot_singing = False
                                for sp_i, (offset, spoken, lang, sp_sing) in enumerate(active_raw_spans):
                                    if active_span_slots and sp_i < len(active_span_slots):
                                        belongs = (active_span_slots[sp_i] == sid)
                                    else:
                                        belongs = any(s_off <= offset < e_off for s_off, e_off in slot_ranges)
                                    if belongs:
                                        matched_slot_spans.append(
                                            (offset, wrap_authored_speech(spoken, lang=lang, cue=speech_delivery_cue(spoken)))
                                        )
                                        sp_bseq = (
                                            active_span_block_seqs[sp_i]
                                            if sp_i < len(active_span_block_seqs)
                                            else 0
                                        )
                                        matched_order_keys.append((offset, sp_bseq, sp_i))
                                        if singsing and sp_sing:
                                            slot_singing = True
                                slot_spans = tuple(matched_slot_spans)
                                slot_vis = "\n".join(info["chunks"]).strip() if isinstance(info, Mapping) else ""
                                if needs_voice_only_fallback and not slot_spans:
                                    continue
                                if slot_vis or slot_spans:
                                    sender_id = (
                                        str(info.get("sender_id") or "")
                                        if isinstance(info, Mapping)
                                        else str((slot_meta or {}).get("sender_id") or "")
                                    )
                                    quote_msg_id = (
                                        str(info.get("quote_msg_id") or "")
                                        if isinstance(info, Mapping)
                                        else str((slot_meta or {}).get("quote_msg_id") or "")
                                    )
                                    spec_entry = {
                                        "slot": sid,
                                        "sender_id": sender_id,
                                        "quote_msg_id": quote_msg_id,
                                        "visible_text": slot_vis,
                                        "spans": slot_spans,
                                        "span_order_keys": tuple(matched_order_keys),
                                        "singing": slot_singing,
                                    }
                                    if isinstance(slot_meta, Mapping):
                                        spec_entry["slot_user_text"] = str(slot_meta.get("text") or "")
                                        spec_entry["slot_laya_turn_bundle"] = slot_meta.get("laya_turn_bundle")
                                        spec_entry["slot_laya_decision"] = slot_meta.get("laya_decision")
                                        if "voice_allowed" in slot_meta:
                                            spec_entry["slot_voice_allowed"] = bool(slot_meta.get("voice_allowed"))
                                        if "voice_gate" in slot_meta:
                                            spec_entry["slot_voice_gate"] = slot_meta.get("voice_gate")
                                        if slot_meta.get("voice_explicit_request"):
                                            spec_entry["slot_voice_explicit_request"] = True
                                        if slot_meta.get("voice_primary_mention"):
                                            spec_entry["slot_voice_primary_mention"] = True
                                        if slot_meta.get("recalled"):
                                            spec_entry["recalled"] = True
                                    built_specs.append(spec_entry)
                            if (
                                not needs_voice_only_fallback
                                and voice_policy.uses_model_tags
                                and built_specs
                            ):
                                authored_slot_specs = [entry for entry in built_specs if entry.get("spans")]
                                if authored_slot_specs:
                                    built_specs = authored_slot_specs
                        if (recalled_any_slot or (is_multitarget_turn and candidate_slot_order)) and not built_specs:
                            voice_spec = None
                        elif len(built_specs) == 1:
                            only_spec = built_specs[0]
                            only_spans = only_spec["spans"]
                            only_repair_fn = None
                            if callable(repair_fn) and (
                                not only_spans or _whole_spans_need_language_repair(only_spans, voice_policy)
                            ):
                                only_vis = only_spec["visible_text"]
                                only_repair_fn = lambda _v=only_vis, _fn=repair_fn: _fn(_v)
                            voice_spec = {
                                "visible_text": only_spec["visible_text"],
                                "spans": only_spans,
                                "singing": only_spec["singing"],
                                "quote_msg_id": only_spec["quote_msg_id"],
                                "slot_context": only_spec,
                                "renderer": renderer,
                                "delivery": delivery,
                                "slot_specs": (),
                                **({"repair_fn": only_repair_fn} if callable(only_repair_fn) else {}),
                            }
                        else:
                            normalized_visible = re.sub(
                                r"\s*" + re.escape(LLM_SEGMENT_MARKER) + r"\s*",
                                "\n",
                                protocol.visible_text or "",
                            ).strip()
                            if len(built_specs) >= 2:
                                from .core_reply_outbound import reconcile_multitarget_voice_specs
                                reconciled = reconcile_multitarget_voice_specs(
                                    event,
                                    built_specs,
                                    fallback_visible_text=normalized_visible,
                                    fallback_spans=spans,
                                    fallback_singing=bool(singsing and protocol.voice_singing),
                                )
                                if isinstance(reconciled, Mapping) and reconciled.get("drop_voice"):
                                    voice_spec = None
                                elif isinstance(reconciled, Mapping):
                                    rec_vis = str(reconciled.get("visible_text") or "")
                                    rec_spans = tuple(reconciled.get("spans") or ())
                                    rec_repair_fn = repair_fn
                                    if callable(repair_fn) and not reconciled.get("slot_specs"):
                                        if not rec_spans or _whole_spans_need_language_repair(rec_spans, voice_policy):
                                            rec_repair_fn = lambda _v=rec_vis, _fn=repair_fn: _fn(_v)
                                        else:
                                            rec_repair_fn = None
                                    voice_spec = {
                                        "visible_text": rec_vis,
                                        "spans": rec_spans,
                                        "singing": bool(reconciled.get("singing", False)),
                                        "renderer": renderer,
                                        "delivery": delivery,
                                        "slot_specs": tuple(reconciled.get("slot_specs") or ()),
                                        **({"quote_msg_id": reconciled["quote_msg_id"]} if reconciled.get("quote_msg_id") else {}),
                                        **({"slot_context": reconciled["slot_context"]} if isinstance(reconciled.get("slot_context"), Mapping) else {}),
                                        **({"repair_fn": rec_repair_fn} if callable(rec_repair_fn) else {}),
                                    }
                                else:
                                    voice_spec = {
                                        "visible_text": normalized_visible,
                                        "spans": spans,
                                        "singing": bool(singsing and protocol.voice_singing),
                                        "renderer": renderer,
                                        "delivery": delivery,
                                        "slot_specs": tuple(built_specs),
                                        **({"repair_fn": repair_fn} if callable(repair_fn) else {}),
                                    }
                            else:
                                voice_spec = {
                                    "visible_text": normalized_visible,
                                    "spans": spans,
                                    "singing": bool(singsing and protocol.voice_singing),
                                    "renderer": renderer,
                                    "delivery": delivery,
                                    "slot_specs": (),
                                    **({"repair_fn": repair_fn} if callable(repair_fn) else {}),
                                }

                deliver_reaction = False
                if sent_any_text:
                    reaction = core.get("_reaction_reply")
                    if (isinstance(reaction, dict) and reaction.get("enabled")
                            and not reaction.get("attempted")):
                        is_mt = bool(isinstance(multitarget_bundle, Mapping) and multitarget_bundle.get("slots"))
                        mt_slot_map = (
                            multitarget_bundle.get("slot_map")
                            if is_mt and isinstance(multitarget_bundle.get("slot_map"), Mapping)
                            else {}
                        )
                        if is_mt and slot_delivery_order:
                            target_slot = reaction.get("target_slot")
                            if not isinstance(target_slot, dict):
                                eligible_sids = [
                                    sid for sid in slot_delivery_order
                                    if isinstance(mt_slot_map.get(sid), dict)
                                    and not mt_slot_map[sid].get("recalled")
                                    and mt_slot_map[sid].get("reaction_allowed") is not False
                                ]
                                if eligible_sids:
                                    chosen_sid = eligible_sids[-1]
                                    target_slot = mt_slot_map[chosen_sid]
                                    reaction["target_slot"] = target_slot
                                    reaction["quote_msg_id"] = str(target_slot.get("quote_msg_id") or "")
                                    reaction["user_text"] = str(target_slot.get("text") or "")
                            if isinstance(target_slot, dict):
                                tsid = str(target_slot.get("slot") or "")
                                if tsid in slot_deliveries:
                                    reaction["reply_text"] = "\n".join(slot_deliveries[tsid]["chunks"]).strip()
                                if target_slot.get("recalled") or target_slot.get("reaction_allowed") is False:
                                    reaction["intent"] = ""
                                    reaction["reason"] = "multimodal_gate:slot_suppressed"
                                elif not reaction.get("intent") and reaction.get("reason") != "model_declined":
                                    capture_core_reaction_intent(
                                        event,
                                        reaction.get("reply_text") or protocol.visible_text,
                                        target_slot={"slot": tsid},
                                    )
                            else:
                                reaction["intent"] = ""
                                reaction["reason"] = "multimodal_gate:all_slots_suppressed"
                        elif not reaction.get("intent") and reaction.get("reason") != "model_declined":
                            capture_core_reaction_intent(event, protocol.visible_text)
                        if reaction.get("intent"):
                            reaction["deferred_after_text"] = True
                            deliver_reaction = True

                if voice_spec is not None or deliver_reaction:
                    dispatch = core.get("_dispatch_post_text_delivery")
                    if callable(dispatch):
                        post_task = dispatch(
                            voice_spec=voice_spec,
                            deliver_reaction=deliver_reaction,
                        )
                        if prepared.get("post_delivery_sync") and post_task is not None:
                            await post_task
                    elif deliver_reaction:
                        deliver_deferred = core.get("_deliver_deferred_reaction")
                        if callable(deliver_deferred):
                            with managed_core_delivery(event):
                                await deliver_deferred()
        except SteeringInterruptedError:
            state["stopped"] = True
            core["_steering_interrupted"] = True
            if core.get("_steering_propagate_interrupt"):
                raise
            return None
        finally:
            core.pop("_async_post_text_delivery", None)
            core.pop("_voice_async_whole_deferred", None)
        return None
    finally:
        if isinstance(core, dict):
            core["delivery_guard_active"] = bool(previous_guard)


async def send_group_stream(event, generator):
    """Backward-compatible entry point delegating to :func:`send_managed_core_stream`."""
    return await send_managed_core_stream(event, generator)
