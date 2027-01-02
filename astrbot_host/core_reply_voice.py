"""Apply configured TTS to authorized AstrBot core replies."""

from collections import OrderedDict, deque
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timezone
import asyncio
import inspect
import re
import threading
import time
from typing import Any

from astrbot.api import logger
from astrbot.core.message.components import At, AtAll, Plain, Record, Reply
from astrbot.core.message.message_event_result import MessageChain

from companion_v2.conversation.multimodal_gate import (
    evaluate_voice_delivery_gate,
    evaluate_voice_turn_gate,
    resolve_gate_engine,
)
from companion_v2.conversation.segment_control import LLM_SEGMENT_MARKER
from companion_v2.conversation.segmentation import TRAILING_BUBBLE_COMMA_CHARS
from companion_v2.conversation.text_processing import markdown_code_runs, unwrap_text_emit_calls
from companion_v2.conversation.asmr_adapters import AsmrRuntimeConfig, resolve_effective_voice_cue
from companion_v2.conversation.voice_prosody import (
    choose_shape, extract_emotion_cues, local_rate_for, policy_rhythm_hint, shape_from_policy,
)
from companion_v2.conversation.voice_reply import (
    HEAD_START_FIRST_CHUNK_CHARS,
    HEAD_START_THRESHOLD_CHARS,
    VoiceIntentTier,
    VoiceReplyPolicy,
    authored_singing,
    classify_voice_intent_tier,
    compact_provider_direction,
    detected_speech_language,
    is_minimal_persona_mode,
    is_pure_spoken_prose,
    progressive_speech_chunks,
    separate_spoken,
    speech_candidates,
    speech_chunks,
    speech_covers_visible,
    speech_delivery_cue,
    strip_voice_markup,
    tts_wait_budget,
    voice_policy_for_turn,
    voice_wrapper_pairing,
    with_minimal_persona_mode,
    wrap_authored_speech,
)
from .audio.qq_voice import is_qq_voice_platform, normalize_qq_voice_base64
from .core_reply import CORE_REPLY_CONTEXT_EXTRA
from .core_reply_presentation import core_reply_presentation
from companion_v2.conversation.voice_markup import (
    MAX_PC_INSTRUCTION_CHARS,
    extract_pc_instructions,
    merge_voice_delivery_cues,
    slice_speech,
    strip_singing_provider_cue,
    visible_speech,
)
from .voice import VoiceAudioTooLargeError, _http_status_code, _sanitize_tts_error_detail, singsing_config_origin


from companion_v2.execution.models import digest
from companion_v2.foundation.refs import normalize_utc
from companion_v2.storage.tuning_config import active_tts_max_concurrency

MAX_CONCURRENT_TTS = 3
MAX_CHUNK_ESTIMATED_SECONDS = 75.0
MAX_DEFERRED_REPAIR_TIMEOUT_SECONDS = 20.0
DEFERRED_REPAIR_BUDGET_FRACTION = 0.4
# Turns are synthesized segment by segment; the turn-wide <pc_instr> note is
# lifted once and cached on the reply context under this key.
TURN_INSTRUCTIONS_KEY = "_voice_turn_instructions"

_VOICE_RUNTIME_EVENTS_LOCK = threading.Lock()
_VOICE_RUNTIME_EVENTS_MAX_ROUTES = 64
_VOICE_RUNTIME_EVENTS_MAX_PER_ROUTE = 12
_VOICE_RUNTIME_EVENTS: OrderedDict[str, deque[dict[str, Any]]] = OrderedDict()


def voice_route_key(context) -> str:
    """Return the exact redacted route fingerprint shared with ``conversation_voice_cooldowns``."""
    scope = getattr(context, "scope", None)
    role_binding = getattr(context, "role_binding", None)
    role = getattr(role_binding, "role", None)
    if scope is None or role is None:
        return ""
    kind = getattr(getattr(scope, "kind", None), "value", None)
    installation_id = getattr(scope, "installation_id", None)
    platform = getattr(scope, "platform", None)
    bot_id = getattr(scope, "bot_id", None)
    account_id = getattr(scope, "account_id", None)
    conversation_id = getattr(scope, "conversation_id", None)
    if not (installation_id and platform and kind and conversation_id):
        return ""
    try:
        return digest([
            installation_id,
            platform,
            kind,
            bot_id,
            account_id,
            conversation_id,
            role,
        ])
    except Exception:
        return ""


def _parse_utc_iso(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)


def inspect_voice_route_cooldown(delivery_or_runtime, context, *, now: datetime | None = None) -> dict[str, Any]:
    """Read-only inspection of active window voice cooldown for ``context`` (never mutates DB)."""
    result: dict[str, Any] = {"active": False, "until_at": None, "remaining_seconds": None}
    if delivery_or_runtime is None or context is None:
        return result
    rem_getter = getattr(delivery_or_runtime, "remaining_core_route_cooldown", None)
    if callable(rem_getter):
        try:
            raw_rem = rem_getter(context)
            if isinstance(raw_rem, (int, float)) and not isinstance(raw_rem, bool):
                rem = max(0.0, float(raw_rem))
                result["active"] = rem > 0
                result["remaining_seconds"] = round(rem, 1)
                return result
        except Exception:
            pass
    runtime = getattr(delivery_or_runtime, "runtime", None)
    if runtime is None and callable(getattr(delivery_or_runtime, "read_one", None)):
        runtime = delivery_or_runtime
    if runtime is None or not callable(getattr(runtime, "read_one", None)):
        return result
    route_key = voice_route_key(context)
    if not route_key:
        return result
    try:
        row = runtime.read_one(
            "SELECT part_id, until_at FROM conversation_voice_cooldowns WHERE route_key = ?",
            (route_key,),
        )
    except Exception:
        return result
    if row is None:
        return result
    until_raw = row["until_at"] if isinstance(row, Mapping) or hasattr(row, "keys") else getattr(row, "until_at", None)
    until_dt = _parse_utc_iso(until_raw)
    if until_dt is None:
        return result
    clock_now = now
    if clock_now is None:
        clock = getattr(delivery_or_runtime, "now", None)
        if callable(clock):
            try:
                clock_now = clock()
            except Exception:
                clock_now = None
    if clock_now is None:
        clock_now = datetime.now(timezone.utc)
    try:
        now_dt = normalize_utc(clock_now, field="voice_cooldown_clock")
    except Exception:
        now_dt = clock_now if clock_now.tzinfo is not None else clock_now.replace(tzinfo=timezone.utc)
    remaining = (until_dt - now_dt).total_seconds()
    if remaining <= 0:
        return {"active": False, "until_at": None, "remaining_seconds": 0.0}
    return {
        "active": True,
        "until_at": until_dt.isoformat(),
        "remaining_seconds": round(remaining, 1),
    }


def record_voice_runtime_event(
    context,
    *,
    state: str,
    reason: str = "",
    event_ref: str = "",
    gate_reason: str = "",
    error_type: str = "",
    http_status: int | None = None,
    cooldown_seconds: int | None = None,
    remaining_seconds: float | None = None,
    provider_id: str = "",
    tier: str = "",
    observed_at: str | None = None,
) -> dict[str, Any]:
    """Append a bounded, secret-free voice delivery/skip record for read-only diagnostics."""
    entry: dict[str, Any] = {
        "state": str(state or "unknown"),
        "observed_at": observed_at or datetime.now(timezone.utc).isoformat(),
    }
    if reason:
        entry["reason"] = str(reason)
    if event_ref:
        entry["event_ref"] = str(event_ref)[:64]
    if gate_reason:
        entry["gate_reason"] = str(gate_reason)[:80]
    if error_type:
        entry["error_type"] = str(error_type)[:80]
    if isinstance(http_status, int) and not isinstance(http_status, bool):
        entry["http_status"] = http_status
    if isinstance(cooldown_seconds, int) and not isinstance(cooldown_seconds, bool):
        entry["cooldown_seconds"] = cooldown_seconds
    if isinstance(remaining_seconds, (int, float)) and not isinstance(remaining_seconds, bool):
        entry["remaining_seconds"] = round(max(0.0, float(remaining_seconds)), 1)
    if provider_id:
        entry["provider_id"] = str(provider_id)[:80]
    if tier:
        entry["tier"] = str(tier)[:32]
    key = voice_route_key(context)
    if not key:
        return entry
    with _VOICE_RUNTIME_EVENTS_LOCK:
        bucket = _VOICE_RUNTIME_EVENTS.get(key)
        if bucket is None:
            bucket = deque(maxlen=_VOICE_RUNTIME_EVENTS_MAX_PER_ROUTE)
            _VOICE_RUNTIME_EVENTS[key] = bucket
        else:
            _VOICE_RUNTIME_EVENTS.move_to_end(key)
        bucket.append(entry)
        while len(_VOICE_RUNTIME_EVENTS) > _VOICE_RUNTIME_EVENTS_MAX_ROUTES:
            _VOICE_RUNTIME_EVENTS.popitem(last=False)
    return entry


def get_recent_voice_runtime_events(context, *, limit: int = 8) -> tuple[dict[str, Any], ...]:
    """Return recent secret-free voice runtime events for ``context`` (oldest to newest)."""
    key = voice_route_key(context)
    if not key:
        return ()
    capped = max(1, min(int(limit), _VOICE_RUNTIME_EVENTS_MAX_PER_ROUTE))
    with _VOICE_RUNTIME_EVENTS_LOCK:
        bucket = _VOICE_RUNTIME_EVENTS.get(key)
        if not bucket:
            return ()
        return tuple(dict(item) for item in list(bucket)[-capped:])


def reset_voice_runtime_events(context=None) -> None:
    """Clear recorded in-memory voice runtime diagnostic events (all or one route)."""
    with _VOICE_RUNTIME_EVENTS_LOCK:
        if context is None:
            _VOICE_RUNTIME_EVENTS.clear()
            return
        key = voice_route_key(context)
        if key:
            _VOICE_RUNTIME_EVENTS.pop(key, None)


def _deferred_voice_total_budget(policy: VoiceReplyPolicy) -> float:
    budget = tts_wait_budget(policy, segment_index=0, segment_count=1, whole_reply=True)
    if isinstance(budget, (int, float)) and budget > 0:
        return float(budget)
    raw = getattr(policy, "timeout_seconds", 60)
    try:
        val = float(raw)
    except (TypeError, ValueError):
        val = 60.0
    return max(1.0, val)


def compute_deferred_repair_timeout(
    remaining_seconds: float,
    *,
    policy_timeout: float | None = None,
) -> float:
    """Cap deferred voice authoring repair at ``min(20s, remaining * 0.4)``."""
    rem = max(0.0, float(remaining_seconds))
    cap = min(MAX_DEFERRED_REPAIR_TIMEOUT_SECONDS, rem * DEFERRED_REPAIR_BUDGET_FRACTION)
    if isinstance(policy_timeout, (int, float)) and policy_timeout > 0:
        cap = min(cap, float(policy_timeout))
    return cap


_TEXT_ONLY_SUPPRESSION_REASONS = frozenset({"explicit_text_only", "user_text_only_request"})


def _apply_explicit_voice_gate_exemption(delivery_gate, tier: VoiceIntentTier):
    """Align ``VoiceIntentTier.EXPLICIT`` exemption across all voice delivery entrypoints.

    Explicit voice / ASMR / singing requests are never silently dropped by ambient
    Tier-1 or delivery heuristics — only an explicit ``text_only`` request overrides them.
    """
    if (
        not delivery_gate.allow
        and tier is VoiceIntentTier.EXPLICIT
        and delivery_gate.reason not in _TEXT_ONLY_SUPPRESSION_REASONS
    ):
        reason = (
            "explicit_voice_exempt_from_min_chars"
            if delivery_gate.reason == "short_reply_below_min_speech_chars"
            else "explicit_voice_exempt"
        )
        return replace(delivery_gate, allow=True, reason=reason)
    return delivery_gate


def _handle_voice_cooldown_skip(
    core,
    prepared,
    note: dict[str, Any],
    delivery,
    context,
    cooldown: int,
    *,
    tier: VoiceIntentTier | None = None,
) -> dict[str, Any]:
    """Log and record a structured redacted cooldown skip when ``claim_core_route`` returns None."""
    event_ref = str(prepared.get("event_ref", "unknown") if isinstance(prepared, Mapping) else "unknown")
    cd_state = inspect_voice_route_cooldown(delivery, context)
    remaining = cd_state.get("remaining_seconds")
    cooldown_int = int(cooldown)
    note["state"] = "cooldown"
    note["cooldown_seconds"] = cooldown_int
    if remaining is not None:
        note["remaining_seconds"] = remaining
    skip_record: dict[str, Any] = {
        "reason": "cooldown",
        "remaining_seconds": remaining,
        "cooldown_seconds": cooldown_int,
        "event_ref": event_ref,
    }
    if isinstance(core, dict):
        core["last_voice_skip"] = dict(skip_record)
    record_voice_runtime_event(
        context,
        state="cooldown",
        reason="cooldown",
        event_ref=event_ref,
        cooldown_seconds=cooldown_int,
        remaining_seconds=remaining,
        tier=tier.value if tier is not None else "",
    )
    logger.info(
        "[CompanionV2][media] stage=delivery event_ref=%s media=voice state=cooldown "
        "cooldown_seconds=%d remaining_seconds=%s",
        event_ref,
        cooldown_int,
        f"{remaining:.1f}" if isinstance(remaining, (int, float)) else "unknown",
    )
    return skip_record


def _max_concurrent_tts(policy=None) -> int:
    value = getattr(policy, "max_concurrent_tts", None)
    if isinstance(value, int) and not isinstance(value, bool) and value >= 1:
        return value
    return active_tts_max_concurrency(default=MAX_CONCURRENT_TTS)


_SINGSING_INSTRUCTION = (
    '遵守本轮触发条件和朗读范围，按语境自主选择说话或唱歌。'
    '适合说话时用 <pc_tts>实际要说的话</pc_tts>，'
    '适合唱歌时在最终正文用 <pc_tts style="sing">实际要唱的歌词</pc_tts>；'
    '同一条回复只选一种语音方式，多个唱歌标签均注明 style="sing"。'
    '按语境决定，触发模式允许且无合适内容时可以回复纯文字；用户只要文字时不要使用语音标签。'
    '用户明确要语音或唱歌时优先按其要求；不能满足时坦诚回复，不声称已经发送。'
    '唱歌标签内只写歌词，不叠加表演标记；不要在可见正文中写合成指令。'
)


_LANGUAGE_LABELS = {"zh": "中文", "ja": "日语", "en": "英语"}
_PRIMARY_MENTION_NOTE = "主要用户的已认证账号在本轮原生消息中被提及，且正文命中定向语音词。"


def static_voice_reply_policy(prepared):
    """Window-level voice policy for the cached system prompt.

    Keying the static voice protocol on ``configured_voice_reply_policy`` keeps
    ``sys_hash`` invariant across voice-eligible and cooldown/untriggered turns.
    Falls back to ``voice_reply_policy`` when a caller only supplies the active
    policy.
    """
    if not isinstance(prepared, Mapping):
        return None
    configured = prepared.get("configured_voice_reply_policy")
    policy = configured if configured is not None else prepared.get("voice_reply_policy")
    if not isinstance(policy, VoiceReplyPolicy):
        return policy
    static_features = prepared.get("static_contract_features")
    minimal = bool(
        isinstance(static_features, Mapping) and static_features.get("minimal_persona_mode")
    )
    rules_override = str(prepared.get("voice_rules_instruction") or "").strip()
    if not rules_override:
        material_rules = prepared.get("static_material_rules")
        if isinstance(material_rules, Mapping):
            rules_override = str(material_rules.get("voice_rules") or "").strip()
    if minimal or rules_override:
        return with_minimal_persona_mode(policy, minimal, voice_rules_override=rules_override)
    return policy


def static_voice_provider_instruction(prepared):
    """Window-level TTS performance guidance paired with ``static_voice_reply_policy``."""
    if not isinstance(prepared, Mapping):
        return ""
    if "configured_voice_provider_instruction" in prepared:
        direction = str(prepared.get("configured_voice_provider_instruction") or "")
    else:
        direction = str(prepared.get("voice_provider_instruction") or "")
    material_rules = prepared.get("static_material_rules")
    if direction and isinstance(material_rules, Mapping):
        from companion_v2.system_prompts.catalog import (
            BREEZE_DIRECTION,
            DRAMA_DIRECTION,
            INDEXTTS_DIRECTION,
            S3_PRO_DIRECTION,
        )
        stripped = direction.strip()
        for key, builtin in (
            ("voice_drama", DRAMA_DIRECTION),
            ("voice_s3_pro", S3_PRO_DIRECTION),
            ("voice_indextts", INDEXTTS_DIRECTION),
            ("voice_breeze", BREEZE_DIRECTION),
        ):
            custom = str(material_rules.get(key) or "").strip()
            if custom and stripped == builtin.strip():
                return custom
    return direction


def static_voice_singsing_enabled(prepared):
    """Window-level singing capability paired with ``static_voice_reply_policy``."""
    if not isinstance(prepared, Mapping):
        return False
    if "configured_voice_singsing_enabled" in prepared:
        return bool(prepared.get("configured_voice_singsing_enabled"))
    return bool(prepared.get("voice_singsing_enabled"))


def _prepared_user_text(prepared):
    if not isinstance(prepared, Mapping):
        return ""
    native_input = prepared.get("native_input")
    text = getattr(native_input, "text", None)
    if isinstance(text, str) and text.strip():
        return text
    raw = prepared.get("text")
    return raw if isinstance(raw, str) else ""


