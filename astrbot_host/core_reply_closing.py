"""Run the deterministic private closing guard before AstrBot wakes its reply model.

The guard is intentionally pre-model and side-effect free: it reads the already
authorized native dialogue and the per-window reply settings, then either returns
``suppress_reply=True`` or leaves the ordinary core path untouched.  It never
calls a model, sends, writes storage or decides identity.  A missing application,
history, clock or configuration always fails open (reply continues), because a
stale read must never turn into silence.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
import logging
import math
from time import perf_counter

from companion_v2.conversation import private_closing
from companion_v2.conversation.native_history import dialogue
from companion_v2.conversation.reply_settings import GROUP
from companion_v2.conversation.text_processing import has_closing_tag, strip_internal_expression_protocol
from companion_v2.conversation.voice_reply import strip_voice_markup
from companion_v2.decision.prompt import (
    PRIVATE_CLOSING_CHOICES,
    private_closing_question,
    render_private_closing_state,
)
from companion_v2.execution.models import TaskContext, digest, require, stamp


logger = logging.getLogger(__name__)
_PRESENTATION_PREFIX = GROUP + "."
_CLOSING_TAG_META_PREFIX = "conversation.private_closing.tag.v1:"
_HEAVY_CONTENT = frozenset({"Image", "Record", "Video", "File", "Forward", "Node", "Nodes", "Json"})


def _closing_tag_key(context):
    return _CLOSING_TAG_META_PREFIX + digest(context.key)


def record_assistant_closing(runtime, context, *, reply_text, at=None, explicit_closing=None):
    """Persist a bounded closing-tag marker when the reply carries <pc_closing/> or <pc_meta> closing=true."""
    if runtime is None or not isinstance(context, TaskContext) or not isinstance(reply_text, str):
        return False
    if explicit_closing is False:
        return False
    if explicit_closing is None and not has_closing_tag(reply_text):
        return False
    if not private_closing.role_closed(reply_text, explicit_closing=bool(explicit_closing)):
        return False
    visible = strip_voice_markup(strip_internal_expression_protocol(reply_text)).strip()
    if not visible:
        return False
    when = at if isinstance(at, datetime) else datetime.now(timezone.utc)
    payload = json.dumps(
        {"at": stamp(when), "text_digest": digest(" ".join(visible.split()))},
        ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    )
    with runtime.transaction() as connection:
        connection.execute(
            """INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
               ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
            (_closing_tag_key(context), payload),
        )
    return True


def _apply_recorded_closing_marker(application, context, recent):
    """Attach closing_tag=True onto the latest assistant turn when its stored marker matches."""
    runtime = getattr(application, "runtime", None)
    if runtime is None or not recent:
        return recent
    try:
        row = runtime.read_one(
            "SELECT value FROM runtime_metadata WHERE key = ?",
            (_closing_tag_key(context),),
        )
        if row is None:
            return recent
        marker = json.loads(row["value"])
    except Exception:
        return recent
    if not isinstance(marker, dict) or not marker.get("text_digest"):
        return recent
    items = [dict(item) if isinstance(item, dict) else item for item in recent]
    for index in range(len(items) - 1, -1, -1):
        entry = items[index]
        if isinstance(entry, dict) and entry.get("speaker") == "assistant":
            clean = strip_voice_markup(strip_internal_expression_protocol(str(entry.get("text") or ""))).strip()
            if clean and digest(" ".join(clean.split())) == marker["text_digest"]:
                entry["closing_tag"] = True
            break
    return items


def _has_heavy_content(event):
    """True for an image/audio/video/file/forward part, never for At/Reply/Face."""
    from .core_reply_forwards import get_parsed_forwards

    if get_parsed_forwards(event) is not None:
        return True
    kinds = set()
    for part in getattr(getattr(event, "message_obj", None), "message", ()) or ():
        part_type = getattr(part, "type", None)
        kinds.add(getattr(part_type, "value", part_type))
    return bool(kinds & _HEAVY_CONTENT)


