"""Connect model-authored reaction intent to the authorized native sender."""

import asyncio
import base64
from collections import OrderedDict
import inspect
import logging
import math
import time

from astrbot.core.message.components import Image, Plain
from astrbot.core.message.message_event_result import MessageChain

from companion_v2.conversation.multimodal_gate import (
    evaluate_sticker_gate,
    evaluate_sticker_turn_gate,
    resolve_gate_engine,
)
from companion_v2.decision.turn_intent_bundle import coerce_turn_intent_bundle
from companion_v2.execution.models import TaskError
from companion_v2.conversation.voice_reply import VoiceReplyPolicy, is_minimal_persona_mode, separate_spoken
from companion_v2.expression.reactions import (
    CONCURRENT_REVIEW_BATCH_SIZE,
    DECISION_REVIEW_MAX_TIMEOUT_SECONDS,
    MAX_REVIEW_ATTEMPTS,
)
from companion_v2.expression.reply_intent import (
    INSTRUCTION, TURN_INSTRUCTION, authored_reply_decision, extract_reply_intent,
    extract_reply_reaction_meta, reply_context_intent,
)
from .core_reply import CORE_REPLY_CONTEXT_EXTRA


logger = logging.getLogger(__name__)
REACTION_RETRIEVAL_TIMEOUT_MARGIN_SECONDS = 5.0
DEFAULT_POST_TTS_REACTION_TAIL_WAIT_SECONDS = 6.0
DEFAULT_DEFERRED_REACTION_MAX_WAIT_SECONDS = 14.0
DEFAULT_DEFERRED_REACTION_STALENESS_SECONDS = 18.0
_GROUP_TURN_EPOCH_MAX_KEYS = 512
_GROUP_TURN_EPOCHS: OrderedDict[str, tuple[int, str]] = OrderedDict()
_GROUP_TURN_EPOCH_SEQ = 0
_SESSION_TURN_EPOCHS: OrderedDict[str, tuple[int, str]] = OrderedDict()
_SESSION_TURN_EPOCH_SEQ = 0


def record_session_turn_epoch(event, turn_id: str) -> int:
    """Advance the monotonic per-session turn epoch for cross-turn ordering."""
    global _SESSION_TURN_EPOCH_SEQ
    umo = _reaction_event_umo(event)
    if not umo:
        return 0
    cleaned_turn = str(turn_id or "").strip()
    existing = _SESSION_TURN_EPOCHS.get(umo)
    if existing is not None and cleaned_turn and existing[1] == cleaned_turn:
        _SESSION_TURN_EPOCHS.move_to_end(umo)
        return existing[0]
    _SESSION_TURN_EPOCH_SEQ += 1
    _SESSION_TURN_EPOCHS[umo] = (_SESSION_TURN_EPOCH_SEQ, cleaned_turn)
    _SESSION_TURN_EPOCHS.move_to_end(umo)
    while len(_SESSION_TURN_EPOCHS) > _GROUP_TURN_EPOCH_MAX_KEYS:
        _SESSION_TURN_EPOCHS.popitem(last=False)
    return _SESSION_TURN_EPOCH_SEQ


def current_session_turn_epoch(event) -> tuple[int, str]:
    umo = _reaction_event_umo(event)
    if not umo:
        return (0, "")
    return _SESSION_TURN_EPOCHS.get(umo, (0, ""))


def is_session_turn_epoch_superseded(event, *, epoch: int, turn_id: str = "") -> bool:
    """Return True when a newer user turn started on this session after ``epoch``."""
    if int(epoch or 0) <= 0:
        return False
    cur_epoch, cur_turn = current_session_turn_epoch(event)
    cleaned_turn = str(turn_id or "").strip()
    return cur_epoch > int(epoch) and (not cleaned_turn or cur_turn != cleaned_turn)


def is_deferred_bubble_superseded(event, core, part) -> bool:
    """Guard delayed post-reply stickers & trailing bubbles against frame-stealing."""
    if isinstance(core, dict) and (
        core.get("soft_barge_in_aborted")
        or core.get("silent_suppressed")
        or core.get("recall_aborted")
    ):
        return True
    chain = getattr(part, "chain", None) or ()
    meta = None
    for comp in chain:
        candidate = getattr(comp, "_companion_v2_reaction_attachment", None)
        if isinstance(candidate, dict):
            meta = candidate
            break
    if isinstance(meta, dict):
        turn_id = str(meta.get("turn_id") or "").strip()
        session_epoch = int(meta.get("session_epoch") or 0)
        if session_epoch > 0 and is_session_turn_epoch_superseded(event, epoch=session_epoch, turn_id=turn_id):
            return True
        group_epoch = int(meta.get("turn_epoch") or 0)
        if group_epoch > 0 and _is_deferred_group_reaction_superseded(
            event, core, {"turn_id": turn_id, "_group_epoch_at_defer": group_epoch}
        ):
            return True
    elif isinstance(core, dict):
        turn_id = str(core.get("turn_id") or (core.get("prepared") or {}).get("turn_id") or "").strip()
        session_epoch = int(core.get("_session_turn_epoch") or 0)
        if session_epoch > 0 and is_session_turn_epoch_superseded(event, epoch=session_epoch, turn_id=turn_id):
            return True
    return False


def _reaction_event_umo(event) -> str:
    if event is None:
        return ""
    origin = getattr(event, "unified_msg_origin", None)
    if isinstance(origin, str) and origin.strip():
        return origin.strip()
    session_id = getattr(event, "session_id", None)
    return session_id.strip() if isinstance(session_id, str) and session_id.strip() else ""


def _is_group_reaction_event(event, core=None) -> bool:
    if isinstance(core, dict):
        prepared = core.get("prepared")
        if isinstance(prepared, dict):
            ch = str(prepared.get("channel") or "").strip().lower()
            if ch:
                return ch == "group"
    umo = _reaction_event_umo(event)
    if "GroupMessage" in umo:
        return True
    msg_type = getattr(getattr(getattr(event, "message_obj", None), "type", None), "value", None)
    return msg_type == "GroupMessage"