def apply_multimodal_voice_gate(prepared):
    """Apply Laya ``reply_form`` and Tier 1 suppressors to per-turn ``voice_reply_policy``.

    Keeps ``configured_voice_reply_policy`` untouched so the cached system prompt
    remains byte-identical across turns. Explicit user voice requests are never blocked.
    """
    if not isinstance(prepared, dict):
        return None
    laya_decision = prepared.get("laya_decision")
    turn_bundle = prepared.get("laya_turn_bundle") or prepared.get("turn_intent_bundle")
    engine = resolve_gate_engine(prepared=prepared, field="voice_gate_engine")
    marker = (
        id(laya_decision) if isinstance(laya_decision, Mapping) else None,
        id(turn_bundle) if turn_bundle is not None else None,
        engine,
    )
    if prepared.get("_voice_multimodal_gate_marker") == marker:
        return prepared.get("voice_multimodal_gate")
    static_policy = static_voice_reply_policy(prepared)
    active_policy = prepared.get("voice_reply_policy")
    if not isinstance(static_policy, VoiceReplyPolicy) and not isinstance(active_policy, VoiceReplyPolicy):
        return None
    user_text = _prepared_user_text(prepared)
    explicit_flag = bool(prepared.get("voice_explicit_request"))
    primary_mention = bool(prepared.get("voice_primary_mention"))
    random_flip = bool(prepared.get("voice_random_flip"))
    channel = str(prepared.get("channel") or "").strip().lower()
    if channel not in {"private", "group"}:
        context = prepared.get("context")
        scope = getattr(context, "scope", None)
        scope_kind = getattr(scope, "kind", None)
        channel = "group" if getattr(scope_kind, "value", scope_kind) == "group" else "private"
    policy_for_check = active_policy if isinstance(active_policy, VoiceReplyPolicy) else static_policy
    gate = evaluate_voice_turn_gate(
        user_text=user_text,
        policy=policy_for_check,
        primary_mention=primary_mention or explicit_flag,
        laya_decision=laya_decision if isinstance(laya_decision, Mapping) else None,
        turn_intent_bundle=turn_bundle,
        engine=engine,
        random_flip=random_flip,
        channel=channel,
        batch_id=prepared.get("turn_id") or prepared.get("event_ref") or "",
    )
    prepared["_voice_multimodal_gate_marker"] = marker
    prepared["voice_multimodal_gate"] = gate.to_dict()
    if not gate.allow and isinstance(active_policy, VoiceReplyPolicy):
        if "configured_voice_reply_policy" not in prepared:
            prepared["configured_voice_reply_policy"] = active_policy
        prepared["voice_reply_policy"] = None
        logger.info(
            "[CompanionV2][media] stage=gate event_ref=%s media=voice state=suppressed reason=%s tier=%s reply_form=%s",
            prepared.get("event_ref", "unknown"), gate.reason, gate.tier, gate.reply_form or "-",
        )
    elif (gate.allow and gate.tier == "laya_reply_form"
          and gate.reply_form in {"voice", "text_voice"}
          and isinstance(static_policy, VoiceReplyPolicy)
          and static_policy.trigger_mode != "request"
          and static_policy.chance(channel) > 0):
        activated = active_policy if isinstance(active_policy, VoiceReplyPolicy) else voice_policy_for_turn(static_policy, user_text)
        if gate.reply_form == "text_voice" and activated.delivery_mode == "voice_only":
            activated = replace(activated, delivery_mode="voice_and_text")
        prepared["voice_reply_policy"] = activated
        logger.info(
            "[CompanionV2][media] stage=gate event_ref=%s media=voice state=activated reason=%s reply_form=%s",
            prepared.get("event_ref", "unknown"), gate.reason, gate.reply_form,
        )
    return prepared["voice_multimodal_gate"]


def _active_multitarget_slots_for_voice(event) -> tuple[dict, ...]:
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
    if not isinstance(bundle, Mapping):
        return ()
    raw_slots = bundle.get("slots")
    if not isinstance(raw_slots, (list, tuple)):
        return ()
    return tuple(slot for slot in raw_slots if isinstance(slot, dict) and not slot.get("recalled"))


def reconcile_multitarget_voice_policy(event, prepared):
    """Evaluate per-slot voice turn gates so one slot's conflict never silences peer slots."""
    if event is None or not isinstance(prepared, dict):
        return ()
    active_slots = _active_multitarget_slots_for_voice(event)
    if len(active_slots) < 2:
        return ()
    static_policy = static_voice_reply_policy(prepared)
    active_policy = prepared.get("voice_reply_policy")
    base_policy = (
        static_policy
        if isinstance(static_policy, VoiceReplyPolicy)
        else (active_policy if isinstance(active_policy, VoiceReplyPolicy) else None)
    )
    if not isinstance(base_policy, VoiceReplyPolicy):
        return ()
    engine = resolve_gate_engine(prepared=prepared, field="voice_gate_engine")
    channel = str(prepared.get("channel") or "group").strip().lower()
    if channel not in {"private", "group"}:
        channel = "group"
    random_flip = bool(prepared.get("voice_random_flip"))
    allowed_policies: list[VoiceReplyPolicy] = []
    for idx, slot in enumerate(active_slots):
        slot_text = str(slot.get("text") or "").strip()
        slot_bundle = slot.get("laya_turn_bundle")
        slot_laya = slot.get("laya_decision")
        if idx == 0:
            if not slot_text:
                slot_text = _prepared_user_text(prepared)
            if slot_bundle is None:
                slot_bundle = prepared.get("laya_turn_bundle") or prepared.get("turn_intent_bundle")
            if slot_laya is None:
                slot_laya = prepared.get("laya_decision")
        slot_explicit = bool(slot.get("voice_explicit_request")) or (
            idx == 0 and bool(prepared.get("voice_explicit_request"))
        )
        slot_primary = bool(slot.get("voice_primary_mention")) or (
            idx == 0 and bool(prepared.get("voice_primary_mention"))
        )
        slot_policy = slot.get("voice_reply_policy")
        policy_for_slot = slot_policy if isinstance(slot_policy, VoiceReplyPolicy) else base_policy
        gate = evaluate_voice_turn_gate(
            user_text=slot_text,
            policy=policy_for_slot,
            primary_mention=slot_primary or slot_explicit,
            laya_decision=slot_laya if isinstance(slot_laya, Mapping) else None,
            turn_intent_bundle=slot_bundle,
            engine=engine,
            random_flip=random_flip,
            channel=channel,
            batch_id=slot.get("turn_id") or prepared.get("turn_id") or prepared.get("event_ref") or "",
        )
        slot_eligible = bool(gate.allow)
        if slot_eligible and not isinstance(slot_policy, VoiceReplyPolicy):
            if policy_for_slot.trigger_mode == "request":
                slot_eligible = gate.tier == "explicit_override"
            elif policy_for_slot.chance(channel) <= 0 and gate.tier not in {"explicit_override", "gate_prompt"}:
                slot_eligible = False
        slot["voice_gate"] = gate.to_dict()
        slot["voice_allowed"] = slot_eligible
        if slot_eligible:
            allowed_policies.append(policy_for_slot)

    if allowed_policies:
        if not isinstance(prepared.get("voice_reply_policy"), VoiceReplyPolicy):
            if "configured_voice_reply_policy" not in prepared:
                prepared["configured_voice_reply_policy"] = base_policy
            prepared["voice_reply_policy"] = allowed_policies[0]
            logger.info(
                "[CompanionV2][media] stage=gate event_ref=%s media=voice state=multitarget_isolated allowed_slots=%s",
                prepared.get("event_ref", "unknown"),
                ",".join(str(s.get("slot") or "") for s in active_slots if s.get("voice_allowed")),
            )
    elif isinstance(prepared.get("voice_reply_policy"), VoiceReplyPolicy):
        if "configured_voice_reply_policy" not in prepared:
            prepared["configured_voice_reply_policy"] = base_policy
        prepared["voice_reply_policy"] = None
    return active_slots


def voice_turn_note(prepared, *, event=None):
    """Per-turn voice eligibility and overrides carried in the uncached user tail."""
    apply_multimodal_voice_gate(prepared)
    active_mt_slots = reconcile_multitarget_voice_policy(event, prepared) if event is not None else ()
    static_policy = static_voice_reply_policy(prepared)
    if not isinstance(static_policy, VoiceReplyPolicy):
        return ""
    active_policy = prepared.get("voice_reply_policy") if isinstance(prepared, Mapping) else None
    if not isinstance(active_policy, VoiceReplyPolicy):
        return ("本轮不使用语音回复：不要输出 <pc_tts> 或任何语音标签，"
                "按普通可见文字回复，不要向用户解释这条规则。")
    notes = []
    if active_policy.uses_model_tags:
        if active_policy.trigger_mode == "always":
            notes.append("本轮语音可用：请按系统语音规则输出语音标签。")
        elif active_policy.trigger_mode == "request":
            notes.append("本轮已命中语音请求：请按系统语音规则输出语音标签。")
        else:
            notes.append("本轮语音可用：可按语境自主决定是否输出语音标签。")
        hint = policy_rhythm_hint(active_policy)
        if hint:
            notes.append(hint)
        if active_policy.language != "zh" and active_policy.foreign_text_mode == "translation":
            notes.append(
                "每段外语先写语音标签，紧接一份完整中文译文，这份译文就是给对方看的回复。"
                "同一意思只答一次，标签前不写中文草稿，译文后不再换称呼、缩写或改口复述。"
            )
    if len(active_mt_slots) >= 2:
        allowed_ids = [f"slot{s.get('slot')}" for s in active_mt_slots if s.get("voice_allowed")]
        blocked_ids = [f"slot{s.get('slot')}" for s in active_mt_slots if not s.get("voice_allowed")]
        if allowed_ids and blocked_ids:
            notes.append(
                f"多目标槽位语音隔离：{'、'.join(blocked_ids)} 仅用文字回复不要输出语音标签；"
                f"{'、'.join(allowed_ids)} 可按语音规则正常使用语音标签。"
            )
    if active_policy.language != static_policy.language:
        label = _LANGUAGE_LABELS.get(active_policy.language, active_policy.language)
        detail = f"本轮用户指定语种为{label}：语音标签内请改用自然{label}表达。"
        if active_policy.language == "zh":
            detail += "用户要求中文时标签内直接写中文，不再另附译文。"
        notes.append(detail)
    if active_policy.delivery_mode != static_policy.delivery_mode and active_policy.delivery_mode == "voice_only":
        notes.append("本轮为仅语音发送：请把全部口语正文放进语音标签内，标签外不重复普通文字。")
    if bool(isinstance(prepared, Mapping) and prepared.get("voice_primary_mention")):
        notes.append(_PRIMARY_MENTION_NOTE)
        mention_extra = static_policy.primary_mention_prompt.strip()
        if mention_extra:
            notes.append(mention_extra)
    else:
        active_extra = active_policy.extra_prompt.strip()
        static_extra = static_policy.extra_prompt.strip()
        if active_extra and active_extra != static_extra:
            notes.append(active_extra)
    if static_voice_singsing_enabled(prepared):
        if bool(isinstance(prepared, Mapping) and prepared.get("voice_singsing_enabled")):
            notes.append('本轮支持按语境使用唱歌样式（style="sing"）。')
        else:
            notes.append('本轮不使用唱歌样式（不要使用 style="sing"）。')
    if active_policy.asmr_enabled and active_policy.asmr_mode == "always":
        if active_policy.uses_model_tags:
            notes.append(
                '本轮处于沉浸 ASMR 模式：请在 <pc_tts> 标签上标注 mode="asmr"'
                '（可按语境附 ear="center|left|right|pan_lr|pan_rl"、closeness="close|whisper"、pace="slow"），'
                '以轻柔贴耳的自然气声表达。'
            )
        else:
            notes.append("本轮处于沉浸 ASMR 模式：请以轻柔贴耳、语速舒缓的自然低语口吻表达。")
    return "\n".join(notes)


# Breeze 硬格式 reminder：只重复输出形状（先一行说明、再下一行语音块），
# 不写任何表演内容，也不做插件侧推导。它只能进本轮用户尾注，不能进 system prompt。
_BREEZE_FORMAT_REMINDER = (
    "本轮语音：先在最前面写一行 <pc_instr>…</pc_instr>（表演说明，不朗读、不显示），"
    "紧接下一行再按本轮语音规则写 <pc_tts>…</pc_tts>。"
)


def _breeze_direction_present(prepared, direction):
    """Whether this turn's provider guidance really is the Breeze direction block."""
    if not direction.strip():
        return False
    return bool(isinstance(prepared, Mapping) and prepared.get("voice_provider_is_breeze"))


def breeze_format_reminder(prepared):
    """Per-turn hard-format reminder for Breeze model-tag turns only.

    Rides the per-turn user tail (_turn_notes["voice"]) so sys_hash stays
    invariant; other engines, plain turns and disabled directions get nothing.
    """
    if not isinstance(prepared, Mapping):
        return ""
    policy = prepared.get("voice_reply_policy")
    if not isinstance(policy, VoiceReplyPolicy) or not policy.uses_model_tags:
        return ""
    direction = str(prepared.get("voice_provider_instruction") or "")
    if not _breeze_direction_present(prepared, direction):
        return ""
    return _BREEZE_FORMAT_REMINDER


def voice_prompt_instruction(
    policy,
    provider_instruction="",
    rules_override="",
    *,
    singsing=False,
    minimal_persona_mode=None,
):
    if not isinstance(policy, VoiceReplyPolicy):
        return ""
    from companion_v2.conversation.voice_reply import capability_instruction

    use_minimal = (
        is_minimal_persona_mode(policy)
        if minimal_persona_mode is None
        else bool(minimal_persona_mode)
    )
    effective_override = (
        rules_override
        if isinstance(rules_override, str) and rules_override.strip()
        else getattr(policy, "_voice_rules_override", "")
    )
    rules = (
        policy.instruction_with_rules(effective_override, minimal=use_minimal)
        if (isinstance(effective_override, str) and effective_override.strip()) or use_minimal
        else policy.instruction
    )
    effective_provider = compact_provider_direction(provider_instruction, minimal=use_minimal)
    singing_instruction = (_SINGSING_INSTRUCTION
                           if singsing and policy.uses_model_tags and policy.direction_mode != "off" else "")
    return "\n".join(part for part in (
        capability_instruction(policy, minimal=use_minimal),
        rules,
        effective_provider,
        singing_instruction,
    ) if part)


def _voice_render_context(prepared):
    """Return full task context, or synthetic lightweight render context for TTS."""
    if not isinstance(prepared, Mapping):
        return None
    context = prepared.get("context")
    return context if context is not None else prepared.get("voice_render_context")


def _voice_scope_kind(prepared, context=None):
    """Resolve ``"group"`` / ``"private"`` scope kind for TTS overrides and cooldowns."""
    target = context if context is not None else _voice_render_context(prepared)
    kind = getattr(getattr(getattr(target, "scope", None), "kind", None), "value", None)
    if kind is not None:
        return kind
    if isinstance(prepared, Mapping):
        channel = str(prepared.get("channel") or "").strip().lower()
        if channel in ("group", "private"):
            return channel
    return None


def _cleanup_voice_policy(prepared):
    """Return active voice policy, or configured model-tag policy for non-voice turn cleanup."""
    if not isinstance(prepared, Mapping):
        return None
    active = prepared.get("voice_reply_policy")
    if isinstance(active, VoiceReplyPolicy):
        return active
    configured = prepared.get("configured_voice_reply_policy")
    if isinstance(configured, VoiceReplyPolicy) and configured.uses_model_tags:
        return configured
    return None


def observe_core_voice_response(event, response, *, final=True):
    """Capture speech before native regex segmentation can break its wrappers."""
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if (not isinstance(core, dict) or response is None or getattr(response, "is_chunk", False)
            or getattr(response, "role", None) != "assistant"
            or getattr(response, "tools_call_name", ())):
        return
    if core.get("_voice_observed_response") is response:
        return
    core["_voice_observed_response"] = response
    prepared = core.get("prepared")
    policy = prepared.get("voice_reply_policy") if isinstance(prepared, Mapping) else None
    cleanup_policy = _cleanup_voice_policy(prepared)
    strip_cues = bool(isinstance(policy, VoiceReplyPolicy) and getattr(policy, "language", "zh") != "zh")
    singsing = bool(isinstance(prepared, Mapping) and (
        prepared.get("voice_singsing_enabled") or prepared.get("configured_voice_singsing_enabled")
    ))
    result_chain = getattr(response, "result_chain", None)
    chain = getattr(result_chain, "chain", None)
    if isinstance(chain, list):
        text = _plain_text(result_chain)
        visible, spans, cleaned = _clean_plain_runs(
            result_chain, cleanup_policy, unwrap_calls=False, singsing=singsing, strip_stage_cues=strip_cues,
        )
        if visible != text:
            chain[:] = cleaned.chain
    else:
        text = getattr(response, "completion_text", "") or ""
        visible, spans = separate_spoken(text, cleanup_policy, singsing=singsing, strip_stage_cues=strip_cues)
        if visible != text:
            response.completion_text = visible
    if isinstance(policy, VoiceReplyPolicy):
        # The chain above is now the visible text: the note is already gone from
        # it, so harvest the raw reply before _turn_instructions reads the chain.
        _remember_turn_instructions(core, text)
    if not isinstance(policy, VoiceReplyPolicy):
        spans = ()
    core["_voice_checked_code_reply"] = visible if any(is_code for is_code, _ in markdown_code_runs(visible)) else ""
    repaired = core.pop("_voice_repaired_response", None)
    deferred_repair = core.get("_voice_deferred_repair")
    is_deferred_repair = isinstance(deferred_repair, dict) and deferred_repair.get("response") is response
    existing_authored = core.get("_voice_authored")
    if repaired is not None and repaired["response"] is response:
        plan = dict(repaired["plan"])
        if isinstance(existing_authored, dict) and existing_authored.get("singing"):
            plan["singing"] = True
        elif final and singsing and authored_singing(text):
            plan["singing"] = True
        core["_voice_authored"] = plan
        spans = plan["spans"]
    elif isinstance(existing_authored, dict) and existing_authored.get("_incremental_stream"):
        # Incremental stream delivery already tracks live cursor offsets against
        # emitted bubbles; keep its cursor/used state while recording singing.
        if final and singsing and authored_singing(text):
            existing_authored["singing"] = True
    elif spans:
        core["_voice_authored"] = {"visible": visible, "spans": spans, "cursor": 0, "used": set(),
            "singing": bool(final and singsing and authored_singing(text))}
    elif not is_deferred_repair:
        core.pop("_voice_authored", None)
    if isinstance(policy, VoiceReplyPolicy):
        reason = (
            "authored"
            if spans
            else "deferred_authoring"
            if is_deferred_repair
            else "plain_generation"
            if policy.generation_mode == "plain" and policy.trigger_mode != "adaptive"
            else "no_authored_speech"
        )
        core["_voice_response_diagnostics"] = {
            "mode": policy.trigger_mode,
            "spoken_spans": len(spans),
            "reason": reason,
        }
        logger.info("[CompanionV2][media] stage=response event_ref=%s media=voice mode=%s spans=%s reason=%s",
                    prepared.get("event_ref", "unknown"), policy.trigger_mode, len(spans),
                    core["_voice_response_diagnostics"]["reason"])


