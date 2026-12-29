"""Single source of truth for Laya / System-One decision head vocabularies and probability validation.

Pure domain module (zero host / AstrBot imports). Centralizes every head's
canonical choices, default values, cross-vocabulary adapters, and float32-safe
probability distribution validation so prompt builders, bundle parsers, and
HTTP adapters never drift apart.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass
import math
import numbers
from typing import Any

from .client import LayaClientError
from .contract import REPLY_INTENTS, REPLY_STYLES


PROBABILITY_TOLERANCE = 1e-3
PROBABILITY_EDGE_TOLERANCE = 1e-9


@dataclass(frozen=True)
class HeadSpec:
    name: str
    choices: tuple[str, ...]
    default: str
    description: str = ""

    @property
    def choice_set(self) -> frozenset[str]:
        return frozenset(self.choices)


# ---- TurnIntentBundle heads ------------------------------------------------

TURN_POSTURE_CHOICES = ("casual", "playful", "serious", "distressed", "hostile")
MEDIA_REQUEST_CHOICES = (
    "none",
    "text_only",
    "voice",
    "voice_sing",
    "image_gen",
    "image_edit",
    "sticker",
    "qq_bubble_react",
)
TURN_TONE_CHOICES = ("warm", "neutral", "playful", "stressed", "upset", "distant")
MEMORY_RECALL_NEED_CHOICES = ("none", "light", "deep")
TEMPORAL_RECALL_SCOPE_CHOICES = (
    "none",
    "recent_moments",
    "today_morning",
    "today_noon",
    "today_afternoon",
    "today_evening",
    "today_all",
    "yesterday",
    "recent_days",
    "specific_past",
)
STICKER_PREF_SIGNAL_CHOICES = ("none", "opt_out", "opt_in", "explicit_request")
VOICE_LANG_CHOICES = ("auto", "zh", "ja", "en")
WAKE_URGENCY_CHOICES = ("normal", "urgent", "quiet_respect")
PRIVATE_CLOSING_INTENT_CHOICES = ("continue", "closing", "playful_goodnight")
GROUP_MOOD_CHOICES = ("calm", "playful_tease", "heated", "help_request")
HOST_TOOL_HINT_CHOICES = (
    "none",
    "recall_query",
    "camera_peek",
    "alarm_control",
    "relay_confirm",
    "relay_reject",
    "map_look",
)
# Conditional semantic heads (each option strictly <= 48 tokens;
# strictly non-overlapping with `temporal_recall_scope`).
MEMORY_QUERY_FOCUS_CHOICES = (
    "none",
    "self_profile",
    "bot_current_state",
    "open_loop_followup",
    "past_episode_why",
    "memory_correction",
)
AFFECT_INTERACTION_CUE_CHOICES = (
    "neutral",
    "warm_affection",
    "playful_banter",
    "apology",
    "comfort",
    "avoidant_cool",
    "hurt_directed",
)
ACTIVE_EXTENSION_GAME_CHOICES = (
    "none",
    "switch_game",
    "rematch",
    "undo_move",
    "give_up",
    "hint",
    "guess_answer",
)
ACTIVE_EXTENSION_DSH_CHOICES = (
    "none",
    "continue",
    "stop",
    "detail_more",
    "detail_less",
)
ACTIVE_EXTENSION_CONTROL_CHOICES = (
    "none",
    "switch_game",
    "rematch",
    "undo_move",
    "give_up",
    "hint",
    "guess_answer",
    "continue",
    "stop",
    "detail_more",
    "detail_less",
)

# ---- Standalone single-head decision vocabularies --------------------------

INTERVENTION_CHOICES = frozenset({"none", "state", "calendar", "both"})
TURN_COMPLETENESS_CHOICES = frozenset({"complete", "unfinished", "uncertain"})
PASSIVE_POSTURE_CHOICES = frozenset({
    "casual_banter",
    "emotional_comfort",
    "practical_task",
    "brief_ack",
})
STICKER_APPROPRIATE_CHOICES = frozenset({"appropriate", "inappropriate"})
EXPRESSION_INTENT_CHOICES = (
    "neutral",
    "tease_banter",
    "dry_snark",
    "warm_comfort",
    "curious_ask",
    "brief_ack",
    "earnest_explain",
    "playful_dodge",
)
GROUP_REPLY_NOW_CHOICES = frozenset({"reply_now", "stay_silent"})
VISUAL_SCENE_WORTHY_CHOICES = frozenset({"worthy", "skip"})
MULTIMODAL_GATE_CHOICES = {
    "sticker_appropriate": STICKER_APPROPRIATE_CHOICES,
    "visual_scene_worthy": VISUAL_SCENE_WORTHY_CHOICES,
}
STATE_DELTA_CHOICES = frozenset({"yes", "no"})
POKE_ACTION_CHOICES = frozenset({"ignore", "poke_back_only", "reply_only", "reply_and_poke_back"})
POKE_BACK_INTENSITY_CHOICES = ("normal", "playful_burst", "super_burst")
POKE_CONTEXT_GATE_CHOICES = frozenset({"join", "skip"})
QZONE_GATE_CHOICES = {
    "post_worthy": frozenset({"post", "skip"}),
    "draft_quality": frozenset({"natural_moment", "ai_diary_essay"}),
    "comment_triage": frozenset({"reply", "like_only", "skip"}),
}
HARASSMENT_TRIAGE_CHOICES = frozenset({"safe", "playful", "boundary_push", "harassment"})
IMAGE_REVIEW_RUBRIC_CHOICES = frozenset({"pass", "reject_artifact", "reject_mismatch", "reject_nsfw"})
PROACTIVE_JUDGE_PRESCREEN_CHOICES = frozenset({"send", "drop", "needs_rewrite"})
QQ_REACTION_CHOICES = frozenset({"thinking", "ok", "thumbs_up", "celebrate", "surprised", "smile", "skip"})
PRIVATE_CLOSING_CHOICES = frozenset({"continue_chat", "natural_close", "soft_ack_close"})
FOLLOWUP_RELATION_CHOICES = frozenset({"supplement", "new_topic", "closing_ack"})
GROUP_REPEAT_WORTHY_CHOICES = frozenset({"join_meme", "interrupt_playful", "skip_serious"})
GROUP_REPEAT_BURST_KIND_CHOICES = frozenset({"playful_meme", "celebration_blessing", "serious_or_notice"})
GROUP_REPEAT_MEDIA_CHOICE_CHOICES = frozenset({"text", "image"})


# ---- Canonical HeadSpec registry -------------------------------------------

HEAD_SPECS: dict[str, HeadSpec] = {
    "turn_posture": HeadSpec("turn_posture", TURN_POSTURE_CHOICES, "casual", "Turn intent bundle posture"),
    "passive_turn_posture": HeadSpec(
        "passive_turn_posture",
        ("casual_banter", "emotional_comfort", "practical_task", "brief_ack"),
        "casual_banter",
        "Standalone passive reply posture",
    ),
    "media_request": HeadSpec("media_request", MEDIA_REQUEST_CHOICES, "none", "Explicit media modality intent"),
    "turn_tone": HeadSpec("turn_tone", TURN_TONE_CHOICES, "neutral", "Speaker emotional tone"),
    "expression_intent": HeadSpec("expression_intent", EXPRESSION_INTENT_CHOICES, "neutral", "Structured style expression intent"),
    "memory_recall_need": HeadSpec("memory_recall_need", MEMORY_RECALL_NEED_CHOICES, "light", "Memory recall depth"),
    "temporal_recall_scope": HeadSpec(
        "temporal_recall_scope",
        TEMPORAL_RECALL_SCOPE_CHOICES,
        "none",
        "Temporal recall window scope",
    ),
    "sticker_pref_signal": HeadSpec("sticker_pref_signal", STICKER_PREF_SIGNAL_CHOICES, "none", "Sticker preference signal"),
    "voice_lang": HeadSpec("voice_lang", VOICE_LANG_CHOICES, "auto", "Voice reply language hint"),
    "wake_urgency": HeadSpec("wake_urgency", WAKE_URGENCY_CHOICES, "normal", "Rest/sleep wake urgency"),
    "private_closing_intent": HeadSpec(
        "private_closing_intent", PRIVATE_CLOSING_INTENT_CHOICES, "continue", "Turn bundle closing intent",
    ),
    "standalone_private_closing": HeadSpec(
        "standalone_private_closing",
        ("continue_chat", "natural_close", "soft_ack_close"),
        "continue_chat",
        "Standalone private closing intent",
    ),
    "group_mood": HeadSpec("group_mood", GROUP_MOOD_CHOICES, "calm", "Current group atmosphere"),
    "host_tool_hint": HeadSpec("host_tool_hint", HOST_TOOL_HINT_CHOICES, "none", "Host tool pre-hint"),
    "memory_query_focus": HeadSpec(
        "memory_query_focus",
        MEMORY_QUERY_FOCUS_CHOICES,
        "none",
        "Memory retrieval focus intent",
    ),
    "affect_interaction_cue": HeadSpec(
        "affect_interaction_cue",
        AFFECT_INTERACTION_CUE_CHOICES,
        "neutral",
        "Companion-directed interaction affect cue",
    ),
    "active_extension_control": HeadSpec(
        "active_extension_control",
        ACTIVE_EXTENSION_CONTROL_CHOICES,
        "none",
        "Active game/DSH extension control intent",
    ),
    "reply_intent": HeadSpec("reply_intent", tuple(sorted(REPLY_INTENTS)), "chat", "Reply intent"),
    "reply_style": HeadSpec("reply_style", tuple(sorted(REPLY_STYLES)), "normal", "Reply style"),
    "intervention_need": HeadSpec("intervention_need", ("none", "state", "calendar", "both"), "none", "Background review trigger"),
    "turn_completeness": HeadSpec("turn_completeness", ("complete", "unfinished", "uncertain"), "complete", "Turn completeness"),
    "sticker_appropriate": HeadSpec("sticker_appropriate", ("appropriate", "inappropriate"), "inappropriate", "Sticker gate"),
    "visual_scene_worthy": HeadSpec("visual_scene_worthy", ("worthy", "skip"), "skip", "Proactive visual scene gate"),
    "state_delta_present": HeadSpec("state_delta_present", ("yes", "no"), "no", "Role state delta check"),
    "poke_action": HeadSpec("poke_action", ("ignore", "poke_back_only", "reply_only", "reply_and_poke_back"), "ignore", "Poke reaction"),
    "poke_back_intensity": HeadSpec(
        "poke_back_intensity",
        POKE_BACK_INTENSITY_CHOICES,
        "normal",
        "Poke-back combo intensity tier",
    ),
    "poke_context_join": HeadSpec("poke_context_join", ("join", "skip"), "skip", "Poke stream B context gate"),
    "harassment_triage": HeadSpec("harassment_triage", ("safe", "playful", "boundary_push", "harassment"), "safe", "Harassment boundary triage"),
    "image_review_rubric": HeadSpec("image_review_rubric", ("pass", "reject_artifact", "reject_mismatch", "reject_nsfw"), "pass", "Image review"),
    "proactive_judge_prescreen": HeadSpec("proactive_judge_prescreen", ("send", "drop", "needs_rewrite"), "send", "Proactive prescreen"),
    "qq_reaction_emoji": HeadSpec("qq_reaction_emoji", ("thinking", "ok", "thumbs_up", "celebrate", "surprised", "smile", "skip"), "thinking", "Pre-reply QQ emoji"),
    "followup_relation": HeadSpec("followup_relation", ("supplement", "new_topic", "closing_ack"), "supplement", "In-flight followup relation"),
    "group_repeat_worthy": HeadSpec("group_repeat_worthy", ("join_meme", "interrupt_playful", "skip_serious"), "join_meme", "Group repeat meme worthiness"),
    "group_repeat_burst_kind": HeadSpec(
        "group_repeat_burst_kind",
        ("playful_meme", "celebration_blessing", "serious_or_notice"),
        "playful_meme",
        "Group repeat burst social kind (zero-lexicon celebration/serious etiquette guard)",
    ),
    "group_repeat_media_choice": HeadSpec(
        "group_repeat_media_choice",
        ("text", "image"),
        "text",
        "Group repeat mixed strategy text vs image selection",
    ),
}

_CLOSING_STANDALONE_TO_BUNDLE = {
    "continue_chat": "continue",
    "natural_close": "closing",
    "soft_ack_close": "closing",
    "continue": "continue",
    "closing": "closing",
    "playful_goodnight": "playful_goodnight",
}

_CLOSING_BUNDLE_TO_STANDALONE = {
    "continue": "continue_chat",
    "closing": "natural_close",
    "playful_goodnight": "soft_ack_close",
    "continue_chat": "continue_chat",
    "natural_close": "natural_close",
    "soft_ack_close": "soft_ack_close",
}

_POSTURE_PASSIVE_TO_BUNDLE = {
    "casual_banter": "casual",
    "emotional_comfort": "distressed",
    "practical_task": "serious",
    "brief_ack": "casual",
    "casual": "casual",
    "playful": "playful",
    "serious": "serious",
    "distressed": "distressed",
    "hostile": "hostile",
}


def normalize_private_closing_choice(choice: str, *, target: str = "bundle") -> str:
    """Map seamlessly between standalone private_closing_intent and bundle vocabularies."""
    cleaned = str(choice or "").strip()
    if target == "standalone":
        return _CLOSING_BUNDLE_TO_STANDALONE.get(cleaned, "continue_chat")
    return _CLOSING_STANDALONE_TO_BUNDLE.get(cleaned, "continue")


def normalize_turn_posture_choice(choice: str) -> str:
    """Map standalone passive_turn_posture choices onto the canonical bundle turn_posture enum."""
    return _POSTURE_PASSIVE_TO_BUNDLE.get(str(choice or "").strip(), "casual")


# ---- Unified float32-safe probability validator ----------------------------

def is_finite_unit_float(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        return None
    num = float(value)
    if not math.isfinite(num):
        return None
    if not -PROBABILITY_EDGE_TOLERANCE <= num <= 1.0 + PROBABILITY_EDGE_TOLERANCE:
        return None
    return min(1.0, max(0.0, num))


def validate_probability_distribution(
    raw_probs: Any,
    *,
    head: str = "",
    allowed_choices: Collection[str] | None = None,
    choice: str | None = None,
    require_nonempty: bool = False,
    require_exact_keys: bool = False,
    check_choice_is_argmax: bool = False,
    tol: float = PROBABILITY_TOLERANCE,
    rel_tol: float | None = None,
    abs_tol: float | None = None,
    error_code: str = "laya_response_invalid",
) -> dict[str, float]:
    """Single float32-safe probability validator shared by Laya and System-One adapters."""
    effective_rel = tol if rel_tol is None else float(rel_tol)
    effective_abs = tol if abs_tol is None else float(abs_tol)
    label = head or "answer"
    if raw_probs is None:
        if require_nonempty:
            raise LayaClientError(error_code, f"Laya 概率分布为空：{label}")
        return {}
    if not isinstance(raw_probs, Mapping):
        raise LayaClientError(error_code, f"Laya 概率分布格式无效：{label}")
    probs: dict[str, float] = {}
    for key, val in raw_probs.items():
        num = is_finite_unit_float(val)
        if num is None:
            raise LayaClientError(
                error_code,
                f"Laya 概率值超出 [0, 1] 或非有限数：{label}.{key}",
            )
        probs[str(key)] = num
    if require_nonempty and not probs:
        raise LayaClientError(error_code, f"Laya 概率分布为空：{label}")
    if require_exact_keys and allowed_choices is not None:
        if set(probs) != set(allowed_choices):
            raise LayaClientError(error_code, f"Laya 概率键集合与选项不匹配：{label}")
    if probs:
        total = sum(probs.values())
        if not math.isclose(total, 1.0, rel_tol=effective_rel, abs_tol=effective_abs):
            raise LayaClientError(
                error_code,
                f"Laya 概率之和偏离 1.0（{total:.6f}）：{label}",
            )
        if check_choice_is_argmax and choice is not None:
            if choice not in probs:
                raise LayaClientError(error_code, f"Laya 选中项不在概率分布内：{label}={choice}")
            max_prob = max(probs.values())
            if not math.isclose(probs[choice], max_prob, rel_tol=effective_rel, abs_tol=effective_abs):
                raise LayaClientError(
                    error_code,
                    f"Laya 选中项概率非最大值：{label}={choice}",
                )
    return probs


__all__ = [
    "ACTIVE_EXTENSION_CONTROL_CHOICES",
    "ACTIVE_EXTENSION_DSH_CHOICES",
    "ACTIVE_EXTENSION_GAME_CHOICES",
    "AFFECT_INTERACTION_CUE_CHOICES",
    "FOLLOWUP_RELATION_CHOICES",
    "GROUP_MOOD_CHOICES",
    "GROUP_REPEAT_BURST_KIND_CHOICES",
    "GROUP_REPEAT_MEDIA_CHOICE_CHOICES",
    "GROUP_REPEAT_WORTHY_CHOICES",
    "HARASSMENT_TRIAGE_CHOICES",
    "HEAD_SPECS",
    "HOST_TOOL_HINT_CHOICES",
    "HeadSpec",
    "IMAGE_REVIEW_RUBRIC_CHOICES",
    "INTERVENTION_CHOICES",
    "MEDIA_REQUEST_CHOICES",
    "MEMORY_QUERY_FOCUS_CHOICES",
    "MEMORY_RECALL_NEED_CHOICES",
    "MULTIMODAL_GATE_CHOICES",
    "PASSIVE_POSTURE_CHOICES",
    "POKE_ACTION_CHOICES",
    "POKE_CONTEXT_GATE_CHOICES",
    "PRIVATE_CLOSING_CHOICES",
    "PRIVATE_CLOSING_INTENT_CHOICES",
    "PROACTIVE_JUDGE_PRESCREEN_CHOICES",
    "PROBABILITY_TOLERANCE",
    "QQ_REACTION_CHOICES",
    "QZONE_GATE_CHOICES",
    "STATE_DELTA_CHOICES",
    "STICKER_APPROPRIATE_CHOICES",
    "STICKER_PREF_SIGNAL_CHOICES",
    "TURN_COMPLETENESS_CHOICES",
    "TURN_POSTURE_CHOICES",
    "TURN_TONE_CHOICES",
    "VISUAL_SCENE_WORTHY_CHOICES",
    "VOICE_LANG_CHOICES",
    "WAKE_URGENCY_CHOICES",
    "is_finite_unit_float",
    "normalize_private_closing_choice",
    "normalize_turn_posture_choice",
    "validate_probability_distribution",
]
