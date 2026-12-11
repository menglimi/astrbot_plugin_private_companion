"""Apply captured V2 group reply decorations at AstrBot's send boundary."""

from collections.abc import Mapping
from datetime import datetime, timezone
import logging

from astrbot.core.message.components import At, AtAll, Image, Plain, Record, Reply
from astrbot.core.message.message_event_result import MessageChain

from companion_v2.adapters.astrbot.native import NativeConversationInput
from companion_v2.conversation.outbound_plan import outbound_plan, resolve_reply_quote_policy
from companion_v2.delivery.components import order_rank
from companion_v2.execution.models import TaskError
from .core_reply import sent_core_text
from .core_reply_presentation import CONTROL_TYPES


logger = logging.getLogger(__name__)
MEMORY_OUTGOING_SEGMENTS_EXTRA = "_memory_outgoing_segments"


def resolve_multitarget_route(bundle, attrs):
    """Validate a ``<pc_reply>`` header against the turn's immutable slot whitelist.

    Returns a route dict with ``valid=True`` and exact ``(slot, sender_id, quote_msg_id)``
    only when matched against a live, non-recalled whitelist slot. Forged/unknown slots
    or untagged blocks inside a multi-target turn degrade safely with ``valid=False`` so
    no wrong ``Reply(id)`` or ``At(qq)`` can ever be attached.
    """
    has_bundle = isinstance(bundle, Mapping) and bool(bundle.get("slots"))
    if attrs is None:
        if has_bundle:
            return {
                "valid": False,
                "untagged_multitarget": True,
                "slot": "",
                "sender_id": "",
                "quote_msg_id": "",
            }
        return None
    if not has_bundle:
        slot_label = str((attrs or {}).get("slot") or (attrs or {}).get("to") or "").strip()
        logger.warning(
            "[CompanionV2] 群聊单目标回复出现未声明的 <pc_reply> 槽位，已降级纯文本防误引用 slot=%s",
            slot_label or "-",
        )
        return {
            "valid": False,
            "slot": slot_label,
            "sender_id": "",
            "quote_msg_id": "",
        }
    slot_map = bundle.get("slot_map") if isinstance(bundle.get("slot_map"), Mapping) else {}
    slots = tuple(bundle.get("slots") or ())
    parsed = attrs if isinstance(attrs, Mapping) else {}
    slot_key = str(parsed.get("slot") or "").strip()
    matched = None
    recalled_match = None
    if slot_key:
        candidate = slot_map.get(slot_key)
        if isinstance(candidate, Mapping):
            if candidate.get("recalled"):
                recalled_match = candidate
            else:
                matched = candidate
    else:
        to_id = str(parsed.get("to") or "").strip()
        quote_id = str(parsed.get("quote") or "").strip()
        all_candidates = [
            item for item in slots
            if isinstance(item, Mapping)
            and (
                (quote_id and (
                    quote_id == str(item.get("quote_msg_id") or "")
                    or quote_id in tuple(item.get("message_ids") or ())
                ))
                or (to_id and to_id == str(item.get("sender_id") or ""))
            )
        ]
        if len(all_candidates) == 1:
            if all_candidates[0].get("recalled"):
                recalled_match = all_candidates[0]
            else:
                matched = all_candidates[0]
    if recalled_match is not None:
        recalled_slot = str(recalled_match.get("slot") or slot_key)
        logger.info(
            "[CompanionV2] 群聊多目标槽位已撤回，静默跳过该槽位回复 slot=%s",
            recalled_slot or "-",
        )
        return {
            "valid": False,
            "recalled": True,
            "slot": recalled_slot,
            "sender_id": "",
            "quote_msg_id": "",
        }
    if matched is None:
        logger.warning(
            "[CompanionV2] 群聊多目标回复出现未命中白名单槽位，已降级纯文本防误引用 slot=%s",
            slot_key or str(parsed.get("to") or parsed.get("quote") or "-"),
        )
        return {
            "valid": False,
            "slot": slot_key,
            "sender_id": "",
            "quote_msg_id": "",
        }
    return {
        "valid": True,
        "slot": str(matched.get("slot") or slot_key),
        "sender_id": str(matched.get("sender_id") or ""),
        "quote_msg_id": str(matched.get("quote_msg_id") or ""),
        "display_name": str(matched.get("display_name") or ""),
    }


