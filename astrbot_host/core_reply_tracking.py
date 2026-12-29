"""Observe AstrBot core group replies without owning generation or delivery."""

from collections import deque
from collections.abc import Mapping
import json
import logging
from threading import Lock

from companion_v2.conversation.group_admission import REASONS
from companion_v2.execution.models import TaskContext
from companion_v2.foundation.refs import ScopeKind
from .core_reply import CORE_REPLY_CONTEXT_EXTRA, is_core_delivery_guard_active, is_core_sendable_message


CORE_REPLY_TRACKING_EXTRA = "_companion_v2_core_reply_tracking"
logger = logging.getLogger("astrbot_host.core_reply_tracking")

_SEND_STATE_RANK = {
    "not_started": 0,
    "started": 1,
    "failed": 2,
    "ambiguous_ack": 3,
    "returned": 4,
    "unknown": 5,
    "denied": 6,
}


def _promote_send_state(current: str, candidate: str) -> str:
    """Monotonically advance send_state along denied > unknown > returned > ambiguous_ack > failed > started > not_started."""
    if _SEND_STATE_RANK.get(candidate, -1) > _SEND_STATE_RANK.get(current, -1):
        return candidate
    return current


def _dispatch(state, work):
    """A single background drain preserves this event's storage order."""
    if not callable(state.get("submit")):
        return work()
    with state["_record_lock"]:
        state["_record_queue"].append(work)
        if state["_record_draining"]:
            return None
        state["_record_draining"] = True

    def drain():
        while True:
            with state["_record_lock"]:
                if not state["_record_queue"]:
                    state["_record_draining"] = False
                    return
                pending = state["_record_queue"].popleft()
            try:
                pending()
            except Exception as error:
                logger.warning("[CompanionV2] 核心群回复后台记录暂不可用 error_type=%s",
                               type(error).__name__)

    try:
        state["submit"](drain)
    except Exception as error:
        with state["_record_lock"]:
            state["_record_queue"].clear()
            state["_record_draining"] = False
        logger.warning("[CompanionV2] 核心群回复记录提交暂不可用 error_type=%s", type(error).__name__)
    return None


def _extract_sent_text(message) -> str:
    """Extract concise plain text from an outbound message for group ``[我]`` transcript history."""
    from companion_v2.conversation.group_lurking_buffer import sanitize_bot_lurking_text

    if isinstance(message, str):
        return " ".join(sanitize_bot_lurking_text(message).split()).strip()[:160]
    chain = getattr(message, "chain", None)
    if not isinstance(chain, (list, tuple)):
        return ""
    parts = []
    for item in chain:
        raw_kind = getattr(item, "type", None)
        kind = getattr(raw_kind, "value", raw_kind)
        if kind is not None:
            if str(kind) not in ("Plain", "text"):
                continue
        else:
            cls_name = type(item).__name__
            if cls_name in ("Record", "Audio", "Image", "Video", "File", "Face", "Mface", "At", "Reply"):
                continue
            if hasattr(item, "file") and not isinstance(item, str) and cls_name != "Plain":
                continue
        text = getattr(item, "text", None)
        if isinstance(text, str) and text.strip():
            cleaned = sanitize_bot_lurking_text(text)
            if cleaned:
                parts.append(cleaned)
    return " ".join(" ".join(parts).split()).strip()[:160]


def _persist(state, stage, *, platform_ids=(), at=None, text=None):
    try:
        moment, identifiers = at if at is not None else state["now"](), tuple(platform_ids)
        kwargs = {"stage": stage, "at": moment, "platform_ids": identifiers}
        if stage == "send_returned":
            if text:
                kwargs["text"] = text
            if state.get("talk_value") is not None:
                kwargs["talk_value"] = state["talk_value"]
        def _mark():
            try:
                return state["admission"].mark_core_reply(
                    state["context"], state["event_id"], **kwargs,
                )
            except TypeError:
                return state["admission"].mark_core_reply(
                    state["context"], state["event_id"], stage=stage, at=moment, platform_ids=identifiers,
                )
        return _dispatch(state, _mark)
    except Exception as error:
        logger.warning("[CompanionV2] 核心群回复记录暂不可用 stage=%s error_type=%s",
                       stage, type(error).__name__)
        return None