def _record_group_turn_activity(event, turn_id: str) -> int:
    """Advance the per-group turn epoch when a new group turn starts or finishes."""
    global _GROUP_TURN_EPOCH_SEQ
    record_session_turn_epoch(event, turn_id)
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA) if callable(getattr(event, "get_extra", None)) else None
    if not _is_group_reaction_event(event, core):
        return 0
    umo = _reaction_event_umo(event)
    if not umo:
        return 0
    cleaned_turn = str(turn_id or "").strip()
    existing = _GROUP_TURN_EPOCHS.get(umo)
    if existing is not None and cleaned_turn and existing[1] == cleaned_turn:
        _GROUP_TURN_EPOCHS.move_to_end(umo)
        return existing[0]
    _GROUP_TURN_EPOCH_SEQ += 1
    _GROUP_TURN_EPOCHS[umo] = (_GROUP_TURN_EPOCH_SEQ, cleaned_turn)
    _GROUP_TURN_EPOCHS.move_to_end(umo)
    while len(_GROUP_TURN_EPOCHS) > _GROUP_TURN_EPOCH_MAX_KEYS:
        _GROUP_TURN_EPOCHS.popitem(last=False)
    return _GROUP_TURN_EPOCH_SEQ


def _current_group_turn_epoch(event, core=None) -> tuple[int, str]:
    if not _is_group_reaction_event(event, core):
        return (0, "")
    umo = _reaction_event_umo(event)
    if not umo:
        return (0, "")
    return _GROUP_TURN_EPOCHS.get(umo, (0, ""))


def _is_deferred_group_reaction_superseded(event, core, reaction: dict) -> bool:
    """Return True when a newer group turn has already started or replied on the same group."""
    if not _is_group_reaction_event(event, core):
        return False
    turn_id = str(reaction.get("turn_id") or "").strip()
    defer_epoch = int(reaction.get("_group_epoch_at_defer") or 0)
    cur_epoch, cur_turn = _current_group_turn_epoch(event, core)
    if defer_epoch > 0 and cur_epoch > defer_epoch and (not turn_id or cur_turn != turn_id):
        return True
    try:
        from .core_reply_followup_guard import _ACTIVE_FOLLOWUP_GUARDS
        for guard in tuple(_ACTIVE_FOLLOWUP_GUARDS):
            if guard.has_active_group_turn(event):
                return True
    except Exception:
        pass
    return False


def _deferred_reaction_staleness_budget(reaction: dict, *, max_staleness_seconds: float | None = None) -> float:
    """Resolve post-reply staleness budget in seconds (<=0 disables)."""
    if max_staleness_seconds is not None:
        try:
            val = float(max_staleness_seconds)
            return val if math.isfinite(val) and val > 0 else 0.0
        except (TypeError, ValueError):
            return DEFAULT_DEFERRED_REACTION_STALENESS_SECONDS
    semantic = reaction.get("semantic")
    if semantic is not None:
        try:
            settings = semantic.store.settings()
            if isinstance(settings, dict) and "reaction_post_reply_staleness_seconds" in settings:
                raw = float(settings["reaction_post_reply_staleness_seconds"])
                return raw if math.isfinite(raw) and raw > 0 else 0.0
        except Exception:
            pass
    return DEFAULT_DEFERRED_REACTION_STALENESS_SECONDS


def clear_reaction_group_turn_epochs() -> None:
    """Reset per-group and per-session turn epochs (primarily for test isolation)."""
    _GROUP_TURN_EPOCHS.clear()
    _SESSION_TURN_EPOCHS.clear()


def _positive_seconds(value, fallback: float) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return fallback
    return parsed if math.isfinite(parsed) and parsed > 0 else fallback


def _reaction_retrieval_timeout_seconds(settings, *, reaction_settings=None) -> float:
    """Compute an outer ceiling strictly wider than inner search + visual review budgets.

    ``ReactionLibrary._review()`` already bounds each visual review attempt with
    ``vision_review_timeout_seconds`` and fails open on timeout. Keeping the outer
    ``asyncio.wait_for`` budget above search + review + safety margin prevents
    premature cancellation from dropping optional attachments before fail-open runs.
    """
    search_timeout = _positive_seconds(settings.get("timeout_seconds"), 8.0)
    search_budget = search_timeout * 2.0
    vision_enabled = bool(settings.get("vision_review", True))
    if reaction_settings is not None and getattr(reaction_settings, "vision_verify_mode", None) == "off":
        vision_enabled = False
    if not vision_enabled:
        return max(search_timeout * 3.0, search_budget + REACTION_RETRIEVAL_TIMEOUT_MARGIN_SECONDS)
    vision_timeout = _positive_seconds(settings.get("vision_review_timeout_seconds"), search_timeout)
    engine = str(settings.get("vision_review_engine") or "auto").strip().lower()
    primary = str(settings.get("vision_review_provider") or settings.get("analysis_provider") or "").strip()
    fallback = str(settings.get("vision_review_fallback_provider") or "").strip()
    provider_slots = 2 if (fallback and fallback != primary) else 1
    candidate_limit = getattr(reaction_settings, "candidate_limit", MAX_REVIEW_ATTEMPTS)
    try:
        review_attempts = max(1, min(MAX_REVIEW_ATTEMPTS, int(candidate_limit)))
    except (TypeError, ValueError):
        review_attempts = MAX_REVIEW_ATTEMPTS
    review_waves = max(1, math.ceil(review_attempts / float(max(1, CONCURRENT_REVIEW_BATCH_SIZE))))
    if engine in {"decision_multimodal", "decision_text"}:
        per_wave_timeout = min(vision_timeout, DECISION_REVIEW_MAX_TIMEOUT_SECONDS)
        review_budget = per_wave_timeout * review_waves
    else:
        # Preserve generous outer ceiling for VLM / auto (which may run Tier-1 decision
        # and escalate to Tier-2 VLM + fallback across concurrent review waves).
        review_budget = vision_timeout * provider_slots * review_attempts
    return max(
        search_timeout * 3.0,
        search_budget + review_budget + REACTION_RETRIEVAL_TIMEOUT_MARGIN_SECONDS,
    )


def _bundle_explicit_sticker(turn_intent_bundle) -> bool:
    bundle = coerce_turn_intent_bundle(turn_intent_bundle)
    if bundle is None or not bundle.is_laya_bundle:
        return False
    if bundle.has_head("sticker_pref_signal") and bundle.sticker_pref_signal == "opt_out":
        return False
    if bundle.has_head("media_request") and bundle.media_request == "text_only":
        return False
    return bool(
        (bundle.has_head("sticker_pref_signal") and bundle.sticker_pref_signal == "explicit_request")
        or (bundle.has_head("media_request") and bundle.media_request == "sticker")
    )


def _prepared_read_only_reaction(prepared, event=None) -> bool:
    decision = prepared.get("group_capability_decision") if isinstance(prepared, dict) else None
    if decision is None and event is not None:
        from .group_scope_resolver import get_frozen_group_decision
        decision = get_frozen_group_decision(event)
    return bool(decision is not None and not getattr(decision, "persist_in_group_directory", True))


