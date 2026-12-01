"""Adapt a governed V2 reply to AstrBot's active message pipeline."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import is_dataclass
from inspect import isawaitable
import json
import logging
import time
from typing import Any

from companion_v2.execution.models import TaskContext, TaskError, encode, require
from companion_v2.foundation.outcome import Outcome


logger = logging.getLogger(__name__)

CORE_REPLY_CONTEXT_EXTRA = "_companion_v2_core_reply_context"
# Pre-send verification rejections that intentionally silence an outbound reply
# rather than representing a transport or authorization fault. Suppressing them
# cleanly at the send boundary avoids bubbling unhandled TaskError tracebacks
# into AstrBot's RespondStage.
SILENT_SEND_DENIAL_CODES = frozenset({"message_withdrawn"})
_QQ_PACE_PLATFORMS = frozenset({"aiocqhttp", "qq_official", "qq_official_webhook"})
# Inter-part pause around QQ Record sends (across both single-send splits and
# separate RespondStage event.send() calls) to avoid 0ms anti-flood rejections.
QQ_RECORD_PART_PACE_SECONDS = 0.65


def _is_silent_send_denial(error: BaseException) -> bool:
    return isinstance(error, TaskError) and error.code in SILENT_SEND_DENIAL_CODES


def _clear_suppressed_result_chain(event: Any) -> None:
    getter = getattr(event, "get_result", None)
    result = getter() if callable(getter) else None
    chain = getattr(result, "chain", None)
    if isinstance(chain, list):
        chain.clear()


Authorize = Callable[[Any], Awaitable[Any]]
OnDenied = Callable[[Any, BaseException], Awaitable[Any] | Any]
OnSent = Callable[[Any, str], Any]
OnDelivery = Callable[[str], Any]
PrepareSend = Callable[[Any, Any, Callable[..., Awaitable[Any]], int, int], Awaitable[Any] | Any]


def _require_authorization_result(result: Any) -> None:
    if not isinstance(result, Outcome):
        raise TypeError("core reply authorization must return an Outcome")
    require(result)


def assert_core_reply_connection(event: Any) -> None:
    """Keep a native turn on the account connection it was admitted with."""
    state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    guard = state.get("assert_connection_current") if isinstance(state, dict) else None
    if guard is not None:
        guard()


def watch_core_reply_connection(event: Any) -> None:
    """Cancel only this turn when its admitted account connection is replaced."""
    state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    waiter = state.get("wait_connection_changed") if isinstance(state, dict) else None
    if waiter is None:
        return
    task = asyncio.current_task()
    if task is None or (state.get("_connection_owner_task") is task
                        and state.get("_connection_prepared") is state["prepared"]):
        return
    old_task = state.pop("_connection_owner_task", None)
    old_done = state.pop("_connection_owner_done", None)
    if old_task is not None and old_done is not None:
        old_task.remove_done_callback(old_done)
    previous = state.pop("_connection_waiter", None)
    if previous is not None:
        previous.cancel()
    prepared = state["prepared"]

    async def changed():
        await waiter()
        if (event.get_extra(CORE_REPLY_CONTEXT_EXTRA) is state
                and state.get("prepared") is prepared and not task.done()):
            task.cancel()

    worker = asyncio.create_task(changed(), name="companion:core-account-connection")

    def finished(_):
        worker.cancel()
        if state.get("_connection_waiter") is worker:
            state.pop("_connection_waiter", None)
            state.pop("_connection_owner_task", None)
            state.pop("_connection_owner_done", None)
            state.pop("_connection_prepared", None)

    state.update(_connection_waiter=worker, _connection_owner_task=task,
                 _connection_owner_done=finished, _connection_prepared=prepared)
    task.add_done_callback(finished)


def restore_core_reply_prepared(prepared: Mapping) -> Mapping:
    """Reconstruct captured values after reload without choosing new settings."""
    from companion_v2.conversation.voice_reply import VoiceReplyPolicy

    restored = {}
    context = prepared.get("context")
    if is_dataclass(context) and not isinstance(context, TaskContext):
        current = TaskContext.restore(json.loads(encode(context)))
        if current.key != context.key:
            raise TaskError("core_reply_context_changed", "reload changed the captured reply context")
        restored["context"] = current
    for name in ("voice_reply_policy", "configured_voice_reply_policy"):
        policy = prepared.get(name)
        if is_dataclass(policy) and not isinstance(policy, VoiceReplyPolicy):
            restored[name] = VoiceReplyPolicy(**json.loads(encode(policy)))
    return {**prepared, **restored} if restored else prepared


def is_core_sendable_message(message: Any) -> bool:
    """Distinguish reply content from empty streams and agent metadata."""
    if isinstance(message, str):
        return bool(message.strip())
    if getattr(message, "type", None) in {"tool_call", "tool_result", "agent_stats", "reasoning", "break"}:
        return False
    chain = getattr(message, "chain", None)
    if isinstance(chain, (list, tuple)):
        return any(bool(getattr(component, "text", "").strip())
                   if isinstance(getattr(component, "text", None), str) else True
                   for component in chain)
    return bool(_plain_text(message).strip())


def _plain_text(message: Any) -> str:
    if isinstance(message, str):
        return message
    if getattr(message, "type", None) in {"tool_call", "tool_result", "agent_stats", "reasoning", "break"}:
        return ""
    getter = getattr(message, "get_plain_text", None)
    return getter() if callable(getter) else ""


def sent_core_text(message: Any) -> str:
    """Observe the spoken text of native TTS as well as delivered plain text."""
    text = _plain_text(message)
    chain = getattr(message, "chain", ())
    spoken = [text for component in chain
              if getattr(getattr(component, "type", None), "name", None) == "Record"
              for text in (getattr(component, "_companion_v2_spoken_text", None),
                           getattr(component, "text", None))
              if isinstance(text, str) and text.strip()][:1]
    # Native dual output includes the same body as Plain and Record. Keep one
    # observation for it, while retaining genuinely additional spoken content.
    for body in dict.fromkeys(spoken):
        if body.strip() not in text:
            text = text + ("\n" if text else "") + body
    return text


def is_core_reply_stream(event: Any) -> bool:
    get_result = getattr(event, "get_result", None)
    result = get_result() if callable(get_result) else None
    return getattr(getattr(result, "result_content_type", None), "name", None) == "STREAMING_RESULT"


def _is_core_reply_result(event: Any) -> bool:
    getter = getattr(event, "get_result", None)
    if not callable(getter):
        return True
    result = getter()
    if getattr(getattr(result, "result_content_type", None), "name", None) in {"LLM_RESULT", "STREAMING_RESULT"}:
        return True
    check = getattr(result, "is_llm_result", None)
    return bool(check()) if callable(check) else False


def _watch_delivery_turn_end(event: Any, state: dict) -> None:
    """Drop this turn's send net when the task that owns the reply finishes.

    The net is bound to the turn identity, so a leftover one can never be read by
    a later turn; removing it anyway keeps the event's reply state from keeping a
    body after the turn it belonged to is over.  Without a running task (a plain
    synchronous host call) there is nothing to watch and the identity alone still
    protects the next turn.
    """
    try:
        task = asyncio.current_task()
    except RuntimeError:
        return
    if task is None:
        return
    old_task, old_callback = state.pop("_delivery_net_task", None), state.pop(
        "_delivery_net_task_done", None)
    if old_task is not None and old_callback is not None:
        old_task.remove_done_callback(old_callback)

    def delivery_net_done(_task):
        if event.get_extra(CORE_REPLY_CONTEXT_EXTRA) is state:
            from .core_reply_idempotency import finish_core_reply_delivery_turn
            finish_core_reply_delivery_turn(event)

    state["_delivery_net_task"], state["_delivery_net_task_done"] = task, delivery_net_done
    task.add_done_callback(delivery_net_done)


def _message_has_media(message: Any) -> bool:
    """True when message carries any Image/Record/Video/File component (never drop paid media on text_only)."""
    chain = getattr(message, "chain", None)
    if not isinstance(chain, (list, tuple)):
        return False
    for component in chain:
        ctype = getattr(getattr(component, "type", None), "name", None)
        if ctype in {"Image", "Record", "Video", "File"}:
            return True
        cls_name = type(component).__name__
        if cls_name in {"Image", "Record", "Video", "File"}:
            return True
    return False


def _private_interrupt_mode(state: Mapping) -> str:
    prepared = state.get("prepared") if isinstance(state, Mapping) else None
    if isinstance(prepared, Mapping):
        for candidate in (
            prepared.get("private_interrupt_mode"),
            (prepared.get("presentation_settings") or {}).get("private_interrupt_mode")
            if isinstance(prepared.get("presentation_settings"), Mapping)
            else None,
            (prepared.get("segmentation_settings") or {}).get("private_interrupt_mode")
            if isinstance(prepared.get("segmentation_settings"), Mapping)
            else None,
        ):
            if candidate in {"text_only", "off", "all"}:
                return candidate
    return "text_only"


def private_reply_interrupted(state, *, has_media: bool = False):
    mode = _private_interrupt_mode(state)
    if mode == "off":
        return False
    if mode == "text_only" and has_media:
        return False
    signal = state.get("_private_input_signal")
    if signal is None or not signal.is_set():
        return False
    if not state.get("reply_interrupted"):
        state["reply_interrupted"] = True
        logger.info("[CompanionV2] 新私聊消息中断未发送的回复分段 event_ref=%s confirmed=%s mode=%s",
                    state["prepared"].get("event_ref"), state["send_returns"], mode)
        _keep_confirmed_reply_history(state)
    return True


def track_private_reply_history(event, run_context, response):
    """Remember the exact final assistant message before AstrBot sends it."""
    state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    prepared = state.get("prepared") if isinstance(state, dict) else None
    original = getattr(response, "completion_text", None)
    messages = getattr(run_context, "messages", None)
    if not (isinstance(prepared, Mapping) and prepared.get("channel") == "private"
            and original and messages and getattr(response, "role", None) == "assistant"):
        return
    message = messages[-1]
    if getattr(message, "role", None) != "assistant" or getattr(message, "tool_calls", None):
        return
    confirmed = state.get("_confirmed_reply_texts") or ()
    already_interrupted = state.get("reply_interrupted")
    start_index = 0 if already_interrupted else len(confirmed)
    state["_private_reply_history"] = message, response, original, start_index
    if already_interrupted:
        _keep_confirmed_reply_history(state)


def _keep_confirmed_reply_history(state):
    record = state.pop("_private_reply_history", None)
    if record is None:
        return
    message, response, original, start_index = record
    confirmed = "\n".join((state.get("_confirmed_reply_texts") or ())[start_index:])
    body = message.content
    if body == original:
        message.content = confirmed
    elif isinstance(body, list):
        from astrbot.core.agent.message import TextPart

        if "".join(part.text for part in body if isinstance(part, TextPart)) != original:
            return
        message.content = [part for part in body if not isinstance(part, TextPart)]
        if confirmed:
            message.content.append(TextPart(text=confirmed))
    else:
        return
    if response.completion_text == original:
        response.completion_text = confirmed


def prepare_core_reply_event(
    event: Any,
    prepared: Any,
    *,
    authorize: Authorize,
    on_denied: OnDenied | None = None,
    on_sent: OnSent | None = None,
    on_delivery: OnDelivery | None = None,
    on_reply_end: Callable[[], Any] | None = None,
    prepare_send: PrepareSend | None = None,
    media_submit: Callable | None = None,
    owner: Any = None,
    application: Any = None,
    astrbot_context: Any = None,
    assert_connection_current: Callable[[], Any] | None = None,
    wait_connection_changed: Callable[[], Awaitable[Any]] | None = None,
) -> None:
    """Attach reply authorization and guard final delivery on this event."""
    state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if not isinstance(state, dict) or "_original_send" not in state:
        state = {
            "_original_send": event.send,
            "_original_send_streaming": getattr(event, "send_streaming", None),
        }

        async def authorize_delivery() -> None:
            try:
                assert_core_reply_connection(event)
                result = await state["authorize"](state["prepared"])
                # Retained wrappers outlive their module during hot reload.
                # Check the current owner's Outcome class, just as we call
                # that owner's authorization callback through this state.
                state["_require_authorization_result"](result)
            except BaseException as error:
                callback = state.get("on_denied")
                if not state.get("denial_notified"):
                    state["denial_notified"] = True
                    if callback is not None:
                        try:
                            callback_result = callback(state["prepared"], error)
                            if isawaitable(callback_result):
                                await callback_result
                        except BaseException:
                            pass
                notify_delivery("denied")
                raise

        async def authorized_send(message: Any, *args: Any, **kwargs: Any) -> Any:
            try:
                return await guarded_send(message, *args, **kwargs)
            except BaseException as error:
                finish_core_reply_presence(event, force=True)
                if _is_silent_send_denial(error):
                    state["silent_suppressed"] = True
                    _clear_suppressed_result_chain(event)
                    return None
                raise

        def arm_private_reply_interrupt() -> None:
            if "_private_input_signal" in state:
                return
            prepared = state["prepared"]
            runtime = getattr(state.get("application"), "runtime", None)
            if runtime is None or not isinstance(prepared, Mapping) or prepared.get("channel") != "private":
                return
            scope = getattr(prepared.get("context"), "scope", None)
            if scope is not None:
                from companion_v2.conversation.native_turns import watch_private_window_input

                state["_private_input_signal"] = watch_private_window_input(runtime, scope)

        async def guarded_send(message: Any, *args: Any, **kwargs: Any) -> Any:
            if getattr(message, "type", None) in {"tool_call", "tool_result", "agent_stats", "reasoning", "break"}:
                return await state["_original_send"](message, *args, **kwargs)
            # Strip reaction-intent protocol before either branch: native
            # bubble/stream adapters can submit each bubble through send()
            # directly.  Leave other protocol cleanup to presentation so its
            # diagnostics (removed-text/tool-call notes) still run.
            raw_message = _plain_text(message)
            folded = raw_message.casefold()
            if "pc" in folded and "reaction" in folded and "expression" in folded:
                from .core_reply_presentation import strip_internal_expression_message
                message = strip_internal_expression_message(message)
                if message is None:
                    return None
            if not state.get("delivery_guard_active"):
                external_meta = getattr(message, "_companion_generated_image_meta", None)
                from .core_reply_presentation import strip_internal_expression_message
                message = strip_internal_expression_message(message)
                if message is None:
                    return None
                from .core_reply_image_review_gate import enforce_group_image_review_gate
                gate_outcome = await enforce_group_image_review_gate(
                    event, message, source="external_tool_send"
                )
                if gate_outcome.blocked_count > 0:
                    if gate_outcome.message is None:
                        return None
                    message = gate_outcome.message
                send_result = await state["_original_send"](message, *args, **kwargs)
                if send_result is not False:
                    try:
                        from .core_reply_external_images import observe_external_tool_send_returned
                        observe_external_tool_send_returned(event, message, message_meta=external_meta)
                    except Exception:
                        pass
                return send_result
            if state.get("silent_suppressed") or state.get("group_participation", {}).get("mode") == "skip":
                return None
            if private_reply_interrupted(state, has_media=_message_has_media(message)):
                return None
            if state["send_unknown"]:
                raise TaskError("core_reply_delivery_unknown", "the platform send outcome is unknown; do not replay this reply")
            if state.get("_prepared_decoration"):
                from .core_reply_segmentation import unwrap_core_forward_node
                message = unwrap_core_forward_node(event, message)
            from .core_reply_idempotency import NATIVE_TOOL_CHECKED_ATTR, should_drop_native_tool_response
            native_tool_checked = getattr(message, NATIVE_TOOL_CHECKED_ATTR, False)
            from .core_reply_reaction_delivery import capture_core_reaction_intent
            capture_core_reaction_intent(event, message)
            from .core_reply_voice import capture_core_voice_message
            message = capture_core_voice_message(event, message)
            from .core_reply_presentation import present_core_reply_message
            voice_source = getattr(message, "_companion_v2_voice_source", _plain_text(message))
            message = present_core_reply_message(event, message, from_stream=True)
            if message is None:
                return None
            if state.get("_voice_authored") and hasattr(message, "chain"):
                object.__setattr__(message, "_companion_v2_voice_source", voice_source)
            if not native_tool_checked and should_drop_native_tool_response(event, message):
                return None
            callback = state.get("prepare_send")
            if callback is not None:
                message = callback(state["prepared"], message, authorize_delivery,
                                   state.get("voice_segment_index", 0),
                                   state.get("voice_segment_count", 1))
                if isawaitable(message):
                    message = await message
            from .core_reply_media_delivery import is_optional_singing_message, native_reply_messages, native_wire_message
            from .core_reply_voice import commit_pending_voice_claim, release_pending_voice_claim
            from .core_reply_idempotency import (record_core_reply_delivery,
                                                  should_drop_core_reply_duplicate)
            result = None
            outbound_parts = native_reply_messages(event, message)
            from astrbot.core.message.components import Record
            platform_getter = getattr(event, "get_platform_name", None)
            is_qq_platform = callable(platform_getter) and platform_getter() in _QQ_PACE_PLATFORMS

            async def _pace_qq_send(*, current_has_record: bool) -> None:
                if not is_qq_platform or QQ_RECORD_PART_PACE_SECONDS <= 0:
                    return
                last_at = state.get("_qq_last_send_monotonic")
                last_had_record = bool(state.get("_qq_last_send_had_record", False))
                if last_at is None or not (last_had_record or current_has_record):
                    return
                remaining = QQ_RECORD_PART_PACE_SECONDS - (time.monotonic() - last_at)
                if remaining > 0:
                    await asyncio.sleep(remaining)

            def _record_qq_send(*, had_record: bool) -> None:
                if is_qq_platform:
                    state["_qq_last_send_monotonic"] = time.monotonic()
                    state["_qq_last_send_had_record"] = had_record

            for part in outbound_parts:
                part_has_media = _message_has_media(part)
                if private_reply_interrupted(state, has_media=part_has_media):
                    break
                # A repeat right after an accepted body is the same delivery twice.
                # Only this guarded native loop is compared: send_streaming paths
                # that do not re-enter it (native streaming bubbles) are not seen.
                # Dropping it here keeps the send accounting honest: no attempt, no
                # notification and no behavior record for a body that never leaves.
                if should_drop_core_reply_duplicate(event, part):
                    continue
                from .core_reply_image_review_gate import enforce_group_image_review_gate
                gate_outcome = await enforce_group_image_review_gate(
                    event, part, source="core_reply_final"
                )
                if gate_outcome.blocked_count > 0:
                    if gate_outcome.message is None:
                        release_pending_voice_claim(event)
                        continue
                    part = gate_outcome.message
                current_has_record = any(isinstance(component, Record) for component in getattr(part, "chain", ()))
                await _pace_qq_send(current_has_record=current_has_record)
                try:
                    await authorize_delivery()
                    from .core_reply_t2i import apply_deferred_core_t2i
                    rendered = await apply_deferred_core_t2i(event, part)
                    wire = await native_wire_message(event, rendered)
                    assert_core_reply_connection(event)
                except BaseException:
                    release_pending_voice_claim(event)
                    raise
                if private_reply_interrupted(state, has_media=part_has_media or _message_has_media(wire)):
                    release_pending_voice_claim(event)
                    break
                arm_private_reply_interrupt()
                state["send_attempts"] += 1
                notify_delivery("started")
                from .core_reply_behavior import observe_core_behavior_delivery
                observe_core_behavior_delivery(event, part, "started")
                try:
                    send_result = await state["_original_send"](wire, *args, **kwargs)
                except BaseException:
                    state["send_unknown"] += 1
                    notify_delivery("unknown")
                    observe_core_behavior_delivery(event, part, "unknown")
                    raise
                if send_result is False:
                    release_pending_voice_claim(event)
                    if is_optional_singing_message(part):
                        observe_core_behavior_delivery(event, part, "failed")
                        break
                    state["send_failed"] += 1
                    notify_delivery("failed")
                    observe_core_behavior_delivery(event, part, "failed")
                    raise TaskError("core_reply_platform_unavailable", "the platform did not accept this reply")
                result = send_result
                _record_qq_send(had_record=current_has_record)
                state["send_returns"] += 1
                record_core_reply_delivery(event, part)
                if current_has_record:
                    commit_pending_voice_claim(event)
                notify_delivery("returned")
                observe_core_behavior_delivery(event, part, "returned")
                notify_sent(sent_core_text(part))
                try:
                    from .core_reply_reaction_delivery import observe_core_reaction_returned
                    observe_core_reaction_returned(event, part, submit=state.get("media_submit"))
                except Exception:
                    pass
            # In the default separate-after mode, the text has already been
            # accepted by the platform.  Retrieve the optional image only now,
            # then deliver it as its own native message so retrieval latency
            # cannot delay the final text segment.
            signal = state.get("_private_input_signal")
            if ((signal is None or not signal.is_set())
                    and any(sent_core_text(part).strip() for part in outbound_parts)):
                from .core_reply_reaction_delivery import prepare_deferred_core_reaction_image
                attachment = await prepare_deferred_core_reaction_image(
                    event, authorize=authorize_delivery)
                if attachment is not None:
                    part = attachment
                    attachment_has_record = any(
                        isinstance(component, Record) for component in getattr(part, "chain", ())
                    )
                    await _pace_qq_send(current_has_record=attachment_has_record)
                    try:
                        await authorize_delivery()
                        wire = await native_wire_message(event, part)
                        assert_core_reply_connection(event)
                    except BaseException:
                        release_pending_voice_claim(event)
                        raise
                    if private_reply_interrupted(state, has_media=True):
                        release_pending_voice_claim(event)
                        return result
                    arm_private_reply_interrupt()
                    state["send_attempts"] += 1
                    notify_delivery("started")
                    from .core_reply_behavior import observe_core_behavior_delivery
                    observe_core_behavior_delivery(event, part, "started")
                    try:
                        result = await state["_original_send"](wire, *args, **kwargs)
                    except BaseException:
                        state["send_unknown"] += 1
                        notify_delivery("unknown")
                        observe_core_behavior_delivery(event, part, "unknown")
                        raise
                    if result is False:
                        release_pending_voice_claim(event)
                        state["send_failed"] += 1
                        notify_delivery("failed")
                        observe_core_behavior_delivery(event, part, "failed")
                        raise TaskError("core_reply_platform_unavailable", "the platform did not accept this reply")
                    _record_qq_send(had_record=attachment_has_record)
                    state["send_returns"] += 1
                    record_core_reply_delivery(event, part)
                    notify_delivery("returned")
                    observe_core_behavior_delivery(event, part, "returned")
                    try:
                        from .core_reply_reaction_delivery import observe_core_reaction_returned
                        observe_core_reaction_returned(event, part, submit=state.get("media_submit"))
                    except Exception:
                        pass
            return result

        def notify_delivery(stage: str) -> None:
            callback = state.get("on_delivery")
            if callback is not None:
                try:
                    callback(stage)
                except Exception:
                    pass
            if stage in {"denied", "unknown", "failed"}:
                finish_core_reply_presence(event, force=True)

        def notify_sent(text: str) -> None:
            if text and "_private_input_signal" in state:
                state.setdefault("_confirmed_reply_texts", []).append(text)
            callback = state.get("on_sent")
            if callback is not None and text:
                try:
                    # The callback schedules its own background work. The core
                    # send never awaits storage, extraction or diagnostics.
                    callback(state["prepared"], text)
                except Exception:
                    pass

        async def authorized_streaming(*args: Any, **kwargs: Any) -> Any:
            try:
                return await guarded_streaming(*args, **kwargs)
            except BaseException as error:
                finish_core_reply_presence(event, force=True)
                if _is_silent_send_denial(error):
                    state["silent_suppressed"] = True
                    _clear_suppressed_result_chain(event)
                    return None
                raise

        async def guarded_streaming(*args: Any, **kwargs: Any) -> Any:
            # AstrBot skips result decorators for an active stream with no chain.
            # Its own streaming result therefore activates the send check here.
            if not state.get("delivery_guard_active") and not is_core_reply_stream(event):
                ext_args = list(args)
                ext_kwargs = dict(kwargs)
                ext_stream = ext_args[0] if ext_args else ext_kwargs.get("generator")
                if ext_stream is not None and hasattr(ext_stream, "__aiter__"):
                    async def _gated_external_stream():
                        from .core_reply_image_review_gate import (
                            chain_has_potential_group_review_media,
                            enforce_group_image_review_gate,
                        )
                        async for chunk in ext_stream:
                            chunk_chain = getattr(chunk, "chain", None)
                            if chain_has_potential_group_review_media(chunk_chain):
                                gate_outcome = await enforce_group_image_review_gate(
                                    event, chunk, source="external_tool_stream"
                                )
                                if gate_outcome.blocked_count > 0:
                                    if gate_outcome.message is None:
                                        continue
                                    chunk = gate_outcome.message
                            yield chunk
                    if ext_args:
                        ext_args[0] = _gated_external_stream()
                    else:
                        ext_kwargs["generator"] = _gated_external_stream()
                    return await state["_original_send_streaming"](*ext_args, **ext_kwargs)
                return await state["_original_send_streaming"](*args, **kwargs)
            if state.get("silent_suppressed") or state.get("group_participation", {}).get("mode") == "skip":
                notify_delivery("finished")
                restore_core_reply_event(event)
                return None
            state["_presence_stream_active"] = True
            state["delivery_guard_active"] = True
            attempts_before = state["send_attempts"]
            returned_before = state["send_returns"]
            unknown_before = state["send_unknown"]
            chunks = []
            stream_started = False
            original_args = list(args)
            original_kwargs = dict(kwargs)
            stream = original_args[0] if original_args else original_kwargs.get("generator")
            from .core_reply_segmentation import send_group_stream, uses_managed_group_stream
            from .core_reply_presentation import (
                core_reply_presentation, present_core_reply_stream, presented_stream,
                strip_internal_expression_stream,
            )
            managed_group_stream = hasattr(stream, "__aiter__") and uses_managed_group_stream(event)
            presentation = core_reply_presentation(event)
            platform_getter = getattr(event, "get_platform_name", None)
            platform = (platform_getter() if callable(platform_getter)
                        else getattr(getattr(event, "platform_meta", None), "name", None))
            native_bubbles = presentation is not None and platform == "aiocqhttp"
            if stream is not None and hasattr(stream, "__aiter__"):
                stream = strip_internal_expression_stream(stream)
            prepared_stream = (presentation if not managed_group_stream and not native_bubbles
                               and hasattr(stream, "__aiter__") else None)
            if prepared_stream is not None:
                stream = present_core_reply_stream(event, stream)
            accounted_by_parts = managed_group_stream or native_bubbles
            state["_stream_send_accounted_by_parts"] = accounted_by_parts

            def start_stream() -> None:
                nonlocal stream_started
                if not stream_started:
                    stream_started = True
                    state["send_attempts"] += 1
                    notify_delivery("stream_started")

            if stream is not None and hasattr(stream, "__aiter__"):
                async def observed_stream():
                    from .core_reply_image_review_gate import (
                        chain_has_potential_group_review_media,
                        enforce_group_image_review_gate,
                    )
                    async for chunk in stream:
                        assert_core_reply_connection(event)
                        chunk_chain = getattr(chunk, "chain", None)
                        if chain_has_potential_group_review_media(chunk_chain):
                            gate_outcome = await enforce_group_image_review_gate(
                                event, chunk, source="core_reply_stream"
                            )
                            if gate_outcome.blocked_count > 0:
                                if gate_outcome.message is None:
                                    continue
                                chunk = gate_outcome.message
                        if not accounted_by_parts and is_core_sendable_message(chunk):
                            start_stream()
                        chunks.append(_plain_text(chunk))
                        yield chunk
                if original_args:
                    original_args[0] = observed_stream()
                else:
                    original_kwargs["generator"] = observed_stream()
            try:
                await authorize_delivery()
                if not hasattr(stream, "__aiter__") and is_core_sendable_message(stream):
                    start_stream()
                try:
                    if managed_group_stream:
                        generator = original_args[0] if original_args else original_kwargs["generator"]
                        result = await send_group_stream(event, generator)
                    else:
                        with presented_stream(prepared_stream):
                            result = await state["_original_send_streaming"](*original_args, **original_kwargs)
                except BaseException:
                    if (stream_started and state["send_unknown"] == unknown_before
                            and not state.get("denial_notified")):
                        state["send_unknown"] += 1
                        notify_delivery("unknown")
                    raise
                if stream_started and state["send_returns"] == returned_before:
                    state["send_returns"] += 1
                    notify_delivery("returned")
                    notify_sent("".join(chunks))
                return result
            finally:
                # RespondStage returns directly for streaming, without its usual
                # after_message_sent hook. Do not leave wrappers on this event.
                if stream_started and state["send_attempts"] > attempts_before + 1:
                    # QQ implements streaming through event.send. Count its
                    # real send invocations once, rather than the outer stream.
                    state["send_attempts"] -= 1
                notify_delivery("finished")
                state["_presence_stream_active"] = False
                restore_core_reply_event(event)

        state["_send_wrapper"] = authorized_send
        state["_streaming_wrapper"] = authorized_streaming
        state["_authorize_delivery"] = authorize_delivery
        state["_notify_delivery"] = notify_delivery
        state["_notify_sent"] = notify_sent

    state.pop("_text_presentation", None)
    state.pop("_text_presentation_removed", None)
    state.pop("_prepared_decoration", None)
    state.pop("_deferred_t2i", None)
    state.pop("_private_input_signal", None)
    state.pop("_confirmed_reply_texts", None)
    state.pop("_private_reply_history", None)
    state.pop("reply_interrupted", None)
    state.pop("_core_request_seen", None)
    old_task, old_callback = state.pop("_presence_owner_task", None), state.pop("_presence_task_done", None)
    if old_task is not None and old_callback is not None:
        old_task.remove_done_callback(old_callback)
    state.update(
        prepared=prepared,
        authorize=authorize,
        _require_authorization_result=_require_authorization_result,
        on_denied=on_denied,
        on_sent=on_sent,
        on_delivery=on_delivery,
        on_reply_end=on_reply_end,
        prepare_send=prepare_send,
        media_submit=media_submit,
        owner=owner,
        application=application,
        astrbot_context=astrbot_context,
        assert_connection_current=assert_connection_current,
        wait_connection_changed=wait_connection_changed,
        delivery_guard_active=False,
        denial_notified=False,
        silent_suppressed=False,
        send_attempts=0,
        send_returns=0,
        send_unknown=0,
        send_failed=0,
        _presence_finished=False,
        _presence_agent_running=False,
        _presence_stream_active=False,
    )
    event.set_extra(CORE_REPLY_CONTEXT_EXTRA, state)
    watch_core_reply_connection(event)
    from .core_reply_idempotency import begin_core_reply_delivery_turn, reset_core_reply_delivery_net
    if begin_core_reply_delivery_turn(event):
        # A new turn may legitimately repeat the last turn's words.  Re-entering
        # prepare with the same snapshot keeps the net instead of losing dedupe.
        reset_core_reply_delivery_net(event)
    _watch_delivery_turn_end(event, state)
    if on_reply_end is not None:
        # The native message task owns intake, the agent and RespondStage. Its
        # completion is a cleanup backstop for SDK paths with no final hook.
        task = asyncio.current_task()
        if task is not None:
            def reply_task_done(_task):
                if event.get_extra(CORE_REPLY_CONTEXT_EXTRA) is state:
                    finish_core_reply_presence(event, force=True)
            state["_presence_owner_task"], state["_presence_task_done"] = task, reply_task_done
            task.add_done_callback(reply_task_done)
    event.send = state["_send_wrapper"]
    if callable(state["_original_send_streaming"]):
        event.send_streaming = state["_streaming_wrapper"]
    from .core_reply_voice import prepare_core_reply_voice
    prepare_core_reply_voice(event)
    if isinstance(prepared, Mapping) and prepared.get("reaction_reply_enabled"):
        event.set_extra("enable_streaming", False)


def adopt_core_reply_event(
    event: Any,
    *,
    owner: Any,
    prepared: Any = None,
    authorize: Authorize,
    on_denied: OnDenied | None = None,
    on_sent: OnSent | None = None,
    on_delivery: OnDelivery | None = None,
    on_reply_end: Callable[[], Any] | None = None,
    prepare_send: PrepareSend | None = None,
    media_submit: Callable | None = None,
    application: Any = None,
    astrbot_context: Any = None,
    assert_connection_current: Callable[[], Any] | None = None,
    wait_connection_changed: Callable[[], Awaitable[Any]] | None = None,
) -> bool:
    """Move an in-flight reply guard to the current plugin instance.

    The original send wrappers stay in place because they resolve callbacks
    through ``state`` on every call.  Replacing those callbacks lets a newly
    loaded host re-authenticate the same native event without replaying an
    already attempted platform send.
    """
    state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if (not isinstance(state, dict) or "_original_send" not in state
            or "_send_wrapper" not in state):
        return False
    if prepared is None:
        prepared = state.get("prepared")
    if not isinstance(prepared, Mapping):
        return False
    changed_owner = state.get("owner") is not owner
    if changed_owner:
        prepared = restore_core_reply_prepared(prepared)
        old_task, old_callback = state.pop("_presence_owner_task", None), state.pop("_presence_task_done", None)
        if old_task is not None and old_callback is not None:
            old_task.remove_done_callback(old_callback)
        # A previous host may have denied before reaching the platform.  A
        # clean authorization from the new host can safely recover that send;
        # unknown or already-attempted sends stay fenced by guarded_send.
        if not state.get("send_unknown") and not state.get("send_attempts"):
            state["denial_notified"] = False
            state["silent_suppressed"] = False
            state["_presence_finished"] = False
            state.pop("_text_presentation", None)
            state.pop("_text_presentation_removed", None)
    state.update(
        prepared=prepared,
        owner=owner,
        **(
            {"astrbot_context": astrbot_context}
            if astrbot_context is not None
            else {}
        ),
        authorize=authorize,
        _require_authorization_result=_require_authorization_result,
        on_denied=on_denied,
        on_sent=on_sent,
        on_delivery=on_delivery,
        on_reply_end=on_reply_end,
        prepare_send=prepare_send,
        media_submit=media_submit,
        application=application if application is not None else state.get("application"),
        assert_connection_current=assert_connection_current,
        wait_connection_changed=wait_connection_changed,
    )
    if changed_owner:
        previous_task = state.pop("_connection_owner_task", None)
        previous_done = state.pop("_connection_owner_done", None)
        if previous_task is not None and previous_done is not None:
            previous_task.remove_done_callback(previous_done)
    watch_core_reply_connection(event)
    if changed_owner and on_reply_end is not None:
        task = asyncio.current_task()
        if task is not None:
            def reply_task_done(_task):
                if event.get_extra(CORE_REPLY_CONTEXT_EXTRA) is state:
                    finish_core_reply_presence(event, force=True)
            state["_presence_owner_task"], state["_presence_task_done"] = task, reply_task_done
            task.add_done_callback(reply_task_done)
    return True


def activate_core_reply_delivery_guard(event: Any) -> None:
    """Guard only AstrBot's final response, after result decorators have run."""
    state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if isinstance(state, dict) and _is_core_reply_result(event):
        try:
            from .core_reply_external_images import clear_active_external_tools
            clear_active_external_tools(event)
        except Exception:
            pass
        state["delivery_guard_active"] = True
        # A native agent can yield several results around tool calls. AstrBot's
        # after-send hook restores methods after each result, so re-arm here.
        if event.send == state["_original_send"]:
            event.send = state["_send_wrapper"]
        if getattr(event, "send_streaming", None) == state.get("_original_send_streaming"):
            if callable(state.get("_original_send_streaming")):
                event.send_streaming = state["_streaming_wrapper"]