def _log(state, stage):
    if state["mentioned"] or stage in state["logged_stages"]:
        return
    state["logged_stages"].add(stage)
    send_state = state["send_state"]
    decision = dict(state.get("participation") or {})
    laya = dict(state.get("laya") or {})
    laya_action = (laya.get("applied_decision") or {}).get("action", "not_applied")

    def record():
        try:
            if not state["admission"].mark_core_reply_logged(state["context"], state["event_id"], stage):
                return
        except Exception:
            return
        reason = decision.get("reason") or ("Laya 分类为 " + laya_action if laya_action != "not_applied"
                 else REASONS.get(state["reason"], state["reason"]))
        source = decision.get("source", "model") if decision.get("reason") else "laya" if laya_action != "not_applied" else "policy"
        logger.info("[CompanionV2] 非@群回复原因 event_ref=%s stage=%s trigger=%s reason=%s "
                    "reason_source=%s participation=%s laya_status=%s laya_action=%s send_state=%s platform_confirmed=false",
                    state["event_id"], stage, state["reason"],
                    json.dumps(reason, ensure_ascii=False), source, decision.get("mode", "pending"),
                    laya.get("status", "unavailable"), laya_action, send_state)

    _dispatch(state, record)


def _platform_ids(result):
    """Use only IDs actually returned by the send call, never event/input IDs."""
    if isinstance(result, Mapping):
        identifier = result.get("message_id")
        if identifier is None and isinstance(result.get("data"), Mapping):
            identifier = result["data"].get("message_id")
    else:
        identifier = getattr(result, "message_id", None)
    return (str(identifier),) if type(identifier) in (int, str) and str(identifier) else ()


def _is_core_delivery(event, state, *, streaming=False):
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if (not state["inflight"] or not isinstance(core, dict)
            or core.get("group_participation", {}).get("mode") == "skip"):
        return False
    getter = getattr(event, "get_result", None)
    try:
        result = getter() if callable(getter) else None
        name = getattr(getattr(result, "result_content_type", None), "name", "")
        if streaming and name == "STREAMING_RESULT":
            return True
        if not is_core_delivery_guard_active(event, core):
            return False
        if not callable(getter):
            return True
        if name in ("LLM_RESULT", "STREAMING_RESULT"):
            return True
        is_llm_result = getattr(result, "is_llm_result", None)
        return bool(is_llm_result()) if callable(is_llm_result) else False
    except Exception:
        return False


def _attach_observers(event, state):
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if isinstance(core, dict) and callable(core.get("_notify_part")):
        core["_group_part_observer"] = state.get("_observe_part")
    event.send = state["_send_wrapper"]
    if callable(state["_original_streaming"]):
        event.send_streaming = state["_streaming_wrapper"]