def prepare_reaction_turn(
    semantic,
    context,
    original,
    turn_id,
    *,
    turn_intent_bundle=None,
    read_only: bool = False,
):
    """Freeze eligibility before AstrBot selects its streaming mode."""
    if semantic is None or original is None:
        return False
    bundle = coerce_turn_intent_bundle(turn_intent_bundle)
    if not read_only:
        try:
            semantic.reaction_preferences.prepare_native(
                context, turn_id, event_id=original.event_id, text=original.text, at=original.at,
                defer_feedback=True, turn_intent_bundle=bundle,
            )
        except TypeError:
            semantic.reaction_preferences.prepare_native(
                context, turn_id, event_id=original.event_id,
                text=original.text, at=original.at,
            )
    if bundle is not None and bundle.is_laya_bundle:
        if bundle.has_head("sticker_pref_signal") and bundle.sticker_pref_signal == "opt_out":
            return False
        if bundle.has_head("media_request") and bundle.media_request == "text_only":
            return False
        explicit_sticker = (
            (bundle.has_head("sticker_pref_signal") and bundle.sticker_pref_signal == "explicit_request")
            or (bundle.has_head("media_request") and bundle.media_request == "sticker")
        )
        if (not explicit_sticker and bundle.has_head("turn_posture")
                and bundle.turn_posture in {"distressed", "hostile"}):
            return False
        if read_only and explicit_sticker:
            prefs = getattr(semantic, "reaction_preferences", None)
            allowed_fn = getattr(prefs, "allowed", None)
            allowed = True if not callable(allowed_fn) else bool(allowed_fn(context, turn_id))
            return bool(semantic.reaction_capable(context) and allowed)
    return semantic.reaction_available(context, turn_id)


def _active_multitarget_slots_for_reaction(event) -> tuple[dict, ...]:
    if event is None:
        return ()
    getter = getattr(event, "get_extra", None)
    if not callable(getter):
        return ()
    try:
        from .core_reply_followup_guard import GROUP_MULTITARGET_EXTRA
        bundle = getter(GROUP_MULTITARGET_EXTRA)
    except Exception:
        return ()
    if not isinstance(bundle, dict) and not hasattr(bundle, "get"):
        return ()
    raw_slots = bundle.get("slots")
    if not isinstance(raw_slots, (list, tuple)):
        return ()
    return tuple(slot for slot in raw_slots if isinstance(slot, dict) and not slot.get("recalled"))


def _resolve_reaction_multitarget_slot(event, target_slot):
    """Resolve an explicit ``<pc_reply slot='...'>`` target dict against ``GROUP_MULTITARGET_EXTRA``."""
    if event is None or not target_slot:
        return None
    getter = getattr(event, "get_extra", None)
    if not callable(getter):
        return None
    try:
        from .core_reply_followup_guard import GROUP_MULTITARGET_EXTRA
        bundle = getter(GROUP_MULTITARGET_EXTRA)
    except Exception:
        return None
    if not isinstance(bundle, dict) and not hasattr(bundle, "get"):
        return None
    slot_id = str(target_slot.get("slot") or "").strip() if hasattr(target_slot, "get") else str(target_slot).strip()
    if not slot_id:
        return None
    slot_map = bundle.get("slot_map")
    if isinstance(slot_map, dict) and isinstance(slot_map.get(slot_id), dict):
        return slot_map[slot_id]
    for slot in bundle.get("slots") or ():
        if isinstance(slot, dict) and str(slot.get("slot") or "").strip() == slot_id:
            return slot
    return None


def _reaction_turn_note(
    capable,
    enabled,
    *,
    voice_policy=None,
    allowed_slots=(),
    blocked_slots=(),
    minimal_persona_mode=False,
):
    """Tell the model this turn's choice without touching the cached prefix."""
    if not capable:
        return ""
    if enabled:
        note = TURN_INSTRUCTION
        if (isinstance(voice_policy, VoiceReplyPolicy) and voice_policy.language == "ja"
                and voice_policy.foreign_text_mode == "translation"
                and (voice_policy.generation_mode == "model_tag" or voice_policy.trigger_mode == "adaptive")):
            if minimal_persona_mode or is_minimal_persona_mode(voice_policy):
                note += "\n语音标签与末尾 <pc_reaction_expression> 彼此独立，按各自格式输出。"
            else:
                note += ('\n当本轮允许表情判定且启用语音时，两者彼此独立。完整格式示例：'
                         '<pc_tts>分かった、あとで確認するよ</pc_tts>知道了，待会儿我看一下'
                         '<pc_reaction_expression>{"intent":"轻松应答，表示已知晓"}</pc_reaction_expression>。'
                         '实际回复按本轮语境和角色语气生成，不照抄示例。')
        if allowed_slots and blocked_slots:
            note += (
                f"\n多目标槽位表情包隔离：仅可在 {'、'.join(allowed_slots)} 回复块内附带 "
                f"<pc_reaction_expression>；{'、'.join(blocked_slots)} 禁止附带表情包。"
            )
        return note
    return "本轮不使用图库表情。直接给出面向用户的回复。"


def prefetch_core_reaction_inputs(prepared, semantic, turn_id):
    """Read SQLite-backed reaction capability/availability and gate engine on a worker thread."""
    context = prepared["context"]
    capable = semantic.reaction_capable(context)
    enabled = capable and semantic.reaction_available(context, turn_id)
    app = getattr(semantic, "app", None)
    engine = resolve_gate_engine(
        getattr(app, "runtime", None), context, prepared=prepared, field="sticker_gate_engine",
    )
    allowed_override = None
    if capable and not enabled:
        prefs = getattr(semantic, "reaction_preferences", None)
        allowed_fn = getattr(prefs, "allowed", None)
        allowed_override = bool(callable(allowed_fn) and allowed_fn(context, turn_id))
        if (
            allowed_override
            and _prepared_read_only_reaction(prepared)
            and _bundle_explicit_sticker(
                prepared.get("laya_turn_bundle") or prepared.get("turn_intent_bundle")
            )
        ):
            enabled = True
    return (capable, enabled, engine, allowed_override)


