"""Connect native reply events to the optional, recipient-scoped typing lease."""


def observe_native_reply_presence(application, prepared, stage):
    if not isinstance(prepared, dict):
        return
    attention = getattr(application, "role_attention", None)
    lease = prepared.get("role_attention")
    if stage == "finished" and attention is not None and lease is not None:
        attention.finish(lease)
    presence = getattr(application, "presence", None)
    context, turn_id = prepared.get("context"), prepared.get("turn_id")
    if presence is None or context is None or not turn_id:
        return
    if stage == "finished":
        presence.finish_native_reply(context, turn_id)
    elif stage == "returned":
        presence.note_native_reply_sent(context)
    else:
        presence.native_reply_stage(context, turn_id, stage)


def agent_presence_begin(event):
    from .core_reply import CORE_REPLY_CONTEXT_EXTRA
    state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if isinstance(state, dict):
        state["_presence_agent_running"] = True
        state["_presence_no_delivery"] = False
        state["_turn_delivery_closed"] = False


def _has_pending_reaction_delivery(state) -> bool:
    if not isinstance(state, dict):
        return False
    reaction = state.get("_reaction_reply")
    return bool(
        isinstance(reaction, dict)
        and reaction.get("enabled")
        and reaction.get("intent")
        and not reaction.get("attempted")
    )


def agent_presence_done(event, response):
    """Generation can finish before delivery, including inside a live stream."""
    from .core_reply import CORE_REPLY_CONTEXT_EXTRA, finish_core_reply_presence, is_core_sendable_message
    state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if not isinstance(state, dict):
        return
    state["_presence_agent_running"] = False
    chain = getattr(response, "result_chain", None)
    text = (getattr(response, "completion_text", None) or "").strip()
    pending = (is_core_sendable_message(chain) if chain is not None else bool(text))
    sent = event.get_extra("_send_message_to_user_current_session_plain_texts", [])
    components = getattr(chain, "chain", ())
    from companion_v2.conversation.text_processing import has_turn_done_sentinel, strip_internal_expression_protocol
    if text and has_turn_done_sentinel(text) and not strip_internal_expression_protocol(text).strip():
        pending = False
    if text and isinstance(sent, list) and text in sent and all(
            getattr(getattr(part, "type", None), "name", None) in {"Plain", "At", "Reply"}
            for part in components):
        if not _has_pending_reaction_delivery(state):
            pending = False  # AstrBot skips the already delivered tool text.
    if pending:
        from .core_reply_idempotency import evaluate_completed_turn_suppression
        suppressed, reaction_only, _reason = evaluate_completed_turn_suppression(
            event, chain if chain is not None else text
        )
        if suppressed and not reaction_only:
            pending = False
    if not pending and _has_pending_reaction_delivery(state):
        pending = True
    if getattr(response, "role", None) != "assistant" or not pending:
        state["_presence_no_delivery"] = True
        finish_core_reply_presence(event)


def result_presence(event):
    """RespondStage has no after-send callback for empty or deduplicated bodies."""
    from .core_reply import CORE_REPLY_CONTEXT_EXTRA, finish_core_reply_presence, is_core_sendable_message
    state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    has_pending_reaction = _has_pending_reaction_delivery(state)
    getter = getattr(event, "get_result", None)
    result = getter() if callable(getter) else None
    kind = getattr(getattr(result, "result_content_type", None), "name", None)
    if kind == "STREAMING_RESULT":
        if getattr(result, "async_stream", None) is None:
            finish_core_reply_presence(event, force=True)
        return
    if result is None or kind == "STREAMING_FINISH" or not is_core_sendable_message(result):
        if not has_pending_reaction:
            finish_core_reply_presence(event)
        return
    text = result.get_plain_text().strip()
    from companion_v2.conversation.text_processing import has_turn_done_sentinel, strip_internal_expression_protocol
    if text and has_turn_done_sentinel(text) and not strip_internal_expression_protocol(text).strip():
        if not has_pending_reaction:
            finish_core_reply_presence(event)
        return
    sent = event.get_extra("_send_message_to_user_current_session_plain_texts", [])
    if text and isinstance(sent, list) and text in sent and all(
            getattr(getattr(part, "type", None), "name", None) in {"Plain", "At", "Reply"}
            for part in result.chain):
        if not has_pending_reaction:
            finish_core_reply_presence(event)
        return
    from .core_reply_idempotency import evaluate_completed_turn_suppression
    suppressed, reaction_only, _reason = evaluate_completed_turn_suppression(event, result)
    if suppressed and not reaction_only:
        finish_core_reply_presence(event)