def prepare_core_reply_tracking(event, prepared, *, admission, now, reason="", mentioned=False, submit=None):
    """Attach after the authorization wrapper; bookkeeping never blocks a reply."""
    if not isinstance(prepared, Mapping):
        return None
    context, event_id = prepared.get("context"), prepared.get("event_id")
    if (not isinstance(context, TaskContext) or context.scope.kind is not ScopeKind.GROUP
            or not isinstance(event_id, str) or not event_id):
        return None
    state = event.get_extra(CORE_REPLY_TRACKING_EXTRA)
    raw_talk_value = prepared.get("group_talk_value")
    if raw_talk_value is None and isinstance(prepared.get("presentation_settings"), Mapping):
        raw_talk_value = prepared["presentation_settings"].get("group_talk_value")
    if not isinstance(state, dict):
        state = {"context": context, "event_id": event_id, "admission": admission, "now": now,
                 "laya": dict(prepared.get("laya_decision") or {}),
                 "reason": reason, "mentioned": bool(mentioned), "talk_value": raw_talk_value,
                 "inflight": False,
                 "send_state": "not_started", "send_attempts": 0, "send_returns": 0,
                 "unknown_sends": 0, "ambiguous_sends": 0, "send_failed": 0, "completed": False,
                 "streaming_depth": 0, "logged_stages": set(), "submit": submit,
                 "_record_queue": deque(), "_record_lock": Lock(), "_record_draining": False}
        state["_original_send"] = event.send
        state["_original_streaming"] = getattr(event, "send_streaming", None)

        def begin_send(*, at=None):
            state["completed"] = False
            state["send_attempts"] += 1
            state["send_state"] = _promote_send_state(state["send_state"], "started")
            _persist(state, "send_started", at=at)

        def send_returned(result, *, text=""):
            core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            if isinstance(core, dict) and core.get("denial_notified"):
                state["send_state"] = _promote_send_state(state["send_state"], "denied")
                _persist(state, "send_denied")
                return
            state["send_returns"] += 1
            state["send_state"] = _promote_send_state(state["send_state"], "returned")
            _persist(state, "send_returned", platform_ids=_platform_ids(result), text=text)

        def send_failed():
            core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            denied = isinstance(core, dict) and core.get("denial_notified")
            state["send_state"] = _promote_send_state(state["send_state"], "denied" if denied else "unknown")
            if not denied:
                state["unknown_sends"] += 1
            _persist(state, "send_denied" if denied else "send_unknown")

        def observe_part(stage, *, result=None, part=None):
            # Only real host sends reach this hook. A completed generation can
            # still have a late final bubble, deferred voice or tool attachment.
            if stage == "started":
                stream = state.get("_stream_observation")
                if isinstance(stream, dict):
                    stream["nested"] += 1
                state["_close_after_part"] = state["completed"]
                begin_send()
                return
            if stage == "returned":
                send_returned(result, text=_extract_sent_text(part))
            elif stage == "failed":
                state["send_failed"] += 1
                state["send_state"] = _promote_send_state(state["send_state"], "failed")
                _persist(state, "send_failed")
            elif stage == "ambiguous_ack":
                stream = state.get("_stream_observation")
                if isinstance(stream, dict) and not stream["nested"]:
                    stream["nested"] += 1
                    begin_send(at=stream.get("started_at"))
                state["ambiguous_sends"] = state.get("ambiguous_sends", 0) + 1
                state["send_state"] = _promote_send_state(state["send_state"], "ambiguous_ack")
                _persist(state, "send_ambiguous_ack")
            elif stage in {"unknown", "denied"}:
                send_failed()
            if state.pop("_close_after_part", False) or stage == "finished":
                finish_core_reply_tracking(event, log_completion=stage == "finished")

        state["_observe_part"] = observe_part

        async def observed_call(original, args, kwargs):
            core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            if isinstance(core, dict) and core.get("_group_part_observer"):
                return await original(*args, **kwargs)
            message = args[0] if args else kwargs.get("message")
            if not _is_core_delivery(event, state):
                return await original(*args, **kwargs)
            from .core_reply_presentation import present_core_reply_message
            presented = present_core_reply_message(event, message, from_stream=True)
            if presented is None:
                return None
            if presented is not message:
                if args:
                    args = (presented, *args[1:])
                else:
                    kwargs = {**kwargs, "message": presented}
            if not is_core_sendable_message(presented):
                return await original(*args, **kwargs)
            # after_message_sent closes one delivery phase. Tool loops can later
            # yield another real reply on this same event.
            stream = state.get("_stream_observation")
            if state["streaming_depth"] and isinstance(stream, dict):
                stream["nested"] += 1
            sent_text = _extract_sent_text(presented)
            begin_send()
            try:
                result = await original(*args, **kwargs)
            except BaseException:
                send_failed()
                raise
            send_returned(result, text=sent_text)
            return result

        async def observed_send(*args, **kwargs):
            return await observed_call(state["_original_send"], args, kwargs)

        async def observed_streaming(*args, **kwargs):
            if state["streaming_depth"] or not _is_core_delivery(event, state, streaming=True):
                return await state["_original_streaming"](*args, **kwargs)
            observed = {"nested": 0, "started_at": None, "text_parts": []}
            core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            attempts_before = core.get("send_attempts", 0) if isinstance(core, dict) else 0
            ambiguous_before = core.get("send_ambiguous_ack", 0) if isinstance(core, dict) else 0
            original_args, original_kwargs = list(args), dict(kwargs)
            generator = original_args[0] if original_args else original_kwargs.get("generator")
            if generator is not None and hasattr(generator, "__aiter__"):
                async def observed_chunks():
                    async for chunk in generator:
                        if observed["started_at"] is None and is_core_sendable_message(chunk):
                            observed["started_at"] = state["now"]()
                        piece = _extract_sent_text(chunk)
                        if piece and len("".join(observed["text_parts"])) < 160:
                            observed["text_parts"].append(piece)
                        yield chunk
                if original_args:
                    original_args[0] = observed_chunks()
                else:
                    original_kwargs["generator"] = observed_chunks()
            elif is_core_sendable_message(generator):
                observed["started_at"] = state["now"]()
                piece = _extract_sent_text(generator)
                if piece:
                    observed["text_parts"].append(piece)
            state["_stream_observation"] = observed
            state["streaming_depth"] += 1
            try:
                result = await state["_original_streaming"](*original_args, **original_kwargs)
            except BaseException:
                core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
                parts_only = isinstance(core, dict) and core.get("_stream_send_accounted_by_parts")
                attempted = (not isinstance(core, dict) or "_send_wrapper" not in core
                             or core.get("send_attempts", 0) > attempts_before)
                if not observed["nested"] and not parts_only:
                    if observed["started_at"] is not None and attempted:
                        begin_send(at=observed["started_at"])
                        send_failed()
                    else:
                        core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
                        if isinstance(core, dict) and core.get("denial_notified"):
                            state["send_state"] = "denied"
                            _persist(state, "send_denied")
                raise
            else:
                core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
                parts_only = isinstance(core, dict) and core.get("_stream_send_accounted_by_parts")
                attempted = (not isinstance(core, dict) or "_send_wrapper" not in core
                             or core.get("send_attempts", 0) > attempts_before)
                ambiguous_hit = isinstance(core, dict) and core.get("send_ambiguous_ack", 0) > ambiguous_before
                if not observed["nested"] and observed["started_at"] is not None and not parts_only and attempted:
                    begin_send(at=observed["started_at"])
                    if ambiguous_hit:
                        state["ambiguous_sends"] = state.get("ambiguous_sends", 0) + 1
                        state["send_state"] = _promote_send_state(state["send_state"], "ambiguous_ack")
                        _persist(state, "send_ambiguous_ack")
                    else:
                        streamed_text = " ".join(observed["text_parts"]).strip()[:160]
                        send_returned(result, text=streamed_text)
                return result
            finally:
                state["streaming_depth"] -= 1
                state.pop("_stream_observation", None)
                # AstrBot returns before after_message_sent on streaming replies.
                finish_core_reply_tracking(event)

        state["_send_wrapper"] = observed_send
        state["_streaming_wrapper"] = observed_streaming
        event.set_extra(CORE_REPLY_TRACKING_EXTRA, state)
    elif state["event_id"] != event_id or state["context"] != context:
        return None
    try:
        note_live = getattr(admission, "note_live_core_turn", None)
        if callable(note_live):
            note_live(context, event_id, active=True)
        at, instruction = now(), prepared.get("instruction", "")
        def _record_admission():
            try:
                return admission.record_core_reply(
                    context, event_id, instruction=instruction,
                    reason=reason, mentioned=mentioned, at=at,
                    continuation=(prepared.get("group_admission") or {}).get("continuation"),
                    talk_value=state.get("talk_value"),
                )
            except TypeError:
                return admission.record_core_reply(
                    context, event_id, instruction=instruction,
                    reason=reason, mentioned=mentioned, at=at,
                    continuation=(prepared.get("group_admission") or {}).get("continuation"),
                )
        _dispatch(state, _record_admission)
    except Exception as error:
        logger.warning("[CompanionV2] 核心群回复准入记录暂不可用 error_type=%s", type(error).__name__)
    _attach_observers(event, state)
    _log(state, "admitted")
    return state