def inject_core_reaction_instruction(event, request, semantic, turn_id, *, precomputed=None):
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if not isinstance(core, dict):
        return
    prepared = core["prepared"]
    context = prepared["context"]
    turn_bundle = prepared.get("laya_turn_bundle") or prepared.get("turn_intent_bundle")
    explicit_request = _bundle_explicit_sticker(turn_bundle)
    if precomputed is not None:
        capable, enabled, engine, allowed_override = precomputed
    else:
        capable = semantic.reaction_capable(context)
        enabled = capable and semantic.reaction_available(context, turn_id)
        app = getattr(semantic, "app", None)
        engine = resolve_gate_engine(
            getattr(app, "runtime", None), context, prepared=prepared, field="sticker_gate_engine",
        )
        allowed_override = None
        if capable and not enabled and explicit_request and _prepared_read_only_reaction(prepared, event):
            prefs = getattr(semantic, "reaction_preferences", None)
            allowed_fn = getattr(prefs, "allowed", None)
            allowed_override = True if not callable(allowed_fn) else bool(allowed_fn(context, turn_id))
            if allowed_override:
                enabled = True
    user_text = getattr(prepared.get("native_input"), "text", "") or prepared.get("text", "")
    turn_gate = evaluate_sticker_turn_gate(
        user_text=user_text,
        laya_decision=prepared.get("laya_decision"),
        turn_intent_bundle=turn_bundle,
        engine=engine,
    )
    previous = core.get("_reaction_reply")
    previous = previous if isinstance(previous, dict) else {}
    reason = previous.get("reason", "")
    if enabled and not turn_gate.allow:
        enabled = False
        reason = "multimodal_gate:" + turn_gate.reason
        logger.info(
            "[CompanionV2][media] stage=gate event_ref=%s media=reaction state=turn_suppressed reason=%s tier=%s",
            prepared.get("event_ref", "unknown"), turn_gate.reason, turn_gate.tier,
        )
    elif (not enabled and capable and turn_gate.allow
          and turn_gate.tier == "laya_reply_form" and turn_gate.reply_form == "image"):
        if allowed_override is None:
            prefs = getattr(semantic, "reaction_preferences", None)
            allowed_fn = getattr(prefs, "allowed", None)
            allowed_override = bool(callable(allowed_fn) and allowed_fn(context, turn_id))
        if allowed_override:
            enabled = True
            reason = "laya_reply_form_image"
            logger.info(
                "[CompanionV2][media] stage=gate event_ref=%s media=reaction state=turn_activated reply_form=image",
                prepared.get("event_ref", "unknown"),
            )
    allowed_mt_slots: list[str] = []
    blocked_mt_slots: list[str] = []
    active_mt_slots = _active_multitarget_slots_for_reaction(event)
    if capable and len(active_mt_slots) >= 2:
        for idx, slot in enumerate(active_mt_slots):
            slot_text = str(slot.get("text") or "").strip()
            slot_bundle = slot.get("laya_turn_bundle")
            slot_laya = slot.get("laya_decision")
            if idx == 0:
                if not slot_text:
                    slot_text = user_text
                if slot_bundle is None:
                    slot_bundle = prepared.get("laya_turn_bundle") or prepared.get("turn_intent_bundle")
                if slot_laya is None:
                    slot_laya = prepared.get("laya_decision")
            slot_gate = evaluate_sticker_turn_gate(
                user_text=slot_text,
                laya_decision=slot_laya,
                turn_intent_bundle=slot_bundle,
                engine=engine,
            )
            slot["reaction_gate"] = slot_gate.to_dict()
            slot["reaction_allowed"] = bool(slot_gate.allow)
            label = f"slot{slot.get('slot')}"
            if slot_gate.allow:
                allowed_mt_slots.append(label)
            else:
                blocked_mt_slots.append(label)
        if allowed_mt_slots and not enabled:
            if allowed_override is None:
                prefs = getattr(semantic, "reaction_preferences", None)
                allowed_fn = getattr(prefs, "allowed", None)
                allowed_override = bool(callable(allowed_fn) and allowed_fn(context, turn_id))
            if allowed_override or any(bool(s.get("reaction_reply_enabled")) for s in active_mt_slots if s.get("reaction_allowed")):
                enabled = True
                reason = "multitarget_isolated"
                logger.info(
                    "[CompanionV2][media] stage=gate event_ref=%s media=reaction state=multitarget_isolated allowed_slots=%s",
                    prepared.get("event_ref", "unknown"), ",".join(allowed_mt_slots),
                )
        elif not allowed_mt_slots and enabled:
            enabled = False
            reason = "multimodal_gate:all_slots_suppressed"

    core["_reaction_reply"] = previous | {
        "semantic": semantic, "context": context, "turn_id": turn_id,
        "capable": capable, "enabled": enabled,
        "explicit_request": explicit_request,
        "user_text": user_text,
        "multimodal_gate": turn_gate.to_dict(),
        "allowed_slots": tuple(allowed_mt_slots),
        "blocked_slots": tuple(blocked_mt_slots),
        # Kept here so an attempted/deferred turn still has a readable reason;
        # the response observer logs it before any capture can run.
        "reason": reason}
    _record_group_turn_activity(event, str(turn_id or ""))
    prev_sys_block = core.pop("_reaction_system_instruction", None)
    prompt_text = request.system_prompt or ""
    if isinstance(prev_sys_block, str) and prev_sys_block and prev_sys_block in prompt_text:
        prompt_text = prompt_text.replace(prev_sys_block, "", 1).rstrip()
    if capable:
        if INSTRUCTION not in prompt_text:
            block = ("\n\n" + INSTRUCTION) if prompt_text.rstrip() else INSTRUCTION
            prompt_text = prompt_text.rstrip() + block
            core["_reaction_system_instruction"] = block
    request.system_prompt = prompt_text
    # The per-turn roll belongs to the current user message, not the system
    # prefix: flipping it there would invalidate the whole cached conversation.
    # The host clears turn context after tool injection, so record it here and
    # let the caller apply it once that pass has finished.
    voice_policy = (
        prepared.get("voice_reply_policy")
        or prepared.get("configured_voice_reply_policy")
        if isinstance(prepared, dict) else None
    )
    static_features = prepared.get("static_contract_features") if isinstance(prepared, dict) else None
    minimal_mode = bool(
        isinstance(static_features, dict) and static_features.get("minimal_persona_mode")
    )
    notes = core.setdefault("_turn_notes", {})
    if isinstance(notes, dict):
        notes["reactions"] = _reaction_turn_note(
            capable,
            enabled,
            voice_policy=voice_policy,
            allowed_slots=tuple(allowed_mt_slots),
            blocked_slots=tuple(blocked_mt_slots),
            minimal_persona_mode=minimal_mode,
        )