def restore_core_reply_event(event: Any) -> None:
    """Restore native event send methods after AstrBot finishes its response."""
    state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if not isinstance(state, dict):
        return
    try:
        from .core_reply_external_images import clear_active_external_tools
        clear_active_external_tools(event)
    except Exception:
        pass
    state["delivery_guard_active"] = False
    state.pop("_prepared_decoration", None)
    state.pop("_deferred_t2i", None)
    state.pop("_private_reply_history", None)
    event.send = state["_original_send"]
    original_streaming = state.get("_original_send_streaming")
    if callable(original_streaming):
        event.send_streaming = original_streaming
    finish_core_reply_presence(event)


def finish_core_reply_presence(event: Any, *, force=False) -> None:
    """Close once, after the whole reply rather than an intermediate tool send."""
    state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if not isinstance(state, dict) or state.get("_presence_finished"):
        return
    if not force and (state.get("_presence_agent_running") or state.get("_presence_stream_active")):
        return
    state["_presence_finished"] = True
    task, done = state.pop("_presence_owner_task", None), state.pop("_presence_task_done", None)
    if task is not None and done is not None:
        task.remove_done_callback(done)
    callback = state.get("on_reply_end")
    if callback is not None:
        try:
            callback()
        except Exception:
            pass  # Optional presentation must not turn a returned send into an error.