def adopt_core_reply_tracking(event, *, admission, now, submit=None, prepared=None, reopen=False):
    """Keep group bookkeeping attached after a plugin instance is replaced."""
    state = event.get_extra(CORE_REPLY_TRACKING_EXTRA)
    if not isinstance(state, dict):
        return False
    state["admission"], state["now"], state["submit"] = admission, now, submit
    if isinstance(prepared, Mapping):
        state["laya"] = dict(prepared.get("laya_decision") or {})
        group = prepared.get("group_admission") or {}
        state["reason"] = group.get("reason") or state.get("reason", "")
        state["mentioned"] = bool(group.get("mentioned", state.get("mentioned", False)))
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if (isinstance(core, dict) and not core.get("send_attempts")
            and not core.get("send_unknown") and not core.get("send_ambiguous_ack")):
        state["completed"] = False
        state["send_state"] = "not_started"
        state["send_attempts"] = 0
        state["send_returns"] = 0
        state["unknown_sends"] = 0
        state["ambiguous_sends"] = 0
        state["send_failed"] = 0
        if reopen and not state["inflight"]:
            state["inflight"] = True
            _persist(state, "inflight")
    _attach_observers(event, state)
    return True


def mark_core_reply_inflight(event):
    state = event.get_extra(CORE_REPLY_TRACKING_EXTRA)
    if not isinstance(state, dict) or state["completed"]:
        return None
    if not state["inflight"]:
        state["inflight"] = True
        _persist(state, "inflight")
    return state