def capture_core_reaction_intent(event, message, *, target_slot=None):
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if not isinstance(core, dict):
        return
    chain = getattr(message, "chain", ())
    text = message if isinstance(message, str) else "".join(part.text for part in chain if isinstance(part, Plain))
    reaction = core.get("_reaction_reply")
    if (isinstance(reaction, dict) and reaction.get("enabled") and not reaction.get("intent")
            and reaction.get("reason") != "model_declined"):
        resolved_slot = _resolve_reaction_multitarget_slot(event, target_slot) if target_slot else None
        if isinstance(resolved_slot, dict):
            if resolved_slot.get("recalled") or resolved_slot.get("reaction_allowed") is False:
                return
        _capture_reply_intent(core, text, target_slot=resolved_slot)


def _trailing_meta_reaction(core):
    meta = core.get("_trailing_meta") if isinstance(core, dict) else None
    if meta is None:
        prepared = core.get("prepared") if isinstance(core, dict) else None
        meta = prepared.get("trailing_meta") if isinstance(prepared, dict) else None
    if meta is None:
        return None
    reaction = getattr(meta, "reaction", None) if not isinstance(meta, dict) else meta.get("reaction")
    return reaction if isinstance(reaction, dict) else None


def _capture_reply_intent(core, text, *, target_slot=None):
    reaction = core.get("_reaction_reply")
    if not isinstance(reaction, dict) or not reaction.get("enabled") or reaction.get("attempted"):
        return
    clean, intent, appropriate, decided = extract_reply_reaction_meta(text)
    if not decided:
        meta_reaction = _trailing_meta_reaction(core)
        if meta_reaction is not None:
            appropriate = meta_reaction.get("appropriate") if type(meta_reaction.get("appropriate")) is bool else None
            intent = "" if appropriate is False else str(meta_reaction.get("intent") or "")
            decided = True
    reaction["review_reply"] = not decided
    prepared = core["prepared"]
    visible, _ = separate_spoken(clean, prepared.get("voice_reply_policy"))
    if isinstance(target_slot, dict):
        original = str(target_slot.get("text") or "")
        reaction["target_slot"] = target_slot
        reaction["quote_msg_id"] = str(target_slot.get("quote_msg_id") or "")
    else:
        original = getattr(prepared.get("native_input"), "text", "") or prepared.get("text", "")
    reaction["reply_text"] = visible
    reaction["user_text"] = original
    if type(appropriate) is bool:
        reaction["appropriate"] = appropriate
        reaction["skip_appropriateness_check"] = True
        if not appropriate:
            reaction["intent"] = ""
            reaction["reason"] = "model_declined"
            return
    if not intent and not decided:
        intent = reply_context_intent(original, visible)
    reaction["intent"] = intent
    reaction["reason"] = ("intent_authored" if decided and intent else "model_declined" if decided
                          else "reply_context" if intent else "no_reply_text")


def observe_core_reaction_response(event, response):
    """Consume internal intent before native segmentation can discard it."""
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if (not isinstance(core, dict) or response is None or getattr(response, "is_chunk", False)
            or getattr(response, "role", None) != "assistant"):
        return
    source = getattr(response, "completion_text", "") or ""
    cleaned, intent, appropriate, decided = extract_reply_reaction_meta(source)
    # Strip before any side effect: capture/logging used to abort on a missing
    # reason and leave the protocol in text AstrBot was about to send.
    if cleaned != source:
        response.completion_text = cleaned
        for part in getattr(getattr(response, "result_chain", None), "chain", ()):
            if isinstance(part, Plain):
                part.text = extract_reply_intent(part.text)[0]
    reaction = core.get("_reaction_reply")
    _record_group_turn_activity(
        event,
        str(
            (reaction.get("turn_id") if isinstance(reaction, dict) else "")
            or (core.get("prepared") or {}).get("turn_id", "")
        ),
    )
    try:
        if isinstance(reaction, dict) and reaction.get("enabled") and not getattr(response, "tools_call_name", ()):
            resolved_slot = None
            mt_slots = _active_multitarget_slots_for_reaction(event)
            if mt_slots and "<pc_reply" in source:
                from companion_v2.conversation.text_processing import split_reply_target_blocks
                matched_block_source = None
                for block in split_reply_target_blocks(source):
                    b_text = str(block.get("text") or "")
                    _b_clean, b_intent, b_appropriate, b_decided = extract_reply_reaction_meta(b_text)
                    if not (b_intent or b_decided):
                        continue
                    cand_slot = _resolve_reaction_multitarget_slot(event, block.get("attrs"))
                    if isinstance(cand_slot, dict) and (cand_slot.get("recalled") or cand_slot.get("reaction_allowed") is False):
                        continue
                    resolved_slot = cand_slot
                    matched_block_source = b_text
                    if b_intent and b_appropriate is not False:
                        reaction["intent"] = b_intent
                    break
                if matched_block_source is not None:
                    _capture_reply_intent(core, matched_block_source, target_slot=resolved_slot)
                elif not intent and not decided:
                    _capture_reply_intent(core, source)
            else:
                if intent and appropriate is not False:
                    reaction["intent"] = intent
                _capture_reply_intent(core, source)
            authored = bool(intent) or (decided and appropriate is False) or bool(_trailing_meta_reaction(core))
            logger.info("[CompanionV2][media] stage=response event_ref=%s media=reaction authored_intent=%s lookup=%s reason=%s",
                        core["prepared"].get("event_ref", "unknown"), authored,
                        bool(reaction.get("intent")), reaction.get("reason", "unset"))
            # Cancel any speculative prefetch if the model declined or changed intent.
            if not reaction.get("intent") or reaction.get("reason") == "model_declined":
                cancel_core_reaction_prefetch(core)
            # When the model authored an explicit reaction intent, kick off speculative
            # prefetch immediately so retrieval & review overlap with text/TTS pacing.
            elif authored and not reaction.get("attempted"):
                authorize_prefetch = core.get("_authorize_media_prefetch")
                if callable(authorize_prefetch):
                    prefetch_core_reaction_image(
                        event, None, authorize=authorize_prefetch, allow_early=True,
                    )
    except Exception:
        logger.debug("[CompanionV2][media] reaction observer degraded", exc_info=True)


