"""Local, optional V2 background for AstrBot-owned conversation turns.

The host keeps its own current conversation history, media and model pipeline.
This bridge only reads the domain owners' authorized background. It never
admits a V2 reply batch, invokes a model or starts a worker.
"""

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
import json
import logging
import re
import threading
import time
from typing import Any
from zoneinfo import ZoneInfo

from companion_v2.conversation.foreground import ContextContribution, ContributionState
from companion_v2.conversation.awareness_context import INSTRUCTION as CROSS_WINDOW_INSTRUCTION
from companion_v2.conversation.desktop_presence import DESKTOP_PRESENCE_INSTRUCTION
from companion_v2.conversation.device_context import DEVICE_CONTEXT_INSTRUCTION
from companion_v2.conversation.growth_context import ROLE_GROWTH_INSTRUCTION
from companion_v2.conversation.health_context import HEALTH_INSTRUCTION
from companion_v2.conversation.life_context import (
    PUBLIC_READING_INSTRUCTION,
    dream_fragment_projection,
    life_reference_instruction,
)
from companion_v2.conversation.location_context import LOCATION_CONTEXT_INSTRUCTION
from companion_v2.conversation.open_items_context import INSTRUCTION as OPEN_ITEMS_INSTRUCTION
from companion_v2.conversation.phone_context import PHONE_CONTEXT_INSTRUCTION
from companion_v2.conversation.perception_settings import (
    DEFAULTS as PERCEPTION_DEFAULTS,
    awareness_context_options,
    growth_context_options,
    inspirations_context_options,
    life_context_options,
    open_items_context_options,
    relationship_context_options,
    self_review_context_options,
    sent_history_options,
)
from companion_v2.conversation.relationship_context import RELATIONSHIP_INSTRUCTION
from companion_v2.conversation.screen_context import SCREEN_CONTEXT_INSTRUCTION
from companion_v2.conversation.self_review_context import SELF_REVIEW_INSTRUCTION
from companion_v2.conversation.style_context import EXPRESSION_STYLE_INSTRUCTION
from companion_v2.execution.models import TaskError, digest, encode, require, stamp
from companion_v2.delivery.history import CONTEXT_INSTRUCTION as SENT_MESSAGE_INSTRUCTION
from companion_v2.foundation.refs import ScopeKind
from companion_v2.agenda.planning_config import (
    SCHEDULE_MODE_CONTINUOUS,
    SCHEDULE_MODE_ORCHESTRATED,
)
from companion_v2.knowledge.members import MEMBER_CLUE_INSTRUCTION
from companion_v2.role_work.state.service import INSTRUCTION as STATE_INSTRUCTION
from companion_v2.sources.dependencies import validation_batch
from companion_v2.system_prompts.catalog import (
    BACKGROUND_INSTRUCTION, CORE_REPLY_TIME_STYLE, KNOWLEDGE_INSTRUCTION, MEMORY_INSTRUCTION,
)
from companion_v2.system_prompts.context import SystemPromptContext
from .core_reply_health import health_perception_snapshot, reality_mobile_window_capable
from .core_reply_mobile import (
    desktop_live_capture_window_capable,
    desktop_presence_snapshot,
    desktop_presence_window_capable,
    device_scene_snapshot,
    location_scene_snapshot,
    phone_scene_snapshot,
    screen_scene_snapshot,
)


logger = logging.getLogger(__name__)
_DAILY_PIN_CACHE_LOCK = threading.Lock()


def _ensure_daily_pin_cache(application):
    """Lazily initialize a per-application DailyPinnedHoistCache for production hoisting."""
    if application is None:
        return None
    existing = getattr(application, "_daily_pin_cache", None)
    if existing is not None:
        return existing
    with _DAILY_PIN_CACHE_LOCK:
        existing = getattr(application, "_daily_pin_cache", None)
        if existing is not None:
            return existing
        from .core_reply_extra_slimmer import DailyPinnedHoistCache
        cache = DailyPinnedHoistCache(runtime=getattr(application, "runtime", None))
        try:
            setattr(application, "_daily_pin_cache", cache)
        except (AttributeError, TypeError):
            return None
        return cache


def invalidate_daily_pin_cache(
    application,
    *,
    context_key: str | None = None,
    section: str | None = None,
) -> int:
    """Explicitly evict daily-pinned Layer-2 blocks after permission or manual edits."""
    if application is None:
        return 0
    cache = getattr(application, "_daily_pin_cache", None)
    if cache is None and getattr(application, "runtime", None) is not None:
        cache = _ensure_daily_pin_cache(application)
    invalidate = getattr(cache, "invalidate", None)
    if not callable(invalidate):
        return 0
    try:
        return int(invalidate(role_key=context_key, section=section) or 0)
    except TypeError:
        return int(invalidate(role_key=context_key) or 0)
from .group_public_contact import PublicGroupContact
from companion_v2.conversation.static_contract import (
    CURRENT_TIME_MEANING,
    EDITABLE_STATIC_MATERIAL_RULES,
    GROUP_INSTRUCTION,
    LEGACY_MEMORY_INSTRUCTION,
    PRIVATE_GROUP_CONTEXT_INSTRUCTION,
    SENT_CONTINUATION_INSTRUCTION,
    SENT_INVITATION_RULE,
)


@dataclass(frozen=True)
class CoreReplyPrompt:
    instruction: str
    sections: tuple[str, ...]
    expression_signal_ids: tuple[str, ...] = ()
    materials: tuple[dict, ...] = ()
    build_ms: int | None = None
    perception_options: tuple[bool, bool, bool] | None = None
    perception_context: str = ""
    perception_instructions: tuple[str, ...] = ()
    perception_guidance: str = ""
    stable_instruction: str = ""
    context_instruction: str = ""
    context_blocks: tuple[dict, ...] = ()
    perception_style: str | None = None
    perception_policy: str | None = None
    native_contact_parts: tuple[tuple[str, int], ...] = ()
    static_contract_features: dict[str, bool] | None = None
    section_snapshots: tuple[dict, ...] = ()
    daily_pin_date: str = ""
    static_material_rules: dict[str, str] | None = None
    message_alias_map: dict[str, str] | None = None
    message_alias_meta: dict[str, dict] | None = None
    group_lurking_context: str = ""
    cross_window_coverage: str = "none"


_VOLATILE_PERSON_CARD_KEYS = frozenset({"msg_count", "last_seen", "active_days", "contexts"})


DAILY_CALENDAR_PIN_HEADER = "【今日静态日历与重要日期】"
_DYNAMIC_CLOCK_KEYS = frozenset({"timezone", "local_date", "local_time", "period", "timezone_mode"})


def _extract_daily_static_calendar(perception_data: Mapping[str, Any]) -> dict[str, Any]:
    """Extract day-invariant calendar and personal-date entries for Layer-2 daily pinning."""
    pinned: dict[str, Any] = {}
    local_cal = perception_data.get("local_calendar_context")
    if isinstance(local_cal, Mapping):
        static_cal = {k: v for k, v in local_cal.items() if k not in ("local_time", "period")}
        if any(k not in _DYNAMIC_CLOCK_KEYS for k in static_cal):
            pinned["local_calendar_static"] = static_cal
    personal_dates = perception_data.get("personal_date_context")
    if isinstance(personal_dates, Mapping) and (
        personal_dates.get("entries") or personal_dates.get("auto_anniversaries")
    ):
        pinned["personal_date_context"] = dict(personal_dates)
    return pinned


def _prior_user_input_at(runtime, context, native_input, cutoff) -> str | None:
    """Return the latest prior user input timestamp before this turn in this private window."""
    if runtime is None or not callable(getattr(runtime, "read_one", None)):
        return None
    context_key = getattr(context, "key", None)
    if not isinstance(context_key, str) or not context_key:
        return None
    current_event_id = str(getattr(native_input, "event_id", "") or "")
    cutoff_iso = stamp(cutoff) if isinstance(cutoff, datetime) else str(cutoff or "")
    try:
        row = runtime.read_one(
            """SELECT observed_at FROM conversation_native_observations
               WHERE context_key = ? AND kind = 'input' AND delivery_state = 'input_observed'
                 AND observed_at < ? AND event_id != ?
               ORDER BY observed_at DESC, observation_id DESC LIMIT 1""",
            (context_key, cutoff_iso, current_event_id),
        )
    except Exception:
        return None
    if row is None:
        return None
    value = row["observed_at"] if isinstance(row, Mapping) or hasattr(row, "keys") else row[0]
    return value if isinstance(value, str) and value.strip() else None


def _laya_requests_memory_recall(laya_decision) -> bool:
    """Return True when an upstream structured Laya decision asks for memory/source recall."""
    if not isinstance(laya_decision, Mapping):
        return False
    need = str(laya_decision.get("memory_recall_need") or "").strip().lower()
    if need in ("light", "deep", "high", "required"):
        return True
    if laya_decision.get("recall_need") is True:
        return True
    bundle = laya_decision.get("turn_intent_bundle")
    if isinstance(bundle, Mapping):
        bundle_need = str(bundle.get("memory_recall_need") or "").strip().lower()
        if bundle_need in ("light", "deep", "high", "required"):
            return True
    return False


def _filter_relevant_inspirations(
    material: ContextContribution | None,
    *,
    prior_user_at: str | None,
    input_text: str,
    laya_decision=None,
) -> ContextContribution | None:
    """Inject proactive inspirations on passive turns only when structurally relevant."""
    if material is None or material.state is not ContributionState.READY or not material.payload:
        return material
    try:
        payload = json.loads(material.payload)
    except (TypeError, ValueError):
        return material
    if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
        return material
    items = payload["items"]
    if not items:
        return None
    recall_requested = _laya_requests_memory_recall(laya_decision)
    text_lower = str(input_text or "").strip().lower()
    kept = []
    for item in items:
        if not isinstance(item, Mapping):
            kept.append(item)
            continue
        # 1) Linked to a post-last-user proactive message still in this turn's sent_rounds.
        if item.get("sent_ref"):
            kept.append(item)
            continue
        # 2) Shared after the prior user turn (or no prior user / no timestamp recorded).
        shared_at = str(item.get("shared_at") or "").strip()
        if not shared_at or not prior_user_at or shared_at >= prior_user_at:
            kept.append(item)
            continue
        # 3) Upstream Laya structured recall intent with provenance present.
        prov = item.get("provenance")
        if recall_requested and isinstance(prov, Mapping) and prov:
            kept.append(item)
            continue
        # 4) Data-driven match against the item's own provenance media/title (zero static wordlists).
        if text_lower and isinstance(prov, Mapping):
            matched = False
            for field in ("media", "title"):
                candidate = str(prov.get(field) or "").strip().lower()
                if len(candidate) >= 2 and candidate in text_lower:
                    matched = True
                    break
            if matched:
                kept.append(item)
    if not kept:
        return None
    if len(kept) == len(items):
        return material
    return replace(material, payload=encode({**payload, "items": kept}))


def _compact_calendar_payload(payload):
    """Strip disabled calendar sub-blocks so dynamic JSON carries only active signals."""
    if not isinstance(payload, dict):
        return payload
    cleaned = {}
    lunar_disabled = payload.get("lunar_status") == "disabled"
    for key, value in payload.items():
        if isinstance(value, dict) and value.get("status") == "disabled":
            continue
        if key == "lunar_status" and value == "disabled":
            continue
        if key == "lunar_date" and value is None and lunar_disabled:
            continue
        if key == "fixed_gregorian_holiday" and value is None:
            continue
        cleaned[key] = value
    return cleaned