def activate_core_reply_tracking(event):
    """Re-arm the optional observer after the core guard re-arms each result."""
    from .core_reply import _is_core_reply_result, is_core_reply_delivery_closed
    if not _is_core_reply_result(event) or is_core_reply_delivery_closed(event):
        return
    state = event.get_extra(CORE_REPLY_TRACKING_EXTRA)
    if not isinstance(state, dict):
        return
    _attach_observers(event, state)


def observe_core_reply_tool_delivery(event, stage, result=None, *, continuing=False):
    """Observe a native tool's direct context send without sending through event."""
    try:
        state = event.get_extra(CORE_REPLY_TRACKING_EXTRA)
        if not isinstance(state, dict):
            return None
        if stage == "started":
            state["inflight"] = True
            state["completed"] = False
            state["send_attempts"] += 1
            state["send_state"] = _promote_send_state(state["send_state"], "started")
            _persist(state, "send_started")
            return None
        if stage == "returned":
            state["send_returns"] += 1
            state["send_state"] = _promote_send_state(state["send_state"], "returned")
            _persist(state, "send_returned", platform_ids=_platform_ids(result))
        elif stage == "ambiguous_ack":
            state["ambiguous_sends"] = state.get("ambiguous_sends", 0) + 1
            state["send_state"] = _promote_send_state(state["send_state"], "ambiguous_ack")
            _persist(state, "send_ambiguous_ack")
            if continuing:
                return None
        elif stage == "unknown":
            state["unknown_sends"] += 1
            state["send_state"] = _promote_send_state(state["send_state"], "unknown")
            _persist(state, "send_unknown")
        elif stage == "denied":
            state["send_state"] = _promote_send_state(state["send_state"], "denied")
            _persist(state, "send_denied")
        elif stage == "failed":
            state["send_failed"] += 1
            state["send_state"] = _promote_send_state(state["send_state"], "failed")
            _persist(state, "send_failed")
        else:
            return None
        if continuing:
            return None
        return finish_core_reply_tracking(event)
    except Exception as error:
        logger.warning("[CompanionV2] 核心工具发送记录暂不可用 stage=%s error_type=%s",
                       stage, type(error).__name__)
        return None


def observe_core_group_participation(event, decision):
    """Queue the role's native choice on the same FIFO as send observations."""
    state = event.get_extra(CORE_REPLY_TRACKING_EXTRA)
    if isinstance(state, dict):
        state["participation"] = dict(decision)
        frozen = dict(decision)
        origin = {key: frozen[key] for key in ("source", "decision_action", "wait_until") if frozen.get(key)}
        _dispatch(state, lambda: state["admission"].mark_core_participation(
            state["context"], state["event_id"], mode=frozen["mode"], reason=frozen["reason"],
            act=frozen["act"], signature=frozen["signature"], **origin))


def finish_core_reply_tracking(event, *, log_completion=True):
    """Close the phase using observed send outcomes, not _has_send_oper."""
    state = event.get_extra(CORE_REPLY_TRACKING_EXTRA)
    if not isinstance(state, dict):
        return None
    if not state["completed"]:
        state["completed"] = True
        try:
            note_live = getattr(state.get("admission"), "note_live_core_turn", None)
            if callable(note_live):
                note_live(state["context"], state["event_id"], active=False)
        except Exception:
            pass
        _persist(state, "completed")
    if log_completion:
        _log(state, "completed")
    return {key: state[key] for key in (
        "event_id", "send_state", "send_attempts", "send_returns",
        "unknown_sends", "ambiguous_sends", "send_failed",
    )}