async def _retrieve_core_reaction_image(event, reaction, *, authorize, delivery_mode):
    """Resolve the optional original image once, sharing all retrieval guards."""
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    semantic, context, turn_id = reaction["semantic"], reaction["context"], reaction["turn_id"]
    try:
        def _load_reaction_settings_sync():
            store_settings = semantic.store.settings()
            cfg_val = None
            get_reaction_settings = getattr(semantic, "reaction_settings", None)
            if callable(get_reaction_settings):
                try:
                    cfg_val, _ = get_reaction_settings(context)
                except Exception:
                    cfg_val = None
            return store_settings, cfg_val

        settings, reaction_cfg = await asyncio.to_thread(_load_reaction_settings_sync)
        reaction["attempted"] = True
        await authorize()
        prepared = core["prepared"]
        target_slot = reaction.get("target_slot")
        if isinstance(target_slot, dict):
            if target_slot.get("recalled") or target_slot.get("reaction_allowed") is False:
                reaction["reason"] = "multimodal_gate:slot_suppressed"
                logger.info(
                    "[CompanionV2][media] stage=gate event_ref=%s media=reaction state=suppressed reason=slot_suppressed slot=%s",
                    prepared.get("event_ref", "unknown"), target_slot.get("slot", "-"),
                )
                return None
            gate_user_text = str(target_slot.get("text") or reaction.get("user_text") or "")
            gate_laya_decision = target_slot.get("laya_decision")
            gate_turn_bundle = target_slot.get("laya_turn_bundle")
        else:
            gate_user_text = reaction.get("user_text") or getattr(prepared.get("native_input"), "text", "") or prepared.get("text", "")
            gate_laya_decision = prepared.get("laya_decision")
            gate_turn_bundle = prepared.get("laya_turn_bundle") or prepared.get("turn_intent_bundle")
        app = getattr(semantic, "app", None)
        engine = await asyncio.to_thread(
            resolve_gate_engine,
            getattr(app, "runtime", None),
            context,
            prepared=prepared,
            field="sticker_gate_engine",
        )
        gate = await evaluate_sticker_gate(
            user_text=gate_user_text,
            reply_text=reaction.get("reply_text", ""),
            intent_text=reaction["intent"],
            laya_decision=gate_laya_decision,
            turn_intent_bundle=gate_turn_bundle,
            engine=engine,
            application=app,
            context=context,
        )
        reaction["multimodal_gate"] = gate.to_dict()
        if not gate.allow:
            reaction["reason"] = "multimodal_gate:" + gate.reason
            logger.info(
                "[CompanionV2][media] stage=gate event_ref=%s media=reaction state=suppressed reason=%s tier=%s engine=%s",
                prepared.get("event_ref", "unknown"), gate.reason, gate.tier, gate.engine,
            )
            return None
        read_only_reaction = _prepared_read_only_reaction(prepared, event)
        explicit_request = bool(
            reaction.get("explicit_request") or _bundle_explicit_sticker(gate_turn_bundle)
        )
        kwargs = {"review_reply": True} if reaction.get("review_reply") else {}
        search_fn = semantic.reactions.search_native
        try:
            params = inspect.signature(search_fn).parameters
            has_var_kw = any(
                p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()
            )
            if "gate_checked" in params or has_var_kw:
                kwargs["gate_checked"] = True
            if read_only_reaction and ("persist_offer" in params or has_var_kw):
                kwargs["persist_offer"] = False
            if explicit_request and ("explicit_request" in params or has_var_kw):
                kwargs["explicit_request"] = True
        except (TypeError, ValueError):
            pass
        outer_timeout = _reaction_retrieval_timeout_seconds(settings, reaction_settings=reaction_cfg)
        payload = await asyncio.wait_for(search_fn(
            context, turn_id, "reply-attachment", reaction["intent"], **kwargs),
            timeout=outer_timeout)
        await authorize()
        native_images_fn = semantic.reactions.native_images
        native_images_kwargs = {}
        if read_only_reaction:
            try:
                ni_params = inspect.signature(native_images_fn).parameters
                if "verify_offer" in ni_params or any(
                    p.kind is inspect.Parameter.VAR_KEYWORD for p in ni_params.values()
                ):
                    native_images_kwargs["verify_offer"] = False
            except (TypeError, ValueError):
                pass
        images = await asyncio.to_thread(
            lambda: native_images_fn(
                context, turn_id, "reply-attachment", payload, **native_images_kwargs
            )
        )
        if not images:
            reaction["reason"] = "no_matching_image"
            logger.info("[CompanionV2] 表情附件未命中 event_ref=%s reason=%s",
                        core["prepared"].get("event_ref", "unknown"), reaction["reason"])
            return None
        original = images[0]
        encoded = await asyncio.to_thread(lambda data=original.content: base64.b64encode(data).decode("ascii"))
        image = Image.fromBase64(encoded)
        object.__setattr__(image, "_companion_v2_reaction_attachment", reaction)
        reaction.update(payload=payload, content_hash=original.descriptor.content_hash,
                        delivery_mode=delivery_mode, image_format=settings["reactions_image_format"],
                        reason="prepared", dispatch_state="pending", read_only=read_only_reaction)
        review = payload["items"][0].get("review", {})
        logger.info(
            "[CompanionV2][media] stage=retrieval event_ref=%s media=reaction state=prepared review=%s review_code=%s review_engine=%s",
            core["prepared"].get("event_ref", "unknown"),
            review.get("state", "unknown"),
            review.get("code", "none"),
            review.get("engine", "none"),
        )
        return image
    except TaskError as error:
        if core.get("denial_notified"):
            raise
        reaction["reason"] = error.code
    except Exception as error:
        reaction["reason"] = type(error).__name__
    logger.warning("[CompanionV2] 表情附件退回正文 event_ref=%s reason=%s",
                   core["prepared"].get("event_ref", "unknown"), reaction["reason"])
    return None