def _read_dialogue(application, context, at, *, limit: int | None = None, max_chars: int | None = None):
    messages = getattr(application, "messages", None)
    if messages is None:
        raise RuntimeError("private closing guard has no message owner")
    require(messages.tasks.authorize_context(context, action="conversation.reply", observed_at=at))
    if limit is None or max_chars is None:
        from .core_reply_decision import resolve_application_decision_context_limits

        ctx_limits = resolve_application_decision_context_limits(application, context)
        eff_private = max(6, int(ctx_limits.get("private_messages") or 6))
        eff_chars = max(360, int(ctx_limits.get("private_msg_chars") or 360))
        resolved_limit = max(8, eff_private + 2) if limit is None else max(1, int(limit))
        resolved_max_chars = (
            max(4000, eff_private * max(480, eff_chars + 120))
            if max_chars is None
            else max(256, int(max_chars))
        )
    else:
        resolved_limit = max(1, int(limit))
        resolved_max_chars = max(256, int(max_chars))
    return dialogue(messages, context, at, limit=resolved_limit, max_chars=resolved_max_chars)


def _settings(application, context, at):
    owner = getattr(application, "reply_settings", None)
    if owner is None:
        raise RuntimeError("private closing guard has no reply settings owner")
    snapshot = owner.snapshot(context.actor, context, at)
    values = {key.removeprefix(_PRESENTATION_PREFIX): value
              for key, value in snapshot.values.items()}
    return private_closing.Settings.from_values(values)


def _prepare_private_closing_with_recent(event, prepared, *, application, now=None, recent_dialogue=None):
    """Run the deterministic private closing guard and also return the recent dialogue slice."""
    started = perf_counter()
    result = {
        "status": "skipped", "reason": "not_private", "suppress_reply": False,
        "action": "reply", "last_reply_at": None, "categories": (),
        "last_assistant_closing": False, "prior_user_closing": False,
        "window_seconds": None, "instruction": "",
    }
    if not isinstance(prepared, dict):
        return result, ()
    if prepared.get("channel") != "private":
        prepared["private_closing"] = result
        return result, ()
    context = prepared.get("context")
    if application is None or not isinstance(context, TaskContext):
        result.update(reason="application_unavailable", elapsed_ms=_elapsed(started))
        prepared["private_closing"] = result
        _log(prepared, result)
        return result, ()
    native = prepared.get("native_input")
    at = getattr(native, "at", None)
    if not isinstance(at, datetime):
        at = now() if callable(now) else datetime.now(timezone.utc)
    runtime = getattr(application, "runtime", None)
    read_snapshot = getattr(runtime, "read_snapshot", None)

    def _read_inputs():
        try:
            settings_val = _settings(application, context, at)
        except Exception as error:
            return None, None, ("settings_unavailable", type(error).__name__)
        if not settings_val.enabled:
            return settings_val, (), None
        try:
            recent_val = _apply_recorded_closing_marker(
                application,
                context,
                recent_dialogue if recent_dialogue is not None
                else _read_dialogue(application, context, at),
            )
        except Exception as error:
            return settings_val, None, ("history_unavailable", type(error).__name__)
        return settings_val, recent_val, None

    if callable(read_snapshot):
        with read_snapshot():
            settings, recent, failure = _read_inputs()
    else:
        settings, recent, failure = _read_inputs()
    if failure is not None:
        reason, detail = failure
        result.update(reason=reason, elapsed_ms=_elapsed(started), detail=detail)
        prepared["private_closing"] = result
        _log(prepared, result)
        return result, ()
    if not settings.enabled:
        result.update(status="ok", reason="disabled", elapsed_ms=_elapsed(started),
                      window_seconds=settings.window_seconds)
        prepared["private_closing"] = result
        _log(prepared, result)
        return result, ()
    text = str(prepared.get("text") or getattr(native, "text", "") or "")
    bundle = prepared.get("laya_turn_bundle")
    if bundle is None and event is not None:
        from .turn_intent_router import get_event_turn_intent_bundle

        bundle = get_event_turn_intent_bundle(event)
    decision_kwargs = {"current_text": text, "at": at, "has_media": _has_heavy_content(event)}
    if bundle is not None:
        decision_kwargs["turn_intent_bundle"] = bundle
    decision = private_closing.closing_decision(settings, recent, **decision_kwargs)
    instruction = private_closing.closing_instruction(settings, decision)
    result = {**decision, "status": "ok", "instruction": instruction,
              "elapsed_ms": _elapsed(started)}
    if instruction:
        prepared["prompt_instruction"] = (
            str(prepared.get("prompt_instruction") or "") + "\n\n" + instruction).strip()
    prepared["private_closing"] = result
    _log(prepared, result)
    return result, recent