def repair_tool_call_history(contexts: Any) -> int:
    """Drop tool-call batches whose tool results are no longer in the history.

    AstrBot keeps one shared context list; trimming, another plugin's history
    cleanup or an interrupted tool batch can leave an assistant message with
    ``tool_calls`` but no matching ``tool`` messages.  OpenAI-compatible
    providers reject that whole request with a 400, so remove the orphan batch
    (and its stray tool messages) while keeping the assistant's visible text.
    """
    if not isinstance(contexts, list):
        return 0
    output, removed, index = [], 0, 0
    while index < len(contexts):
        message = contexts[index]
        if not (isinstance(message, dict) and message.get("role") == "assistant"
                and message.get("tool_calls")):
            output.append(message)
            index += 1
            continue
        end = index + 1
        while (end < len(contexts) and isinstance(contexts[end], dict)
               and contexts[end].get("role") == "tool"):
            end += 1
        calls = [call for call in message["tool_calls"] if isinstance(call, dict)]
        answered = {str(part.get("tool_call_id")) for part in contexts[index + 1:end]
                    if isinstance(part, dict)}
        identifiers = [str(call.get("id")) for call in calls if call.get("id") is not None]
        if identifiers and set(identifiers) <= answered:
            output.append(message)
            output.extend(contexts[index + 1:end])
            index = end
            continue
        removed += 1
        if str(message.get("content") or "").strip():
            output.append({key: value for key, value in message.items() if key != "tool_calls"})
        index = end
    if removed:
        contexts[:] = output
    return removed