async def prepare_core_reaction_message(event, message, *, authorize, segment_index=0, segment_count=1):
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    reaction = core.get("_reaction_reply") if isinstance(core, dict) else None
    if not reaction or not reaction.get("enabled") or not reaction.get("intent"):
        return message
    if reaction.get("attempted") or core.get("_reaction_media", {}).get("offers"):
        return message
    semantic = reaction["semantic"]
    try:
        settings = semantic.store.settings()
        segment_index = max(0, int(segment_index))
        segment_count = max(segment_index + 1, int(segment_count))
        mode = settings["reactions_delivery_mode"]
        if ((mode == "separate_after" and segment_index < segment_count - 1)
                or (mode != "separate_after" and segment_index > 0)):
            return message
        chain = getattr(message, "chain", ())
        if any(isinstance(part, Image) for part in chain):
            reaction["attempted"] = True
            reaction["reason"] = "existing_image"
            return message
        # ``separate_after`` is already represented as a separate native
        # message by core_reply_media_delivery.  Do not make the last text
        # segment wait for optional reaction retrieval; the caller will fetch
        # and send the image after the text send has returned.
        if mode == "separate_after":
            reaction["deferred_after_text"] = True
            if (
                "text_sent_monotonic" not in reaction
                or reaction.pop("_text_sent_monotonic_from_prefetch", False)
            ):
                reaction["text_sent_monotonic"] = time.monotonic()
            epoch = _record_group_turn_activity(event, str(reaction.get("turn_id") or ""))
            if epoch > 0:
                reaction["_group_epoch_at_defer"] = epoch
            return message
        # Retrieval can include remote embedding, reranking and visual review.
        # A timeout drops the optional attachment and preserves the primary reply.
        image = await _retrieve_core_reaction_image(event, reaction, authorize=authorize,
                                                    delivery_mode=mode)
        if image is None:
            return message
        components = list(chain) if chain else [Plain(message)] if isinstance(message, str) else []
        if settings["reactions_delivery_mode"] == "separate_before":
            components.insert(0, image)
        else:
            components.append(image)
        derive = getattr(message, "derive", None)
        output = derive(components) if callable(derive) else MessageChain(chain=components)
        source = getattr(message, "_companion_v2_voice_source", None)
        if source is not None:
            object.__setattr__(output, "_companion_v2_voice_source", source)
        return output
    except TaskError as error:
        if core.get("denial_notified"):
            raise
        reaction["reason"] = error.code
    except Exception as error:
        reaction["reason"] = type(error).__name__
    logger.warning("[CompanionV2] 表情附件退回正文 event_ref=%s reason=%s",
                   core["prepared"].get("event_ref", "unknown"), reaction["reason"])
    return message


def reaction_delivery_mode(reaction):
    """Safely read configured reaction delivery mode, defaulting to ``separate_after``."""
    if not isinstance(reaction, dict):
        return "separate_after"
    semantic = reaction.get("semantic")
    try:
        mode = semantic.store.settings().get("reactions_delivery_mode") if semantic is not None else None
    except Exception:
        mode = None
    return mode or "separate_after"


def prefetch_core_reaction_image(event, message, *, authorize, allow_early: bool = False):
    """Prepare a separate-after image while the original reply is being sent."""
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    reaction = core.get("_reaction_reply") if isinstance(core, dict) else None
    if (not isinstance(reaction, dict) or not reaction.get("enabled")
            or not reaction.get("intent") or reaction.get("attempted")
            or reaction.get("prefetch_task") is not None or core.get("_reaction_media", {}).get("offers")):
        return
    getter = getattr(event, "get_result", None)
    result = getter() if callable(getter) else None
    if not allow_early and getattr(getattr(result, "result_content_type", None), "name", None) != "LLM_RESULT":
        return
    if any(isinstance(part, Image) for chain in (result, message) for part in getattr(chain, "chain", ()) or ()):
        return
    try:
        if reaction["semantic"].store.settings()["reactions_delivery_mode"] != "separate_after":
            return
    except Exception:
        return  # A settings read for optional prefetch must not block the primary reply.

    # Keep speculative state separate until the real delivery boundary.
    if "text_sent_monotonic" not in reaction:
        reaction["text_sent_monotonic"] = time.monotonic()
        reaction["_text_sent_monotonic_from_prefetch"] = True
    epoch = _record_group_turn_activity(event, str(reaction.get("turn_id") or ""))
    if epoch > 0:
        reaction["_group_epoch_at_defer"] = epoch
    prepared = reaction.copy()

    async def retrieve():
        image = await _retrieve_core_reaction_image(
            event, prepared, authorize=authorize, delivery_mode="separate_after")
        return image, prepared

    task = asyncio.create_task(retrieve(), name="companion:reply-reaction-prefetch")
    reaction["prefetch_task"] = task
    task.add_done_callback(_observe_prefetch_completion)


def _observe_prefetch_completion(task):
    if not task.cancelled():
        task.exception()  # The owner may discard the task before reaching media delivery.


def cancel_core_reaction_prefetch(core):
    reaction = core.get("_reaction_reply")
    task = reaction.pop("prefetch_task", None) if isinstance(reaction, dict) else None
    if task is not None and not task.done():
        task.cancel()


async def _consume_prefetch(task, signal, *, timeout: float | None = None):
    interrupt = asyncio.create_task(signal.wait()) if signal is not None else None
    try:
        if interrupt is not None:
            done, _pending = await asyncio.wait(
                (task, interrupt),
                timeout=timeout,
                return_when=asyncio.FIRST_COMPLETED,
            )
            if signal.is_set() or task not in done:
                return None, {}
            return await task
        if timeout is not None:
            return await asyncio.wait_for(asyncio.shield(task), timeout=timeout)
        return await task
    except asyncio.TimeoutError:
        return None, {}
    finally:
        if interrupt is not None:
            interrupt.cancel()
        if not task.done():
            task.cancel()
        pending = (task, interrupt) if interrupt is not None else (task,)
        await asyncio.gather(*pending, return_exceptions=True)


def _resolve_deferred_wait_budget(
    reaction: dict,
    *,
    has_prefetch: bool,
    max_tail_wait_seconds: float | None = None,
    max_wait_seconds: float | None = None,
    clock=time.monotonic,
) -> float | None:
    """Compute a bounded tail wait so slow stickers never block turn closure indefinitely."""
    if max_tail_wait_seconds is not None:
        tail_cap = _positive_seconds(max_tail_wait_seconds, DEFAULT_POST_TTS_REACTION_TAIL_WAIT_SECONDS)
    elif reaction.get("post_tts_tail_wait_seconds") is not None:
        tail_cap = _positive_seconds(
            reaction.get("post_tts_tail_wait_seconds"),
            DEFAULT_POST_TTS_REACTION_TAIL_WAIT_SECONDS,
        )
    else:
        tail_cap = DEFAULT_POST_TTS_REACTION_TAIL_WAIT_SECONDS

    if max_wait_seconds is not None:
        overall_cap = _positive_seconds(max_wait_seconds, DEFAULT_DEFERRED_REACTION_MAX_WAIT_SECONDS)
    elif reaction.get("deferred_max_wait_seconds") is not None:
        overall_cap = _positive_seconds(
            reaction.get("deferred_max_wait_seconds"),
            DEFAULT_DEFERRED_REACTION_MAX_WAIT_SECONDS,
        )
    else:
        overall_cap = DEFAULT_DEFERRED_REACTION_MAX_WAIT_SECONDS

    voice_done_ts = reaction.get("voice_finished_monotonic")
    if isinstance(voice_done_ts, (int, float)) and not isinstance(voice_done_ts, bool):
        since_voice = max(0.0, float(clock()) - float(voice_done_ts))
        return min(overall_cap, max(0.001, tail_cap - since_voice))
    if has_prefetch:
        # Prefetch already overlapped with text/TTS; keep remaining post-TTS tail tightly bounded.
        return min(tail_cap, overall_cap)
    return overall_cap