def prepare_private_closing_decision(event, prepared, *, application, now=None, recent_dialogue=None):
    """Return the pre-model closing decision and append its optional guidance.

    The caller merges ``suppress_reply`` with the ordinary decision result and
    owns the actual default-reply suppression, ledger row and presence cleanup.
    """
    result, _ = _prepare_private_closing_with_recent(
        event, prepared, application=application, now=now, recent_dialogue=recent_dialogue,
    )
    return result


_DEFAULT_PREPARE_PRIVATE_CLOSING_DECISION = prepare_private_closing_decision


CLOSING_LAYA_MAX_CHARS = 64
CLOSING_LAYA_MIN_CONFIDENCE = 0.75
CLOSING_LAYA_TIMEOUT_SECONDS = 1.0


async def evaluate_closing_laya_semantic(
    current_text: str,
    *,
    recent_dialogue=(),
    last_assistant_closing: bool = False,
    prior_user_closing: bool = False,
    laya_service=None,
    min_confidence: float = CLOSING_LAYA_MIN_CONFIDENCE,
    timeout_seconds: float = CLOSING_LAYA_TIMEOUT_SECONDS,
) -> dict:
    """Optional lightweight Laya check for colloquial private conversation endings.

    Preserves the core safety invariant: never silences questions, long messages,
    or the user's first closing before the assistant has closed.
    """
    text = str(current_text or "").strip()
    if not text or len(text) > CLOSING_LAYA_MAX_CHARS or "?" in text or "？" in text:
        return {"status": "skipped", "suppress_reply": False, "intent": "continue_chat", "reason": "not_short_closing_candidate"}
    if not (last_assistant_closing or prior_user_closing):
        return {"status": "skipped", "suppress_reply": False, "intent": "continue_chat", "reason": "no_prior_closing"}
    classify_fn = getattr(laya_service, "classify_questions", None)
    if not callable(classify_fn):
        return {"status": "skipped", "suppress_reply": False, "intent": "continue_chat", "reason": "laya_unavailable"}
    try:
        from .core_reply_decision import resolve_service_decision_context_limits

        ctx_limits = (
            resolve_service_decision_context_limits(laya_service)
            if (getattr(laya_service, "context_limits", None) is not None
                or getattr(laya_service, "store", None) is not None)
            else None
        )
        state = render_private_closing_state(
            text,
            recent_dialogue=recent_dialogue,
            last_assistant_closing=last_assistant_closing,
            context_limits=ctx_limits,
        )
        questions = private_closing_question()
        result = await asyncio.wait_for(
            classify_fn(
                state,
                questions,
                logical_source="private_closing",
                timeout_seconds=timeout_seconds,
            ),
            timeout=max(0.2, float(timeout_seconds) + 0.2),
        )
    except asyncio.CancelledError:
        raise
    except Exception as error:
        logger.debug("[CompanionV2] 私聊收尾 Laya 语义判断降级 error_type=%s", type(error).__name__)
        return {"status": "skipped", "suppress_reply": False, "intent": "continue_chat", "reason": "laya_error"}
    if not isinstance(result, dict) or result.get("status") != "ok":
        return {"status": "skipped", "suppress_reply": False, "intent": "continue_chat", "reason": "laya_skipped"}
    answer = (result.get("answers") or {}).get("private_closing_intent")
    if not isinstance(answer, dict):
        return {"status": "skipped", "suppress_reply": False, "intent": "continue_chat", "reason": "laya_invalid"}
    intent = str(answer.get("choice") or "").strip()
    if intent not in PRIVATE_CLOSING_CHOICES:
        return {"status": "skipped", "suppress_reply": False, "intent": "continue_chat", "reason": "laya_invalid"}
    raw_conf = answer.get("answer_confidence")
    confidence = (
        float(raw_conf)
        if type(raw_conf) in (int, float) and not isinstance(raw_conf, bool) and math.isfinite(raw_conf)
        else None
    )
    should_suppress = (
        intent in ("natural_close", "soft_ack_close")
        and (confidence is None or confidence >= float(min_confidence))
    )
    return {
        "status": "ok",
        "suppress_reply": should_suppress,
        "intent": intent,
        "confidence": confidence,
        "reason": "laya_natural_closing" if should_suppress else f"laya_{intent}",
    }