def clean_core_voice_response_text(event, response):
    """Run post-voice exact-dedup safety net while keeping authored voice span offsets aligned."""
    if (response is None or getattr(response, "role", None) != "assistant"
            or getattr(response, "is_chunk", False)):
        return 0
    from .core_reply_cleanup import clean_reply_text

    text = getattr(response, "completion_text", "") or ""
    cleaned, removed = clean_reply_text(text)
    if not removed:
        return 0
    response.completion_text = cleaned
    for part in getattr(getattr(response, "result_chain", None), "chain", ()) or ():
        if type(getattr(part, "text", None)) is str:
            part.text, _ = clean_reply_text(part.text)
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    authored = core.get("_voice_authored") if isinstance(core, dict) else None
    if isinstance(authored, dict) and authored.get("visible") == text:
        old_len = len(text)
        new_len = len(cleaned)
        remapped, seen = [], set()
        for offset, speech in authored.get("spans", ()):
            if new_len <= 0:
                continue
            if offset >= new_len:
                delta = old_len - new_len
                mapped = offset - delta if delta > 0 and offset >= delta else 0
                mapped = max(0, min(mapped, new_len - 1))
            else:
                mapped = offset
            key = (mapped, speech)
            if key not in seen:
                seen.add(key)
                remapped.append((mapped, speech))
        authored["visible"] = cleaned
        authored["spans"] = tuple(remapped)
    return removed


def capture_core_voice_message(event, message):
    """Consume native tool speech before text cleanup or segmentation."""
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    prepared = core.get("prepared") if isinstance(core, dict) else None
    policy = prepared.get("voice_reply_policy") if isinstance(prepared, Mapping) else None
    cleanup_policy = _cleanup_voice_policy(prepared)
    source = _plain_text(message)
    if isinstance(core, dict):
        # 原生消息里的说明同样要在清理/分段前抓住：整轮第一条写入缓存并广播到每段。
        _remember_turn_instructions(core, source)
    if not isinstance(cleanup_policy, VoiceReplyPolicy) or _already_checked_code(core, source):
        return message
    singsing = bool(isinstance(prepared, Mapping) and (
        prepared.get("voice_singsing_enabled") or prepared.get("configured_voice_singsing_enabled")
    ))
    strip_cues = bool(isinstance(policy, VoiceReplyPolicy) and getattr(policy, "language", "zh") != "zh")
    visible, spans, cleaned = _clean_plain_runs(
        message, cleanup_policy, singsing=singsing, strip_stage_cues=strip_cues,
    )
    if spans and isinstance(policy, VoiceReplyPolicy):
        existing_authored = core.get("_voice_authored") if isinstance(core, dict) else None
        singing_flag = bool(
            (isinstance(existing_authored, dict) and existing_authored.get("singing"))
            or (singsing and authored_singing(source))
        )
        core["_voice_authored"] = {
            "visible": visible, "spans": spans, "cursor": 0, "used": set(),
            "singing": singing_flag,
        }
        return cleaned
    if visible == source:
        return message
    # 未配对/未闭合的语音包装已经被 separate_spoken 去掉；这里如果退回原始消息，
    # 字面量 <pc_tts> 就会随正文发给用户，因为下游协议清洗刻意排除了 tts 家族。
    # plain 生成模式下成对标签也走这条分支，所以 state 只描述"清理了包装"，
    # 由 pairing 区分成对/未成对，避免把成对标签误记成 unpaired。
    paired, stray = voice_wrapper_pairing(source)
    pairing = "unpaired" if stray else ("paired" if paired else "other")
    logger.info("[CompanionV2][media] stage=voice_cleanup event_ref=%s media=voice "
                "state=voice_wrapper_cleanup pairing=%s paired_wrappers=%d stray_tags=%d "
                "removed_chars=%d visible_chars=%d",
                prepared.get("event_ref", "unknown"), pairing, paired, stray,
                len(source) - len(visible), len(visible))
    return cleaned


def _find_authored_span(authored_visible, needle, cursor):
    start = authored_visible.find(needle, cursor)
    if start >= 0:
        return start, start + len(needle)
    if not needle or cursor >= len(authored_visible):
        return -1, -1
    from companion_v2.conversation.segment_control import LLM_SEGMENT_MARKER, control_token_ranges
    if not control_token_ranges(authored_visible):
        return -1, -1
    stripped_parts, orig_indices = [], []
    offset = cursor
    for line in authored_visible[cursor:].splitlines(keepends=True):
        if line.count(LLM_SEGMENT_MARKER) == 1:
            left, right = line.split(LLM_SEGMENT_MARKER)
            if not (left.strip() and right.strip()):
                if left.strip():
                    for idx, ch in enumerate(left.rstrip()):
                        stripped_parts.append(ch)
                        orig_indices.append(offset + idx)
                if left.strip() and not right.strip():
                    right_start = len(left) + len(LLM_SEGMENT_MARKER)
                    for idx, ch in enumerate(right):
                        stripped_parts.append(ch)
                        orig_indices.append(offset + right_start + idx)
                elif right.strip():
                    trimmed = right.lstrip()
                    right_start = len(left) + len(LLM_SEGMENT_MARKER) + (len(right) - len(trimmed))
                    for idx, ch in enumerate(trimmed):
                        stripped_parts.append(ch)
                        orig_indices.append(offset + right_start + idx)
                offset += len(line)
                continue
        tokens = control_token_ranges(line)
        if not tokens:
            for idx, ch in enumerate(line):
                stripped_parts.append(ch)
                orig_indices.append(offset + idx)
        else:
            pos = 0
            for tok_start, tok_end in tokens:
                for idx in range(pos, tok_start):
                    stripped_parts.append(line[idx])
                    orig_indices.append(offset + idx)
                if (tok_start and tok_end < len(line)
                        and not line[tok_start - 1].isspace() and not line[tok_end].isspace()):
                    stripped_parts.append(" ")
                    orig_indices.append(offset + tok_start)
                pos = tok_end
            for idx in range(pos, len(line)):
                stripped_parts.append(line[idx])
                orig_indices.append(offset + idx)
        offset += len(line)
    stripped = "".join(stripped_parts)
    match_start = stripped.find(needle)
    if match_start < 0:
        return -1, -1
    match_end = match_start + len(needle) - 1
    return orig_indices[match_start], orig_indices[match_end] + 1


def _find_authored_span_skipping_ranges(visible, needle, cursor, skip_ranges=()):
    """Locate ``needle`` from ``cursor`` without ever matching inside skipped/recalled ranges."""
    if not skip_ranges:
        return _find_authored_span(visible, needle, cursor)
    search_pos = cursor
    while search_pos <= len(visible):
        jumped = False
        for r_start, r_end in skip_ranges:
            if r_start <= search_pos < r_end:
                search_pos = r_end
                jumped = True
                break
        if jumped:
            continue
        start, end = _find_authored_span(visible, needle, search_pos)
        if start < 0:
            return -1, -1
        overlap_end = None
        for r_start, r_end in skip_ranges:
            if start < r_end and end > r_start:
                overlap_end = max(overlap_end or 0, r_end)
        if overlap_end is not None:
            search_pos = max(search_pos + 1, overlap_end)
            continue
        return start, end
    return -1, -1


def _captured_speech(core, visible):
    authored = core.get("_voice_authored") if isinstance(core, dict) else None
    if not authored:
        return ""
    authored["last_matched_indices"] = ()
    authored["last_matched_spans"] = ()
    needle = visible.strip()
    recalled_ranges = authored.get("recalled_visible_ranges") or ()
    start, end = _find_authored_span_skipping_ranges(
        authored["visible"], needle, authored["cursor"], recalled_ranges,
    )
    if start < 0:
        return ""
    authored["cursor"] = end
    span_slots = authored.get("span_slots") if isinstance(authored.get("span_slots"), (list, tuple)) else ()
    span_block_seqs = (
        authored.get("span_block_seqs")
        if isinstance(authored.get("span_block_seqs"), (list, tuple))
        else ()
    )
    suppressed_indices = authored.get("suppressed_indices") or ()
    block_end_offsets = (
        authored.get("block_end_offsets")
        if isinstance(authored.get("block_end_offsets"), Mapping)
        else {}
    )
    recalled_indices = authored.get("recalled_indices") or ()
    active_block_seq = core.get("_voice_active_block_seq")
    active_route = core.get("_multitarget_active_route")
    in_multitarget_route = isinstance(active_route, Mapping)
    active_slot = (
        str(active_route.get("slot") or "")
        if in_multitarget_route and active_route.get("valid")
        else ""
    )
    visible_full = authored["visible"]
    selected = []
    matched_indices = []
    matched_spans = []
    for index, (position, speech) in enumerate(authored["spans"]):
        if index in recalled_indices:
            continue
        if span_slots and index < len(span_slots):
            owner_slot = span_slots[index]
            if owner_slot and active_slot and owner_slot != active_slot:
                continue
            if owner_slot and not active_slot and in_multitarget_route:
                continue
            if not owner_slot and active_slot:
                continue
        if (
            active_block_seq is not None
            and span_block_seqs
            and index < len(span_block_seqs)
            and span_block_seqs[index] != active_block_seq
        ):
            continue
        displayed = visible_speech(speech)
        cue = speech_delivery_cue(speech)
        if visible_full.startswith(displayed, position):
            left, right = max(start, position), min(end, position + len(displayed))
            if right > left:
                piece = slice_speech(speech, left - position, right - position)
                piece = wrap_authored_speech(piece, cue=cue)
                selected.append(piece)
                authored["used"].add(index)
                matched_indices.append(index)
                matched_spans.append((index, left, piece))
        elif index not in authored["used"] and start <= position < end:
            selected.append(speech)
            authored["used"].add(index)
            matched_indices.append(index)
            matched_spans.append((index, position, speech))
        elif (
            index not in authored["used"]
            and index in suppressed_indices
            and position >= end
        ):
            gap = visible_full[end:position].strip()
            if not gap or (len(gap) == 1 and gap in TRAILING_BUBBLE_COMMA_CHARS):
                tail_after_pos = visible_full[position:].lstrip(" \t\r\n")
                if (
                    not gap
                    and tail_after_pos
                    and tail_after_pos[0] in TRAILING_BUBBLE_COMMA_CHARS
                ):
                    tail_after_comma = tail_after_pos[1:].lstrip(" \t\r\n")
                else:
                    tail_after_comma = None
                block_end = (
                    block_end_offsets.get(active_block_seq)
                    if active_block_seq is not None
                    else None
                )
                block_gap = (
                    visible_full[position:block_end].strip()
                    if isinstance(block_end, int) and position <= block_end
                    else None
                )
                at_bubble_boundary = (
                    not tail_after_pos
                    or tail_after_pos.startswith(LLM_SEGMENT_MARKER)
                    or (
                        tail_after_comma is not None
                        and (not tail_after_comma or tail_after_comma.startswith(LLM_SEGMENT_MARKER))
                    )
                    or (
                        block_gap is not None
                        and (
                            not block_gap
                            or (not gap and len(block_gap) == 1 and block_gap in TRAILING_BUBBLE_COMMA_CHARS)
                        )
                    )
                )
                if at_bubble_boundary:
                    selected.append(speech)
                    authored["used"].add(index)
                    matched_indices.append(index)
                    matched_spans.append((index, position, speech))
                    if position > authored["cursor"]:
                        authored["cursor"] = position
    authored["last_matched_indices"] = tuple(matched_indices)
    authored["last_matched_spans"] = tuple(matched_spans)
    joined = "\n".join(selected)
    if not joined:
        return ""
    return wrap_authored_speech(joined, cue=merge_voice_delivery_cues(selected))


def _plain_text(message):
    chain = getattr(message, "chain", None)
    if isinstance(chain, (list, tuple)):
        return "".join(component.text for component in chain if isinstance(component, Plain))
    return message if isinstance(message, str) else ""


def _cached_turn_instructions(core):
    """Return the turn-wide note already cached on this reply context."""
    if not isinstance(core, dict):
        return ""
    value = core.get(TURN_INSTRUCTIONS_KEY)
    return value if isinstance(value, str) and value.strip() else ""


def _turn_note_from_text(text):
    """Lift the turn-wide `<pc_instr>…</pc_instr>` note out of one raw reply text.

    整轮只取第一条；没有就是空元组。
    """
    notes = extract_pc_instructions(text)
    return (notes[0],) if notes else ()


def _remember_turn_instructions(core, text):
    """Harvest the raw reply's note before observe rewrites the chain.

    `observe_core_voice_response` replaces the result chain with the *visible*
    text, which no longer carries the note; `_turn_instructions` reads that
    same chain later, so the raw text has to be cached here first.  Only the
    note written *outside* the turn's speech wrapper counts (see
    `extract_pc_instructions`); the first one wins: one instruction per turn,
    broadcast to every segment.
    """
    if not isinstance(core, dict) or _cached_turn_instructions(core):
        return
    notes = _turn_note_from_text(text)
    note = notes[0] if notes else ""
    if note:
        core[TURN_INSTRUCTIONS_KEY] = note


def remember_core_voice_instructions(event, text):
    """Harvest the raw reply's note at the earliest provider boundary.

    A later delivery-chain filter (including a third-party plugin) may strip
    <pc_instr> before observe_core_voice_response sees it; caching the raw model
    text here keeps the note available for every segment. First note wins, an
    existing cache is never overwritten, and a broken reply is never raised.
    Returns the cached note (empty when there is nothing to cache).
    """
    if not isinstance(text, str) or not text:
        return ""
    try:
        get_extra = getattr(event, "get_extra", None)
        core = get_extra(CORE_REPLY_CONTEXT_EXTRA) if callable(get_extra) else None
        _remember_turn_instructions(core, text)
        return _cached_turn_instructions(core)
    except Exception:
        return ""


def _stored_turn_instructions(event):
    """Return the turn-wide note already cached on this reply context."""
    get_extra = getattr(event, "get_extra", None)
    if not callable(get_extra):
        return ""
    try:
        core = get_extra(CORE_REPLY_CONTEXT_EXTRA)
    except Exception:
        return ""
    return _cached_turn_instructions(core)


def _turn_instructions(event, message):
    """Lift this turn's performance note once and share it with every segment.

    The note is normally harvested from the raw reply and cached by
    `observe_core_voice_response` before the chain is rewritten; that cached
    copy wins.  Raw text still carrying the note is the fallback.

    The note sits outside the turn's only speech span (before it, on its own
    line), but every segment should be performed the same way; the first call
    caches the note on the reply context so the other segments reuse it.
    """
    cached = _stored_turn_instructions(event)
    if cached:
        return cached
    parts = []
    get_result = getattr(event, "get_result", None)
    result = get_result() if callable(get_result) else None
    chain = getattr(result, "chain", None) if result is not None else None
    if isinstance(chain, (list, tuple)):
        parts.extend(component.text for component in chain if isinstance(component, Plain))
    parts.append(_plain_text(message))
    # The note is one per turn, written once inside the turn's only speech span:
    # the first one found wins outright (it is never concatenated).
    note = ""
    for text in parts:
        notes = extract_pc_instructions(text)
        note = notes[0] if notes else ""
        if note:
            break
    if not note:
        return ""
    get_extra = getattr(event, "get_extra", None)
    if callable(get_extra):
        try:
            core = get_extra(CORE_REPLY_CONTEXT_EXTRA)
        except Exception:
            core = None
        if isinstance(core, dict):
            core[TURN_INSTRUCTIONS_KEY] = note
    return note


def _already_checked_code(core, source):
    """Do not reinterpret a literal tag if Core separated it from its fence."""
    authored = core.get("_voice_checked_code_reply", "") if isinstance(core, dict) else ""
    segment = source.strip()
    return bool(segment and segment in authored)


def _clean_plain_runs(message, policy, *, unwrap_calls=True, singsing=False, strip_stage_cues=None):
    def separate(text):
        return separate_spoken(
            unwrap_text_emit_calls(text) if unwrap_calls else text,
            policy,
            singsing=singsing,
            strip_stage_cues=strip_stage_cues,
        )

    if isinstance(message, str):
        visible, spans = separate(message)
        return visible, spans, visible

    chain = getattr(message, "chain", None)
    if not isinstance(chain, (list, tuple)):
        return "", (), message
    output, visible_parts, spans, index = [], [], [], 0
    while index < len(chain):
        component = chain[index]
        if not isinstance(component, Plain):
            output.append(component)
            index += 1
            continue
        start = index
        run = []
        while index < len(chain) and isinstance(chain[index], Plain):
            run.append(chain[index].text)
            index += 1
        source = "".join(run)
        run_visible, run_spans = separate(source)
        offset = sum(map(len, visible_parts))
        spans.extend((offset + position, speech) for position, speech in run_spans)
        visible_parts.append(run_visible)
        if run_visible == source:
            output.extend(chain[start:index])
        elif run_visible:
            output.append(Plain(run_visible))
    visible = "".join(visible_parts)
    derive = getattr(message, "derive", None)
    cleaned = derive(output) if callable(derive) else MessageChain(chain=output)
    return visible, tuple(spans), cleaned


def _message_with_voice(message, visible, records, policy, *, hide_text, singing=False):
    chain = getattr(message, "chain", None)
    if not isinstance(chain, (list, tuple)):
        chain = [Plain(message)] if isinstance(message, str) and message else []
        message = MessageChain(chain=chain)

    output = []
    first_plain = None
    last_plain = None
    for component in chain:
        if isinstance(component, Plain):
            if first_plain is None:
                first_plain = len(output)
            if not hide_text:
                output.append(component)
                last_plain = len(output) - 1
        else:
            output.append(component)

    if singing:
        insert_at = len(output)
    elif policy.position == "before_text":
        insert_at = first_plain if first_plain is not None else 0
    elif policy.position == "after_text":
        insert_at = last_plain + 1 if last_plain is not None else 0
    else:
        insert_at = len(output)
    insert_at = max(0, min(insert_at, len(output)))
    output[insert_at:insert_at] = records

    derive = getattr(message, "derive", None)
    return derive(output) if callable(derive) else MessageChain(chain=output)


def _should_hide_text(event, cleaned_message, visible, speech, policy, *, singing, segment_count, failed_chunks=0):
    """Decide whether voice_only should hide visible text and return a diagnostic reason."""
    if policy.delivery_mode != "voice_only":
        return False, "delivery_voice_and_text"
    if singing:
        return False, "singing_keeps_text"
    if failed_chunks > 0:
        return False, "partial_chunk_failure"
    if policy.segment_mode == "whole" and segment_count > 1:
        return False, "whole_segmented_keeps_text"
    # Native quotes and mentions are metadata on a text send, not on a media
    # send. Keep the authored text as their carrier even in voice-only mode;
    # otherwise TTS leaves an unsupported Reply/At + Record payload.
    platform = getattr(event, "get_platform_name", None)
    native_text_carrier = (callable(platform) and platform() == "wechat_native"
                           and any(isinstance(part, (Reply, At, AtAll))
                                   for part in getattr(cleaned_message, "chain", ())))
    if native_text_carrier:
        return False, "native_text_carrier"
    presentation = core_reply_presentation(event) if callable(getattr(event, "get_extra", None)) else None
    if speech_covers_visible(visible, speech, presentation=presentation):
        return True, "covered"
    return False, "partial_or_uncovered_content"