async def prepare_deferred_core_reaction_image(
    event,
    *,
    authorize,
    max_staleness_seconds: float | None = None,
    max_tail_wait_seconds: float | None = None,
    max_wait_seconds: float | None = None,
    clock=time.monotonic,
):
    """Take the prepared image once the primary output has returned.

    Cancels stale delayed stickers once elapsed time exceeds the staleness
    budget (default 18s after main text send) or when a newer group turn has
    already started/replied in the same group.
    """
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    reaction = core.get("_reaction_reply") if isinstance(core, dict) else None
    if (not isinstance(reaction, dict) or not reaction.get("deferred_after_text")
            or reaction.get("attempted") or not reaction.get("intent")):
        return None
    event_ref = (core.get("prepared") or {}).get("event_ref", "unknown") if isinstance(core, dict) else "unknown"
    budget = _deferred_reaction_staleness_budget(reaction, max_staleness_seconds=max_staleness_seconds)
    anchor_ts = reaction.get("text_sent_monotonic")
    if type(anchor_ts) not in (int, float):
        anchor_ts = float(clock())
        reaction["text_sent_monotonic"] = anchor_ts
    task = reaction.pop("prefetch_task", None)

    async def _cancel_prefetch_task() -> None:
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    def _elapsed_now() -> float:
        return max(0.0, float(clock()) - float(anchor_ts))

    if _is_deferred_group_reaction_superseded(event, core, reaction):
        await _cancel_prefetch_task()
        reaction["attempted"] = True
        reaction["reason"] = "reaction_superseded_by_newer_turn"
        logger.info(
            "[CompanionV2][media] stage=delivery event_ref=%s media=reaction state=cancelled "
            "reason=reaction_superseded_by_newer_turn elapsed_ms=%d",
            event_ref,
            round(_elapsed_now() * 1000),
        )
        return None

    elapsed = _elapsed_now()
    if budget > 0 and elapsed > budget:
        await _cancel_prefetch_task()
        reaction["attempted"] = True
        reaction["reason"] = "reaction_stale_expired"
        logger.info(
            "[CompanionV2][media] stage=delivery event_ref=%s media=reaction state=cancelled "
            "reason=reaction_stale_expired elapsed_ms=%d budget_ms=%d",
            event_ref,
            round(elapsed * 1000),
            round(budget * 1000),
        )
        return None

    wait_budget = _resolve_deferred_wait_budget(
        reaction,
        has_prefetch=task is not None,
        max_tail_wait_seconds=max_tail_wait_seconds,
        max_wait_seconds=max_wait_seconds,
        clock=clock,
    )
    timeout_reason = "reaction_tail_timeout"
    if budget > 0 and budget - elapsed <= wait_budget:
        wait_budget = max(0.001, budget - elapsed)
        timeout_reason = "reaction_stale_expired"
    if task is None:
        try:
            coro = _retrieve_core_reaction_image(
                event, reaction, authorize=authorize, delivery_mode="separate_after",
            )
            image = await asyncio.wait_for(coro, timeout=wait_budget)
        except asyncio.TimeoutError:
            reaction["attempted"] = True
            reaction["reason"] = timeout_reason
            logger.info(
                "[CompanionV2][media] stage=delivery event_ref=%s media=reaction state=cancelled "
                "reason=%s budget_ms=%d",
                event_ref, timeout_reason,
                round(float(wait_budget or 0.0) * 1000),
            )
            return None
    else:
        image, prepared = await _consume_prefetch(
            task,
            core.get("_private_input_signal"),
            timeout=wait_budget,
        )
        if not prepared:
            if not reaction.get("attempted"):
                reaction["attempted"] = True
                reaction["reason"] = timeout_reason
                logger.info(
                    "[CompanionV2][media] stage=delivery event_ref=%s media=reaction state=cancelled "
                    "reason=%s budget_ms=%d",
                    event_ref, timeout_reason,
                    round(float(wait_budget or 0.0) * 1000),
                )
            return None
        for key in ("attempted", "reason", "payload", "content_hash", "delivery_mode",
                    "image_format", "dispatch_state", "read_only"):
            if key in prepared:
                reaction[key] = prepared[key]
        if image is not None:
            object.__setattr__(image, "_companion_v2_reaction_attachment", reaction)

    if image is None:
        return None

    if _is_deferred_group_reaction_superseded(event, core, reaction):
        reaction["attempted"] = True
        reaction["reason"] = "reaction_superseded_by_newer_turn"
        logger.info(
            "[CompanionV2][media] stage=delivery event_ref=%s media=reaction state=cancelled "
            "reason=reaction_superseded_by_newer_turn elapsed_ms=%d",
            event_ref,
            round(_elapsed_now() * 1000),
        )
        return None

    elapsed_after = _elapsed_now()
    if budget > 0 and elapsed_after > budget:
        reaction["attempted"] = True
        reaction["reason"] = "reaction_stale_expired"
        logger.info(
            "[CompanionV2][media] stage=delivery event_ref=%s media=reaction state=cancelled "
            "reason=reaction_stale_expired elapsed_ms=%d budget_ms=%d",
            event_ref,
            round(elapsed_after * 1000),
            round(budget * 1000),
        )
        return None

    return MessageChain(chain=[image])


def observe_core_reaction_returned(event, message, *, submit):
    """Count usage only for an original included in a returned platform send."""
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    reaction = core.get("_reaction_reply") if isinstance(core, dict) else None
    if not reaction or reaction.get("dispatch_state") == "returned":
        return
    if not any(getattr(part, "_companion_v2_reaction_attachment", None) is reaction
               for part in getattr(message, "chain", ())):
        return
    reaction["dispatch_state"] = "returned"
    semantic = reaction["semantic"]
    observed_at = semantic.app.now()
    read_only = bool(reaction.get("read_only")) or _prepared_read_only_reaction(core.get("prepared"), event)
    if callable(submit) and not read_only:
        submit(lambda: semantic.reactions.mark_reply_returned(
            reaction["context"], reaction["turn_id"], "reply-attachment", reaction["payload"],
            reaction["content_hash"], observed_at))
    logger.info("[CompanionV2] 表情附件发送返回 event_ref=%s",
                core["prepared"].get("event_ref", "unknown"))