def _window_static_contract_features(application, context, settings, at) -> dict[str, bool]:
    """Compute window/role-level static feature switches for system-prompt rule gating.

    Every boolean here MUST depend strictly on window/role configuration or
    installed service capabilities (never on per-turn text, per-speaker identity
    in groups, or transient DB row presence), so ``system_hash`` stays 100%
    invariant across turns while omitting rules for disabled subsystems.
    """
    messages = getattr(application, "messages", None)
    runtime = getattr(application, "runtime", None)
    is_private = getattr(getattr(context, "scope", None), "kind", None) is ScopeKind.PRIVATE
    calendar_on = bool(settings.get("calendar_enabled", True))
    features = {
        "current_time": bool(settings.get("current_time_enabled", True)),
        "calendar": calendar_on,
        "almanac": bool(calendar_on and settings.get("almanac_enabled", False)),
        "personal_date": True,
        "emoji": True,
        "trailing_meta": True,
        "cross_window": getattr(messages, "cross_window_context", None) is not None,
        "knowledge": getattr(messages, "knowledge", None) is not None,
        "knowledge_member": getattr(messages, "knowledge", None) is not None,
        "memory": True,
    }
    role_state_owner = getattr(messages, "role_state_context", None)
    if role_state_owner is None:
        features.update(role_state=False, role_state_feeling_only=False, state_band=False,
                        mood=False, cycle=False, schedule=False)
    else:
        state_service = getattr(role_state_owner, "service", None)
        if state_service is not None and callable(getattr(state_service, "settings", None)):
            try:
                state_values, _ = state_service.settings(context)
                state_on = bool(state_values.get("enabled", False))
                zero_intensity = state_values.get("humanized_state_intensity") == 0
                feeling_only = (
                    state_values.get("reply_state_injection_mode", "full") == "feeling_only"
                    or zero_intensity
                )
                features["role_state"] = bool(state_on and not feeling_only)
                features["role_state_feeling_only"] = bool(state_on and feeling_only)
                features["state_band"] = bool(state_on and not zero_intensity)
                features["mood"] = bool(state_on and not feeling_only and state_values.get("mood_enabled", False))
                cycle_hint_mode = state_values.get("reply_cycle_hint_mode", "default")
                features["cycle"] = bool(
                    state_on
                    and not feeling_only
                    and state_values.get("cycle_enabled", False)
                    and cycle_hint_mode != "off"
                )
                calendar_schedule_on = bool(state_on and state_values.get("calendar_enabled", True))
                schedule_mode = state_values.get("schedule_simulation_mode", SCHEDULE_MODE_ORCHESTRATED)
                features["schedule"] = calendar_schedule_on
                features["schedule_orchestrated"] = bool(
                    calendar_schedule_on and schedule_mode == SCHEDULE_MODE_ORCHESTRATED
                )
                features["schedule_continuous"] = bool(
                    calendar_schedule_on and schedule_mode == SCHEDULE_MODE_CONTINUOUS
                )
                features["state_projection_embodied_prose"] = bool(
                    state_on and state_values.get("state_projection_style", "structured") == "embodied_prose"
                )
            except Exception:
                features.update(role_state=True, role_state_feeling_only=False, state_band=True,
                                mood=True, cycle=True, schedule=True,
                                schedule_orchestrated=True, schedule_continuous=False,
                                state_projection_embodied_prose=False)
        else:
            features.update(role_state=True, role_state_feeling_only=False, state_band=True,
                            mood=True, cycle=True, schedule=True)

    expr_owner = getattr(messages, "expression_style_context", None)
    if expr_owner is None:
        features["expression_style"] = False
    elif runtime is not None:
        try:
            from companion_v2.expression.configuration import read_settings as read_expr_settings
            expr_policy = read_expr_settings(runtime, context)
            if isinstance(expr_policy, Mapping):
                features["expression_style"] = bool(expr_policy.get("enabled", True))
            else:
                features["expression_style"] = bool(
                    expr_policy.applies_to(context) and getattr(expr_policy, "rules_per_turn", 1) > 0
                )
        except Exception:
            features["expression_style"] = True
    else:
        features["expression_style"] = True

    if is_private:
        features["sent_messages"] = bool(
            getattr(application, "background_history", None) is not None
            and int(settings.get("sent_history_round_limit", 8) or 0) > 0
        )
        features["inspirations"] = getattr(messages, "proactive_inspirations", None) is not None
        features["relationship"] = getattr(messages, "relationship_context", None) is not None
        features["growth"] = getattr(messages, "role_growth_context", None) is not None
        features["self_review"] = getattr(messages, "role_self_review_context", None) is not None
        features["open_items"] = getattr(messages, "open_items_context", None) is not None

        life_owner = getattr(messages, "life_context", None)
        if life_owner is None:
            features["life"] = False
        elif runtime is not None:
            try:
                from companion_v2.role_work.life.configuration import (
                    GROUP as LIFE_GROUP, LifeConfigurationOwner, configuration_fields as life_fields,
                    target_for as life_target_for,
                )
                life_snap = LifeConfigurationOwner(runtime).read(life_target_for(context), life_fields())
                features["life"] = bool(life_snap.fields[LIFE_GROUP + ".enabled"].value)
            except Exception:
                features["life"] = True
        else:
            features["life"] = True

        mobile_capable = reality_mobile_window_capable(application, context)
        # The private health contract also covers Huawei cloud without a mobile gateway.
        features["health"] = settings.get("health_enabled") is True
        features["phone"] = mobile_capable
        features["location"] = mobile_capable
        features["device"] = mobile_capable
        features["desktop_presence"] = desktop_presence_window_capable(application, context, at)
        features["desktop_live_capture"] = desktop_live_capture_window_capable(application, context, at)

        memory_owner = getattr(application, "memory", None)
        legacy_owner = getattr(getattr(memory_owner, "query", None), "legacy", None)
        mem_ctx_for_feat = getattr(messages, "memory_context", None)
        mem_delegated_feat = False
        if mem_ctx_for_feat is not None and callable(getattr(mem_ctx_for_feat, "delegated", None)):
            try:
                mem_delegated_feat = bool(mem_ctx_for_feat.delegated(context))
            except TypeError:
                mem_delegated_feat = bool(mem_ctx_for_feat.delegated())
        if legacy_owner is None or mem_delegated_feat:
            features["legacy_memory"] = False
        else:
            try:
                policy = memory_owner.writer.access.policy_for(context)
                features["legacy_memory"] = bool(policy.automatic_context and policy.context_items)
            except Exception:
                features["legacy_memory"] = True
    else:
        features["group_core"] = True
        features["private_group_context"] = True
        behavior = getattr(
            getattr(getattr(application, "tools", None), "group_participation", None),
            "behavior",
            None,
        )
        features["group_behavior_tools"] = False
        features["group_behavior_learning"] = False
        if behavior is not None:
            try:
                behavior_settings = behavior.settings(context)
                features["group_behavior_learning"] = behavior_settings.get("enable_group_behavior_learning") is True
                features["group_behavior_tools"] = any(
                    behavior_settings.get(name) is True
                    for name in (
                        "enable_group_behavior_learning",
                        "enable_group_behavior_imitation",
                        "enable_group_behavior_feedback",
                    )
                )
            except Exception:
                features["group_behavior_tools"] = False
        from .core_reply_decision import group_admission_pre_gate_active
        features["group_admission_pre_settled"] = group_admission_pre_gate_active(application, context)

    minimal_override = (
        bool(settings.get("prompt_minimal_persona_mode"))
        if isinstance(settings, Mapping) and "prompt_minimal_persona_mode" in settings
        else (
            bool(settings.get("minimal_persona_mode"))
            if isinstance(settings, Mapping) and "minimal_persona_mode" in settings
            else None
        )
    )
    monologue_override = (
        bool(settings.get("first_person_thinking_monologue_enabled"))
        if isinstance(settings, Mapping) and "first_person_thinking_monologue_enabled" in settings
        else (
            bool(settings.get("first_person_thinking_monologue"))
            if isinstance(settings, Mapping) and "first_person_thinking_monologue" in settings
            else None
        )
    )
    if minimal_override is not None and monologue_override is not None:
        features["minimal_persona_mode"] = minimal_override
        features["first_person_thinking_monologue"] = monologue_override
    elif getattr(application, "reply_settings", None) is not None and callable(
        getattr(application.reply_settings, "snapshot", None)
    ):
        try:
            from companion_v2.conversation.reply_settings import (
                GROUP as REPLY_GROUP,
                PROMPT_DIET_DEFAULTS,
                THINKING_MONOLOGUE_DEFAULTS,
            )
            reply_snap = application.reply_settings.snapshot(getattr(context, "actor", None), context, at)
            features["minimal_persona_mode"] = (
                minimal_override
                if minimal_override is not None
                else bool(
                    reply_snap.values.get(
                        REPLY_GROUP + ".prompt_minimal_persona_mode",
                        PROMPT_DIET_DEFAULTS["prompt_minimal_persona_mode"],
                    )
                )
            )
            features["first_person_thinking_monologue"] = (
                monologue_override
                if monologue_override is not None
                else bool(
                    reply_snap.values.get(
                        REPLY_GROUP + ".first_person_thinking_monologue_enabled",
                        THINKING_MONOLOGUE_DEFAULTS["first_person_thinking_monologue_enabled"],
                    )
                )
            )
        except Exception:
            features["minimal_persona_mode"] = bool(minimal_override) if minimal_override is not None else False
            features["first_person_thinking_monologue"] = (
                monologue_override if monologue_override is not None else True
            )
    elif runtime is not None:
        try:
            from companion_v2.configuration.models import ConfigLayer
            from companion_v2.configuration.registry import FieldDefinition, ValueKind
            from companion_v2.conversation.reply_settings import (
                GROUP as REPLY_GROUP,
                OWNER as REPLY_OWNER,
                PROMPT_DIET_DEFAULTS,
                THINKING_MONOLOGUE_DEFAULTS,
                ReplyConfigurationOwner,
                target_for as reply_target_for,
            )
            diet_field = FieldDefinition(
                REPLY_GROUP + ".prompt_minimal_persona_mode",
                REPLY_GROUP,
                REPLY_GROUP,
                ValueKind.BOOLEAN,
                PROMPT_DIET_DEFAULTS["prompt_minimal_persona_mode"],
                layers=(ConfigLayer.ROLE, ConfigLayer.WINDOW),
                owner_id=REPLY_OWNER,
            )
            monologue_field = FieldDefinition(
                REPLY_GROUP + ".first_person_thinking_monologue_enabled",
                REPLY_GROUP,
                REPLY_GROUP,
                ValueKind.BOOLEAN,
                THINKING_MONOLOGUE_DEFAULTS["first_person_thinking_monologue_enabled"],
                layers=(ConfigLayer.ROLE, ConfigLayer.WINDOW),
                owner_id=REPLY_OWNER,
            )
            diet_snap = ReplyConfigurationOwner(runtime).read(
                reply_target_for(context), (diet_field, monologue_field),
            )
            features["minimal_persona_mode"] = (
                minimal_override
                if minimal_override is not None
                else bool(diet_snap.fields[diet_field.field_id].value)
            )
            features["first_person_thinking_monologue"] = (
                monologue_override
                if monologue_override is not None
                else bool(diet_snap.fields[monologue_field.field_id].value)
            )
        except Exception:
            features["minimal_persona_mode"] = bool(minimal_override) if minimal_override is not None else False
            features["first_person_thinking_monologue"] = (
                monologue_override if monologue_override is not None else True
            )
    else:
        features["minimal_persona_mode"] = bool(minimal_override) if minimal_override is not None else False
        features["first_person_thinking_monologue"] = (
            monologue_override if monologue_override is not None else True
        )

    return features


def has_narrow_expression_style_candidates(application, context, at) -> bool:
    """Return True when this turn has adopted style rules gated on a non-``any`` intent."""
    if application is None or context is None:
        return False
    messages = getattr(application, "messages", None)
    owner = getattr(messages, "expression_style_context", None)
    runtime = getattr(application, "runtime", None)
    if owner is None or runtime is None:
        return False
    try:
        from companion_v2.expression.configuration import read_settings
        from companion_v2.expression import learning as style_learning

        policy = read_settings(runtime, context)
        if not policy.applies_to(context):
            return False
        snapshot = owner.capture(context, at, policy=policy)
        if not isinstance(snapshot, Mapping) or snapshot.get("state") != "ready":
            return False
        refs = snapshot.get("references") or ()
        signal_ids = [ref["signal_id"] for ref in refs if isinstance(ref, Mapping) and ref.get("signal_id")]
        if not signal_ids:
            return False
        placeholders = ",".join("?" * len(signal_ids))
        rows = runtime.read_all(
            f"SELECT applicability_json FROM expression_style_signals "
            f"WHERE state = 'adopted' AND signal_id IN ({placeholders})",
            tuple(signal_ids),
        )
        for row in rows:
            try:
                applicability = style_learning.normalize_applicability(json.loads(row["applicability_json"]))
            except (TypeError, ValueError, KeyError):
                continue
            if applicability.get("intent", "any") != "any":
                return True
        return False
    except Exception:
        return False