def _voice_only_plain_fallback_speech(core, prepared, visible, policy, *, checked_code):
    """Fallback to reading pure prose when voice_only+full model omitted voice tags."""
    if not (isinstance(policy, VoiceReplyPolicy)
            and policy.delivery_mode == "voice_only"
            and policy.conversion_scope == "full"
            and policy.trigger_mode in {"always", "request"}
            and policy.uses_model_tags):
        return ""
    if checked_code or not is_pure_spoken_prose(visible):
        return ""
    if isinstance(core, dict):
        repair = core.get("_voice_authoring_repair")
        if isinstance(repair, Mapping) and repair.get("state") == "no_authored_speech":
            return ""
    if isinstance(prepared, Mapping):
        original = getattr(prepared.get("native_input"), "text", "") or prepared.get("text", "")
        from companion_v2.conversation.multimodal_gate import is_text_only_request
        if is_text_only_request(original, turn_intent_bundle=_prepared_turn_intent_bundle(prepared)):
            return ""
    detected = detected_speech_language(visible)
    if policy.language != "zh" and detected and detected != policy.language:
        return ""
    return visible.strip()


def _extract_segment_speech(core, message, policy, *, singsing, whole=False, prepared=None):
    """Extract visible text, cleaned chain, and spoken content for one segment."""
    source = _plain_text(message)
    matching_source = getattr(message, "_companion_v2_voice_source", source)
    checked_code = _already_checked_code(core, matching_source)
    chain = getattr(message, "chain", None)
    if isinstance(message, Record) or (isinstance(chain, (list, tuple)) and
                                       any(isinstance(component, Record) for component in chain)):
        return {"skip_state": "native_voice_exists", "message": message}
    if not source.strip() and not whole:
        return {"skip_state": "no_text", "message": message}
    visible, spans, cleaned_message = ((source, (), message) if checked_code
                                       else _clean_plain_runs(message, policy, singsing=singsing))
    if not visible.strip() and not whole:
        return {"skip_state": "no_visible_text", "message": cleaned_message}
    voice_source = getattr(message, "_companion_v2_voice_source", source if checked_code else visible)
    captured_speech = _captured_speech(core, voice_source) if not spans else ""
    candidates = speech_candidates(visible, (visible,), spans, policy)
    first_candidate = candidates[0] if candidates else ""
    first_stripped = first_candidate.strip() if first_candidate else ""
    first_cue = speech_delivery_cue(first_candidate)
    if first_stripped:
        first_stripped = wrap_authored_speech(first_stripped, cue=first_cue)
    segment_speech = captured_speech or first_stripped
    fallback_plain = False
    if not segment_speech:
        fallback = _voice_only_plain_fallback_speech(
            core, prepared, visible, policy, checked_code=checked_code,
        )
        if fallback:
            segment_speech = fallback
            fallback_plain = True
    singing = bool(captured_speech and isinstance(core, dict) and singsing
                   and core.get("_voice_authored", {}).get("singing", False))
    return {
        "skip_state": None,
        "visible": visible,
        "cleaned_message": cleaned_message,
        "segment_speech": segment_speech,
        "singing": singing,
        "fallback_plain": fallback_plain,
    }


def _build_stereo_file_component(file_value: str, audio_data: Mapping, chunk: str):
    """Build an AstrBot ``File`` component for QQ stereo ASMR audio, falling back to ``Record``."""
    try:
        import base64
        from pathlib import Path
        from uuid import uuid4
        from astrbot.core.message.components import File
        from astrbot.core.utils.astrbot_path import get_astrbot_temp_path

        raw_name = str(audio_data.get("name") or "asmr_binaural.mp3").strip()
        safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", raw_name) or "asmr_binaural.mp3"
        suffix = Path(safe_name).suffix or ".mp3"
        payload = base64.b64decode(file_value[len("base64://"):])
        temp_dir = Path(get_astrbot_temp_path())
        temp_dir.mkdir(parents=True, exist_ok=True)
        out_path = temp_dir / f"companion_asmr_{uuid4().hex[:12]}{suffix}"
        out_path.write_bytes(payload)
        return File(name=safe_name, file=str(out_path))
    except Exception:
        return Record(file=file_value, text=chunk)


def _voice_platform_type(event) -> str:
    getter = getattr(event, "get_platform_name", None)
    if callable(getter):
        try:
            platform = str(getter() or "")
            if platform:
                return platform
        except Exception:
            pass
    return str(getattr(getattr(event, "platform_meta", None), "name", "") or "")


def _voice_platform(event, context) -> str:
    return _voice_platform_type(event) or str(getattr(getattr(context, "scope", None), "platform", "") or "")


def _format_tts_failure_summary(failure_report: Mapping[str, Any] | None) -> str:
    """Build a concise redacted summary from NativeVoiceReply.render failure_report."""
    if not isinstance(failure_report, Mapping) or not failure_report:
        return ""
    parts: list[str] = []
    http_status = failure_report.get("http_status")
    if isinstance(http_status, int) and not isinstance(http_status, bool):
        parts.append(f"HTTP {http_status}")
    err_type = str(failure_report.get("error_type") or "").strip()
    if err_type:
        parts.append(err_type)
    provider = str(failure_report.get("provider_id") or "").strip()
    if provider:
        parts.append(f"provider={provider}")
    detail = _sanitize_tts_error_detail(str(failure_report.get("detail") or ""), max_len=120)
    if detail:
        parts.append(detail)
    return "; ".join(parts)


def _format_tts_error_reason(error: BaseException) -> str:
    """Return a concise redacted error summary preserving HTTP status / upstream cause."""
    attached = getattr(error, "_tts_failure_report", None)
    if isinstance(attached, Mapping) and attached:
        summary = _format_tts_failure_summary(attached)
        if summary:
            return summary
    parts: list[str] = []
    http_status = _http_status_code(error)
    if http_status is not None:
        parts.append(f"HTTP {http_status}")
    err_name = type(error).__name__
    detail = _sanitize_tts_error_detail(error, max_len=140)
    if detail:
        if parts:
            return f"{parts[0]} ({err_name}: {detail})"
        return f"{err_name}: {detail}"
    if parts:
        return f"{parts[0]} ({err_name})"
    return err_name


def _prosody_options(policy, chunk, language, *, event, kind, segment_index, chunk_index):
    if policy.asmr_enabled and resolve_effective_voice_cue(chunk, AsmrRuntimeConfig.from_policy(policy)).is_asmr:
        return {}

    settings = shape_from_policy(policy)
    local_rate = local_rate_for(chunk)
    cues = ()
    if language == "zh" and policy.uses_model_tags and settings.shape_enabled and settings.emotion_shape:
        cues = extract_emotion_cues(chunk)
    options = {
        "prosody_language": language,
        "prosody_tidy": settings.tidy,
        "prosody_controls": policy.uses_model_tags,
        "prosody_shape": choose_shape(settings, language, cues=cues, local_rate=local_rate),
    }
    origin = getattr(event, "unified_msg_origin", "")
    if language == "zh" and policy.prosody_extension_id and origin:
        options["prosody_extension"] = {
            "plugin_id": policy.prosody_extension_id,
            "umo": str(origin),
            "segment_ref": f"{segment_index}:{chunk_index or 0}",
            "local_rate": local_rate,
            "kind": str(kind or ""),
            "allow_pitch": settings.shape_enabled,
        }
    return options


async def _render_chunk(
    event,
    context,
    chunk,
    policy,
    *,
    kind,
    singing,
    renderer,
    segment_index,
    segment_count,
    whole,
    chunk_index: int | None = None,
    chunk_count: int = 1,
    deadline: float | None = None,
):
    language = detected_speech_language(chunk) or policy.language
    effective_timeout = float(policy.timeout_seconds)
    budget = tts_wait_budget(
        policy,
        segment_index=segment_index,
        segment_count=segment_count,
        whole_reply=whole,
    )
    if deadline is not None:
        remaining_deadline = deadline - time.monotonic()
        if remaining_deadline <= 0:
            raise TimeoutError("voice_turn_deadline_exceeded")
        effective_timeout = min(effective_timeout, remaining_deadline)
        budget = min(budget, remaining_deadline) if budget is not None else remaining_deadline
    render_options = {
        "provider_id": policy.provider_for_language(kind, language=language),
        "timeout_seconds": effective_timeout,
    }
    failure_report: dict[str, Any] = {}
    if _callable_accepts_kwarg(renderer, "failure_report"):
        render_options["failure_report"] = failure_report
    turn_instructions = _stored_turn_instructions(event)
    if turn_instructions:
        render_options["instructions"] = turn_instructions
    model_override = getattr(policy, "_model_override", "")
    voice_override = getattr(policy, "_voice_override", "")
    if model_override:
        render_options["model_override"] = model_override
    if voice_override:
        render_options["voice_override"] = voice_override
        if getattr(policy, "_voice_override_explicit", False) and _callable_accepts_kwarg(renderer, "explicit_voice_override"):
            render_options["explicit_voice_override"] = True
    if chunk_index is not None and _callable_accepts_kwarg(renderer, "chunk_index"):
        render_options["chunk_index"] = chunk_index
    if chunk_count > 1 and _callable_accepts_kwarg(renderer, "chunk_count"):
        render_options["chunk_count"] = chunk_count
    idle_timeout = getattr(policy, "stream_read_idle_timeout_seconds", None)
    if (
        isinstance(idle_timeout, (int, float))
        and _callable_accepts_kwarg(renderer, "stream_read_idle_timeout_seconds")
    ):
        render_options["stream_read_idle_timeout_seconds"] = idle_timeout
    if singing:
        render_options["singing"] = True
        umo = getattr(event, "unified_msg_origin", "")
        if umo:
            render_options.update(singing_umo=umo, singing_config_umo=singsing_config_origin(event))
    elif getattr(policy, "asmr_enabled", False) and _callable_accepts_kwarg(renderer, "asmr_config"):
        render_options["asmr_config"] = AsmrRuntimeConfig.from_policy(policy, platform=_voice_platform(event, context))
    if not singing and getattr(policy, "prosody_enabled", False):
        options = _prosody_options(
            policy, chunk, language, event=event, kind=kind,
            segment_index=segment_index, chunk_index=chunk_index,
        )
        if options and budget is not None:
            render_options["timeout_seconds"] = min(effective_timeout, budget)
        for key, value in options.items():
            if _callable_accepts_kwarg(renderer, key):
                render_options[key] = value
    render_started = time.monotonic()
    render = renderer(context, chunk, **render_options)
    if budget is not None:
        audio = await asyncio.wait_for(render, timeout=budget)
    else:
        audio = await render
    audio_type = audio.get("type") if isinstance(audio, dict) else None
    audio_data = audio.get("data") if isinstance(audio, dict) and audio_type in {"record", "file"} else None
    file_value = audio_data.get("file") if isinstance(audio_data, dict) else None
    if not isinstance(file_value, str) or not file_value.startswith("base64://"):
        summary = _format_tts_failure_summary(failure_report)
        err = ValueError(f"tts_audio_unavailable: {summary}" if summary else "tts_audio_unavailable")
        if failure_report:
            err._tts_failure_report = dict(failure_report)  # type: ignore[attr-defined]
        raise err
    if audio_type == "file":
        record = _build_stereo_file_component(file_value, audio_data, chunk)
    else:
        platform_type = _voice_platform_type(event)
        platform_name = platform_type or str(getattr(getattr(context, "scope", None), "platform", "") or "")
        if getattr(policy, "qq_voice_normalize", False) and is_qq_voice_platform(platform_name, platform_type=platform_type):
            remaining_candidates = []
            if budget is not None:
                remaining_candidates.append(budget - (time.monotonic() - render_started))
            if deadline is not None:
                remaining_candidates.append(deadline - time.monotonic())
            if remaining_candidates:
                remaining_budget = min(remaining_candidates)
                if remaining_budget > 0:
                    file_value = await normalize_qq_voice_base64(file_value, timeout_s=remaining_budget)
            else:
                file_value = await normalize_qq_voice_base64(file_value)
        record = Record(file=file_value, text=chunk)
    object.__setattr__(record, "_companion_v2_spoken_text", visible_speech(chunk).strip())
    if singing:
        object.__setattr__(record, "_companion_v2_optional_singing", True)
    return record, language


