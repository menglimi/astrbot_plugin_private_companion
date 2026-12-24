"""Send literal group repeat actions through the authorized AstrBot event."""

import asyncio
from io import BytesIO
import logging
import math
from pathlib import Path

from astrbot.api.event import MessageEventResult
from astrbot.core.message.components import Image, Plain
from PIL import Image as PillowImage

from companion_v2.conversation.group_interjection import REPEAT_FOLLOW, REPEAT_INTERRUPT
from companion_v2.conversation.group_timing import clean_group_text, repeat_burst, repeat_signature
from companion_v2.conversation.native_participation import _speech_record
from companion_v2.conversation.participation import group_participation_settings
from companion_v2.conversation.repeat_actions import GroupRepeatActions
from companion_v2.decision.prompt import (
    GROUP_REPEAT_WORTHY_CHOICES,
    group_repeat_worthy_question,
    render_group_repeat_worthy_state,
)
from companion_v2.execution.models import TaskError, require, stamp


logger = logging.getLogger(__name__)
MAX_IMAGE_BYTES = 20 * 1024 * 1024
GROUP_REPEAT_LAYA_MIN_CONFIDENCE = 0.7
GROUP_REPEAT_LAYA_TIMEOUT_SECONDS = 1.0


async def evaluate_group_repeat_worthiness(
    text: str,
    *,
    planned_action: str = "follow",
    visible=(),
    laya_service=None,
    turn_intent_bundle=None,
    min_confidence: float = GROUP_REPEAT_LAYA_MIN_CONFIDENCE,
    timeout_seconds: float = GROUP_REPEAT_LAYA_TIMEOUT_SECONDS,
) -> dict:
    """Optional lightweight Laya meme/repeat-worthiness check before sending a repeat.

    Consumes a fresh piggybacked ``TurnIntentBundle.group_repeat_worthy`` with 0 extra RTT
    when available; skips repeats of serious, sad, urgent, or error-log bursts
    (``skip_serious``), while silently falling back to ``allow=True`` on unavailability.
    """
    if turn_intent_bundle is not None:
        from companion_v2.decision.turn_intent_bundle import coerce_turn_intent_bundle

        coerced = coerce_turn_intent_bundle(turn_intent_bundle)
        if (
            coerced is not None
            and coerced.has_head("group_repeat_worthy")
            and coerced.group_repeat_worthy in GROUP_REPEAT_WORTHY_CHOICES
        ):
            verdict = coerced.group_repeat_worthy
            confidence = coerced.confidence_for("group_repeat_worthy")
            skip = verdict == "skip_serious" and (confidence is None or confidence >= float(min_confidence))
            return {"status": "ok", "verdict": verdict, "allow": not skip, "confidence": confidence, "source": "laya_bundle"}
    classify_fn = getattr(laya_service, "classify_questions", None)
    if not callable(classify_fn):
        return {"status": "skipped", "verdict": "join_meme", "allow": True, "confidence": None}
    recent_lines = [
        str(item.get("text") or "").strip()
        for item in (visible or ())[-6:]
        if isinstance(item, dict) and str(item.get("text") or "").strip()
    ]
    try:
        state = render_group_repeat_worthy_state(
            text, planned_action=planned_action, recent_lines=recent_lines,
        )
        questions = group_repeat_worthy_question()
        result = await asyncio.wait_for(
            classify_fn(
                state,
                questions,
                logical_source="group_repeat",
                timeout_seconds=timeout_seconds,
            ),
            timeout=max(0.2, float(timeout_seconds) + 0.2),
        )
    except asyncio.CancelledError:
        raise
    except Exception as error:
        logger.debug("[CompanionV2] 群复读 Laya 玩梗判断降级 error_type=%s", type(error).__name__)
        return {"status": "skipped", "verdict": "join_meme", "allow": True, "confidence": None}
    if not isinstance(result, dict) or result.get("status") != "ok":
        return {"status": "skipped", "verdict": "join_meme", "allow": True, "confidence": None}
    answer = (result.get("answers") or {}).get("group_repeat_worthy")
    if not isinstance(answer, dict):
        return {"status": "skipped", "verdict": "join_meme", "allow": True, "confidence": None}
    verdict = str(answer.get("choice") or "").strip()
    if verdict not in GROUP_REPEAT_WORTHY_CHOICES:
        return {"status": "skipped", "verdict": "join_meme", "allow": True, "confidence": None}
    raw_conf = answer.get("answer_confidence")
    confidence = (
        float(raw_conf)
        if type(raw_conf) in (int, float) and not isinstance(raw_conf, bool) and math.isfinite(raw_conf)
        else None
    )
    skip = verdict == "skip_serious" and (confidence is None or confidence >= float(min_confidence))
    return {"status": "ok", "verdict": verdict, "allow": not skip, "confidence": confidence}