async def prepare_private_closing_decision_async(
    event,
    prepared,
    *,
    application,
    now=None,
    laya_service=None,
    recent_dialogue=None,
):
    """Run deterministic closing guard first, then optional Laya semantic check on colloquial endings."""
    if prepare_private_closing_decision is _DEFAULT_PREPARE_PRIVATE_CLOSING_DECISION:
        result, recent = await asyncio.to_thread(
            _prepare_private_closing_with_recent,
            event,
            prepared,
            application=application,
            now=now,
            recent_dialogue=recent_dialogue,
        )
    else:
        call_kwargs = {"application": application, "now": now}
        if recent_dialogue is not None:
            call_kwargs["recent_dialogue"] = recent_dialogue
        result = await asyncio.to_thread(
            prepare_private_closing_decision,
            event,
            prepared,
            **call_kwargs,
        )
        recent = recent_dialogue if recent_dialogue is not None else ()
    if (
        result.get("status") != "ok"
        or result.get("suppress_reply")
        or result.get("reason") == "disabled"
        or _has_heavy_content(event)
    ):
        return result
    if not (result.get("last_assistant_closing") or result.get("prior_user_closing")):
        return result
    from companion_v2.decision.turn_intent_bundle import coerce_turn_intent_bundle
    bundle = coerce_turn_intent_bundle(prepared.get("laya_turn_bundle")) if isinstance(prepared, dict) else None
    if (bundle is not None and bundle.is_laya_bundle and bundle.has_head("private_closing_intent")) or result.get("reason") in (
        "laya_bundle_continue",
        "laya_bundle_playful_goodnight",
    ):
        return result
    context = prepared.get("context") if isinstance(prepared, dict) else None
    service = laya_service
    if service is None and application is not None and isinstance(context, TaskContext):
        resolver = getattr(application, "laya_decision_resolver", None)
        if callable(resolver):
            try:
                service = resolver(context)
            except Exception:
                service = None
    if service is None:
        return result
    native = prepared.get("native_input")
    text = str(prepared.get("text") or getattr(native, "text", "") or "")
    semantic = await evaluate_closing_laya_semantic(
        text,
        recent_dialogue=recent,
        last_assistant_closing=bool(result.get("last_assistant_closing")),
        prior_user_closing=bool(result.get("prior_user_closing")),
        laya_service=service,
    )
    if semantic.get("suppress_reply"):
        updated = {
            **result,
            "suppress_reply": True,
            "action": "silent",
            "reason": "laya_natural_closing",
            "laya_closing": semantic,
        }
        prepared["private_closing"] = updated
        _log(prepared, updated)
        return updated
    if semantic.get("status") == "ok":
        result["laya_closing"] = semantic
    return result


def _elapsed(started):
    return round((perf_counter() - started) * 1000)


def _log(prepared, result):
    line = ("[CompanionV2] 私聊收尾判断 event_ref=%s turn_id=%s status=%s action=%s "
            "reason=%s last_reply_at=%s categories=%s elapsed_ms=%s")
    fields = (
        prepared.get("event_ref"), prepared.get("turn_id"), result.get("status"),
        result.get("action"), result.get("reason"), result.get("last_reply_at"),
        ",".join(result.get("categories") or ()) or "-", result.get("elapsed_ms", 0),
    )
    if result.get("suppress_reply") or result.get("last_assistant_closing") or result.get("prior_user_closing"):
        logger.info(line, *fields)
    else:
        logger.debug(line, *fields)