def record_memory_outgoing_segment(
    event,
    *,
    target_sender_id="",
    target_sender_name="",
    quote_msg_id="",
    text="",
):
    """Append a neutral delivered segment record to ``event.extra`` for downstream memory hooks."""
    cleaned = str(text or "").strip()
    if event is None or not cleaned:
        return
    getter = getattr(event, "get_extra", None)
    setter = getattr(event, "set_extra", None)
    if not callable(getter) or not callable(setter):
        return
    existing = getter(MEMORY_OUTGOING_SEGMENTS_EXTRA)
    entries = list(existing) if isinstance(existing, list) else []
    item = {
        "target_sender_id": str(target_sender_id or ""),
        "quote_msg_id": str(quote_msg_id or ""),
        "text": cleaned,
    }
    sender_name = str(target_sender_name or "").strip()
    if sender_name:
        item["target_sender_name"] = sender_name
    entries.append(item)
    setter(MEMORY_OUTGOING_SEGMENTS_EXTRA, entries)


def _kind(component):
    if isinstance(component, Record):
        return "voice"
    if isinstance(component, (At, AtAll)):
        return "at"
    if isinstance(component, Plain):
        return "text"
    if isinstance(component, Image):
        return "image"
    if type(component).__name__ == "Face":
        return "face"
    return None


def _trusted_inputs(prepared):
    captured = prepared.get("native_input")
    if (not isinstance(captured, NativeConversationInput)
            or captured.event_id != prepared.get("event_id")):
        return ()
    principal = captured.principal
    account = getattr(principal, "native_account_id", None)
    return ((captured.event_id, account),)


def _derive(message, chain):
    derive = getattr(message, "derive", None)
    return derive(chain) if callable(derive) else MessageChain(chain=chain)


def _response_latency_seconds(prepared, *, now: datetime | None = None) -> float | None:
    """Elapsed seconds since the triggering inbound message was received."""
    explicit = prepared.get("response_latency_seconds")
    if isinstance(explicit, (int, float)) and not isinstance(explicit, bool) and explicit >= 0:
        return float(explicit)
    captured = prepared.get("native_input")
    received_at = getattr(captured, "at", None)
    if not isinstance(received_at, datetime) or received_at.tzinfo is None:
        return None
    current = now if isinstance(now, datetime) and now.tzinfo is not None else datetime.now(timezone.utc)
    return max(0.0, (current - received_at).total_seconds())


def _target_distance(event, prepared, core) -> int | None:
    """Count of intervening group messages after the quoted target, when known."""
    explicit = prepared.get("reply_target_distance")
    if type(explicit) is int and explicit >= 0:
        return explicit
    if isinstance(core, Mapping):
        intervening = core.get("intervening_group_messages")
        if type(intervening) is int and intervening >= 0:
            return intervening
    from .group_debounce import read_group_burst_context
    burst = read_group_burst_context(event) or prepared.get("group_burst_context") or ()
    if isinstance(burst, (list, tuple)) and len(burst) > 0:
        return len(burst)
    return 0 if prepared.get("channel") == "group" else None