def interrupt_image(path):
    """Use only the administrator's configured, readable local image."""
    if not path:
        return None
    try:
        source = Path(path.strip()).expanduser()
        with source.open("rb") as stream:
            payload = stream.read(MAX_IMAGE_BYTES + 1)
        if not payload or len(payload) > MAX_IMAGE_BYTES:
            return None
        with PillowImage.open(BytesIO(payload)) as image:
            if image.format not in {"PNG", "JPEG", "GIF", "WEBP", "BMP"}:
                return None
            image.verify()
        return Image.fromBytes(payload)
    except (OSError, ValueError, SyntaxError, PillowImage.DecompressionBombError):
        return None


def _observe(operation, *args, **kwargs):
    """Optional receipts must not prevent an already authorized literal send."""
    try:
        return operation(*args, **kwargs)
    except Exception as error:
        logger.warning("[CompanionV2] 群复读记录降级 error_type=%s", type(error).__name__)
        return None


def _other_speech_count(participation, context, native, settings, at):
    visible, turns = participation.admission.native_participation_history(
        context, native.instruction, at=at, max_age_hours=max(48, settings["group_context_max_age_hours"]))
    # The action store reserves repeat sends, including unknown outcomes. Count
    # other native replies here so successful repeats do not consume quota twice.
    record = _speech_record(tuple(turn for turn in turns if turn.get("reason") != "repeat"), visible, at=at,
        policy=participation._interjection_policy(settings, {}), timezone_name=participation.messages.timezone_name)
    return visible, record["used_today"]