def extract_style_laya_selected_ids(source) -> tuple[str, ...] | None:
    """Extract optional Laya-selected expression style signal IDs (None when absent/empty)."""
    if source is None:
        return None
    raw = None
    for key in ("style_laya_selected_ids", "laya_selected_ids", "selected_style_ids", "style_selected_ids"):
        if isinstance(source, Mapping):
            val = source.get(key)
        else:
            val = getattr(source, key, None)
        if val is not None:
            raw = val
            break
    if raw is None or isinstance(raw, (str, bytes)):
        return None
    try:
        items = tuple(
            item.strip()
            for item in raw
            if isinstance(item, str) and item.strip()
        )
    except TypeError:
        return None
    return items or None


def _narrow_expression_style_contributions(contributions, style_decision, *, max_rules):
    """Narrow candidate-pool expression style rules by Laya reply_intent/reply_style."""
    if not contributions:
        return (), ()
    from companion_v2.expression import learning as style_learning

    summary = None
    non_rule = []
    selected_rules = []
    selected_ids = []
    for item in contributions:
        if item.purpose == "expression_style_context":
            summary = item
            continue
        if item.purpose != "expression_style_rule":
            non_rule.append(item)
            continue
        if max_rules is not None and len(selected_rules) >= max_rules:
            continue
        if item.state is not ContributionState.READY or not item.payload:
            continue
        try:
            payload = json.loads(item.payload)
            applicability = style_learning.normalize_applicability(payload.get("applicability"))
        except (TypeError, ValueError, AttributeError):
            continue
        if style_learning.laya_intent_matches(applicability, style_decision):
            selected_rules.append(item)
            signal_id = payload.get("signal_id")
            if isinstance(signal_id, str) and signal_id:
                selected_ids.append(signal_id)
    if not selected_rules:
        if summary is not None and summary.state is not ContributionState.READY:
            return (summary, *non_rule), ()
        return tuple(non_rule), ()
    narrowed = []
    if summary is not None:
        if summary.state is ContributionState.READY and summary.payload:
            try:
                details = json.loads(summary.payload)
                details["rules_injected"] = len(selected_rules)
                details["selection_partial"] = len(selected_rules) < details.get("rules_available", len(selected_rules))
                summary = replace(
                    summary,
                    payload=json.dumps(details, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
                )
            except (TypeError, ValueError):
                pass
        narrowed.append(summary)
    narrowed.extend(non_rule)
    narrowed.extend(selected_rules)
    return tuple(narrowed), tuple(selected_ids)


@dataclass(frozen=True)
class _MaterialSection:
    title: str
    instruction: str
    materials: tuple[dict, ...]
    instruction_only_render: bool = False
    pin_member_ids: frozenset[str] | None = None

    def render(self):
        if self.instruction_only_render:
            return "\n\n【" + self.title + "】\n" + self.instruction
        payload = json.dumps(self.materials, ensure_ascii=False, sort_keys=True,
                             separators=(",", ":"), allow_nan=False)
        if self.instruction:
            return "\n\n【" + self.title + "】\n" + self.instruction + "\n" + payload
        return "\n\n【" + self.title + "】\n" + payload

    def structured(self):
        if self.instruction:
            return {"title": self.title, "instruction": self.instruction,
                    "materials": self.materials}
        return {"title": self.title, "materials": self.materials}


def _ready(materials):
    return tuple(item for item in materials
                 if item is not None and item.state is ContributionState.READY and item.payload)


def _material_section(
    title,
    instruction,
    materials,
    *,
    slim_shells=True,
    preserve_keys=frozenset(),
    extra_strip_keys=frozenset(),
    transform=None,
):
    from .core_reply_extra_slimmer import strip_metadata_shells
    materials = _ready(materials)
    if not materials:
        return ""
    visible = []
    for item in materials:
        try:
            payload = json.loads(item.payload)
        except (TypeError, ValueError):
            payload = item.payload
        if slim_shells and isinstance(payload, (dict, list)):
            payload = strip_metadata_shells(
                payload,
                extra_strip_keys=extra_strip_keys,
                preserve_keys=preserve_keys,
            )
        if callable(transform):
            payload = transform(payload)
        visible.append({"kind": item.purpose, "content": payload})
    return _MaterialSection(title, instruction, tuple(visible))


def _linked_inspiration_material(material, sent_rounds):
    """Reference a confirmed contact only when every displayed part is present."""
    try:
        payload = json.loads(material.payload)
    except (TypeError, ValueError):
        return material
    if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
        return material
    visible = []
    for index, item in enumerate(payload["items"], 1):
        if not isinstance(item, dict):
            visible.append(item)
            continue
        entry = dict(item)
        contact_id = entry.pop("contact_id", None)
        if isinstance(contact_id, str) and contact_id:
            entry["ref"] = "inspiration_" + str(index)
            round_key = "delivery:" + digest(["proactive.contact", contact_id])
            parts = sorted(sent_rounds.get(round_key, ()),
                           key=lambda part: part.get("part", {}).get("sequence", 0))
            if (parts and len(parts) == entry.get("confirmed_parts")
                    and "".join(part.get("text", "") for part in parts) == entry.get("text")):
                entry.pop("text", None)
                entry["sent_ref"] = parts[0]["ref"]
        visible.append(entry)
    return replace(material, payload=encode({**payload, "items": visible}))


def _capture_materials(owner, context, at, *, runtime=None, **options):
    if owner is None:
        return ()
    snapshot = owner.capture(context, at, **options)
    if isinstance(snapshot, dict) and snapshot.get("state") == "unavailable":
        raise TaskError(snapshot.get("reason") or "core_reply_context_unavailable",
                        "optional background is unavailable")
    with validation_batch(runtime, at):
        return owner.contributions(snapshot, context, at)


def _knowledge_materials(messages, context, native_input, at, *, members=False,
                         official_hits=None, include_official=None):
    """Reuse the knowledge owner without duplicating AstrBot's official KB path."""
    owner = getattr(messages, "knowledge", None)
    if owner is None:
        return ()
    arguments = {
        "text": native_input.text, "at": at,
        "batch_id": "core-reply-" + digest([context.key, native_input.event_id, at]),
        "sources": messages.sources, "audience": context.audience,
    }
    if members:
        clue = owner.member_contribution(context, **arguments)
        return (clue,) if clue is not None else ()
    if include_official is not None:
        return owner.background_contributions(
            context, include_official=include_official, official_hits=official_hits, **arguments)
    if official_hits is not None:
        return owner.core_background_contributions(
            context, official_hits=official_hits, **arguments)
    return owner.core_background_contributions(context, **arguments)


def _memory_materials(owner, context, native_input, at, timezone_name):
    """Reuse memory selection and validation with a batch-free lexical session."""
    if owner is None or owner.delegated(context):
        return ()
    from companion_v2.memory.habits import habit_capture
    from companion_v2.memory.models import owner_key
    from companion_v2.memory.pinned import select_pinned
    from companion_v2.memory.time_intent import absolute_day_window

    memory = owner.memory
    memory.writer.access.check(context)
    policy = memory.writer.access.policy_for(context)
    pinned, omitted = select_pinned(memory.writer, context, policy)
    session_id = "memory-core-" + digest([context.key, native_input.event_id, at])
    snapshot = {
        "version": 1, "context_key": context.key, "session_id": session_id,
        "state": "ready", "references": list(pinned), "handles": [], "mutations": [],
        "core_ids": [item["atom_id"] for item in pinned], "core_omitted": omitted,
        "experience_references": [], "habits": habit_capture(memory, context, native_input.text),
    }
    if policy.automatic_context and policy.context_items:
        memory.query.begin(context, session_id, expires_at=at + timedelta(minutes=10))
        remaining = policy.context_items
        day_window = absolute_day_window(native_input.text, at, timezone_name)
        time_range = ({"time_start": day_window[0], "time_end": day_window[1]}
                      if day_window else {})
        intent = "" if day_window else native_input.text[-240:]
        if memory.runtime.read_one("""SELECT 1 FROM memory_views
                WHERE owner_key = ? AND kind = 'experience' AND state = 'active' LIMIT 1""",
                (owner_key(context),)):
            try:
                result = require(memory.query.query(context, session_id, query_intent=intent,
                                                    kind="experiences", limit=1, **time_range))
                snapshot["experience_references"] = [
                    {"view_id": item["view_id"], "revision": item["revision"]}
                    for item in result["items"]
                ]
                remaining -= len(snapshot["experience_references"])
                snapshot["recall_pending"] = (result.get("index_state") == "catching_up"
                                              or result.get("scan_limited", False))
            except Exception as error:
                logger.warning("[CompanionV2] 核心回复经历召回降级 error_type=%s", type(error).__name__)
                snapshot["recall_unavailable"] = getattr(error, "code", "memory_recall_unavailable")
        if remaining:
            try:
                result = require(memory.query.query(context, session_id, query_intent=intent,
                                                    limit=min(remaining, policy.query_items), **time_range))
                snapshot["references"].extend(
                    {"atom_id": item["atom_id"], "revision": item["revision"]}
                    for item in result["items"] if item["atom_id"] not in snapshot["core_ids"]
                )
                snapshot["recall_pending"] = (snapshot.get("recall_pending", False)
                    or result.get("index_state") == "catching_up" or result.get("scan_limited", False))
            except Exception as error:
                logger.warning("[CompanionV2] 核心回复记忆召回降级 error_type=%s", type(error).__name__)
                snapshot["recall_unavailable"] = getattr(error, "code", "memory_recall_unavailable")
    return owner.contributions(snapshot, context)


def _legacy_memory_materials(memory, context, native_input, at, timezone_name):
    """Recall mapped historical material even when an external plugin owns live memory."""
    from companion_v2.memory.time_intent import absolute_day_window
    legacy = getattr(getattr(memory, "query", None), "legacy", None)
    if legacy is None:
        return ()
    policy = memory.writer.access.policy_for(context)
    if not policy.automatic_context or not policy.context_items:
        return ()
    day = absolute_day_window(native_input.text, at, timezone_name)
    arguments = {"time_start": day[0], "time_end": day[1]} if day else {}
    result = require(legacy.query(context, query_intent="" if day else native_input.text[-240:],
        limit=min(3, policy.context_items, policy.query_items), lexical=not bool(day),
        max_result_chars=policy.context_chars, **arguments))
    items = result.get("items", [])
    if not items:
        return ()
    legacy.verify(context, items)
    materials, used = [], 0
    for item in items:
        payload = encode(item)
        if used + len(payload) > policy.context_chars:
            break
        used += len(payload)
        materials.append(ContextContribution("memory:legacy:" + item["id"], "memory", "historical_memory",
            ContributionState.READY, payload))
    return tuple(materials)


_PRIVATE_GROUP_SUMMARY_STUB = "角色与当前发言者近期有私聊互动。"


def _classify_cross_window_payload(scope_kind, payload_text: str) -> str:
    """Classify PC V2 cross-window awareness material coverage for downstream dedup."""
    if not isinstance(payload_text, str) or not payload_text.strip():
        return "none"
    if scope_kind is ScopeKind.GROUP:
        return "signal_only"
    try:
        doc = json.loads(payload_text)
    except (TypeError, ValueError):
        return "signal_only"
    if not isinstance(doc, Mapping) or not doc:
        return "none"
    if (doc.get("recent_group_activity")
            or doc.get("continuity")
            or doc.get("recent_together_activity")):
        # Awareness carries compact 96-char snippets, never full multi-turn transcripts.
        return "snippet_no_reply"
    return "signal_only"


def _cross_window_section(messages, context, at, current_text="", *, input_at=None, **options):
    owner = getattr(messages, "cross_window_context", None)
    if owner is None:
        return ""
    material = owner.contribution(context, at, current_text=current_text, input_at=input_at, **options)
    if material is None:
        return ""
    return _material_section("跨窗口在场", CROSS_WINDOW_INSTRUCTION, (material,))


def _input_received_at(native_input, fallback):
    """Use the original input timestamp when a host adapter names it either way."""
    return getattr(native_input, "at", None) or getattr(native_input, "received_at", None) or fallback


# Users may write an action toward the role in full-width brackets, for example
# "【拍拍头】" or "【转账10元，备注买点好吃的】".  Each bracketed span is offered to
# the model as a real interaction instead of as plain text.
USER_ACTION_PATTERN = re.compile(r"【([^】]{1,120})】")
USER_ACTION_INSTRUCTION = (
    "下面是用户消息里【】括住的内容。"
    "当它描述的是用户此刻对角色做出的动作，或交给角色的东西（拍拍头、抱一下、转账、点外卖、送东西等），"
    "按已经真实发生、作用于角色本人来回应：肢体类按真实触感与情境反应；"
    "物质类视为已经完成，不要说“只看到文字”“没收到”，也不要让用户重新操作。"
    "反应可以嘴硬，但行动和情绪要诚实，之后可以在对话和日记里引用。"
    "如果括住的只是标题、标签或强调（如【重要】），就当普通文字处理。没加【】的部分仍是普通对话。"
)


def extract_user_actions(text) -> tuple[str, ...]:
    """Bracketed spans of ``text``, trimmed and in order; empty and oversized spans are dropped."""
    return tuple(match.strip() for match in USER_ACTION_PATTERN.findall(str(text or "")) if match.strip())


def build_core_reply_prompt(application, context, native_input, *, at, keyword_materials=(), health_material=None,
                            external_memory=None, private_group_context="", group_trigger=None,
                            official_knowledge_hits=None, include_official_knowledge=None,
                            laya_decision=None, prewarm=None,
                            style_query_vector=None, style_vector_index=None,
                            style_laya_selected_ids=None, group_topic_card=None,
                            focus_stream_entries=None):
    """Build optional background independently; no failed section blocks reply."""
    is_group_scope = getattr(getattr(context, "scope", None), "kind", None) is ScopeKind.GROUP
    blocks, stable_blocks, context_blocks, sections, expression_signal_ids = [], [], [], [], []
    section_snapshots = []
    sent_rounds, sent_round_refs, native_contact_parts = {}, {}, []
    measured, started = [], time.monotonic()
    messages = application.messages
    runtime = getattr(application, "runtime", None)
    valid_prewarm = (
        prewarm
        if prewarm is not None
        and callable(getattr(prewarm, "is_valid_for", None))
        and prewarm.is_valid_for(getattr(context, "key", ""))
        else None
    )
    perception_snapshot = {}
    if valid_prewarm is not None and isinstance(valid_prewarm.perception_settings, dict):
        perception_snapshot["settings"] = dict(valid_prewarm.perception_settings)
    if valid_prewarm is not None and isinstance(valid_prewarm.prompt_overrides, dict):
        prompt_overrides = dict(valid_prewarm.prompt_overrides)
    else:
        try:
            prompt_overrides = SystemPromptContext(application.runtime).overrides(context)
        except Exception as error:
            logger.warning("[CompanionV2] 系统提示词覆盖读取降级 error_type=%s", type(error).__name__)
            prompt_overrides = {}

    def system_text(key, default):
        value = str(prompt_overrides.get(key) or "").strip()
        return value or default

    def perception_settings():
        if "settings" not in perception_snapshot:
            captured = application.perception_settings.capture(context, at)["settings"]
            perception_snapshot["settings"] = {**PERCEPTION_DEFAULTS, **captured}
        return perception_snapshot["settings"]

    def conversation_timezone():
        if "timezone" not in perception_snapshot:
            from companion_v2.role_work.life.timezone_policy import effective_conversation_timezone

            configured = perception_settings()["calendar_timezone"]
            perception_snapshot["timezone"] = effective_conversation_timezone(
                runtime, configured, context=context, return_policy=True)
        return perception_snapshot["timezone"]

    def optional(name, load, *, include_in_background=True, stable=False):
        began = time.monotonic()
        block, rendered, state = None, None, "empty"
        try:
            block = load()
            rendered = block.render() if isinstance(block, _MaterialSection) else block
            state = "ready" if block else "empty"
        except Exception as error:
            state = "unavailable"
            logger.warning("[CompanionV2] 核心回复背景降级 section=%s error_type=%s code=%s",
                           name, type(error).__name__, getattr(error, "code", None) or "-")
            return
        finally:
            measured.append({"owner": "private_companion.v2", "purpose": name, "state": state,
                            "elapsed_ms": round(max(0, time.monotonic() - began) * 1000),
                            "chars": len(rendered) if isinstance(rendered, str) else
                                     len(encode(rendered)) if rendered else 0})
        if block:
            if stable:
                stable_blocks.append(rendered)
            elif include_in_background:
                blocks.append(rendered)
                context_blocks.append(block.structured() if isinstance(block, _MaterialSection)
                                      else {"text": rendered.strip()})
            if stable or include_in_background:
                material_section = isinstance(block, _MaterialSection)
                section_snapshots.append({
                    "section": name,
                    "title": block.title if material_section else "",
                    "stable": bool(stable),
                    "chars": len(rendered),
                    "item_count": len(block.materials) if material_section else None,
                })
            sections.append(name)
        return block

    def profile(name, owner, *, stable=False):
        optional(name, lambda: owner.instruction(owner.capture(context, at), context)
                 if owner is not None else "", stable=stable)

    def captured(name, title, instruction, owner, options=None):
        def load():
            if callable(options):
                try:
                    extra = options()
                except Exception:
                    extra = {}
            else:
                extra = options or {}
            return _material_section(title, instruction,
                                     _capture_materials(owner, context, at, runtime=runtime, **extra))
        optional(name, load)

    def role_state():
        from companion_v2.conversation.state_context import ConversationStateContext
        from companion_v2.sources.privacy import PrivacyBoundaryEnforcer
        from .core_reply_extra_slimmer import slim_group_role_state, slim_private_role_state
        owner = getattr(messages, "role_state_context", None)
        materials = _ready(_capture_materials(owner, context, at, runtime=runtime))
        if not materials:
            return ""
        if is_group_scope:
            sanitized = []
            for item in materials:
                if item.purpose == "role_state" and isinstance(item.payload, str):
                    try:
                        doc = json.loads(item.payload)
                        if isinstance(doc, dict) and isinstance(doc.get("simulation"), Mapping):
                            doc["simulation"] = PrivacyBoundaryEnforcer.strip_private_role_state(
                                doc["simulation"], scope_kind=ScopeKind.GROUP,
                            )
                            item = ContextContribution(
                                item.contribution_id, item.owner, item.purpose, item.state,
                                encode(doc), item.source,
                            )
                    except (TypeError, ValueError):
                        pass
                sanitized.append(item)
            materials = tuple(sanitized)
        base_instruction = (
            owner.base_instruction(materials)
            if callable(getattr(owner, "base_instruction", None))
            else ConversationStateContext.base_instruction(materials)
        )
        guidance = {"cycle_guidance": prompt_overrides["reply_cycle"]} if ("reply_cycle" in prompt_overrides and not is_group_scope) else {}
        projection = (slim_private_role_state if context.scope.kind is ScopeKind.PRIVATE
                      else slim_group_role_state)
        return _material_section(
            "角色当前状态",
            base_instruction + owner.instruction(materials, **guidance),
            materials,
            transform=lambda p: projection(p, now=at),
        )

    def expression_preferences():
        if valid_prewarm is not None and valid_prewarm.expression_preferences_block is not None:
            return valid_prewarm.expression_preferences_block
        from companion_v2.conversation.reply_settings import GROUP
        from companion_v2.conversation.text_processing import EXPRESSION_PREFERENCE_FIELDS, text_policy
        snapshot = application.reply_settings.snapshot(context.actor, context, at)
        settings = {name: snapshot.values[GROUP + "." + name]
                    for name in EXPRESSION_PREFERENCE_FIELDS
                    if (GROUP + "." + name) in snapshot.values}
        scope_kind = getattr(getattr(context, "scope", None), "kind", None)
        scope_value = getattr(scope_kind, "value", "private") or "private"
        instruction = text_policy(settings).instruction_for_scope(scope_value)
        return "\n\n【表达偏好】\n" + instruction if instruction else ""

    optional("expression_preferences", expression_preferences, stable=True)

    def task_prompt():
        if valid_prewarm is not None and valid_prewarm.task_prompt_block is not None:
            return valid_prewarm.task_prompt_block
        from companion_v2.configuration.models import ConfigLayer, ConfigTarget
        profile = application.router.profiles.get("conversation.reply")
        if profile is None:
            return ""
        prompt = profile.default_prompt
        try:
            target = ConfigTarget(context.scope.installation_id, ConfigLayer.WINDOW,
                                  context.role_binding.role, context.scope)
            snapshot = require(application.router.configuration.read(
                context.actor, target=target, group_id=profile.group, observed_at=at))
            prompt = snapshot.fields[profile.group + ".prompt"].value
        except Exception as error:
            logger.warning("[CompanionV2] 核心回复附加提示读取降级 error_type=%s", type(error).__name__)
        return "\n\n【对话附加提示】\n" + prompt.strip() if isinstance(prompt, str) and prompt.strip() else ""

    group_instruction_emitted = False

    def _group_material_section(title, materials, *, extra_strip_keys=frozenset()):
        nonlocal group_instruction_emitted
        instruction = "" if group_instruction_emitted else GROUP_INSTRUCTION
        section = _material_section(title, instruction, materials, extra_strip_keys=extra_strip_keys)
        if section:
            group_instruction_emitted = True
        return section

    optional("task_prompt", task_prompt, stable=True)

    pin_cache = (
        _ensure_daily_pin_cache(application)
        if context.scope.kind in (ScopeKind.PRIVATE, ScopeKind.GROUP)
        else None
    )
    pin_scope = context.scope.kind.value
    pin_role_subject = str(
        getattr(getattr(getattr(context, "role_binding", None), "role", None), "subject_id", "")
        or getattr(getattr(context, "role_binding", None), "role", "")
        or ""
    )
    if context.scope.kind is ScopeKind.GROUP:
        group_route = tuple(getattr(context.scope, field, None) for field in (
            "installation_id", "platform", "account_id", "bot_id", "native_scope_id",
        ))
        pin_context_key = "group:" + digest((*group_route, pin_role_subject)) if all(group_route) else ""
    else:
        pin_context_key = str(getattr(context, "key", "") or "")
    pin_day = ""
    if pin_cache is not None:
        try:
            tz = ZoneInfo(conversation_timezone()[0])
            pin_day = at.astimezone(tz).date().isoformat()
        except Exception:
            pin_day = at.date().isoformat()

    def _pin_static_section(
        section_name,
        live_render_fn,
        *,
        delta_section_name=None,
        has_owner=True,
        emit_live_delta_when_changed=False,
    ):
        """Pin a Layer-2 section per (context.key, scope, local_day) with empty-sentinel lock.

        - When initially empty on the first turn of the day, pins an empty sentinel so a
          later mid-day write does NOT shift ``system_prompt``; instead, the newly arrived
          content is routed to Zone C (``delta_section_name``) with zero information loss.
        - When previously non-empty pinned and now empty/revoked, immediately evicts the
          stale Layer-2 entry so deleted/revoked data is never leaked.
        - When ``emit_live_delta_when_changed`` is True and mid-day content updates while
          Layer-2 stays pinned, routes the updated text to Zone C without busting KV-Cache.
        """
        deferred_delta: list[Any] = []

        def _load_stable():
            try:
                live = live_render_fn()
            except TaskError:
                if pin_cache is not None and pin_context_key:
                    invalidate_daily_pin_cache(
                        application, context_key=pin_context_key, section=section_name,
                    )
                raise
            live_text = live.render() if isinstance(live, _MaterialSection) else str(live or "")
            if not live_text:
                if pin_cache is not None and pin_context_key:
                    if pin_cache.has_non_empty_pin(
                        role_key=pin_context_key,
                        scope_kind=pin_scope,
                        local_day=pin_day,
                        section=section_name,
                    ):
                        invalidate_daily_pin_cache(
                            application, context_key=pin_context_key, section=section_name,
                        )
                    elif has_owner:
                        pin_cache.pin_empty_sentinel(
                            role_key=pin_context_key,
                            scope_kind=pin_scope,
                            local_day=pin_day,
                            section=section_name,
                        )
                return ""
            if pin_cache is None or not pin_context_key:
                return live
            if pin_cache.is_empty_pinned(
                role_key=pin_context_key,
                scope_kind=pin_scope,
                local_day=pin_day,
                section=section_name,
            ):
                if delta_section_name:
                    deferred_delta.append(live)
                return ""
            pinned = pin_cache.get_or_pin(
                role_key=pin_context_key,
                scope_kind=pin_scope,
                local_day=pin_day,
                section=section_name,
                loader=lambda: live_text,
                active_ids=live.pin_member_ids if isinstance(live, _MaterialSection) else None,
            )
            if emit_live_delta_when_changed and delta_section_name and live_text != pinned:
                deferred_delta.append(live)
            return pinned

        optional(section_name, _load_stable, stable=pin_cache is not None)
        if delta_section_name and deferred_delta:
            optional(delta_section_name, lambda: deferred_delta[0], stable=False)

    if context.scope.kind is ScopeKind.GROUP:
        optional("person_card", lambda: _group_material_section(
            "当前相识资料",
            (messages.acquaintance.card_contribution(context, at),),
            extra_strip_keys=_VOLATILE_PERSON_CARD_KEYS,
        ))
    else:
        from .core_reply_extra_slimmer import (
            VOLATILE_PINNED_CONTEXT_KEYS,
            normalize_pinned_timestamps,
            split_person_card_static_and_dynamic,
        )
        private_card = None
        card_error = None
        try:
            private_card = messages.acquaintance.card_contribution(context, at)
        except Exception as error:
            card_error = error
        if card_error is not None:
            if pin_cache is not None and pin_context_key:
                invalidate_daily_pin_cache(
                    application, context_key=pin_context_key, section="person_card_static",
                )
            def _raise_person_card(err=card_error):
                raise err
            optional("person_card", _raise_person_card)
        elif private_card is None:
            _pin_static_section(
                "person_card_static",
                lambda: "",
                delta_section_name="person_card_static_delta",
                has_owner=getattr(messages, "acquaintance", None) is not None,
            )
            optional("person_card", lambda: "")
        else:
            static_card, dynamic_card = split_person_card_static_and_dynamic(private_card)
            if dynamic_card is None and static_card is not None:
                _pin_static_section(
                    "person_card",
                    lambda card=static_card: _material_section(
                        "当前相识资料", system_text("memory", MEMORY_INSTRUCTION), (card,),
                        extra_strip_keys=VOLATILE_PINNED_CONTEXT_KEYS,
                        transform=normalize_pinned_timestamps,
                    ),
                    delta_section_name="person_card_static_delta",
                    has_owner=True,
                    emit_live_delta_when_changed=True,
                )
            else:
                if static_card is not None:
                    _pin_static_section(
                        "person_card_static",
                        lambda card=static_card: _material_section(
                            "当前相识静态档案", system_text("memory", MEMORY_INSTRUCTION), (card,),
                            extra_strip_keys=VOLATILE_PINNED_CONTEXT_KEYS,
                            transform=normalize_pinned_timestamps,
                        ),
                        delta_section_name="person_card_static_delta",
                        has_owner=True,
                        emit_live_delta_when_changed=True,
                    )
                if dynamic_card is not None:
                    optional("person_card", lambda card=dynamic_card: _material_section(
                        "当前相识资料", "", (card,)),
                        stable=False)
    cross_window_coverage = "none"
    if context.scope.kind is ScopeKind.GROUP and isinstance(private_group_context, PublicGroupContact):
        optional("private_group_context", private_group_context.instruction, include_in_background=False)
    elif context.scope.kind is ScopeKind.GROUP and isinstance(private_group_context, str) and private_group_context.strip():
        pgc_clean = private_group_context.strip()
        cross_window_coverage = "signal_only" if pgc_clean == _PRIVATE_GROUP_SUMMARY_STUB else "full_turns"
        optional("private_group_context", lambda: "\n\n【当前发言者的私聊上下文摘要】\n"
                 + PRIVATE_GROUP_CONTEXT_INSTRUCTION + "\n"
                 + pgc_clean)
    def account_link_context():
        from companion_v2.relationships.account_link_context import linked_context
        return linked_context(application, context, at=at,
                              before=_input_received_at(native_input, at))

    optional("account_links", account_link_context)
    def cross_window_context_section():
        nonlocal cross_window_coverage
        try:
            settings = perception_settings() if context.scope.kind is ScopeKind.PRIVATE else PERCEPTION_DEFAULTS
        except Exception:
            settings = PERCEPTION_DEFAULTS
        owner = getattr(messages, "cross_window_context", None)
        if owner is None:
            return ""
        material = owner.contribution(
            context, at, current_text=getattr(native_input, "text", ""),
            input_at=_input_received_at(native_input, at),
            **awareness_context_options(settings, non_default_only=True),
        )
        if material is None:
            return ""
        if cross_window_coverage != "full_turns":
            detected = _classify_cross_window_payload(context.scope.kind, getattr(material, "payload", "") or "")
            if detected == "snippet_no_reply" or (detected == "signal_only" and cross_window_coverage == "none"):
                cross_window_coverage = detected
        return _material_section("跨窗口在场", CROSS_WINDOW_INSTRUCTION, (material,))

    optional("cross_window", cross_window_context_section)
    optional("knowledge_reference", lambda: _material_section("角色知识资料", system_text("knowledge", KNOWLEDGE_INSTRUCTION),
        _knowledge_materials(messages, context, native_input, at,
                             official_hits=official_knowledge_hits,
                             include_official=include_official_knowledge)))
    optional("knowledge_member_clue", lambda: _material_section("本窗口成员资料", MEMBER_CLUE_INSTRUCTION,
        _knowledge_materials(messages, context, native_input, at, members=True)))

    def conversation_perception():
        from companion_v2.agenda.planning_config import configured_annual_calendars
        from companion_v2.conversation.date_context import (
            ALMANAC_INSTRUCTION, CALENDAR_INSTRUCTION, PERSONAL_DATE_INSTRUCTION,
            project_local_date, project_personal_dates,
        )

        settings = perception_settings()
        effective_tz, tz_policy = conversation_timezone()
        follow_user_active = (
            tz_policy is not None
            and tz_policy.effective_mode == "follow_user"
            and effective_tz == tz_policy.effective_role_timezone
        )
        perception_data, instructions = {}, []
        if settings["calendar_enabled"]:
            annual_calendars = None
            owner = getattr(messages, "role_state_context", None)
            if owner is not None:
                try:
                    values, _ = owner.service.settings(context)
                    annual_calendars = configured_annual_calendars(values["planning_annual_calendars"])
                except Exception as error:
                    logger.warning("[CompanionV2] 核心回复年度日历降级 error_type=%s", type(error).__name__)
            # Single project_local_date() call when calendar is enabled:
            # local_calendar_context already carries timezone, local_date,
            # weekday, local_time and period, eliminating the duplicate
            # current_local_time projection and disabled stub noise.
            payload = project_local_date(at, effective_tz, annual_calendars,
                holiday_enabled=settings["holiday_enabled"], holiday_country=settings["holiday_country"],
                lunar_enabled=settings["lunar_enabled"], almanac_enabled=settings["almanac_enabled"],
                automatic_solar_terms_enabled=settings["automatic_solar_terms_enabled"],
                solar_term_port=getattr(messages, "solar_term_port", None))
            compact_calendar = _compact_calendar_payload(payload)
            if follow_user_active and isinstance(compact_calendar, dict):
                compact_calendar["timezone_mode"] = "follow_user"
            perception_data["local_calendar_context"] = compact_calendar
            if settings["current_time_enabled"]:
                time_style = prompt_overrides.get("reply_time_style", CORE_REPLY_TIME_STYLE)
                instructions.append("\n".join(filter(None, (CURRENT_TIME_MEANING, time_style))))
            instructions.append(CALENDAR_INSTRUCTION)
            if settings["almanac_enabled"]:
                instructions.append(ALMANAC_INSTRUCTION)
        elif settings["current_time_enabled"]:
            payload = project_local_date(at, effective_tz,
                holiday_enabled=False, lunar_enabled=False, automatic_solar_terms_enabled=False,
                almanac_enabled=False)
            compact_time = _compact_calendar_payload(payload)
            if follow_user_active and isinstance(compact_time, dict):
                compact_time["timezone_mode"] = "follow_user"
            perception_data["current_local_time"] = compact_time
            time_style = prompt_overrides.get("reply_time_style", CORE_REPLY_TIME_STYLE)
            instructions.append("\n".join(filter(None, (CURRENT_TIME_MEANING, time_style))))
        # Cloud and mobile adapters each verify their own source permissions.
        if context.scope.kind is ScopeKind.PRIVATE and settings.get("health_enabled") is True:
            health = health_material
            if health is None:
                health = health_perception_snapshot(application, context, at)
            if health:
                perception_data["health_context"] = health
                instructions.append(HEALTH_INSTRUCTION)
        # The phone's foreground summary needs no separate switch: the phone only
        # reports activity after its own on-device consent and the Reality
        # activity switch, and this window must already be authorized for
        # reality.snapshot.read.  It stays private-only, like health material.
        if context.scope.kind is ScopeKind.PRIVATE:
            try:
                planner = getattr(application, "calendar_planning", None)
                outfit = planner.today_outfit(context, at) if planner is not None else None
                if outfit:
                    perception_data["today_outfit"] = outfit
                    instructions.append("today_outfit 是角色当地当天的穿搭计划，可在谈到穿搭或生成自拍时沿用。")
            except (TaskError, ValueError, OSError, AttributeError):
                logger.debug("[CompanionV2] 当日穿搭提示暂不可用")
            phone = phone_scene_snapshot(application, context, at)
            if phone:
                perception_data["phone_context"] = phone
                instructions.append(PHONE_CONTEXT_INSTRUCTION)
            location = location_scene_snapshot(application, context, at)
            if location:
                perception_data["location_context"] = location
                instructions.append(LOCATION_CONTEXT_INSTRUCTION)
            device = device_scene_snapshot(application, context, at)
            if device:
                perception_data["device_context"] = device
                instructions.append(DEVICE_CONTEXT_INSTRUCTION)
            if settings.get("screen_context_enabled") is True:
                screen = screen_scene_snapshot(application, context, at)
                if screen:
                    perception_data["screen_context"] = screen
                    instructions.append(SCREEN_CONTEXT_INSTRUCTION)
            desktop_presence = desktop_presence_snapshot(application, context, at)
            if desktop_presence:
                perception_data["desktop_presence"] = desktop_presence
                instructions.append(DESKTOP_PRESENCE_INSTRUCTION)
        # Personal birthdays are explicit profile data, so they remain available
        # even when generic calendar labels are disabled. User data is included
        # only for the identified private recipient; role data is safe to share
        # wherever the same role is active.
        role_birthday = ""
        user_birthday = ""
        role_owner = getattr(messages, "role_profile_context", None)
        if role_owner is not None:
            try:
                role_snapshot = role_owner.capture(context, at)
                role_fields = role_snapshot.get("fields", {}) if isinstance(role_snapshot, dict) else {}
                role_birthday = role_fields.get("birthday", "") if isinstance(role_fields, dict) else ""
            except Exception as error:
                logger.warning("[CompanionV2] 角色生日日期参考降级 error_type=%s", type(error).__name__)
        if context.scope.kind is ScopeKind.PRIVATE:
            relationship_owner = getattr(messages, "relationship_profile_context", None)
            if relationship_owner is not None:
                try:
                    relationship_snapshot = relationship_owner.capture(context, at)
                    relationship_fields = (relationship_snapshot.get("fields", {})
                                           if isinstance(relationship_snapshot, dict) else {})
                    user_birthday = (relationship_fields.get("user_birthday", "")
                                     if isinstance(relationship_fields, dict) else "")
                except Exception as error:
                    logger.warning("[CompanionV2] 私聊生日日期参考降级 error_type=%s", type(error).__name__)
        personal_dates = project_personal_dates(
            at, effective_tz, role_birthday=role_birthday,
            user_birthday=user_birthday)
        if context.scope.kind is ScopeKind.PRIVATE and runtime is not None:
            try:
                from companion_v2.relationships import anniversaries
                personal_dates["auto_anniversaries"] = list(anniversaries.upcoming(
                    runtime, context, at,
                    timezone_name=effective_tz, lookahead_days=3))
            except Exception as error:
                logger.warning("[CompanionV2] 互动纪念日日期参考降级 error_type=%s", type(error).__name__)
        if personal_dates["entries"] or personal_dates.get("auto_anniversaries"):
            perception_data["personal_date_context"] = personal_dates
            instructions.append(PERSONAL_DATE_INSTRUCTION)
        return {"context": encode(perception_data), "instructions": tuple(instructions),
                "guidance": settings["guidance"].strip(),
                "options": tuple(settings[name] for name in (
                    "platform_enabled", "model_route_enabled", "configured_modalities_enabled"))}

    perception = optional("perception", conversation_perception, include_in_background=False)

    # Keep midnight-changing daily calendar & personal dates OUT of the static
    # system_prompt prefix so 00:00 date rollover (e.g. today: ["冬至"] -> [])
    # never invalidates the downstream system prompt and conversation KV cache.
    # Full calendar context stays cleanly in the dynamic per-turn perception tail.

    message_alias_map: dict[str, str] = {}
    message_alias_meta: dict[str, dict] = {}
    group_lurking_context = ""
    if context.scope.kind is ScopeKind.PRIVATE:
        prior_user_at_cache: dict[str, Any] = {}

        def _get_prior_user_at():
            if "value" not in prior_user_at_cache:
                received_at = _input_received_at(native_input, at)
                cutoff = min(received_at, at)
                if (isinstance(received_at, datetime) and isinstance(at, datetime)
                        and received_at < at and received_at.microsecond == 0
                        and (at - received_at) < timedelta(seconds=1)):
                    cutoff = at
                prior_user_at_cache["value"] = _prior_user_input_at(runtime, context, native_input, cutoff)
            return prior_user_at_cache["value"]

        def sent_messages():
            owner = getattr(application, "background_history", None)
            if owner is None:
                return ""
            settings = perception_settings()
            received_at = _input_received_at(native_input, at)
            cutoff = min(received_at, at)
            if (isinstance(received_at, datetime) and isinstance(at, datetime)
                    and received_at < at and received_at.microsecond == 0
                    and (at - received_at) < timedelta(seconds=1)):
                cutoff = at
            snapshot = owner.capture(context, at, action="conversation.reply", delivered_through=cutoff,
                                     **sent_history_options(settings, cutoff))
            with validation_batch(runtime, at):
                items = owner.read(snapshot, context, at, action="conversation.reply", round_metadata=True)
            from .core_reply_extra_slimmer import slim_sent_messages_after_last_user

            prior_user_at = _get_prior_user_at()
            materials = []
            for item in items:
                visible = {key: value for key, value in item.items() if not key.startswith("_")}
                slimmed_list = slim_sent_messages_after_last_user([visible], last_user_at=prior_user_at)
                if not slimmed_list:
                    continue
                visible = slimmed_list[0]
                image_count = item.get("_history_image_count")
                if type(image_count) is int and image_count > 0:
                    visible["image_count"] = image_count
                if isinstance(item.get("_history_image_caption"), str) and item["_history_image_caption"]:
                    visible["image_caption"] = item["_history_image_caption"]
                if isinstance(item.get("_history_voice_speech"), str) and item["_history_voice_speech"]:
                    visible["voice_speech"] = item["_history_voice_speech"]
                if isinstance(item.get("_history_voice_mode"), str) and item["_history_voice_mode"]:
                    visible["voice_delivery_mode"] = item["_history_voice_mode"]
                round_key = item.get("_history_round")
                if isinstance(round_key, str) and round_key:
                    ref = sent_round_refs.setdefault(round_key, "sent_" + str(len(sent_round_refs) + 1))
                    visible["ref"] = ref
                    if isinstance(item.get("_history_part"), dict):
                        visible["part"] = item["_history_part"]
                        if item.get("_history_same_window"):
                            native_contact_parts.append((ref, visible["part"]["sequence"]))
                    sent_rounds.setdefault(round_key, []).append(visible)
                materials.append(ContextContribution("core-sent-" + digest(item), "delivery.history",
                    "confirmed_background_message", ContributionState.READY, encode(visible)))
            return _material_section(
                "本窗口已发送的主动消息与提醒",
                SENT_CONTINUATION_INSTRUCTION,
                materials,
                preserve_keys=frozenset({"owner"}),
            )

        optional("sent_messages", sent_messages)

        def inspirations():
            from companion_v2.proactive.inspirations import INSTRUCTION
            from .core_reply_extra_slimmer import slim_proactive_inspirations_material

            owner = getattr(messages, "proactive_inspirations", None)
            if owner is None:
                return ""
            try:
                settings = perception_settings()
            except Exception:
                settings = PERCEPTION_DEFAULTS
            material = owner.capture_contribution(
                context, at, **inspirations_context_options(settings, non_default_only=True))
            if material is None:
                return ""
            linked = _linked_inspiration_material(material, sent_rounds)
            relevant = _filter_relevant_inspirations(
                linked,
                prior_user_at=_get_prior_user_at(),
                input_text=getattr(native_input, "text", ""),
                laya_decision=laya_decision,
            )
            if relevant is None:
                return ""
            slimmed = slim_proactive_inspirations_material(relevant)
            return _material_section("本窗口主动灵感清单", INSTRUCTION, (slimmed,))

        optional("proactive_inspirations", inspirations)
        # Private relationship_profile is explicitly human-configured and stable
        # across turns; pin it in DailyPinnedHoistCache so mid-day updates route
        # through Zone C delta without busting the cached Layer-2 system prefix.
        rel_profile_owner = getattr(messages, "relationship_profile_context", None)
        if rel_profile_owner is not None:
            _pin_static_section(
                "relationship_profile",
                lambda owner=rel_profile_owner: owner.instruction(owner.capture(context, at), context),
                delta_section_name="relationship_profile_delta",
                has_owner=True,
                emit_live_delta_when_changed=True,
            )
        else:
            profile("relationship_profile", None, stable=True)
        mem_ctx = getattr(messages, "memory_context", None)
        mem_delegated = False
        if mem_ctx is not None and callable(getattr(mem_ctx, "delegated", None)):
            try:
                mem_delegated = bool(mem_ctx.delegated(context))
            except TypeError:
                mem_delegated = bool(mem_ctx.delegated())
        optional("memory", lambda: _material_section("当前私聊记忆", system_text("memory", MEMORY_INSTRUCTION),
            _memory_materials(mem_ctx, context, native_input, at,
                              conversation_timezone()[0])))
        # Avoid double memory injection when the external memory plugin already
        # owns foreground LLM hook injection (e.g. memory_companion / LivingMemory).
        if external_memory is not None and not (
            mem_delegated and getattr(external_memory, "skip_when_delegated", False)
        ):
            from .external_memory import external_memory_section
            optional("external_memory", lambda: external_memory_section(external_memory, application, context))
        if not mem_delegated:
            optional("legacy_memory", lambda: _material_section("迁入的历史资料",
                LEGACY_MEMORY_INSTRUCTION,
                _legacy_memory_materials(getattr(application, "memory", None), context, native_input, at,
                                         conversation_timezone()[0])))
        captured("relationship", "相处背景", system_text("relationship", RELATIONSHIP_INSTRUCTION),
                 getattr(messages, "relationship_context", None),
                 options=lambda: relationship_context_options(perception_settings(), non_default_only=True))

        life_materials = ()

        def private_life():
            nonlocal life_materials
            from companion_v2.conversation.biomimetic_life_recall import slim_foreground_life_payload
            owner = getattr(messages, "life_context", None)
            settings = perception_settings()
            life_materials = _capture_materials(owner, context, at, runtime=runtime, **life_context_options(settings))
            dream_mode = settings["life_dream_mode"]
            dream_proj = dream_fragment_projection(native_input.text) if dream_mode == "auto" else None

            def _transform_life(payload):
                if dream_proj is not None:
                    payload = dream_proj(payload)
                return slim_foreground_life_payload(payload, dream_mode=dream_mode)

            return _material_section(
                "角色生活", life_reference_instruction(prompt_overrides), life_materials,
                transform=_transform_life,
            )

        def private_biomimetic_life_recall():
            from companion_v2.conversation.biomimetic_life_recall import (
                BIOMIMETIC_RECALL_INSTRUCTION,
                BIOMIMETIC_RECALL_SECTION_TITLE,
                extract_recall_candidates,
                select_biomimetic_impressions,
            )
            ready = tuple(_ready(life_materials))
            if not ready:
                return ""
            candidates = extract_recall_candidates(ready, now=at)
            if not candidates:
                return ""
            embed_fn = getattr(getattr(application, "semantics", None), "embed_texts_sync", None)
            impressions = select_biomimetic_impressions(
                candidates,
                current_text=getattr(native_input, "text", ""),
                context_key=str(getattr(context, "key", "") or ""),
                embed_fn=embed_fn if callable(embed_fn) else None,
            )
            if not impressions:
                return ""
            return _MaterialSection(
                BIOMIMETIC_RECALL_SECTION_TITLE,
                BIOMIMETIC_RECALL_INSTRUCTION,
                tuple({"kind": "biomimetic_life_recall", "content": item.rendered_line} for item in impressions),
            )

        def private_public_reading():
            settings = perception_settings()
            ready = tuple(_ready(life_materials))
            activities = [item for item in ready if item.purpose == "role_life_activity"]
            if any('"kind":"reading"' in (item.payload or "") for item in activities):
                return ""
            slots = min(4, settings["life_activity_limit"] - len(activities))
            budget = min(settings["life_max_chars"] - sum(len(item.payload or "") for item in ready),
                         settings["life_activity_max_chars"] - sum(len(item.payload or "") for item in activities))
            owner = getattr(messages, "life_context", None)
            if slots <= 0 or budget <= 0 or not hasattr(owner, "public_reading_contributions"):
                return ""
            days = settings["life_activity_lookback_days"]
            recent = owner.public_reading_contributions(
                context, at, max_books=slots, **({"since": at - timedelta(days=days)} if days else {}))
            selected = []
            for item in recent:
                size = len(item.payload or "")
                if size <= budget:
                    selected.append(item)
                    budget -= size
            return _material_section("角色近期阅读书目", PUBLIC_READING_INSTRUCTION, selected)

        def _pinned_or_live(section_name, title, instruction, owner, options_fn):
            from .core_reply_extra_slimmer import (
                VOLATILE_PINNED_CONTEXT_KEYS,
                compact_growth_payload_for_pin,
                normalize_pinned_timestamps,
            )

            def _render_live():
                material = _capture_materials(owner, context, at, runtime=runtime, **options_fn())
                ready_material = _ready(material)
                if not ready_material:
                    return ""
                transform_fn = (
                    compact_growth_payload_for_pin
                    if section_name == "growth"
                    else normalize_pinned_timestamps
                )
                section = _material_section(
                    title, instruction, ready_material,
                    extra_strip_keys=VOLATILE_PINNED_CONTEXT_KEYS,
                    transform=transform_fn,
                )
                if section_name in ("self_review", "growth"):
                    # The owner already rechecks expiry, withdrawal and evidence on every turn.
                    # Keep identifiers out of the prompt and compare them before reusing a pin.
                    return replace(section, pin_member_ids=frozenset(item.contribution_id for item in ready_material))
                return section

            _pin_static_section(
                section_name,
                _render_live,
                delta_section_name=f"{section_name}_midday_delta",
                has_owner=owner is not None,
                emit_live_delta_when_changed=False,
            )

        optional("life", private_life)
        optional("biomimetic_life_recall", private_biomimetic_life_recall)
        optional("public_reading", private_public_reading)
        _pinned_or_live("growth", "角色成长", ROLE_GROWTH_INSTRUCTION,
                        getattr(messages, "role_growth_context", None),
                        lambda: growth_context_options(perception_settings(), non_default_only=True))
        _pinned_or_live("self_review", "角色自我提醒", SELF_REVIEW_INSTRUCTION,
                        getattr(messages, "role_self_review_context", None),
                        lambda: self_review_context_options(perception_settings(), non_default_only=True))
        captured("open_items", "当前未完成事项", OPEN_ITEMS_INSTRUCTION,
                 getattr(messages, "open_items_context", None),
                 options=lambda: open_items_context_options(perception_settings(), non_default_only=True))

        def reminder_dispatch_notices():
            agenda = getattr(application, "agenda", None)
            if agenda is None:
                return ""
            from companion_v2.agenda.recovery import REMINDER_NOTICE_INSTRUCTION, build_notice_prompt_items
            items = build_notice_prompt_items(agenda, context, now=at, consume=True)
            if not items:
                return ""
            materials = tuple(
                ContextContribution(
                    "reminder-notice:" + item["occurrence_id"],
                    "agenda.reminder",
                    "reminder_dispatch_notice",
                    ContributionState.READY,
                    encode(item),
                )
                for item in items
            )
            return _material_section("近期未按时送达的提醒提示", REMINDER_NOTICE_INSTRUCTION, materials)

        optional("reminder_dispatch_notices", reminder_dispatch_notices)

        optional("role_state", role_state)
    elif context.scope.kind is ScopeKind.GROUP:
        from .group_roster import cached_group_people, external_handles_group_people

        display_names, roster_members = cached_group_people(application, context)
        person_clues = None

        def _group_clues():
            nonlocal person_clues
            if person_clues is None:
                from companion_v2.memory.person.service import read_group_person_clues
                person_clues = read_group_person_clues(
                    runtime, str(context.scope.native_scope_id),
                    platform=context.scope.platform, account_id=context.scope.account_id,
                    bot_id=context.scope.bot_id, role_id=pin_role_subject, include_msg_count=True,
                )
            return person_clues

        if not external_handles_group_people(application):
            def _group_regulars():
                if runtime is None:
                    return ""

                def _load():
                    from .group_roster import render_group_regulars_anchor
                    return render_group_regulars_anchor(_group_clues())

                if pin_cache is not None and pin_context_key:
                    return pin_cache.get_or_pin(
                        role_key=pin_context_key,
                        scope_kind=pin_scope,
                        local_day=pin_day,
                        section="group_regulars",
                        loader=_load,
                        pin_empty=True,
                    )
                return _load()

            optional("group_regulars", _group_regulars, stable=True)

        def _group_display_names():
            for uid, clue in _group_clues().items():
                label = clue.get("group_card") or clue.get("platform_nickname")
                if label:
                    display_names.setdefault(uid, label)
            return display_names

        def group_participation():
            nonlocal group_lurking_context
            from companion_v2.conversation.native_participation import native_participation_turn
            from companion_v2.conversation.reply_settings import GROUP
            from .core_reply_extra_slimmer import slim_group_participation_payload
            owner = getattr(application.tools, "group_participation", None)
            if owner is None:
                return ""
            snapshot = application.reply_settings.snapshot(context.actor, context, at)
            settings = {key.removeprefix(GROUP + "."): value for key, value in snapshot.values.items()}
            tz_name = conversation_timezone()[0]
            recent_bot_fn = getattr(getattr(owner, "admission", None), "recent_bot_messages", None)
            recent_bot_messages = ()
            if callable(recent_bot_fn):
                try:
                    recent_bot_messages = recent_bot_fn(context, native_input.instruction, at=at)
                except Exception:
                    recent_bot_messages = ()
            turn = native_participation_turn(
                owner,
                context,
                native_input,
                settings,
                group_trigger=group_trigger,
                display_names=_group_display_names(),
                bot_messages=recent_bot_messages,
                timezone_name=tz_name,
                vision_cache=getattr(application, "vision_cache", None),
            )
            if isinstance(turn.get("lurking_context_text"), str) and turn["lurking_context_text"].strip():
                group_lurking_context = turn["lurking_context_text"]
            if isinstance(turn.get("message_alias_map"), Mapping):
                message_alias_map.update(turn["message_alias_map"])
            if isinstance(turn.get("message_alias_meta"), Mapping):
                message_alias_meta.update(turn["message_alias_meta"])
            compact = turn.get("compact_facts")
            if isinstance(compact, dict):
                return _MaterialSection("群聊参与参考", turn["instruction"],
                    ({"kind": "group_participation_facts", "content": slim_group_participation_payload(compact)},),
                    instruction_only_render=True)
            return "\n\n【群聊参与参考】\n" + turn["instruction"]

        optional("group_participation", group_participation)

        def group_speaker():
            nonlocal group_instruction_emitted
            messages.group_context.authorize(context, at)
            header = "\n\n【当前群聊发言者】\n"
            if not group_instruction_emitted:
                group_instruction_emitted = True
                header += GROUP_INSTRUCTION + "\n"
            return header + encode({
                "speaker_id": context.actor.principal.native_account_id,
                "group_id": context.scope.native_scope_id,
            })

        optional("group_speaker", group_speaker)

        def group_active_people():
            import re
            from .group_roster import render_active_group_people_cards

            bot_ids = {
                str(getattr(context.scope, "account_id", "") or "").strip(),
                str(getattr(context.scope, "bot_id", "") or "").strip(),
            }
            bot_ids.discard("")
            speaker_uid = str(context.actor.principal.native_account_id or "").strip()
            target_uids: list[str] = []
            roles_by_uid: dict[str, str] = {}
            if speaker_uid and speaker_uid not in bot_ids:
                target_uids.append(speaker_uid)
                roles_by_uid[speaker_uid] = "当前发言"
            for q in getattr(native_input, "quotes", ()) or ():
                qsid = str(getattr(q, "sender_id", "") or "").strip()
                if qsid and qsid not in bot_ids and qsid not in target_uids:
                    target_uids.append(qsid)
                    roles_by_uid[qsid] = "被引用"
            if isinstance(group_trigger, Mapping):
                for qsid in group_trigger.get("quoted_sender_ids") or ():
                    qsid_str = str(qsid or "").strip()
                    if qsid_str and qsid_str not in bot_ids and qsid_str not in target_uids:
                        target_uids.append(qsid_str)
                        roles_by_uid[qsid_str] = "被引用"
                for mid in group_trigger.get("mentioned_other_ids") or ():
                    mid_str = str(mid or "").strip()
                    if mid_str and mid_str not in bot_ids and mid_str not in target_uids:
                        target_uids.append(mid_str)
                        roles_by_uid[mid_str] = "被@"
            raw_text = str(getattr(native_input, "group_message_text", None) or getattr(native_input, "text", "") or "")
            for mid_str in re.findall(r"\[提及账号\s+(\d{4,20})\]", raw_text):
                if mid_str not in bot_ids and mid_str not in target_uids:
                    target_uids.append(mid_str)
                    roles_by_uid[mid_str] = "被@"
            # When external memory provider handles group people, skip duplicating the
            # primary speaker card if MC already owns it, while still surfacing up to 2
            # referenced/mentioned thread participants.
            skip_uids = set(bot_ids)
            if external_handles_group_people(application) and speaker_uid:
                skip_uids.add(speaker_uid)
            if not any(uid not in skip_uids for uid in target_uids):
                return ""
            rendered = render_active_group_people_cards(
                target_uids,
                clues=_group_clues(),
                roster_members=roster_members,
                display_names=_group_display_names(),
                roles_by_uid=roles_by_uid,
                skip_uids=skip_uids,
                max_people=3,
            )
            return ("\n\n" + rendered) if rendered else ""

        optional("group_active_people", group_active_people)

        pinned_group_network_edges: frozenset[tuple[str, str]] = frozenset()
        group_net_owner = getattr(messages, "group_network", None)
        if (
            runtime is not None
            and pin_cache is not None
            and pin_context_key
            and group_net_owner is not None
            and callable(getattr(group_net_owner, "read", None))
        ):
            def _group_network_static():
                nonlocal pinned_group_network_edges
                from .core_reply_extra_slimmer import render_group_network_daily_anchor

                text, pairs = pin_cache.get_or_pin_with_meta(
                    role_key=pin_context_key,
                    scope_kind=pin_scope,
                    local_day=pin_day,
                    section="group_network_static",
                    loader=lambda: render_group_network_daily_anchor(
                        group_net_owner.read(context),
                        group_id=str(context.scope.native_scope_id),
                        external_group_people_active=external_handles_group_people(application),
                    ),
                    pin_empty=True,
                )
                if isinstance(pairs, frozenset):
                    pinned_group_network_edges = pairs
                return text

            optional("group_network_static", _group_network_static, stable=True)

        def _load_group_network():
            from .core_reply_extra_slimmer import slim_group_network_material

            raw_contrib = messages.group_network.contribution(context, (native_input,), at=at)
            slim_contrib = slim_group_network_material(
                raw_contrib,
                pinned_edge_pairs=pinned_group_network_edges,
                speaker_card_present="person_card" in sections,
            )
            return _group_material_section("群成员与近期互动", (slim_contrib,))

        optional("group_network", _load_group_network)

        def group_memory():
            mem_ctx = getattr(messages, "memory_context", None)
            group_delegated = getattr(mem_ctx, "group_delegated", None)
            if callable(group_delegated) and group_delegated(context):
                return ""
            owner = messages.group_memory.context
            key = "core-reply-" + digest([context.key, native_input.event_id])
            snapshot = owner.capture(context, key)
            with validation_batch(runtime, key):
                return _group_material_section("群公共记忆",
                                               owner.contributions(snapshot, context, key))

        optional("group_memory", group_memory)

        def group_slang_matches():
            semantics = getattr(getattr(application, "tools", None), "semantic", None)
            slang_owner = getattr(semantics, "slang", None)
            match_fn = getattr(slang_owner, "match_context", None)
            if not callable(match_fn):
                return ""
            candidate_texts = []
            current_text = (
                getattr(native_input, "group_message_text", None)
                or getattr(native_input, "text", None)
                or ""
            )
            if isinstance(current_text, str) and current_text.strip():
                candidate_texts.append(("current_input", current_text))
            if isinstance(group_trigger, Mapping):
                for key in ("peer_texts", "recent_texts"):
                    raw_recent = group_trigger.get(key)
                    if isinstance(raw_recent, (list, tuple)):
                        for entry in raw_recent[-4:]:
                            if isinstance(entry, str) and entry.strip():
                                candidate_texts.append(("recent_group_member", entry))
            if not candidate_texts:
                return ""
            matched = match_fn(context, candidate_texts, limit=5)
            if not matched:
                return ""
            items = tuple(
                {
                    "kind": "group_slang_match",
                    "content": {
                        "term": entry["term"],
                        "meaning": entry["meaning"],
                        **({"usage": entry["usage"]} if entry.get("usage") else {}),
                    },
                }
                for entry in matched[:5]
                if isinstance(entry, Mapping) and entry.get("term") and entry.get("meaning")
            )
            if not items:
                return ""
            return _MaterialSection(
                "本群黑话自动命中参考",
                "本群常见梗与熟词参考：听懂即可，只在顺口时自然化用，不必生硬解释或每轮硬套。",
                items,
            )

        optional("group_slang_matches", group_slang_matches)

        def group_public_reading():
            owner = getattr(messages, "life_context", None)
            if owner is None or not hasattr(owner, "public_reading_contributions"):
                return ""
            return _material_section(
                "角色近期阅读书目",
                PUBLIC_READING_INSTRUCTION,
                owner.public_reading_contributions(context, at),
            )

        optional("public_reading", group_public_reading)
        optional("role_state", role_state)

    def expression_style():
        from companion_v2.conversation.style_context import (
            select_semantic_style_contributions,
            style_index_owner_key,
        )
        from companion_v2.expression.configuration import read_settings
        from .core_reply_decision import extract_style_laya_decision

        owner = getattr(messages, "expression_style_context", None)
        if owner is None:
            return ""
        policy = read_settings(application.runtime, context)
        snapshot = owner.capture(context, at, policy=policy)
        style_decision = extract_style_laya_decision(laya_decision)
        policy_limit = getattr(policy, "rules_per_turn", None)
        snap_limit = snapshot.get("rules_per_turn") if isinstance(snapshot, Mapping) else None
        limits = [value for value in (snap_limit, policy_limit) if type(value) is int and value >= 1]
        rule_limit = min(limits) if limits else None

        # Semantic vector recall path (0 extra API calls via shared query embedding cache).
        semantic_owner = getattr(getattr(application, "tools", None), "semantic", None)
        active_index = style_vector_index or getattr(semantic_owner, "style_index", None)
        owner_key = (
            style_index_owner_key(owner, context)
            if active_index is not None and hasattr(owner, "catalog")
            else ""
        )
        semantic_recall_active = _is_semantic_style_recall_active(
            semantic_owner, active_index, owner_key,
        )
        if active_index is not None and owner_key and active_index.has_index(owner_key):
            query_vec = style_query_vector
            if query_vec is None and semantic_owner is not None and callable(
                getattr(semantic_owner, "peek_style_query_vector", None)
            ):
                query_text = str(getattr(native_input, "text", "") or "").strip()
                query_vec = semantic_owner.peek_style_query_vector(
                    context, query_text, owner_key=owner_key
                )
            if query_vec is not None:
                with validation_batch(runtime, at):
                    pool = owner.contributions(snapshot, context, at, policy=policy, candidate_pool=True)
                    usage_map = owner.usage_map_for(context)
                decay_hours = getattr(policy, "rotation_decay_hours", None)
                mmr_on = getattr(policy, "mmr_diversity_enabled", True)
                resolved_style_laya_ids = (
                    style_laya_selected_ids
                    if style_laya_selected_ids is not None
                    else extract_style_laya_selected_ids(laya_decision)
                )
                from companion_v2.decision.turn_intent_bundle import derive_expression_intent

                expr_intent = derive_expression_intent(
                    laya_decision,
                    reply_intent=(style_decision or {}).get("reply_intent") if isinstance(style_decision, Mapping) else None,
                    reply_style=(style_decision or {}).get("reply_style") if isinstance(style_decision, Mapping) else None,
                    scope_kind="group" if is_group_scope else "private",
                )
                intent_vec = None
                if (
                    expr_intent is not None
                    and semantic_owner is not None
                    and callable(getattr(semantic_owner, "peek_style_query_vector", None))
                ):
                    intent_query = expr_intent.to_query_text()
                    if intent_query:
                        intent_vec = semantic_owner.peek_style_query_vector(
                            context, intent_query, owner_key=owner_key
                        )
                narrowed, selected_ids = select_semantic_style_contributions(
                    pool,
                    owner_key=owner_key,
                    vector_index=active_index,
                    query_vector=query_vec,
                    usage_map=usage_map,
                    at=at,
                    decay_hours=decay_hours,
                    max_rules=rule_limit or 2,
                    style_decision=style_decision,
                    laya_selected_ids=resolved_style_laya_ids,
                    mmr_enabled=bool(mmr_on),
                    expression_intent=expr_intent,
                    intent_query_vector=intent_vec,
                )
                if selected_ids:
                    expression_signal_ids.extend(selected_ids)
                return _material_section("表达习惯参考", EXPRESSION_STYLE_INSTRUCTION, narrowed)
            if semantic_recall_active:
                # Strict Fail-Empty when semantic recall is enabled/bound but query vector is unavailable.
                return ""
        elif semantic_recall_active:
            # Strict Fail-Empty while semantic style index is warming up or awaiting build:
            # never fall back to dumping irrelevant blind-rotation rules onto the turn.
            return ""

        if style_decision is not None:
            with validation_batch(runtime, at):
                pool = owner.contributions(snapshot, context, at, policy=policy, candidate_pool=True)
            narrowed, selected_ids = _narrow_expression_style_contributions(
                pool, style_decision, max_rules=rule_limit,
            )
            if selected_ids:
                expression_signal_ids.extend(selected_ids)
            return _material_section("表达习惯参考", EXPRESSION_STYLE_INSTRUCTION, narrowed)
        # Fallback when semantic vector index and Laya reply_intent/reply_style are unavailable:
        # pin the rotation's first ``rules_per_turn`` rules and record exactly those IDs.
        with validation_batch(runtime, at):
            return _material_section("表达习惯参考", EXPRESSION_STYLE_INSTRUCTION,
                owner.contributions(snapshot, context, at, policy=policy,
                                    on_injection=expression_signal_ids.extend))

    optional("expression_style", expression_style)

    def group_topic_card_section():
        if not is_group_scope or group_topic_card is None:
            return ""
        from companion_v2.conversation.history_compaction import (
            MAX_GROUP_TOPIC_CARD_CHARS,
            RollingContextSummary,
            RollingGroupTopicCard,
            render_compact_topic_card,
        )
        if isinstance(group_topic_card, (RollingGroupTopicCard, RollingContextSummary)):
            rendered = render_compact_topic_card(group_topic_card, max_chars=MAX_GROUP_TOPIC_CARD_CHARS)
        elif isinstance(group_topic_card, str):
            rendered = group_topic_card.strip()[:MAX_GROUP_TOPIC_CARD_CHARS]
        else:
            return ""
        if not rendered:
            return ""
        return (
            '\n\n<group_topic_card note="本群近期刚滑出窗口的话题脉络（仅作接话背景，不复述清单，已翻篇的旧话不强行翻回）">\n'
            + rendered
            + "\n</group_topic_card>"
        )

    optional("group_topic_card", group_topic_card_section)

    def focus_stream_section():
        from companion_v2.conversation.awareness_context import FOCUS_STREAM_INSTRUCTION
        owner = getattr(messages, "cross_window_context", None)
        if owner is None or not callable(getattr(owner, "focus_stream_contribution", None)):
            return ""
        material = owner.focus_stream_contribution(context, at, entries=focus_stream_entries)
        return _material_section("近期意识流", FOCUS_STREAM_INSTRUCTION, (material,)) if material else ""

    optional("focus_stream", focus_stream_section)

    # 用户在【】里写下的动作按真实发生的互动交给模型；本轮消息里没有时这一小节为空。
    def user_action_section():
        actions = extract_user_actions(getattr(native_input, "text", None))
        if not actions:
            return ""
        return _MaterialSection("用户的互动动作", USER_ACTION_INSTRUCTION,
                                tuple({"kind": "user_action", "content": action} for action in actions))
    optional("action_interactions", user_action_section)
    # 关键词材料：用户这轮问到余额这类需要现查的信息时，由调用方在异步阶段取好再传进来。
    # 这里只负责渲染，不发起请求——上下文构建是同步的，取数放在外面才不会阻塞事件循环。
    options = perception.get("options") if isinstance(perception, dict) else None
    if (type(options) is not tuple or len(options) != 3
            or any(type(value) is not bool for value in options)):
        options = None
    if keyword_materials:
        from companion_v2.conversation.keyword_materials import render as render_keyword_materials
        rendered_entries = []
        for entry in keyword_materials:
            if not isinstance(entry, Mapping):
                continue
            is_model_summary = entry.get("owner") == "model.route"
            if is_model_summary and (not options or not options[1]):
                continue
            text = render_keyword_materials((entry,))
            rendered_entries.append(text)
            if is_model_summary:
                context_blocks.append({"title": "当前模型", "text": text})
            else:
                context_blocks.append({"text": text})
        keyword_block = "\n\n".join(rendered_entries)
        if keyword_block:
            blocks.append(keyword_block)
            section_snapshots.append({
                "section": "keyword_materials",
                "title": "关键词实时材料",
                "stable": False,
                "chars": len(keyword_block),
                "item_count": len(rendered_entries),
            })
            sections.append("keyword_materials")
            measured.append({"owner": "private_companion.v2", "purpose": "keyword_materials",
                             "state": "ready", "elapsed_ms": 0, "chars": len(keyword_block)})
    complete_blocks = [*stable_blocks, *blocks]
    instruction = system_text("background", BACKGROUND_INSTRUCTION) + "\n" + "\n".join(complete_blocks) if complete_blocks else ""
    stable_instruction = "\n\n".join(stable_blocks)
    context_instruction = "\n".join(blocks)
    static_contract_features = None
    if valid_prewarm is not None and isinstance(valid_prewarm.static_contract_features, dict):
        static_contract_features = dict(valid_prewarm.static_contract_features)
    else:
        try:
            static_contract_features = _window_static_contract_features(
                application, context, perception_settings(), at)
        except Exception:
            static_contract_features = None
    is_group_scope = getattr(getattr(context, "scope", None), "kind", None) is ScopeKind.GROUP
    if "reply_life" in prompt_overrides and not is_group_scope:
        static_contract_features = {**(static_contract_features or {}), "custom_life_reference_style": True}
    if "reply_time_style" in prompt_overrides:
        static_contract_features = {**(static_contract_features or {}), "custom_time_style": True}
    return CoreReplyPrompt(
        instruction=instruction,
        sections=tuple(sections),
        expression_signal_ids=tuple(expression_signal_ids),
        materials=tuple(measured),
        build_ms=round(max(0, time.monotonic() - started) * 1000),
        perception_options=options,
        perception_context=perception.get("context", "") if isinstance(perception, dict) else "",
        perception_instructions=perception.get("instructions", ()) if isinstance(perception, dict) else (),
        perception_guidance=perception.get("guidance", "") if isinstance(perception, dict) else "",
        stable_instruction=stable_instruction,
        context_instruction=context_instruction,
        context_blocks=tuple(context_blocks),
        perception_style=prompt_overrides.get("reply_style"),
        perception_policy=prompt_overrides.get("reply_policy"),
        native_contact_parts=tuple(native_contact_parts),
        static_contract_features=static_contract_features,
        section_snapshots=tuple(section_snapshots),
        daily_pin_date=pin_day,
        static_material_rules={key: prompt_overrides[key] for key in EDITABLE_STATIC_MATERIAL_RULES
                               if key in prompt_overrides},
        message_alias_map=dict(message_alias_map) if is_group_scope and message_alias_map else None,
        message_alias_meta=dict(message_alias_meta) if is_group_scope and message_alias_meta else None,
        group_lurking_context=group_lurking_context if is_group_scope else "",
        cross_window_coverage=cross_window_coverage,
    )


def _is_semantic_style_recall_active(semantic_owner, active_index, owner_key: str) -> bool:
    """Return True when semantic style vector recall is active or warming up for ``owner_key``."""
    if not owner_key or active_index is None:
        return False
    if semantic_owner is not None:
        from companion_v2.expression.semantic_service import _has_active_style_embedding_binding

        return _has_active_style_embedding_binding(semantic_owner)
    is_warming = getattr(active_index, "is_warming", None)
    return bool(callable(is_warming) and is_warming(owner_key))


async def prepare_live_style_recall(application, context, native_input, *, timeout_seconds: float = 3.0):
    """Lazily build the role's style vector index and resolve the turn query vector (fail-open).

    Reuses ``shared_query_embedding_cache`` so turns whose query text was already
    embedded by memory/reaction retrieval make zero extra embedding API calls.
    """
    semantic = getattr(getattr(application, "tools", None), "semantic", None)
    style_ctx = getattr(getattr(application, "messages", None), "expression_style_context", None)
    if semantic is None or style_ctx is None:
        return None
    prepare_fn = getattr(semantic, "prepare_style_recall", None)
    store = getattr(semantic, "store", None)
    if not callable(prepare_fn) or store is None:
        return None
    try:
        cfg = store.settings()
        if not isinstance(cfg, Mapping) or not cfg.get("enabled"):
            return None
        adopted_rules = await asyncio.to_thread(style_ctx.adopted_rule_descriptors, context)
        if not adopted_rules:
            return None
        from companion_v2.conversation.style_context import style_index_owner_key

        owner_key = style_index_owner_key(style_ctx, context)
        query_text = str(getattr(native_input, "text", "") or "").strip()
        raw_timeout = cfg.get("timeout_seconds", timeout_seconds)
        budget = min(
            float(timeout_seconds),
            float(raw_timeout) if isinstance(raw_timeout, (int, float)) and raw_timeout > 0 else float(timeout_seconds),
        )
        return await asyncio.wait_for(
            prepare_fn(context, adopted_rules, owner_key=owner_key, query_text=query_text),
            timeout=max(0.2, budget),
        )
    except asyncio.CancelledError:
        raise
    except Exception as error:
        logger.debug("[CompanionV2] 表达习惯向量索引准备降级 error_type=%s", type(error).__name__)
        return None


async def build_core_reply_prompt_async(
    application,
    context,
    native_input,
    *,
    at,
    keyword_materials=(),
    health_material=None,
    external_memory=None,
    private_group_context="",
    group_trigger=None,
    official_knowledge_hits=None,
    include_official_knowledge=None,
    laya_decision=None,
    prefetch_readers: Mapping[str, Any] | None = None,
    prewarm=None,
    style_query_vector=None,
    style_vector_index=None,
    style_laya_selected_ids=None,
    group_topic_card=None,
    focus_stream_entries=None,
):
    """Async entry point offloading read-only SQLite prefetch and prompt build off the event loop.

    When optional ``prefetch_readers`` callables are supplied (or when warming
    independent WAL read queries), they execute concurrently via
    ``asyncio.gather`` + ``asyncio.to_thread`` before composing the prompt so
    event-loop latency stays minimal.
    """
    if isinstance(prefetch_readers, Mapping) and prefetch_readers:
        await asyncio.gather(
            *(asyncio.to_thread(fn) for fn in prefetch_readers.values() if callable(fn)),
            return_exceptions=True,
        )
    return await asyncio.to_thread(
        build_core_reply_prompt,
        application,
        context,
        native_input,
        at=at,
        keyword_materials=keyword_materials,
        health_material=health_material,
        external_memory=external_memory,
        private_group_context=private_group_context,
        group_trigger=group_trigger,
        official_knowledge_hits=official_knowledge_hits,
        include_official_knowledge=include_official_knowledge,
        laya_decision=laya_decision,
        prewarm=prewarm,
        style_query_vector=style_query_vector,
        style_vector_index=style_vector_index,
        style_laya_selected_ids=style_laya_selected_ids,
        group_topic_card=group_topic_card,
        focus_stream_entries=focus_stream_entries,
    )