async def _render_chunk_with_retry(
    event,
    context,
    chunk,
    policy,
    *,
    kind,
    singing,
    renderer,
    segment_index,
    segment_count,
    whole,
    semaphore=None,
    allow_transient_retry=False,
    chunk_index: int | None = None,
    chunk_count: int = 1,
    retry_backoff_seconds: float = 0.5,
    deadline: float | None = None,
):
    """Render one chunk, bisecting once on oversize/timeout or retrying transient multi-chunk errors."""
    async def run_once(piece):
        if semaphore is not None:
            async with semaphore:
                return await _render_chunk(
                    event, context, piece, policy,
                    kind=kind, singing=singing, renderer=renderer,
                    segment_index=segment_index, segment_count=segment_count, whole=whole,
                    chunk_index=chunk_index, chunk_count=chunk_count, deadline=deadline,
                )
        return await _render_chunk(
            event, context, piece, policy,
            kind=kind, singing=singing, renderer=renderer,
            segment_index=segment_index, segment_count=segment_count, whole=whole,
            chunk_index=chunk_index, chunk_count=chunk_count, deadline=deadline,
        )

    try:
        record, language = await run_once(chunk)
        return [record], language
    except asyncio.CancelledError:
        raise
    except Exception as first_error:
        if deadline is not None and time.monotonic() >= deadline:
            raise
        visible_len = len(visible_speech(chunk))
        if isinstance(first_error, (VoiceAudioTooLargeError, TimeoutError)) and visible_len > 80:
            halves = speech_chunks(chunk, max(40, visible_len // 2))
            if len(halves) > 1:
                records, language = [], policy.language
                for half in halves:
                    record, language = await run_once(half)
                    records.append(record)
                return records, language
        if (allow_transient_retry
                and not isinstance(first_error, VoiceAudioTooLargeError)
                and not (isinstance(first_error, ValueError) and str(first_error).startswith("tts_audio_unavailable"))):
            backoff = max(0.0, float(retry_backoff_seconds))
            if deadline is not None and time.monotonic() + backoff >= deadline:
                raise
            if backoff > 0:
                await asyncio.sleep(backoff)
            record, language = await run_once(chunk)
            return [record], language
        raise


async def iter_synthesized_chunks_ordered(
    event,
    context,
    chunks,
    policy,
    *,
    kind,
    singing,
    renderer,
    segment_index,
    segment_count,
    whole,
    authorize=None,
    semaphore=None,
    report=None,
    deadline: float | None = None,
):
    """Synthesize chunks concurrently and yield ``(idx, total, records, language)`` strictly in order.

    Unlike an all-or-nothing ``asyncio.gather`` barrier, chunk ``0`` yields as soon as it
    finishes while chunks ``1..N-1`` keep synthesizing concurrently under the semaphore.
    If chunk ``1`` finishes before chunk ``0``, it waits in its task until chunk ``0`` yields
    so listeners never hear out-of-order audio.
    """
    if authorize is not None:
        await authorize()
    total_chunks = len(chunks)
    if total_chunks == 0:
        if isinstance(report, dict):
            report.update(total=0, succeeded=0, failed=0, errors=[])
        return

    sem = semaphore if semaphore is not None else asyncio.Semaphore(_max_concurrent_tts(policy))
    allow_retry = total_chunks > 1
    tasks = [
        asyncio.create_task(
            _render_chunk_with_retry(
                event, context, chunk, policy,
                kind=kind, singing=singing, renderer=renderer,
                segment_index=segment_index, segment_count=segment_count, whole=whole,
                semaphore=sem, allow_transient_retry=allow_retry,
                chunk_index=idx, chunk_count=total_chunks,
                deadline=deadline,
            )
        )
        for idx, chunk in enumerate(chunks)
    ]
    succeeded = 0
    errors: list[BaseException] = []
    try:
        for idx, task in enumerate(tasks):
            try:
                chunk_records, language = await task
            except asyncio.CancelledError:
                raise
            except Exception as error:
                errors.append(error)
                logger.warning(
                    "[CompanionV2] 渐进式流式语音分块合成失败 chunk=%d/%d error_type=%s reason=%s",
                    idx + 1, total_chunks, type(error).__name__, _format_tts_error_reason(error),
                )
                continue
            if chunk_records:
                succeeded += 1
                yield idx, total_chunks, chunk_records, language
            else:
                empty_err = ValueError(f"tts_audio_empty (chunk={idx + 1}/{total_chunks})")
                errors.append(empty_err)
                logger.warning(
                    "[CompanionV2] 渐进式流式语音分块返回空音频 chunk=%d/%d reason=%s",
                    idx + 1, total_chunks, _format_tts_error_reason(empty_err),
                )
    finally:
        unfinished = [t for t in tasks if not t.done()]
        for task in unfinished:
            task.cancel()
        if unfinished:
            await asyncio.gather(*unfinished, return_exceptions=True)
        for task in tasks:
            if task.done() and not task.cancelled():
                try:
                    task.exception()
                except Exception:
                    pass
        error_details = [_format_tts_error_reason(error) for error in errors]
        if isinstance(report, dict):
            report.update(
                total=total_chunks,
                succeeded=succeeded,
                failed=len(errors),
                errors=[type(error).__name__ for error in errors],
                error_details=error_details,
            )
        if errors and succeeded > 0:
            logger.warning(
                "[CompanionV2] 多块流式语音部分失败，已按序交付成功分块 succeeded=%d/%d failed=%d errors=%s details=%s",
                succeeded, total_chunks, len(errors),
                ",".join(type(error).__name__ for error in errors),
                "; ".join(error_details),
            )


def resolve_voice_intent_tier(
    prepared,
    *,
    speech: str = "",
    spans=(),
    singing: bool = False,
    slot_context: Mapping[str, Any] | None = None,
) -> VoiceIntentTier:
    """Resolve two-tier EXPLICIT vs AMBIENT voice intent strictly from structured signals."""
    prepared_map = prepared if isinstance(prepared, Mapping) else {}
    turn_bundle = prepared_map.get("laya_turn_bundle") or prepared_map.get("turn_intent_bundle")
    policy = prepared_map.get("voice_reply_policy") or static_voice_reply_policy(prepared_map)
    return classify_voice_intent_tier(
        turn_intent_bundle=turn_bundle,
        explicit_request=bool(prepared_map.get("voice_explicit_request")),
        primary_mention=bool(prepared_map.get("voice_primary_mention")),
        singing=bool(singing),
        speech=speech,
        spans=spans,
        policy=policy,
        slot_context=dict(slot_context) if isinstance(slot_context, Mapping) else None,
    )


VOICE_DRIFT_BRIDGE_SYSTEM_PROMPT = (
    "你在群聊里刚录好一条语音，但群里已经刷过几条新消息。"
    "因为语音气泡本身不能直接挂引用回复，你要先引用刚才那条消息、随手敲一句极短的中文聊天引子，紧接着把语音发出去。\n"
    "要求：\n"
    "1. 只输出这一句引子本身，严格控制在 3 到 12 个汉字以内（可含自然句末标点，不换行）。\n"
    "2. 必须是角色本人在群里随手打字的第一人称口吻，彻底贴合人设摘要的冷暖、脾气与说话习惯（高冷就简练克制，温柔就轻软自然，嘴硬就略带傲娇）；人设摘要为空时保持平实自然。\n"
    "3. tier=explicit 表示群友刚才主动想听你发语音、念台词、唱歌或耳语，可顺势示意录好了、拿去听；"
    "tier=ambient 表示没人点单、只是你自己顺手把刚聊的内容念了一段，像真人随口补条语音那样自然带过。\n"
    "4. 即使语音片段本身是日语或其他外语，这句群聊文字引子也用自然中文（除非人设明确规定日常打字只用外语）。\n"
    "5. 严禁出现引号、书名号、括号动作描写、星号旁白、颜文字堆砌，严禁使用“刚才那段话的语音”“语音已生成”“补发语音如下”这类第三人称播报或客服腔，也不要复读整段语音原文。"
)

VOICE_DRIFT_BRIDGE_USER_TEMPLATE = (
    "tier: {tier}\n"
    "人设语气摘要: {persona_brief}\n"
    "即将发出的语音片段: {spoken_excerpt}"
)

VOICE_DRIFT_BRIDGE_MINIMAL_EXPLICIT = "刚录好，听吧。"
VOICE_DRIFT_BRIDGE_MINIMAL_AMBIENT = "顺手录了一段。"
VOICE_DRIFT_BRIDGE_LLM_TIMEOUT_SECONDS = 2.5
_VOICE_DRIFT_STAGE_MARKERS = frozenset("[]()（）*<>")
_VOICE_DRIFT_LIGHT_TASK_KINDS = (
    "conversation.expression",
    "proactive.cadence",
    "state.review",
    "conversation.reply",
)


def sanitize_voice_drift_bridge_line(raw: Any) -> str:
    """Validate an auxiliary-LLM drift bridge line with pure structural checks (zero wordlist)."""
    if not isinstance(raw, str):
        return ""
    if "\n" in raw or "\r" in raw:
        return ""
    cleaned = raw.strip().strip("\"'“”‘’「」『』").strip()
    cleaned = " ".join(cleaned.split())
    if not cleaned:
        return ""
    if any(ch in _VOICE_DRIFT_STAGE_MARKERS for ch in cleaned):
        return ""
    if len(cleaned) < 2 or len(cleaned) > 16:
        return ""
    return cleaned


def _extract_voice_drift_persona_brief(
    prepared: Mapping[str, Any] | None = None,
    application: Any = None,
) -> str:
    """Extract a short persona tone brief (<=240 chars) without touching main session KV cache."""
    if isinstance(prepared, Mapping):
        for key in ("voice_drift_persona_brief", "persona_brief", "role_persona_brief"):
            val = prepared.get(key)
            if isinstance(val, str) and val.strip():
                return " ".join(val.split()).strip()[:240]
        parts: list[str] = []
        role_name = str(prepared.get("role_display_name") or prepared.get("role_name") or "").strip()
        if role_name:
            parts.append(f"角色：{role_name}")
        style_hint = str(prepared.get("style_prompt") or "").strip()
        if style_hint:
            parts.append(style_hint)
        if parts:
            return "；".join(parts)[:240]
    context = prepared.get("context") if isinstance(prepared, Mapping) else None
    role_obj = getattr(getattr(context, "role_binding", None), "role", None)
    role_label = str(getattr(role_obj, "display_name", "") or getattr(role_obj, "subject_id", "") or "").strip()
    if role_label and application is not None:
        personas = getattr(getattr(application, "settings", None), "personas", None)
        if isinstance(personas, Mapping):
            persona_cfg = personas.get(role_label)
            if isinstance(persona_cfg, Mapping):
                summary = str(persona_cfg.get("summary") or persona_cfg.get("style_prompt") or "").strip()
                if summary:
                    return " ".join(summary.split())[:240]
    return f"角色：{role_label}"[:240] if role_label else ""


def _resolve_voice_drift_aux_provider(application: Any, context: Any = None):
    """Best-effort resolve a lightweight auxiliary LLM provider from the V2 Task Model Router."""
    if application is None:
        return None
    host_context = (
        getattr(application, "host_context", None)
        or getattr(application, "context", None)
        or getattr(getattr(application, "controller", None), "context", None)
    )
    get_provider = getattr(host_context, "get_provider_by_id", None) if host_context is not None else None
    if not callable(get_provider):
        return None
    router = getattr(application, "router", None) or getattr(getattr(application, "gateway", None), "router", None)
    configuration = getattr(application, "configuration", None) or getattr(router, "configuration", None)
    candidate_ids: list[str] = []
    if router is not None and configuration is not None and context is not None:
        try:
            from companion_v2.configuration.models import ConfigLayer, ConfigTarget
            target = ConfigTarget(
                context.scope.installation_id,
                ConfigLayer.WINDOW,
                context.role_binding.role,
                context.scope,
            )
        except Exception:
            target = None
        profiles = getattr(router, "profiles", None) or {}
        if target is not None:
            for kind in _VOICE_DRIFT_LIGHT_TASK_KINDS:
                profile = profiles.get(kind)
                if profile is None:
                    continue
                try:
                    outcome = configuration.read(context.actor, target=target, group_id=profile.group)
                    snapshot = outcome.unwrap() if getattr(outcome, "is_success", False) else None
                    if snapshot is not None:
                        for suffix in (".provider", ".fallback"):
                            field = snapshot.fields.get(profile.group + suffix)
                            pid = str(getattr(field, "value", "") or "").strip()
                            if pid and pid not in candidate_ids:
                                candidate_ids.append(pid)
                except Exception:
                    pass
                default_pid = str(getattr(profile, "default_provider", "") or "").strip()
                if default_pid and default_pid not in candidate_ids:
                    candidate_ids.append(default_pid)
    for provider_id in candidate_ids:
        try:
            provider = get_provider(provider_id)
        except Exception:
            provider = None
        if provider is not None and callable(getattr(provider, "text_chat", None)):
            return provider
    get_using = getattr(host_context, "get_using_provider", None)
    if callable(get_using):
        try:
            provider = get_using()
            if provider is not None and callable(getattr(provider, "text_chat", None)):
                return provider
        except Exception:
            pass
    return None


def _extract_llm_response_text(result: Any) -> str:
    if isinstance(result, str):
        return result
    for attr in ("completion_text", "text", "content"):
        val = getattr(result, attr, None)
        if isinstance(val, str) and val.strip():
            return val
    if isinstance(result, Mapping):
        for key in ("completion_text", "text", "content"):
            val = result.get(key)
            if isinstance(val, str) and val.strip():
                return val
    return ""


def build_group_drift_bridge_text(
    tier: VoiceIntentTier,
    *,
    prepared: Mapping[str, Any] | None = None,
    slot_context: Mapping[str, Any] | None = None,
) -> str:
    """Build one ultra-short natural minimal anchor line before clip 1 (Mode B / fallback)."""
    del slot_context
    if isinstance(prepared, Mapping):
        custom = prepared.get("voice_drift_bridge_text")
        if isinstance(custom, str) and custom.strip():
            return custom.strip()[:48]
    if tier is VoiceIntentTier.EXPLICIT:
        return VOICE_DRIFT_BRIDGE_MINIMAL_EXPLICIT
    return VOICE_DRIFT_BRIDGE_MINIMAL_AMBIENT


_VOICE_BRIDGE_OFF_EFFORT_VALUES = frozenset({"none", "off", "0", "false", "disabled"})
_VOICE_BRIDGE_THINKING_MODEL_RE = re.compile(
    r"(?:^|[/_\-\s:])(?:"
    r"o1|o3|o4|r1|qwq|thinking|reasoner|deepseek-r1|deepseek-v4|"
    r"gemini-2\.5|gemini-3|gemini-4|"
    r"gpt-5|gpt-6|"
    r"qwen3|glm-(?:4\.[5-9]|5|z)|mimo-v2"
    r")(?:$|[/_\-\s:.])"
    r"|-(?:thinking|reasoning|high)\b",
    re.IGNORECASE,
)


def _voice_bridge_provider_config(provider: Any) -> Mapping[str, Any]:
    for attr in ("provider_config", "config"):
        cfg = getattr(provider, attr, None)
        if isinstance(cfg, Mapping):
            return cfg
    native = getattr(provider, "_native", None) or getattr(provider, "native", None)
    if native is not None:
        cfg = getattr(native, "provider_config", None)
        if isinstance(cfg, Mapping):
            return cfg
    return {}


def _voice_bridge_positive_int(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def _is_voice_bridge_thinking_provider(provider: Any) -> bool:
    """Return True when *provider* is a thinking-capable model with reasoning active."""
    if provider is None:
        return False
    cfg = _voice_bridge_provider_config(provider)
    if cfg.get("ollama_disable_thinking") is True:
        return False

    effort = str(cfg.get("reasoning_effort") or "").strip().lower()
    if effort:
        return effort not in _VOICE_BRIDGE_OFF_EFFORT_VALUES

    gm_thinking = cfg.get("gm_thinking_config")
    if isinstance(gm_thinking, Mapping):
        level = str(gm_thinking.get("thinking_level") or gm_thinking.get("level") or "").strip().lower()
        if level:
            return level not in _VOICE_BRIDGE_OFF_EFFORT_VALUES
        for key in ("thinking_budget", "budget"):
            if key in gm_thinking and gm_thinking[key] not in (None, ""):
                budget = _voice_bridge_positive_int(gm_thinking[key])
                return budget is not None

    anth_thinking = cfg.get("anth_thinking_config")
    if isinstance(anth_thinking, Mapping):
        anth_type = str(anth_thinking.get("type") or "").strip().lower()
        if anth_type in ("enabled", "adaptive"):
            return True
        if anth_type == "disabled":
            return False
        if _voice_bridge_positive_int(anth_thinking.get("budget_tokens")) is not None:
            return True

    extra = cfg.get("custom_extra_body")
    if isinstance(extra, Mapping):
        extra_effort = str(extra.get("reasoning_effort") or "").strip().lower()
        if extra_effort:
            return extra_effort not in _VOICE_BRIDGE_OFF_EFFORT_VALUES
        if extra.get("enable_thinking") is True:
            return True
        if extra.get("enable_thinking") is False:
            return False
        if _voice_bridge_positive_int(extra.get("thinking_budget")) is not None:
            return True
        thinking_cfg = extra.get("thinking")
        if isinstance(thinking_cfg, Mapping):
            t_type = str(thinking_cfg.get("type") or "").strip().lower()
            if t_type in ("enabled", "adaptive"):
                return True
            if t_type == "disabled":
                return False
            if _voice_bridge_positive_int(thinking_cfg.get("budget_tokens")) is not None:
                return True

    model_candidates: list[str] = [
        str(getattr(provider, "model", "") or "").strip(),
        str(getattr(provider, "model_name", "") or "").strip(),
        str(cfg.get("model") or "").strip(),
        str(cfg.get("id") or "").strip(),
    ]
    get_model = getattr(provider, "get_model", None)
    if callable(get_model):
        try:
            resolved = get_model()
            if isinstance(resolved, str) and resolved.strip():
                model_candidates.append(resolved.strip())
        except Exception:
            pass
    for name in model_candidates:
        if name and _VOICE_BRIDGE_THINKING_MODEL_RE.search(name):
            return True

    try:
        from companion_v2.model_gateway.aux_dispatch import is_thinking_model_provider

        if is_thinking_model_provider(provider):
            return True
    except Exception:
        pass
    return False


def _resolve_voice_drift_bridge_max_tokens(provider: Any, base_max_tokens: int = 24) -> int | None:
    """Return ``None`` (omit cap) for thinking-capable providers to prevent mid-thought starvation."""
    if _is_voice_bridge_thinking_provider(provider):
        return None
    return max(1, int(base_max_tokens))


async def resolve_group_drift_bridge_text(
    tier: VoiceIntentTier,
    *,
    policy: VoiceReplyPolicy | None = None,
    prepared: Mapping[str, Any] | None = None,
    application: Any = None,
    speech: str = "",
    slot_context: Mapping[str, Any] | None = None,
    timeout_seconds: float = VOICE_DRIFT_BRIDGE_LLM_TIMEOUT_SECONDS,
) -> tuple[str, str]:
    """Resolve Mode A (persona_llm) / Mode B (minimal) / Mode C (off) group voice drift bridge.

    Returns ``(bridge_text, source)`` where ``source`` is one of ``"off"``, ``"custom"``,
    ``"minimal"``, ``"persona_llm"``, or ``"minimal_fallback"``. Never raises.
    """
    mode = str(getattr(policy, "drift_bridge_mode", "persona_llm") or "persona_llm").strip().lower()
    if mode == "off":
        return "", "off"
    if isinstance(prepared, Mapping):
        custom = prepared.get("voice_drift_bridge_text")
        if isinstance(custom, str) and custom.strip():
            return custom.strip()[:48], "custom"
    minimal = build_group_drift_bridge_text(tier, prepared=prepared, slot_context=slot_context)
    if mode == "minimal":
        return minimal, "minimal"

    persona_brief = _extract_voice_drift_persona_brief(prepared, application)
    spoken_excerpt = " ".join(visible_speech(speech or "").split()).strip()[:80]
    user_prompt = VOICE_DRIFT_BRIDGE_USER_TEMPLATE.format(
        tier=tier.value,
        persona_brief=persona_brief or "（未提供，保持自然平实）",
        spoken_excerpt=spoken_excerpt or "（一段刚录好的语音）",
    )

    aux_callable = None
    if isinstance(prepared, Mapping) and callable(prepared.get("voice_drift_bridge_llm")):
        aux_callable = prepared["voice_drift_bridge_llm"]
    elif application is not None and callable(getattr(application, "voice_drift_bridge_llm", None)):
        aux_callable = getattr(application, "voice_drift_bridge_llm")

    budget = max(0.2, float(timeout_seconds or VOICE_DRIFT_BRIDGE_LLM_TIMEOUT_SECONDS))
    try:
        raw_out = None
        if aux_callable is not None:
            call = aux_callable(
                system_prompt=VOICE_DRIFT_BRIDGE_SYSTEM_PROMPT,
                user_prompt=user_prompt,
                tier=tier.value,
                persona_brief=persona_brief,
                spoken_excerpt=spoken_excerpt,
            )
            raw_out = await asyncio.wait_for(call, timeout=budget) if inspect.isawaitable(call) else call
        else:
            context = prepared.get("context") if isinstance(prepared, Mapping) else None
            provider = _resolve_voice_drift_aux_provider(application, context)
            if provider is not None:
                text_chat = getattr(provider, "text_chat", None)
                if callable(text_chat):
                    call_kwargs: dict[str, Any] = {
                        "prompt": user_prompt,
                        "system_prompt": VOICE_DRIFT_BRIDGE_SYSTEM_PROMPT,
                    }
                    try:
                        sig = inspect.signature(text_chat)
                        if "temperature" in sig.parameters:
                            call_kwargs["temperature"] = 0.45
                        if "max_tokens" in sig.parameters:
                            resolved_max_tokens = _resolve_voice_drift_bridge_max_tokens(provider, 24)
                            if resolved_max_tokens is not None:
                                call_kwargs["max_tokens"] = resolved_max_tokens
                    except (TypeError, ValueError):
                        pass
                    raw_out = await asyncio.wait_for(text_chat(**call_kwargs), timeout=budget)
        candidate = sanitize_voice_drift_bridge_line(_extract_llm_response_text(raw_out))
        if candidate:
            return candidate, "persona_llm"
    except asyncio.CancelledError:
        raise
    except Exception as error:
        logger.debug(
            "[CompanionV2] 群聊语音人设桥接轻量调用降级至极简短句 error_type=%s",
            type(error).__name__,
        )
    return minimal, "minimal_fallback"


def build_voice_failure_feedback_text(
    tier: VoiceIntentTier,
    *,
    partial: bool = False,
    prepared: Mapping[str, Any] | None = None,
) -> str:
    """Build natural in-character feedback for explicit voice/ASMR TTS errors (never for ambient)."""
    if tier is not VoiceIntentTier.EXPLICIT:
        return ""
    if isinstance(prepared, Mapping):
        key = "voice_partial_failure_feedback_text" if partial else "voice_failure_feedback_text"
        custom = prepared.get(key)
        if isinstance(custom, str) and custom.strip():
            return custom.strip()[:120]
    if partial:
        return "后半段语音刚卡了一下没发出来，还想听的话跟我说一声，我再补上。"
    return "刚录的那段语音卡住没发出去，再喊我一声我重录给你。"


@dataclass
class DeferredVoiceStreamPlan:
    policy: VoiceReplyPolicy
    context: Any
    kind: str | None
    speech: str
    chunks: tuple[str, ...]
    singing: bool
    tier: VoiceIntentTier
    note: dict[str, Any]
    claim: Any
    delivery: Any
    core: dict[str, Any] | None
    renderer: Any
    authorize: Any
    deadline: float | None = None


async def prepare_deferred_whole_voice_stream(
    event,
    prepared,
    *,
    visible_text: str,
    spans=(),
    singing: bool = False,
    renderer,
    delivery,
    authorize,
    skip_cooldown_claim: bool = False,
    repair_fn=None,
    slot_context: Mapping[str, Any] | None = None,
) -> DeferredVoiceStreamPlan | None:
    """Prepare a progressive whole-reply voice stream with head-start Chunk 1 chunking."""
    policy = prepared.get("voice_reply_policy") if hasattr(prepared, "get") else None
    get_extra = getattr(event, "get_extra", None)
    core = get_extra(CORE_REPLY_CONTEXT_EXTRA) if callable(get_extra) else None
    if not isinstance(policy, VoiceReplyPolicy) or not callable(renderer) or not callable(get_extra):
        return None
    diagnostics = core.setdefault("_voice_reply_diagnostics", []) if isinstance(core, dict) else []
    singsing = bool(prepared.get("voice_singsing_enabled"))
    context = prepared.get("context")
    event_ref = str(prepared.get("event_ref", "unknown") if isinstance(prepared, Mapping) else "unknown")
    turn_deadline = time.monotonic() + _deferred_voice_total_budget(policy)
    if isinstance(core, dict):
        core["_voice_deferred_deadline"] = turn_deadline
    note = {
        "segment": 1,
        "language": policy.language,
        "state": "not_started",
        "deferred_whole": True,
        "progressive": True,
    }
    if isinstance(slot_context, Mapping) and slot_context.get("slot"):
        note["slot"] = str(slot_context.get("slot"))
    diagnostics.append(note)

    if isinstance(slot_context, Mapping):
        if slot_context.get("recalled"):
            note["state"] = "slot_recalled"
            return None
        if slot_context.get("slot_voice_allowed") is False or slot_context.get("voice_allowed") is False:
            slot_gate = slot_context.get("slot_voice_gate") or slot_context.get("voice_gate") or {}
            note["state"] = "multimodal_gate_suppressed"
            note["gate_reason"] = str(slot_gate.get("reason") or "slot_voice_suppressed")
            note["gate_tier"] = str(slot_gate.get("tier") or "tier1_rule")
            record_voice_runtime_event(
                context,
                state="multimodal_gate_suppressed",
                reason=note["gate_reason"],
                gate_reason=note["gate_reason"],
                event_ref=event_ref,
            )
            return None

    has_wrong_lang = _spans_have_wrong_language(spans, policy)
    pre_repair_tier = resolve_voice_intent_tier(
        prepared,
        spans=spans,
        singing=bool(singing and singsing),
        slot_context=slot_context,
    )
    should_run_repair = callable(repair_fn) and (
        has_wrong_lang
        or (
            not spans
            and (
                policy.conversion_scope != "partial"
                or pre_repair_tier is VoiceIntentTier.EXPLICIT
            )
        )
    )
    if should_run_repair:
        repair_budget = compute_deferred_repair_timeout(
            turn_deadline - time.monotonic(),
            policy_timeout=policy.timeout_seconds,
        )
        if isinstance(core, dict):
            core["_voice_repair_timeout_override"] = repair_budget
        try:
            if repair_budget <= 0:
                raise TimeoutError("voice_repair_deadline_exceeded")
            await authorize()
            repaired_spans = await asyncio.wait_for(repair_fn(), timeout=repair_budget)
            if repaired_spans:
                spans = tuple(repaired_spans)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            note["repair_error_type"] = type(error).__name__
            logger.warning(
                "[CompanionV2] 核心回复异步整轮语音补全失败 event_ref=%s error_type=%s",
                event_ref,
                type(error).__name__,
            )
        finally:
            if isinstance(core, dict):
                core.pop("_voice_repair_timeout_override", None)

    speech = _join_deferred_whole_speech(visible_text, spans, policy, singsing=singsing)
    effective_singing = bool(singing and singsing)
    tier = resolve_voice_intent_tier(
        prepared,
        speech=speech,
        spans=spans,
        singing=effective_singing,
        slot_context=slot_context,
    )
    note["intent_tier"] = tier.value
    if not speech:
        note["state"] = "no_authored_speech"
        record_voice_runtime_event(
            context,
            state="no_authored_speech",
            reason="no_authored_speech",
            event_ref=event_ref,
            tier=tier.value,
        )
        return None

    delivery_gate = _evaluate_prepared_voice_delivery_gate(
        prepared,
        reply_text=visible_text,
        speech_text=visible_speech(speech),
        policy=policy,
        singing=effective_singing,
        authored_spans=bool(spans),
        slot_context=slot_context,
    )
    delivery_gate = _apply_explicit_voice_gate_exemption(delivery_gate, tier)
    if not delivery_gate.allow:
        note["state"] = "multimodal_gate_suppressed"
        note["gate_reason"] = delivery_gate.reason
        note["gate_tier"] = delivery_gate.tier
        record_voice_runtime_event(
            context,
            state="multimodal_gate_suppressed",
            reason=delivery_gate.reason,
            gate_reason=delivery_gate.reason,
            event_ref=event_ref,
            tier=tier.value,
        )
        logger.info(
            "[CompanionV2][media] stage=delivery event_ref=%s media=voice state=multimodal_gate_suppressed "
            "reason=%s tier=%s segment=1/1",
            event_ref,
            delivery_gate.reason,
            delivery_gate.tier,
        )
        return None

    chunks = progressive_speech_chunks(
        speech,
        policy.max_speech_chars,
        max_estimated_seconds=MAX_CHUNK_ESTIMATED_SECONDS,
        head_start_threshold=HEAD_START_THRESHOLD_CHARS,
        first_chunk_max=HEAD_START_FIRST_CHUNK_CHARS,
    )
    if not chunks:
        note["state"] = "no_authored_speech"
        return None
    note["chars"], note["chunks"] = len(speech), len(chunks)

    render_context = _voice_render_context(prepared)
    event_id = prepared.get("event_id") or prepared.get("turn_id") or "core-reply"
    claim = None
    claim_route = getattr(delivery, "claim_core_route", None)
    kind = _voice_scope_kind(prepared, render_context)
    cooldown = policy.cooldown(kind) if kind is not None else policy.cooldown_seconds
    has_cooldown_claim = (
        context is not None
        and tier is not VoiceIntentTier.EXPLICIT
        and (not skip_cooldown_claim)
        and callable(claim_route)
        and bool(cooldown)
    )
    if has_cooldown_claim:
        claim = claim_route(context, event_id, cooldown)
        if claim is None:
            _handle_voice_cooldown_skip(core, prepared, note, delivery, context, cooldown, tier=tier)
            return None

    return DeferredVoiceStreamPlan(
        policy=policy,
        context=render_context,
        kind=kind,
        speech=speech,
        chunks=chunks,
        singing=effective_singing,
        tier=tier,
        note=note,
        claim=claim,
        delivery=delivery,
        core=core if isinstance(core, dict) else None,
        renderer=renderer,
        authorize=authorize,
        deadline=turn_deadline,
    )


async def stream_deferred_whole_voice(
    event,
    prepared,
    plan: DeferredVoiceStreamPlan,
    *,
    report: dict[str, Any] | None = None,
):
    """Yield ordered per-chunk ``MessageChain`` payloads from ``plan`` as each chunk finishes."""
    chunk_report = report if isinstance(report, dict) else {}
    yielded_any = False
    event_ref = str(prepared.get("event_ref", "unknown") if isinstance(prepared, Mapping) else "unknown")
    try:
        await plan.authorize()
        if isinstance(plan.core, dict) and plan.claim is not None:
            plan.core["_voice_reply_pending_claim"] = (plan.delivery, plan.claim)
        async for idx, total, chunk_records, language in iter_synthesized_chunks_ordered(
            event,
            plan.context,
            plan.chunks,
            plan.policy,
            kind=plan.kind,
            singing=plan.singing,
            renderer=plan.renderer,
            segment_index=0,
            segment_count=1,
            whole=True,
            authorize=None,
            semaphore=None,
            report=chunk_report,
            deadline=plan.deadline,
        ):
            plan.note["language"] = language
            yielded_any = True
            yield idx, total, MessageChain(chain=list(chunk_records)), language
    except asyncio.CancelledError:
        if not yielded_any and plan.claim is not None:
            plan.delivery.release(plan.claim, plan.claim["part_id"])
            if isinstance(plan.core, dict):
                plan.core.pop("_voice_reply_pending_claim", None)
        raise
    except Exception as error:
        reason = _format_tts_error_reason(error)
        chunk_report["error"] = type(error).__name__
        chunk_report["error_details"] = [reason]
        chunk_report["failed"] = max(1, int(chunk_report.get("failed", 0)))
        plan.note["state"] = "synthesis_failed"
        plan.note["error_type"] = type(error).__name__
        plan.note["error_reason"] = reason
        record_voice_runtime_event(
            plan.context,
            state="synthesis_failed",
            reason=type(error).__name__,
            error_type=type(error).__name__,
            http_status=_http_status_code(error),
            event_ref=event_ref,
            tier=plan.tier.value,
        )
        logger.warning(
            "[CompanionV2] 核心回复渐进式整轮 TTS 异常 event_ref=%s error_type=%s reason=%s",
            event_ref,
            type(error).__name__,
            reason,
        )
        if not yielded_any and plan.claim is not None:
            plan.delivery.release(plan.claim, plan.claim["part_id"])
            if isinstance(plan.core, dict):
                plan.core.pop("_voice_reply_pending_claim", None)
        return
    finally:
        if isinstance(plan.core, dict):
            plan.core.pop("_voice_deferred_deadline", None)

    failed_chunks = int(chunk_report.get("failed", 0))
    if failed_chunks:
        plan.note["failed_chunks"] = failed_chunks
    if not yielded_any:
        reasons = "; ".join(chunk_report.get("error_details") or ()) or "-"
        plan.note["state"] = "synthesis_failed"
        if reasons != "-":
            plan.note["error_reason"] = reasons
        first_err_type = (chunk_report.get("errors") or ("TTSUnavailable",))[0]
        record_voice_runtime_event(
            plan.context,
            state="synthesis_failed",
            reason=str(first_err_type),
            error_type=str(first_err_type),
            event_ref=event_ref,
            tier=plan.tier.value,
        )
        logger.warning(
            "[CompanionV2] 核心回复渐进式整轮 TTS 未产出有效语音 event_ref=%s failed_chunks=%s reasons=%s",
            event_ref,
            failed_chunks,
            reasons,
        )
        if plan.claim is not None:
            plan.delivery.release(plan.claim, plan.claim["part_id"])
            if isinstance(plan.core, dict):
                plan.core.pop("_voice_reply_pending_claim", None)
        return

    plan.note["state"] = "ready"
    record_voice_runtime_event(
        plan.context,
        state="ready",
        event_ref=event_ref,
        tier=plan.tier.value,
    )
    logger.info(
        "[CompanionV2] 核心回复渐进式整轮 TTS 交付完成 event_ref=%s language=%s chars=%s chunks=%s failed=%s tier=%s",
        event_ref,
        plan.note.get("language") or plan.policy.language,
        len(plan.speech),
        chunk_report.get("succeeded", 0),
        failed_chunks,
        plan.tier.value,
    )


async def _synthesize_chunks(
    event,
    context,
    chunks,
    policy,
    *,
    kind,
    singing,
    renderer,
    segment_index,
    segment_count,
    whole,
    authorize=None,
    semaphore=None,
    report=None,
    deadline: float | None = None,
):
    """Synthesize speech chunks concurrently with per-chunk fault isolation and order preservation."""
    if authorize is not None:
        await authorize()
    if len(chunks) == 1:
        records, language = await _render_chunk_with_retry(
            event, context, chunks[0], policy,
            kind=kind, singing=singing, renderer=renderer,
            segment_index=segment_index, segment_count=segment_count, whole=whole,
            semaphore=semaphore, chunk_index=0, chunk_count=1,
            deadline=deadline,
        )
        if isinstance(report, dict):
            report.update(total=1, succeeded=1, failed=0, errors=[])
        return records, language

    sem = semaphore if semaphore is not None else asyncio.Semaphore(_max_concurrent_tts(policy))
    total_chunks = len(chunks)
    tasks = [
        asyncio.create_task(
            _render_chunk_with_retry(
                event, context, chunk, policy,
                kind=kind, singing=singing, renderer=renderer,
                segment_index=segment_index, segment_count=segment_count, whole=whole,
                semaphore=sem, allow_transient_retry=True,
                chunk_index=idx, chunk_count=total_chunks,
                deadline=deadline,
            )
        )
        for idx, chunk in enumerate(chunks)
    ]
    try:
        outcomes = await asyncio.gather(*tasks, return_exceptions=True)
    except asyncio.CancelledError:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        raise

    records = []
    last_language = policy.language
    errors = []
    for outcome in outcomes:
        if isinstance(outcome, asyncio.CancelledError):
            raise outcome
        if isinstance(outcome, BaseException):
            errors.append(outcome)
            continue
        chunk_records, language = outcome
        records.extend(chunk_records)
        last_language = language

    error_details = [_format_tts_error_reason(error) for error in errors]
    if isinstance(report, dict):
        report.update(
            total=len(chunks),
            succeeded=len(chunks) - len(errors),
            failed=len(errors),
            errors=[type(error).__name__ for error in errors],
            error_details=error_details,
        )
    if not records:
        if errors:
            raise errors[0]
        return [], last_language
    if errors:
        logger.warning(
            "[CompanionV2] 多块语音合成部分失败，已交付成功分块 succeeded=%d/%d failed=%d errors=%s details=%s",
            len(chunks) - len(errors), len(chunks), len(errors),
            ",".join(type(error).__name__ for error in errors),
            "; ".join(error_details),
        )
    return records, last_language


def init_core_voice_segment_prefetch(core, prepared, parts, *, event=None, native_parts=False):
    """Prepare bounded concurrent TTS pre-synthesis state for multi-segment replies."""
    if not isinstance(core, dict) or not isinstance(prepared, Mapping) or len(parts) <= 1:
        return None
    policy = prepared.get("voice_reply_policy")
    if not isinstance(policy, VoiceReplyPolicy):
        return None
    if policy.segment_mode == "whole":
        if core.get("_voice_async_whole_deferred"):
            return None
        platform = getattr(event, "get_platform_name", None)
        get_result = getattr(event, "get_result", None)
        result = get_result() if callable(get_result) else None
        if prepared.get("channel") == "private" and policy.delivery_mode == "voice_only":
            # The complete private reply is known before the first bubble.
            pass
        elif (prepared.get("channel") != "private" or not callable(platform) or platform() != "aiocqhttp"
                or policy.delivery_mode != "voice_and_text" or policy.cooldown("private")
                or getattr(getattr(result, "result_content_type", None), "name", None) != "LLM_RESULT"):
            return None
    elif native_parts or policy.segment_mode != "each":
        return None
    state = {
        "parts": tuple(parts),
        "semaphore": asyncio.Semaphore(_max_concurrent_tts(policy)),
        "started": False,
        "plans": {},
        "tasks": {},
    }
    core["_voice_segment_prefetch"] = state
    return state


def cancel_pending_core_voice_segment_prefetch(core):
    """Detach and cancel TTS tasks when their reply ends."""
    if not isinstance(core, dict):
        return ()
    prefetch = core.pop("_voice_segment_prefetch", None)
    if not isinstance(prefetch, dict):
        return ()
    tasks = list(prefetch.get("tasks", {}).values())
    prefetch["tasks"] = {}
    prefetch["plans"] = {}
    for task in tasks:
        if not task.done():
            task.cancel()
        else:
            _observe_voice_prefetch_completion(task)
    return tasks


async def cancel_core_voice_segment_prefetch(core):
    tasks = cancel_pending_core_voice_segment_prefetch(core)
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)


def _observe_voice_prefetch_completion(task):
    if not task.cancelled():
        task.exception()


def _strip_singing_preserving_lang(speech):
    cue = speech_delivery_cue(speech)
    cleaned = strip_singing_provider_cue(speech)
    return wrap_authored_speech(cleaned, cue=cue) if cleaned else cleaned


def _join_whole_speech_parts(speech_parts, *, singsing=False):
    joined = "\n".join(speech_parts).strip()
    if not joined:
        return ""
    if singsing:
        joined = strip_singing_provider_cue(joined).strip()
    return wrap_authored_speech(joined, cue=merge_voice_delivery_cues(speech_parts)) if joined else ""


def _preview_whole_reply(parts, event, core, prepared, policy, *, bucket, singsing):
    """Read ahead without consuming the live cursor for tagged speech."""
    preview = core.copy()
    authored = core.get("_voice_authored")
    if isinstance(authored, dict):
        if authored.get("singing"):
            return
        preview["_voice_authored"] = dict(authored, used=authored["used"].copy())
    visible_parts = list(bucket["visible"])
    speech_parts = list(bucket["speech"])
    for part in parts[1:]:
        _turn_instructions(event, part)
        extracted = _extract_segment_speech(
            preview, part, policy, singsing=singsing, whole=True, prepared=prepared,
        )
        if extracted["skip_state"] is not None or extracted["singing"]:
            return
        if extracted["visible"].strip():
            visible_parts.append(extracted["visible"])
        if extracted["segment_speech"]:
            speech_parts.append(extracted["segment_speech"])
    speech = _join_whole_speech_parts(speech_parts, singsing=singsing)
    if not speech:
        return
    return "\n".join(visible_parts).strip(), speech


def _schedule_whole_reply_prefetch(
    prefetch, event, core, prepared, policy, *, bucket, singsing, renderer, authorize,
):
    """Synthesize a preview of the complete turn without moving its send position."""
    parts = prefetch["parts"]
    preview = _preview_whole_reply(parts, event, core, prepared, policy, bucket=bucket, singsing=singsing)
    if not preview:
        return
    visible, speech = preview
    prefetch_gate = _evaluate_prepared_voice_delivery_gate(
        prepared,
        reply_text=visible,
        speech_text=visible_speech(speech),
        policy=policy,
        singing=False,
        authored_spans=bool(isinstance(core, dict) and core.get("_voice_authored")),
    )
    if not prefetch_gate.allow:
        return
    chunks = speech_chunks(speech, policy.max_speech_chars, max_estimated_seconds=MAX_CHUNK_ESTIMATED_SECONDS)
    if not chunks:
        return
    render_context = _voice_render_context(prepared)
    kind = _voice_scope_kind(prepared, render_context)
    report = {}
    prefetch["whole_speech"] = speech
    prefetch["whole_report"] = report
    task = asyncio.create_task(
        _synthesize_chunks(
            event, render_context, chunks, policy, kind=kind, singing=False, renderer=renderer,
            segment_index=len(parts) - 1, segment_count=len(parts), whole=True,
            authorize=authorize, report=report,
        ),
        name="companion:whole-reply-voice-prefetch",
    )
    prefetch["tasks"][len(parts) - 1] = task
    task.add_done_callback(_observe_voice_prefetch_completion)
    logger.info("[CompanionV2][media] stage=prefetch event_ref=%s media=voice mode=whole",
                prepared.get("event_ref", "unknown"))


async def _wait_for_whole_reply_prefetch(task, signal):
    if signal is None:
        return await task
    interrupted = asyncio.create_task(signal.wait())
    try:
        await asyncio.wait((task, interrupted), return_when=asyncio.FIRST_COMPLETED)
        return None if signal.is_set() else await task
    finally:
        interrupted.cancel()
        await asyncio.gather(interrupted, return_exceptions=True)


def _evaluate_core_voice_gate(
    prepared,
    *,
    reply_text: str,
    speech_text: str = "",
    policy,
    singing: bool,
    core=None,
    authored_spans: bool | None = None,
    user_text: str | None = None,
    engine: str | None = None,
    slot_context: Mapping[str, Any] | None = None,
):
    """Single entry point for voice delivery gating so every path forwards turn_intent_bundle."""
    mapping = prepared if isinstance(prepared, Mapping) else {}
    if isinstance(slot_context, Mapping):
        resolved_user_text = (
            str(slot_context.get("slot_user_text") or slot_context.get("text") or "")
            if user_text is None
            else user_text
        )
        resolved_primary = bool(
            slot_context.get("slot_voice_primary_mention")
            or slot_context.get("slot_voice_explicit_request")
            or slot_context.get("voice_primary_mention")
            or slot_context.get("voice_explicit_request")
        )
        resolved_laya = (
            slot_context.get("slot_laya_decision")
            if "slot_laya_decision" in slot_context
            else slot_context.get("laya_decision")
        )
        resolved_bundle = (
            slot_context.get("slot_laya_turn_bundle")
            if "slot_laya_turn_bundle" in slot_context
            else slot_context.get("laya_turn_bundle")
        )
    else:
        resolved_user_text = _prepared_user_text(prepared) if user_text is None else user_text
        resolved_primary = bool(
            mapping.get("voice_primary_mention") or mapping.get("voice_explicit_request")
        )
        resolved_laya = mapping.get("laya_decision")
        resolved_bundle = _prepared_turn_intent_bundle(prepared)
    resolved_engine = (
        resolve_gate_engine(prepared=mapping, field="voice_gate_engine")
        if engine is None
        else engine
    )
    resolved_authored = (
        bool(isinstance(core, dict) and core.get("_voice_authored"))
        if authored_spans is None
        else bool(authored_spans)
    )
    return evaluate_voice_delivery_gate(
        user_text=resolved_user_text,
        reply_text=reply_text,
        speech_text=speech_text,
        policy=policy,
        primary_mention=resolved_primary,
        singing=singing,
        laya_decision=resolved_laya,
        turn_intent_bundle=resolved_bundle,
        engine=resolved_engine,
        authored_spans=resolved_authored,
    )


def _schedule_remaining_segment_prefetch(
    prefetch,
    event,
    core,
    policy,
    *,
    prepared=None,
    singsing,
    context,
    kind,
    renderer,
    start_index,
    segment_count,
):
    parts = prefetch["parts"]
    semaphore = prefetch["semaphore"]
    for idx in range(start_index, min(segment_count, len(parts))):
        extracted = _extract_segment_speech(
            core, parts[idx], policy, singsing=singsing, whole=False, prepared=prepared,
        )
        if extracted["skip_state"] is not None:
            prefetch["plans"][idx] = extracted
            continue
        speech = extracted["segment_speech"]
        if not speech:
            prefetch["plans"][idx] = {
                "skip_state": "no_authored_speech",
                "message": extracted["cleaned_message"],
            }
            continue
        if singsing:
            speech = _strip_singing_preserving_lang(speech)
        prefetch_gate = _evaluate_core_voice_gate(
            prepared,
            reply_text=extracted["visible"],
            speech_text=visible_speech(speech),
            policy=policy,
            singing=extracted["singing"],
            core=core,
        )
        if not prefetch_gate.allow:
            prefetch["plans"][idx] = {
                "skip_state": "multimodal_gate_suppressed",
                "message": extracted["cleaned_message"],
            }
            continue
        chunks = speech_chunks(speech, policy.max_speech_chars, max_estimated_seconds=MAX_CHUNK_ESTIMATED_SECONDS)
        if not chunks:
            prefetch["plans"][idx] = {
                "skip_state": "no_authored_speech",
                "message": extracted["cleaned_message"],
            }
            continue
        chunk_report = {}
        prefetch["plans"][idx] = {
            "skip_state": None,
            "visible": extracted["visible"],
            "cleaned_message": extracted["cleaned_message"],
            "speech": speech,
            "singing": extracted["singing"],
            "fallback_plain": extracted["fallback_plain"],
            "chunks": chunks,
            "report": chunk_report,
        }
        prefetch["tasks"][idx] = asyncio.create_task(
            _synthesize_chunks(
                event, context, chunks, policy,
                kind=kind, singing=extracted["singing"], renderer=renderer,
                segment_index=idx, segment_count=segment_count, whole=False,
                authorize=None, semaphore=semaphore, report=chunk_report,
            )
        )


async def prepare_core_reply_voice_message(
    event,
    prepared,
    message,
    *,
    renderer,
    delivery,
    authorize,
    segment_index=0,
    segment_count=1,
):
    """Synthesize one completed segment while preserving text and media order."""
    policy = prepared.get("voice_reply_policy") if hasattr(prepared, "get") else None
    get_extra = getattr(event, "get_extra", None)
    core = get_extra(CORE_REPLY_CONTEXT_EXTRA) if callable(get_extra) else None
    source = _plain_text(message)
    matching_source = getattr(message, "_companion_v2_voice_source", source)
    checked_code = _already_checked_code(core, matching_source)
    if not isinstance(policy, VoiceReplyPolicy):
        if checked_code:
            return message
        if isinstance(message, str):
            return strip_voice_markup(message)
        chain = getattr(message, "chain", None)
        if isinstance(chain, (list, tuple)) and any(
                isinstance(part, Plain) and strip_voice_markup(part.text) != part.text for part in chain):
            return _clean_plain_runs(message, None)[2]
        return message
    diagnostics = core.setdefault("_voice_reply_diagnostics", []) if isinstance(core, dict) else []
    singsing = bool(prepared.get("voice_singsing_enabled"))
    note = {"segment": segment_index + 1, "language": policy.language, "state": "not_started"}
    diagnostics.append(note)
    if not callable(renderer) or not callable(get_extra):
        note["state"] = "renderer_unavailable"
        return message if checked_code else _clean_plain_runs(message, policy, singsing=singsing)[2]

    # Lift the turn-wide note before any segment is synthesized so every
    # segment (and the prefetch tasks below) can reuse the same note.
    _turn_instructions(event, message)

    segment_index = max(0, int(segment_index))
    segment_count = max(1, int(segment_count))
    prefetch = core.get("_voice_segment_prefetch") if isinstance(core, dict) else None
    if (isinstance(prefetch, dict) and policy.segment_mode == "each"
            and segment_index in prefetch.get("plans", {})):
        plan = prefetch["plans"].pop(segment_index)
        task = prefetch["tasks"].pop(segment_index, None)
        if plan["skip_state"] is not None:
            note["state"] = plan["skip_state"]
            if note["state"] == "no_authored_speech":
                logger.info("[CompanionV2][media] stage=delivery event_ref=%s media=voice state=%s segment=%s/%s",
                            prepared.get("event_ref", "unknown"), note["state"], segment_index + 1, segment_count)
            return plan["message"]
        visible = plan["visible"]
        cleaned_message = plan["cleaned_message"]
        speech = plan["speech"]
        singing = plan["singing"]
        chunks = plan["chunks"]
        note["chars"], note["chunks"] = len(speech), len(chunks)
        try:
            await authorize()
            records, language = await task
            note["language"] = language
        except asyncio.CancelledError:
            if task is not None:
                if not task.done():
                    task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            raise
        except Exception as error:
            if task is not None:
                if not task.done():
                    task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            reason = _format_tts_error_reason(error)
            note["state"] = "synthesis_failed"
            note["error_type"] = type(error).__name__
            note["error_reason"] = reason
            logger.warning("[CompanionV2] 核心回复 TTS 降级为文字 event_ref=%s error_type=%s reason=%s",
                           prepared.get("event_ref", "unknown"), type(error).__name__, reason)
            return cleaned_message
        note["state"] = "ready"
        failed_chunks = int((plan.get("report") or {}).get("failed", 0))
        if failed_chunks:
            note["failed_chunks"] = failed_chunks
        if plan.get("fallback_plain"):
            note["fallback_plain_speech"] = True
        hide_text, hide_reason = _should_hide_text(
            event, cleaned_message, visible, speech, policy,
            singing=singing, segment_count=segment_count, failed_chunks=failed_chunks,
        )
        note["hide_text"] = hide_text
        note["hide_reason"] = hide_reason
        logger.info("[CompanionV2] 核心回复 TTS 已合成 event_ref=%s language=%s chars=%s segment=%s/%s "
                    "hide_text=%s hide_reason=%s",
                    prepared.get("event_ref", "unknown"), note.get("language") or policy.language, len(speech),
                    segment_index + 1, segment_count, hide_text, hide_reason)
        return _message_with_voice(cleaned_message, visible, records, policy, singing=singing,
                                   hide_text=hide_text)

    # Whole-reply voice speaks the joined text of the turn, so a segment with no
    # text of its own (a trailing image, say) still has to reach the bucket
    # below: bailing out here dropped the speech collected so far and the turn
    # ended silently.
    whole = policy.segment_mode == "whole" and isinstance(core, dict)
    if whole and isinstance(prefetch, dict) and prefetch.get("whole_attempted"):
        return message if checked_code else _clean_plain_runs(message, policy, singsing=singsing)[2]
    if whole and core.get("_voice_async_whole_deferred"):
        # Managed incremental streaming sends text bubbles immediately and runs
        # one whole-reply TTS synthesis in the per-session post-text background
        # delivery task after text finishes. Capture the runtime handles once.
        core["_voice_async_runtime"] = {"renderer": renderer, "delivery": delivery}
        note["state"] = "async_whole_deferred"
        return message if checked_code else _clean_plain_runs(message, policy, singsing=singsing)[2]
    extracted = _extract_segment_speech(
        core, message, policy, singsing=singsing, whole=whole, prepared=prepared,
    )
    if extracted["skip_state"] is not None:
        note["state"] = extracted["skip_state"]
        return extracted["message"]
    visible = extracted["visible"]
    cleaned_message = extracted["cleaned_message"]
    segment_speech = extracted["segment_speech"]
    singing = extracted["singing"]
    if extracted["fallback_plain"]:
        note["fallback_plain_speech"] = True
    preflight = False
    if whole:
        # Whole-reply voice waits until every text segment has been prepared,
        # then synthesizes the joined speech once.  Per-segment TTS cuts the
        # sentence context and produces noticeably flatter prosody.
        bucket = core.setdefault("_voice_whole_segments", {"visible": [], "speech": [], "singing": True})
        if visible.strip():
            bucket["visible"].append(visible)
        if segment_speech:
            bucket["speech"].append(segment_speech)
            bucket["singing"] = bucket.get("singing", False) and singing
        if (segment_index == 0 and policy.delivery_mode == "voice_only" and not singing
                and isinstance(prefetch, dict) and segment_count == len(prefetch["parts"])):
            preview = _preview_whole_reply(
                prefetch["parts"], event, core, prepared, policy, bucket=bucket, singsing=singsing,
            )
            if preview and _should_hide_text(
                event, cleaned_message, *preview, policy, singing=False, segment_count=1,
            )[0]:
                preflight = prefetch["whole_attempted"] = True
                visible, speech = preview
        if not preflight and segment_index < segment_count - 1:
            if (segment_index == 0 and isinstance(prefetch, dict)
                    and policy.delivery_mode == "voice_and_text"
                    and segment_count == len(prefetch["parts"])):
                _schedule_whole_reply_prefetch(
                    prefetch, event, core, prepared, policy, bucket=bucket,
                    singsing=singsing, renderer=renderer,
                    authorize=core.get("_authorize_media_prefetch", authorize),
                )
            note["state"] = "segment_deferred"
            return cleaned_message
        if not preflight:
            visible = "\n".join(bucket["visible"]).strip()
            speech = _join_whole_speech_parts(bucket["speech"], singsing=singsing)
            singing = bucket.get("singing", False)
        core.pop("_voice_whole_segments", None)
        if not speech:
            note["state"] = "no_authored_speech"
            logger.info("[CompanionV2][media] stage=delivery event_ref=%s media=voice state=%s segment=%s/%s",
                        prepared.get("event_ref", "unknown"), note["state"], segment_index + 1, segment_count)
            return cleaned_message
    else:
        selected = (policy.segment_mode in {"whole", "each"} or
                    policy.segment_mode == "first" and segment_index == 0 or
                    policy.segment_mode == "last" and segment_index == segment_count - 1)
        if not selected:
            note["state"] = "segment_skipped"
            return cleaned_message
        speech = segment_speech
        if not speech:
            note["state"] = "no_authored_speech"
            logger.info("[CompanionV2][media] stage=delivery event_ref=%s media=voice state=%s segment=%s/%s",
                        prepared.get("event_ref", "unknown"), note["state"], segment_index + 1, segment_count)
            return cleaned_message
        if singsing:
            speech = _strip_singing_preserving_lang(speech)
    delivery_gate = _evaluate_core_voice_gate(
        prepared,
        reply_text=visible,
        speech_text=visible_speech(speech),
        policy=policy,
        singing=singing,
        core=core,
    )
    tier = resolve_voice_intent_tier(prepared, speech=speech, singing=singing)
    note["intent_tier"] = tier.value
    delivery_gate = _apply_explicit_voice_gate_exemption(delivery_gate, tier)
    if not delivery_gate.allow:
        note["state"] = "multimodal_gate_suppressed"
        note["gate_reason"] = delivery_gate.reason
        note["gate_tier"] = delivery_gate.tier
        record_voice_runtime_event(
            prepared.get("context") if isinstance(prepared, Mapping) else None,
            state="multimodal_gate_suppressed",
            reason=delivery_gate.reason,
            gate_reason=delivery_gate.reason,
            event_ref=str(prepared.get("event_ref", "unknown") if isinstance(prepared, Mapping) else "unknown"),
            tier=tier.value,
        )
        logger.info(
            "[CompanionV2][media] stage=delivery event_ref=%s media=voice state=multimodal_gate_suppressed "
            "reason=%s tier=%s segment=%s/%s",
            prepared.get("event_ref", "unknown") if isinstance(prepared, Mapping) else "unknown",
            delivery_gate.reason, delivery_gate.tier, segment_index + 1, segment_count,
        )
        return cleaned_message
    chunks = speech_chunks(speech, policy.max_speech_chars, max_estimated_seconds=MAX_CHUNK_ESTIMATED_SECONDS)
    if not chunks:
        note["state"] = "no_authored_speech"
        return cleaned_message
    note["chars"], note["chunks"] = len(speech), len(chunks)

    context = prepared.get("context")
    render_context = _voice_render_context(prepared)
    event_id = prepared.get("event_id") or prepared.get("turn_id") or "core-reply"
    claim = None
    claim_route = getattr(delivery, "claim_core_route", None)
    kind = _voice_scope_kind(prepared, render_context)
    cooldown = policy.cooldown(kind) if kind is not None else policy.cooldown_seconds
    has_cooldown_claim = context is not None and callable(claim_route) and bool(cooldown)
    if has_cooldown_claim:
        claim = claim_route(context, event_id, cooldown)
        if claim is None:
            _handle_voice_cooldown_skip(core, prepared, note, delivery, context, cooldown, tier=tier)
            return cleaned_message

    chunk_report = {}
    try:
        await authorize()
        semaphore = None
        if (isinstance(prefetch, dict) and policy.segment_mode == "each"
                and not prefetch.get("started")):
            prefetch["started"] = True
            semaphore = prefetch["semaphore"]
            if not has_cooldown_claim and segment_index + 1 < segment_count:
                _schedule_remaining_segment_prefetch(
                    prefetch, event, core, policy, prepared=prepared,
                    singsing=singsing, context=render_context, kind=kind, renderer=renderer,
                    start_index=segment_index + 1, segment_count=segment_count,
                )
        whole_task = prefetch["tasks"].get(segment_index) if whole and isinstance(prefetch, dict) else None
        if whole_task is not None and not singing and prefetch["whole_speech"] == speech:
            from .core_reply import _private_interrupt_mode
            signal = core.get("_private_input_signal") if _private_interrupt_mode(core) == "all" else None
            result = await _wait_for_whole_reply_prefetch(whole_task, signal)
            if result is None:
                note["state"] = "interrupted"
                record_voice_runtime_event(
                    context,
                    state="interrupted",
                    reason="interrupted",
                    event_ref=str(prepared.get("event_ref", "unknown")),
                    tier=tier.value,
                )
                return cleaned_message
            records, language = result
            chunk_report = prefetch["whole_report"]
            logger.info("[CompanionV2][media] stage=consume_prefetch event_ref=%s media=voice mode=whole",
                        prepared.get("event_ref", "unknown"))
        else:
            if whole_task is not None:
                whole_task.cancel()
                await asyncio.gather(whole_task, return_exceptions=True)
            records, language = await _synthesize_chunks(
                event, render_context, chunks, policy,
                kind=kind, singing=singing, renderer=renderer,
                segment_index=segment_index, segment_count=segment_count, whole=whole,
                authorize=None, semaphore=semaphore, report=chunk_report,
            )
        note["language"] = language
    except asyncio.CancelledError:
        if claim is not None:
            delivery.release(claim, claim["part_id"])
        raise
    except Exception as error:
        reason = _format_tts_error_reason(error)
        note["state"] = "synthesis_failed"
        note["error_type"] = type(error).__name__
        note["error_reason"] = reason
        record_voice_runtime_event(
            context,
            state="synthesis_failed",
            reason=type(error).__name__,
            error_type=type(error).__name__,
            http_status=_http_status_code(error),
            event_ref=str(prepared.get("event_ref", "unknown")),
            tier=tier.value,
        )
        logger.warning("[CompanionV2] 核心回复 TTS 降级为文字 event_ref=%s error_type=%s reason=%s",
                       prepared.get("event_ref", "unknown"), type(error).__name__, reason)
        if claim is not None:
            delivery.release(claim, claim["part_id"])
        return cleaned_message
    failed_chunks = int(chunk_report.get("failed", 0))
    if failed_chunks:
        note["failed_chunks"] = failed_chunks
    if not records or (preflight and failed_chunks):
        reasons = "; ".join(chunk_report.get("error_details") or ()) or "-"
        note["state"] = "synthesis_failed"
        if reasons != "-":
            note["error_reason"] = reasons
        first_err_type = (chunk_report.get("errors") or ("TTSUnavailable",))[0]
        record_voice_runtime_event(
            context,
            state="synthesis_failed",
            reason=str(first_err_type),
            error_type=str(first_err_type),
            event_ref=str(prepared.get("event_ref", "unknown")),
            tier=tier.value,
        )
        logger.warning("[CompanionV2] 核心回复 TTS 未产出有效语音，降级为文字 event_ref=%s failed_chunks=%s reasons=%s",
                       prepared.get("event_ref", "unknown"), failed_chunks, reasons)
        if claim is not None:
            delivery.release(claim, claim["part_id"])
        return cleaned_message
    note["state"] = "ready"
    record_voice_runtime_event(
        context,
        state="ready",
        event_ref=str(prepared.get("event_ref", "unknown")),
        tier=tier.value,
    )
    if isinstance(core, dict) and claim is not None:
        core["_voice_reply_pending_claim"] = (delivery, claim)
    hide_text, hide_reason = _should_hide_text(
        event, cleaned_message, visible, speech, policy,
        singing=singing, segment_count=1 if preflight else segment_count, failed_chunks=failed_chunks,
    )
    if preflight and hide_text:
        prefetch["whole_covered"] = True
    note["hide_text"] = hide_text
    note["hide_reason"] = hide_reason
    logger.info("[CompanionV2] 核心回复 TTS 已合成 event_ref=%s language=%s chars=%s segment=%s/%s "
                "hide_text=%s hide_reason=%s",
                prepared.get("event_ref", "unknown"), note.get("language") or policy.language, len(speech),
                segment_index + 1, segment_count, hide_text, hide_reason)
    return _message_with_voice(cleaned_message, visible, records, policy, singing=singing,
                               hide_text=hide_text)


def prepare_core_reply_voice(event):
    """Prepare voice policy from the already captured core reply context.

    Upstream SSE streaming stays enabled so long thinking turns keep the relay
    connection alive; downstream managed streaming handles per-segment or
    whole-reply voice synthesis without forcing ``enable_streaming=False``.
    """
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    prepared = core.get("prepared") if isinstance(core, dict) else None
    if isinstance(prepared, dict):
        apply_multimodal_voice_gate(prepared)
        reconcile_multitarget_voice_policy(event, prepared)
    if not isinstance(prepared, dict) or not isinstance(prepared.get("voice_reply_policy"), VoiceReplyPolicy):
        return


def release_pending_voice_claim(event):
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    pending = core.pop("_voice_reply_pending_claim", None) if isinstance(core, dict) else None
    if pending is not None:
        delivery, claim = pending
        delivery.release(claim, claim["part_id"])


def commit_pending_voice_claim(event):
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if isinstance(core, dict):
        core.pop("_voice_reply_pending_claim", None)


def _prepared_turn_intent_bundle(prepared):
    """Extract the per-turn Laya intent bundle from ``prepared`` when present."""
    if not isinstance(prepared, Mapping):
        return None
    bundle = prepared.get("laya_turn_bundle")
    if bundle is not None:
        return bundle
    return prepared.get("turn_intent_bundle")


def _callable_accepts_kwarg(fn, name: str) -> bool:
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False
    return name in params or any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())


def _evaluate_prepared_voice_delivery_gate(
    prepared,
    *,
    reply_text: str,
    speech_text: str = "",
    policy,
    singing: bool,
    authored_spans: bool,
    slot_context: Mapping[str, Any] | None = None,
):
    """Evaluate delivery-time voice gate with full ``turn_intent_bundle`` forwarding."""
    return _evaluate_core_voice_gate(
        prepared,
        reply_text=reply_text,
        speech_text=speech_text,
        policy=policy,
        singing=singing,
        authored_spans=authored_spans,
        slot_context=slot_context,
    )


def _join_deferred_whole_speech(visible_text, spans, policy, *, singsing=False):
    """Assemble whole-reply spoken text from collected streaming spans or plain visible text."""
    selected = []
    for item in spans or ():
        speech = item[1] if isinstance(item, tuple) and len(item) >= 2 else item
        if isinstance(speech, str) and speech.strip():
            cue = speech_delivery_cue(speech)
            cleaned = speech.strip()
            selected.append(wrap_authored_speech(cleaned, cue=cue))
    if selected:
        joined = "\n".join(selected).strip()
        if singsing:
            joined = strip_singing_provider_cue(joined).strip()
        return wrap_authored_speech(joined, cue=merge_voice_delivery_cues(selected)) if joined else ""
    if policy.uses_model_tags:
        return ""
    candidates = speech_candidates(visible_text, (visible_text,), (), policy)
    first = candidates[0].strip() if candidates and isinstance(candidates[0], str) else ""
    if not first:
        return ""
    return strip_singing_provider_cue(first) if singsing else first


def _spans_have_wrong_language(spans, policy) -> bool:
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


async def synthesize_deferred_whole_voice(
    event,
    prepared,
    *,
    visible_text: str,
    spans=(),
    singing: bool = False,
    renderer,
    delivery,
    authorize,
    skip_cooldown_claim: bool = False,
    repair_fn=None,
    slot_context: Mapping[str, Any] | None = None,
):
    """Synthesize one whole-reply voice clip for post-text background delivery.

    Preserves SyuanDrama3 whole-reply prosody, turn-wide instructions,
    multimodal gate evaluation, cooldown claims, and graceful error fallback
    without blocking incremental text bubbles or holding the host session lock.
    """
    policy = prepared.get("voice_reply_policy") if hasattr(prepared, "get") else None
    get_extra = getattr(event, "get_extra", None)
    core = get_extra(CORE_REPLY_CONTEXT_EXTRA) if callable(get_extra) else None
    if not isinstance(policy, VoiceReplyPolicy) or not callable(renderer) or not callable(get_extra):
        return None
    diagnostics = core.setdefault("_voice_reply_diagnostics", []) if isinstance(core, dict) else []
    singsing = bool(prepared.get("voice_singsing_enabled"))
    note = {"segment": 1, "language": policy.language, "state": "not_started", "deferred_whole": True}
    if isinstance(slot_context, Mapping) and slot_context.get("slot"):
        note["slot"] = str(slot_context.get("slot"))
    diagnostics.append(note)

    if isinstance(slot_context, Mapping):
        if slot_context.get("recalled"):
            note["state"] = "slot_recalled"
            return None
        if slot_context.get("slot_voice_allowed") is False or slot_context.get("voice_allowed") is False:
            slot_gate = slot_context.get("slot_voice_gate") or slot_context.get("voice_gate") or {}
            note["state"] = "multimodal_gate_suppressed"
            note["gate_reason"] = str(slot_gate.get("reason") or "slot_voice_suppressed")
            note["gate_tier"] = str(slot_gate.get("tier") or "tier1_rule")
            logger.info(
                "[CompanionV2][media] stage=delivery event_ref=%s media=voice state=multimodal_gate_suppressed "
                "reason=%s tier=%s slot=%s segment=1/1",
                prepared.get("event_ref", "unknown") if isinstance(prepared, Mapping) else "unknown",
                note["gate_reason"], note["gate_tier"], slot_context.get("slot", "-"),
            )
            return None

    context = prepared.get("context")
    event_ref = str(prepared.get("event_ref", "unknown") if isinstance(prepared, Mapping) else "unknown")
    turn_deadline = time.monotonic() + _deferred_voice_total_budget(policy)
    if isinstance(core, dict):
        core["_voice_deferred_deadline"] = turn_deadline

    has_wrong_lang = _spans_have_wrong_language(spans, policy)
    pre_repair_tier = resolve_voice_intent_tier(
        prepared,
        spans=spans,
        singing=bool(singing and singsing),
        slot_context=slot_context,
    )
    should_run_repair = callable(repair_fn) and (
        has_wrong_lang
        or (
            not spans
            and (
                policy.conversion_scope != "partial"
                or pre_repair_tier is VoiceIntentTier.EXPLICIT
            )
        )
    )
    if should_run_repair:
        repair_budget = compute_deferred_repair_timeout(
            turn_deadline - time.monotonic(),
            policy_timeout=policy.timeout_seconds,
        )
        if isinstance(core, dict):
            core["_voice_repair_timeout_override"] = repair_budget
        try:
            if repair_budget <= 0:
                raise TimeoutError("voice_repair_deadline_exceeded")
            await authorize()
            repaired_spans = await asyncio.wait_for(repair_fn(), timeout=repair_budget)
            if repaired_spans:
                spans = tuple(repaired_spans)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            note["repair_error_type"] = type(error).__name__
            logger.warning(
                "[CompanionV2] 核心回复异步整轮语音补全失败 event_ref=%s error_type=%s",
                event_ref,
                type(error).__name__,
            )
        finally:
            if isinstance(core, dict):
                core.pop("_voice_repair_timeout_override", None)

    speech = _join_deferred_whole_speech(visible_text, spans, policy, singsing=singsing)
    if not speech:
        if isinstance(core, dict):
            core.pop("_voice_deferred_deadline", None)
        note["state"] = "no_authored_speech"
        logger.info("[CompanionV2][media] stage=delivery event_ref=%s media=voice state=%s segment=1/1",
                    event_ref, note["state"])
        return None
    effective_singing = bool(singing and singsing)
    tier = resolve_voice_intent_tier(
        prepared, speech=speech, spans=spans, singing=effective_singing, slot_context=slot_context,
    )
    note["intent_tier"] = tier.value
    delivery_gate = _evaluate_prepared_voice_delivery_gate(
        prepared,
        reply_text=visible_text,
        speech_text=visible_speech(speech),
        policy=policy,
        singing=effective_singing,
        authored_spans=bool(spans),
        slot_context=slot_context,
    )
    delivery_gate = _apply_explicit_voice_gate_exemption(delivery_gate, tier)
    if not delivery_gate.allow:
        if isinstance(core, dict):
            core.pop("_voice_deferred_deadline", None)
        note["state"] = "multimodal_gate_suppressed"
        note["gate_reason"] = delivery_gate.reason
        note["gate_tier"] = delivery_gate.tier
        record_voice_runtime_event(
            context,
            state="multimodal_gate_suppressed",
            reason=delivery_gate.reason,
            gate_reason=delivery_gate.reason,
            event_ref=event_ref,
            tier=tier.value,
        )
        logger.info(
            "[CompanionV2][media] stage=delivery event_ref=%s media=voice state=multimodal_gate_suppressed "
            "reason=%s tier=%s segment=1/1",
            event_ref,
            delivery_gate.reason, delivery_gate.tier,
        )
        return None
    chunks = speech_chunks(speech, policy.max_speech_chars, max_estimated_seconds=MAX_CHUNK_ESTIMATED_SECONDS)
    if not chunks:
        if isinstance(core, dict):
            core.pop("_voice_deferred_deadline", None)
        note["state"] = "no_authored_speech"
        return None
    note["chars"], note["chunks"] = len(speech), len(chunks)

    render_context = _voice_render_context(prepared)
    event_id = prepared.get("event_id") or prepared.get("turn_id") or "core-reply"
    claim = None
    claim_route = getattr(delivery, "claim_core_route", None)
    kind = _voice_scope_kind(prepared, render_context)
    cooldown = policy.cooldown(kind) if kind is not None else policy.cooldown_seconds
    has_cooldown_claim = context is not None and (not skip_cooldown_claim) and callable(claim_route) and bool(cooldown)
    if has_cooldown_claim:
        claim = claim_route(context, event_id, cooldown)
        if claim is None:
            if isinstance(core, dict):
                core.pop("_voice_deferred_deadline", None)
            _handle_voice_cooldown_skip(core, prepared, note, delivery, context, cooldown, tier=tier)
            return None

    chunk_report = {}
    try:
        await authorize()
        records, language = await _synthesize_chunks(
            event, render_context, chunks, policy,
            kind=kind, singing=effective_singing, renderer=renderer,
            segment_index=0, segment_count=1, whole=True,
            authorize=None, semaphore=None, report=chunk_report,
            deadline=turn_deadline,
        )
        note["language"] = language
    except asyncio.CancelledError:
        if claim is not None:
            delivery.release(claim, claim["part_id"])
        raise
    except Exception as error:
        reason = _format_tts_error_reason(error)
        note["state"] = "synthesis_failed"
        note["error_type"] = type(error).__name__
        note["error_reason"] = reason
        record_voice_runtime_event(
            context,
            state="synthesis_failed",
            reason=type(error).__name__,
            error_type=type(error).__name__,
            http_status=_http_status_code(error),
            event_ref=event_ref,
            tier=tier.value,
        )
        logger.warning("[CompanionV2] 核心回复异步整轮 TTS 跳过 event_ref=%s error_type=%s reason=%s",
                       event_ref, type(error).__name__, reason)
        if claim is not None:
            delivery.release(claim, claim["part_id"])
        return None
    finally:
        if isinstance(core, dict):
            core.pop("_voice_deferred_deadline", None)

    failed_chunks = int(chunk_report.get("failed", 0))
    if failed_chunks:
        note["failed_chunks"] = failed_chunks
    if not records:
        reasons = "; ".join(chunk_report.get("error_details") or ()) or "-"
        note["state"] = "synthesis_failed"
        if reasons != "-":
            note["error_reason"] = reasons
        logger.warning(
            "[CompanionV2] 核心回复异步整轮 TTS 未产出有效语音 event_ref=%s failed_chunks=%s reasons=%s",
            prepared.get("event_ref", "unknown"),
            failed_chunks,
            reasons,
        )
        if claim is not None:
            delivery.release(claim, claim["part_id"])
        return None

    note["state"] = "ready"
    if isinstance(core, dict) and claim is not None:
        core["_voice_reply_pending_claim"] = (delivery, claim)
    logger.info("[CompanionV2] 核心回复异步整轮 TTS 已合成 event_ref=%s language=%s chars=%s chunks=%s",
                prepared.get("event_ref", "unknown"), note.get("language") or policy.language,
                len(speech), len(records))
    return MessageChain(chain=list(records))


_ORIGINAL_SYNTHESIZE_DEFERRED_WHOLE_VOICE = synthesize_deferred_whole_voice


# ---------------------------------------------------------------------------
# QQ Highway TCP transient upload timeout 1-retry guard
# ---------------------------------------------------------------------------

VOICE_HIGHWAY_RETRY_DELAY_SECONDS = 0.6
VOICE_HIGHWAY_MAX_RETRIES = 1

_TRANSIENT_HIGHWAY_RETCODES = frozenset({1200, -1, 502, 503, 504})
_PERMANENT_VOICE_REJECTION_MARKERS = (
    "forbidden",
    "muted",
    "禁言",
    "not friend",
    "not supported",
    "too large",
    "file not found",
    "permission",
    "denied",
    "blocked",
    "invalid",
    "code=-36",
)
_TRANSIENT_HIGHWAY_ERROR_MARKERS = (
    "highway",
    "timed out",
    "timeout",
    "etimedout",
    "econnreset",
    "econnrefused",
    "epipe",
    "broken pipe",
    "connection reset",
    "socket",
    "tcp",
    "upload",
    "network",
    "超时",
    "上传失败",
)


def _voice_error_details(error: BaseException) -> tuple[str, int | None]:
    parts: list[str] = []
    retcode: int | None = None
    raw_text = str(error)
    if raw_text:
        parts.append(raw_text)
    info = getattr(error, "info", None)
    if isinstance(info, Mapping):
        for key in ("message", "wording", "msg", "status", "error"):
            val = info.get(key)
            if isinstance(val, str) and val.strip():
                parts.append(val.strip())
        rc = info.get("retcode")
        if type(rc) is int:
            retcode = rc
    for attr in ("message", "wording", "msg"):
        val = getattr(error, attr, None)
        if isinstance(val, str) and val.strip():
            parts.append(val.strip())
    if retcode is None:
        rc = getattr(error, "retcode", None)
        if type(rc) is int:
            retcode = rc
    return " ".join(parts).strip().lower(), retcode


def is_transient_voice_highway_error(error: BaseException) -> bool:
    """Return True ONLY for identifiable transient QQ Highway/TCP upload timeouts.

    Never retries permanent rejections (forbidden/muted/too large/etc.), bare
    ``ActionFailed()`` with no transient metadata, or bare ``TimeoutError()``
    whose delivery outcome is ambiguous.
    """
    if isinstance(error, (asyncio.CancelledError, KeyboardInterrupt, SystemExit, VoiceAudioTooLargeError)):
        return False
    from .core_reply import is_ambiguous_onebot_send_error
    if is_ambiguous_onebot_send_error(error):
        return False
    detail, retcode = _voice_error_details(error)
    if any(marker in detail for marker in _PERMANENT_VOICE_REJECTION_MARKERS):
        return False
    err_name = type(error).__name__
    is_action_failed = err_name == "ActionFailed" or any(
        base.__name__ == "ActionFailed" for base in type(error).__mro__
    )
    if is_action_failed and retcode in _TRANSIENT_HIGHWAY_RETCODES:
        return True
    if not detail:
        return False
    if is_action_failed or isinstance(error, (TimeoutError, OSError)):
        return any(marker in detail for marker in _TRANSIENT_HIGHWAY_ERROR_MARKERS)
    return False


async def send_voice_part_with_highway_retry(
    send_fn,
    *,
    max_retries: int = VOICE_HIGHWAY_MAX_RETRIES,
    retry_delay_seconds: float = VOICE_HIGHWAY_RETRY_DELAY_SECONDS,
    can_retry=None,
    before_retry=None,
    on_retry=None,
    event_ref: str = "unknown",
):
    """Send a pre-synthesized voice part with 1 lightweight retry on Highway TCP timeouts.

    Idempotent: once ``send_fn()`` returns any result (success or explicit ``False``),
    it returns immediately and never sends the voice a second time. Re-checks
    ``can_retry`` both before and after the 600ms backoff so cancelled/recalled turns
    abort cleanly without sending.
    """
    retries = max(0, int(max_retries))
    delay = max(0.0, float(retry_delay_seconds))
    attempt = 0
    while True:
        try:
            return await send_fn()
        except BaseException as error:
            if (
                attempt >= retries
                or not is_transient_voice_highway_error(error)
                or (callable(can_retry) and not can_retry())
            ):
                raise
            attempt += 1
            logger.warning(
                "[CompanionV2] 语音上传遇 Highway 瞬态超时，%.0fms 后轻量重试第 %d/%d 次 event_ref=%s error_type=%s",
                delay * 1000.0,
                attempt,
                retries,
                event_ref,
                type(error).__name__,
            )
            if callable(on_retry):
                try:
                    on_retry(attempt, error)
                except Exception:
                    pass
            if delay > 0.0:
                await asyncio.sleep(delay)
            if callable(can_retry) and not can_retry():
                raise
            if callable(before_retry):
                before_retry()