async def receive_group_repeat(controller, event, target, admission, *, prepared=None):
    """No LLM request: send one original line or one configured interruption."""
    if prepared is None:
        prepared = require(await controller.prepare_core_reply(event, target, group_admission=admission))
    context, native = prepared["context"], prepared["native_input"]
    session = controller.session
    participation = session.application.tools.group_participation
    settings = await asyncio.to_thread(group_participation_settings, participation.runtime, context)
    from companion_v2.role_work.life.rest_gate import group_sleep_mute_decision
    sleep_mute = await asyncio.to_thread(
        group_sleep_mute_decision,
        participation.runtime,
        context,
        now=controller.now(),
        mute_enabled=settings["sleep_mute_group_enabled"],
        allow_wake=settings["sleep_mute_group_allow_wake"],
        mentioned=False,
        text=clean_group_text(native.text),
    )
    if sleep_mute["muted"]:
        logger.info(
            "[CompanionV2] 角色睡眠中，群复读静默跳过 event_ref=%s source=%s",
            native.event_id, sleep_mute.get("sleep_source") or "sleep",
        )
        return {
            "action": "skip",
            "state": "skipped",
            "reason": sleep_mute["reason"],
        }
    visible, used_today = await asyncio.to_thread(
        _other_speech_count, participation, context, native, settings, native.at,
    )
    text = clean_group_text(native.text)
    current = {"kind": "member", "speaker_id": context.actor.principal.native_account_id,
               "received_at": stamp(native.at), "text": text, "event_id": native.event_id}
    visible = (*visible, current) if current not in visible else visible
    burst = repeat_burst(repeat_signature(text), visible, at=native.at,
                         window_seconds=settings["group_repeat_window_seconds"])
    actions = GroupRepeatActions(participation.runtime)
    operation = await asyncio.to_thread(
        actions.plan, context, native.event_id, text, at=native.at, burst=burst, settings=settings,
        used_today=used_today, timezone_name=participation.messages.timezone_name,
    )
    if operation["state"] != "planned":
        return {"action": operation["action"], "state": operation["state"], "reason": operation["reason"]}
    turn_bundle = prepared.get("laya_turn_bundle") if isinstance(prepared, dict) else None
    laya_resolver = getattr(session.application, "laya_decision_resolver", None)
    laya_service = None
    if callable(laya_resolver):
        try:
            laya_service = laya_resolver(context)
        except Exception:
            laya_service = None
    if turn_bundle is not None or laya_service is not None:
        worthiness = await evaluate_group_repeat_worthiness(
            text,
            planned_action=operation["action"],
            visible=visible,
            laya_service=laya_service,
            turn_intent_bundle=turn_bundle,
        )
        if not worthiness.get("allow", True):
            await asyncio.to_thread(
                _observe, actions.skip, context, native.event_id, reason="laya_repeat_skip_serious",
            )
            logger.info(
                "[CompanionV2] 群复读经 Laya 语义过滤跳过 event_ref=%s action=%s verdict=%s",
                native.event_id, operation["action"], worthiness.get("verdict"),
            )
            return {
                "action": operation["action"],
                "state": "skipped",
                "reason": "laya_repeat_skip_serious",
                "laya_verdict": worthiness.get("verdict"),
            }
    image = await asyncio.to_thread(interrupt_image, operation["image_path"])
    if operation["image_path"] and image is None:
        logger.info("[CompanionV2] 群复读打断图不可用，采用配置的打断语 event_ref=%s", native.event_id)
    message = MessageEventResult(chain=[image] if image is not None else [Plain(operation["text"])])
    ledger = participation.admission
    await asyncio.to_thread(
        _observe, ledger.record_core_reply, context, native.event_id,
        instruction=native.instruction, reason="repeat", mentioned=False, at=native.at,
    )
    await asyncio.to_thread(
        _observe, ledger.mark_core_participation, context, native.event_id, mode="reply",
        reason=operation["reason"],
        act=REPEAT_FOLLOW if operation["action"] == "follow" else REPEAT_INTERRUPT,
        signature=operation["signature"],
    )
    require(await controller.authorize_core_reply(event, target, prepared))
    _, used_today = await asyncio.to_thread(
        _other_speech_count, participation, context, native, settings, controller.now(),
    )
    if not await asyncio.to_thread(
        actions.begin, context, native.event_id,
        used_today=used_today, limit=settings["group_interject_max_daily"],
    ):
        saved = await asyncio.to_thread(actions.read, context, native.event_id)
        return {"action": saved["action"], "state": saved["state"], "reason": saved["reason"]}
    await asyncio.to_thread(
        _observe, ledger.mark_core_reply, context, native.event_id, stage="send_started", at=controller.now(),
    )
    try:
        await event.send(message)
    except BaseException as error:
        await asyncio.to_thread(_observe, actions.finish, context, native.event_id, state="unknown")
        await asyncio.to_thread(
            _observe, ledger.mark_core_reply, context, native.event_id, stage="send_unknown", at=controller.now(),
        )
        await asyncio.to_thread(
            _observe, ledger.mark_core_reply, context, native.event_id, stage="completed", at=controller.now(),
        )
        if isinstance(error, Exception):
            raise TaskError("group_repeat_send_unknown", "repeat send outcome is unknown; it will not be replayed") from error
        raise
    courtesy = getattr(session, "group_courtesy", None)
    if courtesy is not None:
        courtesy.note_sent(event)
    await asyncio.to_thread(_observe, actions.finish, context, native.event_id, state="returned")
    await asyncio.to_thread(
        _observe, ledger.mark_core_reply, context, native.event_id, stage="send_returned", at=controller.now(),
    )
    await asyncio.to_thread(
        _observe, ledger.mark_core_reply, context, native.event_id, stage="completed", at=controller.now(),
    )
    observer = session.core_reply_observations
    if observer is not None:
        # observer.output schedules an asyncio task on the running loop; keep it on the loop thread.
        _observe(observer.output, prepared, "" if image is not None else operation["text"], state="send_returned")
    logger.info("[CompanionV2] 群复读动作 event_ref=%s action=%s media=%s send_state=returned platform_confirmed=false",
                native.event_id, operation["action"], "image" if image is not None else "text")
    return {"action": operation["action"], "state": "returned", "reason": operation["reason"],
            "media": "image" if image is not None else "text"}