def inject_core_reply_prompt(event: Any, req: Any) -> None:
    """Append only turn-stable V2 guidance to the selected core request."""
    state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if not isinstance(state, dict):
        return

    prepared = state.get("prepared")
    system_prompt = getattr(req, "system_prompt", "") or ""
    # AstrBot already constructs the selected persona and its example dialogs.
    # The captured native instruction is only an authorization fingerprint.
    previous = state.pop("_stable_prompt_instruction", None)
    if isinstance(previous, str) and previous and previous in system_prompt:
        system_prompt = system_prompt.replace(previous, "", 1).rstrip()
    instruction = (prepared.get("stable_prompt_instruction") if isinstance(prepared, Mapping)
                   else getattr(prepared, "stable_prompt_instruction", None))
    if isinstance(instruction, str) and instruction:
        if instruction not in system_prompt:
            system_prompt = (f"{system_prompt.rstrip()}\n\n{instruction}"
                             if system_prompt.strip() else instruction)
        state["_stable_prompt_instruction"] = instruction
    req.system_prompt = system_prompt
    from .core_reply_voice import (
        prepare_core_reply_voice,
        static_voice_provider_instruction,
        static_voice_reply_policy,
        static_voice_singsing_enabled,
        voice_prompt_instruction,
        voice_turn_note,
    )
    voice_instruction = voice_prompt_instruction(
        static_voice_reply_policy(prepared),
        static_voice_provider_instruction(prepared),
        prepared.get("voice_rules_instruction", "") if isinstance(prepared, Mapping) else "",
        singsing=static_voice_singsing_enabled(prepared))
    previous_voice = state.pop("_voice_prompt_instruction", None)
    if previous_voice and previous_voice in req.system_prompt:
        req.system_prompt = req.system_prompt.replace(previous_voice, "", 1).rstrip()
    if voice_instruction:
        req.system_prompt = (req.system_prompt.rstrip() + "\n\n" + voice_instruction).lstrip()
        state["_voice_prompt_instruction"] = voice_instruction
    notes = state.setdefault("_turn_notes", {})
    if isinstance(notes, dict):
        notes["voice"] = voice_turn_note(prepared)
    prepare_core_reply_voice(event)