def prepare_core_reply_outbound_message(
    event,
    prepared,
    message,
    *,
    segment_index=0,
    now: datetime | None = None,
):
    """Attach the sealed quote/@ plan and honor explicit component order."""
    if (not isinstance(prepared, Mapping) or getattr(message, "type", None) in CONTROL_TYPES):
        return message
    settings = prepared.get("outbound_settings")
    if not isinstance(settings, Mapping):
        return message
    chain = getattr(message, "chain", None)
    if isinstance(message, str):
        chain = [Plain(message)]
    elif not isinstance(chain, (list, tuple)):
        return message

    text = message if isinstance(message, str) else sent_core_text(message)
    route = None
    try:
        core = event.get_extra("_companion_v2_core_reply_context")
        first_text_segment = core.get("outbound_first_text_segment", 0) if isinstance(core, dict) else 0
        route = core.get("_multitarget_active_route") if isinstance(core, dict) else None
        from .core_reply_behavior import behavior_targets
        behavior_mentions = behavior_targets(event, prepared,
            first_text=segment_index == first_text_segment, text=text)
        if isinstance(core, dict) and core.get("_behavior_plan"):
            # A directed interaction answers its selected member. Do not also
            # quote or ping the unrelated member who happened to open the turn.
            settings = {**settings, "reply_quote_enabled": False, "reply_mention_speaker_enabled": False}
        effective_inputs = _trusted_inputs(prepared)
        effective_sequence = max(1, int(segment_index) + 1)
        effective_first_sequence = max(1, int(first_text_segment) + 1)
        if isinstance(route, Mapping):
            behavior_mentions = ()
            if not route.get("valid"):
                # Forged/unknown slot or unattributed multi-target prose: degrade
                # to plain text with zero Reply(id) and zero At(qq) to avoid cross-talk.
                settings = {
                    **settings,
                    "reply_quote_enabled": False,
                    "reply_mention_speaker_enabled": False,
                }
                effective_inputs = ()
            else:
                effective_inputs = (
                    (str(route.get("quote_msg_id") or ""), str(route.get("sender_id") or "")),
                )
                effective_sequence = 1 if route.get("first_for_slot", True) else 2
                effective_first_sequence = 1
                settings = {**settings, "reply_quote_skip_chars": 0}
        native_ids = getattr(getattr(event, "platform_meta", None), "name", "") == "wechat_native"
        target_distance = _target_distance(event, prepared, core)
        latency_seconds = _response_latency_seconds(prepared, now=now)
        # The persisted OutboundPlan is a OneBot-number contract. WeChat's
        # original event owns opaque IDs; add its headers only at this native
        # send boundary instead of changing the shared storage contract.
        plan_settings = ({**settings, "reply_quote_enabled": False, "reply_mention_speaker_enabled": False}
                         if native_ids else settings)
        plan = outbound_plan(
            settings=plan_settings,
            scope_kind=prepared.get("channel", "private"),
            sequence=effective_sequence,
            first_text_sequence=effective_first_sequence,
            text=text,
            inputs=effective_inputs,
            target_distance=target_distance,
            response_latency_seconds=latency_seconds,
        )
    except TaskError:
        raise
    except (TypeError, ValueError):
        logger.warning("[CompanionV2] 核心回复出站设置无效，保留宿主消息")
        return message
    native_quote, native_mentions = "", ()
    inputs = effective_inputs
    is_first_for_route = (
        effective_sequence == effective_first_sequence
        if isinstance(route, Mapping)
        else (segment_index == first_text_segment)
    )
    if (native_ids and inputs and prepared.get("channel") == "group" and text.strip()
            and (is_first_for_route or not settings.get("reply_quote_first_part_only", True))):
        threshold = settings.get("reply_quote_skip_chars", 0)
        if (settings.get("reply_quote_enabled", False) and settings.get("reply_quote_group_enabled", True)
                and (not threshold or len("".join(text.split())) > threshold)):
            policy = resolve_reply_quote_policy(settings.get("reply_quote_policy"))
            native_quote = policy.resolve(
                settings,
                text=text,
                target_id=str(inputs[0][0] or ""),
                target_distance=target_distance,
                response_latency_seconds=latency_seconds,
            )
        if settings.get("reply_mention_speaker_enabled", False):
            native_mentions = (inputs[0][1],)
    elif (isinstance(route, Mapping) and route.get("valid") and not native_ids
            and inputs and prepared.get("channel") == "group" and text.strip()
            and (is_first_for_route or not settings.get("reply_quote_first_part_only", True))):
        # Support opaque/non-numeric message or sender IDs gracefully when OneBot
        # numeric validation in outbound_plan skipped a valid whitelisted route.
        if (not (plan and plan.quote) and inputs[0][0]
                and settings.get("reply_quote_enabled", False)
                and settings.get("reply_quote_group_enabled", True)):
            native_quote = inputs[0][0]
        if (not (plan and plan.mentions) and inputs[0][1]
                and settings.get("reply_mention_speaker_enabled", False)):
            native_mentions = (inputs[0][1],)
    quote_id = native_quote or (plan.quote if plan else "")
    output = list(chain)
    quote = bool(quote_id) and not any(isinstance(component, Reply) for component in output)
    mentions = [account for account in (behavior_mentions or native_mentions or (plan.mentions if plan else ()))
                if not any(isinstance(component, At)
                           and str(getattr(component, "qq", "")) == account for component in output)]
    mention_components = [At(qq=account) for account in mentions]
    order = plan.order if plan else ()
    if order:
        output.extend(mention_components)
        ordered_kinds = [_kind(component) for component in output]
        if all(kind is not None for kind in ordered_kinds):
            rank = order_rank(order)
            output.sort(key=lambda component: rank[_kind(component)])
    elif mention_components:
        first_text = next((index for index, component in enumerate(output)
                           if isinstance(component, Plain)), None)
        insert_at = first_text if first_text is not None else 0
        output[insert_at:insert_at] = mention_components

    if not order:
        images = [component for component in output if isinstance(component, Image)]
        if images and any(isinstance(component, Plain) for component in output):
            output = [component for component in output if not isinstance(component, Image)]
            if settings.get("image_position", "after_text") == "before_text":
                insert_at = next(index for index, component in enumerate(output)
                                 if isinstance(component, Plain))
            else:
                insert_at = max(index for index, component in enumerate(output)
                                if isinstance(component, Plain)) + 1
            output[insert_at:insert_at] = images

    if quote:
        output.insert(0, Reply(id=quote_id))
    if output == list(chain):
        return message
    return _derive(message, output)
