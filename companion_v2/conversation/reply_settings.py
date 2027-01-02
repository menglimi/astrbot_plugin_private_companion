"""Reply preferences captured when inputs seal, independent of the host profile."""

from dataclasses import asdict, replace
import json
import math

from companion_v2.configuration.models import ConfigLayer, ConfigTarget, ConfigurationError, EffectiveValue
from companion_v2.configuration.role_settings import RoleSharedSettingsOwner
from companion_v2.configuration.registry import FieldDefinition, ValueKind
from companion_v2.execution.models import require
from companion_v2.foundation.refs import ScopeKind, ScopeRef

from .group_debounce_settings import (
    DEFAULTS as GROUP_DEBOUNCE_DEFAULTS,
    LIMITS as GROUP_DEBOUNCE_LIMITS,
    PRESET_CONFIGS as GROUP_DEBOUNCE_PRESET_CONFIGS,
    GroupDebounceSettings,
    infer_preset as infer_group_debounce_preset,
)
from .segmentation import SegmentationPolicy
from .segmentation import PART_GAP_MODES
from .multimodal_gate import MEDIA_GATE_FIELDS, MULTIMODAL_GATE_DEFAULTS, MULTIMODAL_GATE_ENGINES
from .group_high_intensity import DEFAULT_GROUP_AIR_GUARD_MODE, GROUP_AIR_GUARD_MODES
from .outbound_plan import DEFAULT_REPLY_QUOTE_POLICY, REPLY_QUOTE_POLICIES, component_order
from .passive_cadence import DEFAULTS as PASSIVE_CADENCE_DEFAULTS
from .passive_cadence import PassiveCadenceSettings
from .private_closing import DEFAULTS as PRIVATE_CLOSING_DEFAULTS
from .private_closing import LIMITS as PRIVATE_CLOSING_LIMITS
from .private_closing import Settings as PrivateClosingSettings
from .private_debounce import DEFAULTS as PRIVATE_DEBOUNCE_DEFAULTS
from .private_debounce import IMAGE_MODES as PRIVATE_DEBOUNCE_IMAGE_MODES
from .private_debounce import LIMITS as PRIVATE_DEBOUNCE_LIMITS
from .private_debounce import PRESET_CONFIGS as PRIVATE_DEBOUNCE_PRESET_CONFIGS
from .private_debounce import PRESET_MODES as PRIVATE_DEBOUNCE_PRESET_MODES
from .private_debounce import Policy as PrivateDebounceSettings
from .private_debounce import SEMANTIC_MODES as PRIVATE_DEBOUNCE_SEMANTIC_MODES
from .private_debounce import _UNSET as _PRIVATE_DEBOUNCE_UNSET
from .private_debounce import infer_preset as infer_private_debounce_preset
from .private_reply_decision import DEFAULTS as PRIVATE_REPLY_DECISION_DEFAULTS
from .private_reply_decision import LIMITS as PRIVATE_REPLY_DECISION_LIMITS
from .private_reply_decision import Settings as PrivateReplyDecisionSettings
from .text_processing import FALLBACK_COPY_FIELDS, OPTIONAL_TEXT_FIELDS, TEXT_DEFAULTS, text_policy
from .voice_prosody import LANGUAGES, PITCH_MAX, PITCH_MIN, TEMPO_MAX, TEMPO_MIN
from .voice_reply import VoiceReplyPolicy
from .media.understanding import (
    DEFAULTS as UNDERSTANDING_DEFAULTS,
    LIMITS as UNDERSTANDING_LIMITS,
    format_groups_for_legacy,
    settings as understanding_settings,
)


GROUP = "conversation.presentation"
OWNER = "conversation.presentation"
CONFIGURATION_LAYERS = (ConfigLayer.ROLE, ConfigLayer.WINDOW)
ROLE_PROMPT_FIELDS = frozenset(("style_prompt", "humanized_expression_prompt"))
RULES_FIELD = GROUP + ".rules_enabled"
IMAGE_POSITIONS = frozenset(("after_text", "before_text"))
VOICE_FIELDS = tuple(key for key in asdict(VoiceReplyPolicy())
                     if key not in ("private_probability", "group_probability",
                                    "private_cooldown_seconds", "group_cooldown_seconds"))
PROSODY_LIMITS = {
    **{f"voice_prosody_{lang}_pitch": (PITCH_MIN, PITCH_MAX) for lang in LANGUAGES},
    **{f"voice_prosody_{lang}_tempo": (TEMPO_MIN, TEMPO_MAX) for lang in LANGUAGES},
}
GROUP_AIR_DEFAULTS = {"group_air_guard_enabled": True, "group_air_guard_window_seconds": 60,
                      "group_air_guard_max_bot_replies": 3, "group_air_guard_cooldown_seconds": 150,
                      "group_air_guard_polite_loop_limit": 2, "group_high_intensity_enabled": False,
                      "group_air_guard_mode": DEFAULT_GROUP_AIR_GUARD_MODE}
GROUP_AIR_OPTIONAL_FIELDS = frozenset(("group_air_guard_mode",))
GROUP_AIR_LIMITS = {"group_air_guard_window_seconds": (30, 1800),
                    "group_air_guard_max_bot_replies": (1, 20),
                    "group_air_guard_cooldown_seconds": (0, 1800),
                    "group_air_guard_polite_loop_limit": (1, 10)}
GROUP_CONTINUATION_DEFAULTS = {"group_conversation_followup_enabled": True,
                               "group_conversation_followup_seconds": 120,
                               "group_conversation_followup_max_turns": 3}
GROUP_CONTINUATION_LIMITS = {"group_conversation_followup_seconds": (15, 1800),
                             "group_conversation_followup_max_turns": (1, 12)}
GROUP_WAKEUP_LEGACY_FIELDS = frozenset(("group_wakeup_enabled", "group_wakeup_direct_words",
                                        "group_wakeup_context_words", "group_wakeup_interest_keywords",
                                        "group_wakeup_question_enabled"))
GROUP_WAKEUP_DEFAULTS = {"group_wakeup_enabled": True, "group_wakeup_direct_words": "[]",
                         "group_wakeup_context_words": "[]",
                         "group_wakeup_interest_keywords": "[]", "group_wakeup_question_enabled": False,
                         "group_wakeup_semantic_review_enabled": False,
                         "group_wakeup_bot_name": "", "group_wakeup_primary_member_ids": "[]",
                         "group_wakeup_owner_direct_words": "[]",
                         "group_wakeup_interest_probability": 0.18, "group_wakeup_question_threshold": 65,
                         "group_wakeup_cold_group_enabled": False, "group_wakeup_cold_group_threshold": 65,
                         "group_wakeup_cold_group_idle_minutes": 25, "group_wakeup_cooldown_seconds": 90,
                         "group_wakeup_fatigue_limit": 5, "group_wakeup_fatigue_decay_minutes": 90,
                         "group_wakeup_bot_name_enabled": True,
                         "group_wakeup_generated_keyword_limit": 24,
                         "group_wakeup_topic_interest_max_boost": 45,
                         "group_wakeup_debounce_pending_penalty": 65,
                         "group_wakeup_image_enabled": False,
                         "group_wakeup_image_weight": 0.2,
                         "group_wakeup_image_default_guidance_enabled": True,
                         "group_wakeup_short_text_wait_ms": 15000, "group_wakeup_log_limit": 80}
GROUP_WAKEUP_ADDED_FIELDS = frozenset(("group_wakeup_bot_name_enabled",
    "group_wakeup_generated_keyword_limit", "group_wakeup_topic_interest_max_boost",
    "group_wakeup_debounce_pending_penalty"))
GROUP_WAKEUP_TIMING_FIELDS = frozenset(("group_wakeup_short_text_wait_ms", "group_wakeup_log_limit"))
GROUP_WAKEUP_REVIEW_FIELD = "group_wakeup_semantic_review_enabled"
GROUP_WAKEUP_PROMPT_FIELDS = frozenset(GROUP_WAKEUP_DEFAULTS) - GROUP_WAKEUP_TIMING_FIELDS - {GROUP_WAKEUP_REVIEW_FIELD}
GROUP_WAKEUP_PREVIOUS_FIELDS = GROUP_WAKEUP_PROMPT_FIELDS - GROUP_WAKEUP_ADDED_FIELDS
GROUP_WAKEUP_WORD_FIELDS = ("group_wakeup_direct_words", "group_wakeup_context_words",
                            "group_wakeup_interest_keywords", "group_wakeup_owner_direct_words")
GROUP_WAKEUP_GROUP_FIELDS = frozenset(("group_wakeup_primary_member_ids", "group_wakeup_owner_direct_words"))
GROUP_WAKEUP_LIMITS = {"group_wakeup_question_threshold": (0, 100),
                       "group_wakeup_cold_group_threshold": (0, 100),
                       "group_wakeup_cold_group_idle_minutes": (3, 720),
                       "group_wakeup_cooldown_seconds": (0, 3600),
                       "group_wakeup_fatigue_limit": (1, 20),
                       "group_wakeup_fatigue_decay_minutes": (5, 720),
                       "group_wakeup_generated_keyword_limit": (4, 80),
                       "group_wakeup_topic_interest_max_boost": (0, 150),
                       "group_wakeup_debounce_pending_penalty": (0, 100),
                       "group_wakeup_short_text_wait_ms": (0, 30000), "group_wakeup_log_limit": (10, 300)}

# One window-level tool manifest, resolved once per admitted turn.  Keeping the
# list static is what preserves the provider's cached tool prefix: the plugin
# never adds or removes a tool because one message happens to carry an image,
# mention or follow-up.
GROUP_TOOL_PROFILES = frozenset(("lean", "standard", "full"))
GROUP_TOOL_DEFAULTS = {"group_tool_profile": "full"}
GROUP_AUTO_QUOTE_POLICIES = frozenset(("auto", "smart_pushed", "probabilistic", "always", "never"))
GROUP_RHYTHM_DEFAULTS = {
    "group_talk_value": 0.0,
    "group_natural_view_without_laya_enabled": False,
    "group_auto_quote_policy": "smart_pushed",
    "group_zone_c_temporal_elision_enabled": False,
    "group_laya_peer_framing_enabled": True,
    "group_eavesdrop_non_recipient_framing_enabled": True,
    "group_voluntary_silence_enabled": False,
    "group_post_gen_freshness_gate_enabled": True,
}
INFLIGHT_BURST_DEFAULTS = {
    "inflight_same_sender_burst_merge_enabled": True,
    "inflight_same_sender_burst_window_seconds": 10,
}
INFLIGHT_BURST_LIMITS = {
    "inflight_same_sender_burst_window_seconds": (0, 60),
}
RICH_SEND_DEFAULTS = {
    "rich_send_orchestrator_enabled": False,
}

# Role-level (with optional window override) private-chat tool manifest.
# ``on_demand`` uses the full authorised catalogue with lean declarations
# plus a search proxy. ``lean`` keeps only core companion tools
# (agenda, calendar, memory, interaction); ``custom`` filters by the selected
# functional groups; ``none`` disables Companion tools in private chat while
# preserving tools configured on the host persona card.  Because the resolved
# set depends only on configuration, ``tools_hash`` stays invariant across turns.
PRIVATE_TOOL_PROFILES = frozenset(("full", "on_demand", "lean", "custom", "none"))
PRIVATE_TOOL_GROUP_ORDER = (
    "agenda",
    "calendar",
    "memory",
    "records",
    "interaction",
    "media",
    "diagnostics",
    "relay",
    "extensions",
)
PRIVATE_TOOL_GROUPS = frozenset(PRIVATE_TOOL_GROUP_ORDER)
LEAN_PRIVATE_TOOL_GROUPS = frozenset(("agenda", "calendar", "memory", "interaction"))
PRIVATE_TOOL_DEFAULTS = {
    "private_tool_profile": "full",
    "private_tool_groups": "、".join(PRIVATE_TOOL_GROUP_ORDER),
    "web_search_max_per_turn": 2,
}
PRIVATE_TOOL_LIMITS = {
    "web_search_max_per_turn": (1, 8),
}

# These switches are deliberately part of the sealed reply snapshot.  The
# prompt and the outbound policy must agree about the group audience that was
# authorized when the turn started; reading live persona settings here would
# make a reply change meaning halfway through generation.
GROUP_SAFETY_DEFAULTS = {"enable_group_injection_guard": True,
                         "enable_group_privacy_guard": True,
                         "enable_group_reality_promise_guard": True}
GROUP_SHARING_DEFAULTS = {"group_relationship_mode": "default", "group_private_recall_enabled": False}

# Master switches for the decision page's silence policy. Detail windows remain
# in their own sections; this is the one place that says whether that source may
# cancel a reply at all.
SILENCE_DEFAULTS = {"recall_silence_enabled": True}
PROMPT_DIET_DEFAULTS = {"prompt_minimal_persona_mode": False}
THINKING_MONOLOGUE_DEFAULTS = {"first_person_thinking_monologue_enabled": True}

# What one reply may carry beyond its text and originals. The component order
# replaces the old four-value position switches only when it is non-empty, so an
# installation that never edits it keeps its current placement; the quote
# switches are off by default for the same reason V1's master switch was off.
OUTBOUND_DEFAULTS = {"component_order": "[]", "reply_quote_enabled": False,
                     "reply_quote_group_enabled": True, "reply_quote_first_part_only": True,
                     "reply_quote_skip_chars": 0, "reply_quote_policy": DEFAULT_REPLY_QUOTE_POLICY,
                     "reply_mention_speaker_enabled": False,
                     "private_burst_probabilistic_quote_enabled": False,
                     "same_target_antirepeat_enabled": True}
OUTBOUND_LIMITS = {"reply_quote_skip_chars": (0, 120)}
OUTBOUND_BOOLEAN_FIELDS = ("reply_quote_enabled", "reply_quote_group_enabled",
                           "reply_quote_first_part_only", "reply_mention_speaker_enabled",
                           "private_burst_probabilistic_quote_enabled",
                           "same_target_antirepeat_enabled")
FORWARD_DEFAULTS = {"forward_message_adaptation_enabled": True}
SPACING_DEFAULTS = {"part_gap_mode": "log", "part_gap_min_ms": 1500,
                    "part_gap_max_ms": 3500, "part_gap_log_base": 2.1}
SPACING_FIELDS = frozenset(SPACING_DEFAULTS)
SEGMENTATION_SHARED_FIELDS = frozenset(asdict(SegmentationPolicy())) | SPACING_FIELDS | frozenset(("part_gap_ms",))
TEXT_CLEANUP_SHARED_FIELDS = frozenset(
    key for key in TEXT_DEFAULTS if key.startswith(("content_cleanup_", "content_replacement")))
CONTEXT_IMAGE_DEFAULTS = {"enable_context_image_captioning": False,
                          "context_image_caption_max_items": 2}
IMAGE_NARRATION_DEFAULTS = {"enable_private_image_self_recognition": False,
    "enable_private_image_vision_cache": True, "private_image_vision_cache_max_items": 300,
    "private_image_vision_custom_prompt": "", "private_image_vision_max_chars": 1200,
    "private_image_vision_wait_seconds": 8,
    "private_image_provider_failure_cooldown_seconds": 60,
    "private_image_self_recognition_hint": ""}
DIAGNOSTIC_DEFAULTS = {"reply_diagnostic_limit": 80}
T2I_SEGMENTATION_MODES = frozenset(("per_segment", "whole_reply", "off"))
T2I_DEFAULTS = {"t2i_segmentation_mode": "per_segment"}
PRIVATE_INTERRUPT_MODES = frozenset(("text_only", "off", "all"))
PRIVATE_INTERRUPT_DEFAULTS = {"private_interrupt_mode": "text_only"}
ROLE_SHARED_FIELDS = (frozenset(asdict(SegmentationPolicy())) | SPACING_FIELDS
    | frozenset(("streaming", "part_gap_ms", "image_position", "rules_enabled"))
    | frozenset(("voice_enabled", *("voice_" + key for key in VOICE_FIELDS)))
    | frozenset(GROUP_AIR_DEFAULTS)
    | frozenset(GROUP_SHARING_DEFAULTS)
    | frozenset(GROUP_CONTINUATION_DEFAULTS) | frozenset(GROUP_DEBOUNCE_DEFAULTS)
    | frozenset(PRIVATE_CLOSING_DEFAULTS)
    | frozenset(PRIVATE_DEBOUNCE_DEFAULTS) | frozenset(PRIVATE_REPLY_DECISION_DEFAULTS)
    | (frozenset(GROUP_WAKEUP_DEFAULTS) - GROUP_WAKEUP_GROUP_FIELDS)
    | frozenset(GROUP_SAFETY_DEFAULTS) | frozenset(SILENCE_DEFAULTS) | frozenset(PROMPT_DIET_DEFAULTS) | frozenset(THINKING_MONOLOGUE_DEFAULTS) | frozenset(OUTBOUND_DEFAULTS) | frozenset(TEXT_DEFAULTS)
    | frozenset(FORWARD_DEFAULTS) | frozenset(CONTEXT_IMAGE_DEFAULTS)
    | frozenset(IMAGE_NARRATION_DEFAULTS) | frozenset(UNDERSTANDING_DEFAULTS)
    | frozenset(DIAGNOSTIC_DEFAULTS) | frozenset(T2I_DEFAULTS)
    | frozenset(PRIVATE_INTERRUPT_DEFAULTS) | frozenset(MULTIMODAL_GATE_DEFAULTS)
    | frozenset(GROUP_TOOL_DEFAULTS) | frozenset(GROUP_RHYTHM_DEFAULTS)
    | frozenset(PRIVATE_TOOL_DEFAULTS) | frozenset(PASSIVE_CADENCE_DEFAULTS) | ROLE_PROMPT_FIELDS)


def private_tool_groups_set(raw):
    """Parse and validate a configured set of private-chat tool functional groups."""
    if isinstance(raw, (list, tuple, set, frozenset)):
        tokens = list(raw)
    elif isinstance(raw, str):
        text = raw.strip()
        if not text:
            return frozenset()
        if text.startswith("["):
            try:
                parsed = json.loads(text)
            except (ValueError, TypeError) as error:
                raise ConfigurationError("reply_configuration_invalid",
                                         "invalid private tool groups list") from error
            if type(parsed) is not list:
                raise ConfigurationError("reply_configuration_invalid",
                                         "private tool groups JSON must be a list")
            tokens = parsed
        else:
            normalized = text
            for separator in ("、", ",", "，", ";", "；", "\n", "\r", "\t"):
                normalized = normalized.replace(separator, " ")
            tokens = [part.strip() for part in normalized.split() if part.strip()]
    else:
        raise ConfigurationError("reply_configuration_invalid", "private tool groups must be text")
    result = []
    seen = set()
    for token in tokens:
        if type(token) is not str:
            raise ConfigurationError("reply_configuration_invalid", "private tool group must be a string")
        name = token.strip()
        if name not in PRIVATE_TOOL_GROUPS or name in seen:
            raise ConfigurationError("reply_configuration_invalid", "invalid or duplicate private tool group")
        seen.add(name)
        result.append(name)
    return frozenset(result)


def private_tool_settings(values):
    """Validate and return normalized private-chat tool profile settings."""
    profile = values.get("private_tool_profile", PRIVATE_TOOL_DEFAULTS["private_tool_profile"])
    if type(profile) is not str or profile not in PRIVATE_TOOL_PROFILES:
        raise ConfigurationError("reply_configuration_invalid", "invalid private tool profile")
    raw_groups = values.get("private_tool_groups", PRIVATE_TOOL_DEFAULTS["private_tool_groups"])
    groups = private_tool_groups_set(raw_groups)
    raw_searches = values.get("web_search_max_per_turn", PRIVATE_TOOL_DEFAULTS["web_search_max_per_turn"])
    low, high = PRIVATE_TOOL_LIMITS["web_search_max_per_turn"]
    if type(raw_searches) is not int or not low <= raw_searches <= high:
        raise ConfigurationError("reply_configuration_invalid", "invalid web search per-turn limit")
    return {
        "private_tool_profile": profile,
        "private_tool_groups": groups,
        "web_search_max_per_turn": raw_searches,
    }


def outbound_settings(values):
    settings = {key: values.get(key, default) for key, default in OUTBOUND_DEFAULTS.items()}
    if any(type(settings[key]) is not bool for key in OUTBOUND_BOOLEAN_FIELDS):
        raise ConfigurationError("reply_configuration_invalid", "outbound switches must be boolean")
    for key, (minimum, maximum) in OUTBOUND_LIMITS.items():
        if type(settings[key]) is not int or not minimum <= settings[key] <= maximum:
            raise ConfigurationError("reply_configuration_invalid", "invalid outbound quote setting")
    if type(settings["reply_quote_policy"]) is not str or settings["reply_quote_policy"] not in REPLY_QUOTE_POLICIES:
        raise ConfigurationError("reply_configuration_invalid", "invalid reply quote policy")
    try:
        component_order(settings)
    except ValueError as error:
        raise ConfigurationError("reply_configuration_invalid", str(error)) from error
    return settings


def group_rhythm_settings(values):
    """Validate and normalize group natural-view rhythm and auto-quote settings."""
    from .group_view_rhythm import GROUP_TALK_VALUE_PRESETS, resolve_talk_value

    settings = {key: values.get(key, default) for key, default in GROUP_RHYTHM_DEFAULTS.items()}
    raw_talk = settings["group_talk_value"]
    if isinstance(raw_talk, bool):
        raise ConfigurationError("reply_configuration_invalid", "invalid group talk value")
    if isinstance(raw_talk, str):
        key = raw_talk.strip().lower()
        if key not in GROUP_TALK_VALUE_PRESETS:
            try:
                numeric = float(key)
            except ValueError as error:
                raise ConfigurationError("reply_configuration_invalid", "invalid group talk value") from error
            if not math.isfinite(numeric) or not 0.0 <= numeric <= 1.0:
                raise ConfigurationError("reply_configuration_invalid", "invalid group talk value")
            settings["group_talk_value"] = numeric
        else:
            settings["group_talk_value"] = resolve_talk_value(key, default=0.0)
    elif isinstance(raw_talk, (int, float)):
        numeric = float(raw_talk)
        if not math.isfinite(numeric) or not 0.0 <= numeric <= 1.0:
            raise ConfigurationError("reply_configuration_invalid", "invalid group talk value")
        settings["group_talk_value"] = numeric
    else:
        raise ConfigurationError("reply_configuration_invalid", "invalid group talk value")
    for bool_key in (
        "group_natural_view_without_laya_enabled",
        "group_zone_c_temporal_elision_enabled",
        "group_laya_peer_framing_enabled",
        "group_eavesdrop_non_recipient_framing_enabled",
        "group_voluntary_silence_enabled",
        "group_post_gen_freshness_gate_enabled",
    ):
        if type(settings[bool_key]) is not bool:
            raise ConfigurationError("reply_configuration_invalid", f"invalid {bool_key} switch")
    quote_policy = settings["group_auto_quote_policy"]
    if type(quote_policy) is not str or quote_policy.strip().lower() not in GROUP_AUTO_QUOTE_POLICIES:
        raise ConfigurationError("reply_configuration_invalid", "invalid group auto quote policy")
    settings["group_auto_quote_policy"] = quote_policy.strip().lower()
    return settings


def inflight_burst_settings(values):
    """Validate 10s (0..60s wide) same-sender in-flight burst cancel & merge settings."""
    settings = {key: values.get(key, default) for key, default in INFLIGHT_BURST_DEFAULTS.items()}
    if type(settings["inflight_same_sender_burst_merge_enabled"]) is not bool:
        raise ConfigurationError("reply_configuration_invalid", "invalid inflight_same_sender_burst_merge_enabled")
    low, high = INFLIGHT_BURST_LIMITS["inflight_same_sender_burst_window_seconds"]
    win = settings["inflight_same_sender_burst_window_seconds"]
    if type(win) is not int or not low <= win <= high:
        raise ConfigurationError("reply_configuration_invalid", "invalid inflight_same_sender_burst_window_seconds")
    return settings


def rich_send_settings(values):
    """Validate optional default-OFF hot-prefix parallel rich-send orchestrator switch."""
    settings = {key: values.get(key, default) for key, default in RICH_SEND_DEFAULTS.items()}
    if type(settings["rich_send_orchestrator_enabled"]) is not bool:
        raise ConfigurationError("reply_configuration_invalid", "invalid rich_send_orchestrator_enabled")
    return settings


def group_safety_settings(values):
    settings = {key: values.get(key, default) for key, default in GROUP_SAFETY_DEFAULTS.items()}
    if any(type(value) is not bool for value in settings.values()):
        raise ConfigurationError("reply_configuration_invalid", "group safety switches must be boolean")
    return settings


def silence_settings(values):
    settings = {key: values.get(key, default) for key, default in SILENCE_DEFAULTS.items()}
    if any(type(value) is not bool for value in settings.values()):
        raise ConfigurationError("reply_configuration_invalid", "silence switches must be boolean")
    return settings


def prompt_diet_settings(values):
    settings = {key: values.get(key, default) for key, default in PROMPT_DIET_DEFAULTS.items()}
    if any(type(value) is not bool for value in settings.values()):
        raise ConfigurationError("reply_configuration_invalid", "prompt diet switches must be boolean")
    return settings


def thinking_monologue_settings(values):
    settings = {key: values.get(key, default) for key, default in THINKING_MONOLOGUE_DEFAULTS.items()}
    if any(type(value) is not bool for value in settings.values()):
        raise ConfigurationError("reply_configuration_invalid", "thinking monologue switches must be boolean")
    return settings


def passive_cadence_settings(values):
    """Validate and return normalized passive chat anti-monotony settings."""
    return PassiveCadenceSettings.from_values(values)


def group_air_settings(values):
    settings = {key: values.get(key, default) for key, default in GROUP_AIR_DEFAULTS.items()}
    if (type(settings["group_air_guard_enabled"]) is not bool
            or type(settings["group_high_intensity_enabled"]) is not bool):
        raise ConfigurationError("reply_configuration_invalid", "group air guard enabled must be boolean")
    if type(settings["group_air_guard_mode"]) is not str or settings["group_air_guard_mode"] not in GROUP_AIR_GUARD_MODES:
        raise ConfigurationError("reply_configuration_invalid", "invalid group air guard mode")
    for key, (minimum, maximum) in GROUP_AIR_LIMITS.items():
        if type(settings[key]) is not int or not minimum <= settings[key] <= maximum:
            raise ConfigurationError("reply_configuration_invalid", "invalid group air guard setting")
    return settings


def group_continuation_settings(values):
    settings = {key: values.get(key, default) for key, default in GROUP_CONTINUATION_DEFAULTS.items()}
    if type(settings["group_conversation_followup_enabled"]) is not bool:
        raise ConfigurationError("reply_configuration_invalid", "group conversation follow-up enabled must be boolean")
    for key, (minimum, maximum) in GROUP_CONTINUATION_LIMITS.items():
        if type(settings[key]) is not int or not minimum <= settings[key] <= maximum:
            raise ConfigurationError("reply_configuration_invalid", "invalid group conversation follow-up setting")
    return settings


def group_debounce_settings(values, *, fallback=None):
    """Validate and return normalized per-group debounce settings."""
    if type(values) is not dict:
        raise ConfigurationError("reply_configuration_invalid", "group debounce settings must be a mapping")
    try:
        return GroupDebounceSettings.from_values(values, fallback=fallback)
    except ValueError as error:
        raise ConfigurationError("reply_configuration_invalid", str(error)) from error


def private_debounce_settings(values):
    settings = {key: values.get(key, default) for key, default in PRIVATE_DEBOUNCE_DEFAULTS.items()}
    if (
        type(settings["private_debounce_enabled"]) is not bool
        or type(settings["private_debounce_text_enabled"]) is not bool
        or type(settings["private_debounce_image_enabled"]) is not bool
    ):
        raise ConfigurationError("reply_configuration_invalid",
                                 "private debounce enabled must be boolean")
    if type(settings["private_debounce_semantic_enabled"]) is not bool:
        raise ConfigurationError("reply_configuration_invalid",
                                 "private debounce semantic switch must be boolean")
    has_mode = "private_debounce_semantic_mode" in values
    has_legacy = "private_debounce_semantic_enabled" in values
    semantic_mode = values["private_debounce_semantic_mode"] if has_mode else None
    semantic_enabled = values["private_debounce_semantic_enabled"] if has_legacy else _PRIVATE_DEBOUNCE_UNSET
    if has_mode and (type(semantic_mode) is not str or semantic_mode not in PRIVATE_DEBOUNCE_SEMANTIC_MODES):
        raise ConfigurationError("reply_configuration_invalid",
                                 "private debounce semantic mode is invalid")
    has_preset = "private_debounce_preset" in values
    preset = values["private_debounce_preset"] if has_preset else None
    if has_preset and (type(preset) is not str or preset not in PRIVATE_DEBOUNCE_PRESET_MODES):
        raise ConfigurationError("reply_configuration_invalid",
                                 "private debounce preset is invalid")
    image_mode = settings["private_debounce_image_mode"]
    if type(image_mode) is not str or image_mode not in PRIVATE_DEBOUNCE_IMAGE_MODES:
        raise ConfigurationError("reply_configuration_invalid",
                                 "private debounce image mode is invalid")
    for key, (minimum, maximum) in PRIVATE_DEBOUNCE_LIMITS.items():
        if type(settings[key]) is not int or not minimum <= settings[key] <= maximum:
            raise ConfigurationError("reply_configuration_invalid",
                                     "private debounce timing is out of range")
    image_wait_ms = (
        settings["private_debounce_image_wait_ms"]
        if "private_debounce_image_wait_ms" in values
        else None
    )
    try:
        return PrivateDebounceSettings.from_milliseconds(
            settings["private_debounce_enabled"], settings["private_debounce_min_ms"],
            settings["private_debounce_max_ms"], settings["private_debounce_total_ms"],
            semantic_enabled=semantic_enabled,
            semantic_mode=semantic_mode,
            preset=preset,
            text_enabled=settings["private_debounce_text_enabled"],
            image_enabled=settings["private_debounce_image_enabled"],
            image_mode=image_mode,
            image_wait_ms=image_wait_ms,
            image_hold_ttl_minutes=settings["private_debounce_image_hold_ttl_minutes"])
    except ValueError as error:
        raise ConfigurationError("reply_configuration_invalid",
                                 "private debounce timing is invalid") from error


def group_wakeup_settings(values):
    settings = {key: values.get(key, default) for key, default in GROUP_WAKEUP_DEFAULTS.items()}
    if any(type(settings[key]) is not bool for key in ("group_wakeup_enabled", "group_wakeup_question_enabled",
                                                    "group_wakeup_semantic_review_enabled",
                                                    "group_wakeup_cold_group_enabled", "group_wakeup_bot_name_enabled",
                                                    "group_wakeup_image_enabled",
                                                    "group_wakeup_image_default_guidance_enabled")):
        raise ConfigurationError("reply_configuration_invalid", "group wakeup switches must be boolean")
    for key in GROUP_WAKEUP_WORD_FIELDS:
        raw = settings[key]
        try:
            words = json.loads(raw) if type(raw) is str and len(raw.encode("utf-8")) <= 2048 else None
        except (ValueError, TypeError):
            words = None
        if (type(words) is not list or len(words) > 24
                or any(type(word) is not str or word != word.strip() or not 1 <= len(word) <= 40
                       or any(ord(char) < 32 for char in word) for word in words)
                or len({word.casefold() for word in words}) != len(words)):
            raise ConfigurationError("reply_configuration_invalid", "group wakeup words require a short JSON string list")
        settings[key] = tuple(words)
    name = settings["group_wakeup_bot_name"]
    if (type(name) is not str or len(name) > 40 or name != name.strip()
            or any(ord(char) < 32 for char in name)):
        raise ConfigurationError("reply_configuration_invalid", "group bot name must be a short display name")
    raw = settings["group_wakeup_primary_member_ids"]
    try:
        members = json.loads(raw) if type(raw) is str and len(raw.encode("utf-8")) <= 512 else None
    except (ValueError, TypeError):
        members = None
    if (type(members) is not list or len(members) > 16
            or any(type(member) is not str or not member.isascii() or not member.isdecimal()
                   or not 1 <= len(member) <= 20 or member.startswith("0") for member in members)
            or len(set(members)) != len(members)):
        raise ConfigurationError("reply_configuration_invalid", "primary group members require account IDs")
    settings["group_wakeup_primary_member_ids"] = tuple(members)
    chance = settings["group_wakeup_interest_probability"]
    if type(chance) not in (int, float) or not 0 <= chance <= 1 or not math.isfinite(chance):
        raise ConfigurationError("reply_configuration_invalid", "invalid group interest probability")
    image_weight = settings["group_wakeup_image_weight"]
    if (type(image_weight) not in (int, float) or not 0 <= image_weight <= 1
            or not math.isfinite(image_weight)):
        raise ConfigurationError("reply_configuration_invalid", "invalid group image wakeup weight")
    for key, (minimum, maximum) in GROUP_WAKEUP_LIMITS.items():
        if type(settings[key]) is not int or not minimum <= settings[key] <= maximum:
            raise ConfigurationError("reply_configuration_invalid", "invalid group wakeup setting")
    return settings


def voice_settings(policy=None):
    return {"voice_enabled": policy is not None,
            **{"voice_" + key: value for key, value in asdict(policy or VoiceReplyPolicy()).items()
               if key in VOICE_FIELDS}}


def voice_policy(values):
    defaults = VoiceReplyPolicy()
    policy = VoiceReplyPolicy(**{key: values.get("voice_" + key, getattr(defaults, key)) for key in VOICE_FIELDS})
    if type(values["voice_enabled"]) is not bool:
        raise ValueError("voice enabled must be boolean")
    return policy if values["voice_enabled"] else None


def target_for(context, layer=ConfigLayer.WINDOW):
    if layer is ConfigLayer.ROLE:
        return ConfigTarget(context.scope.installation_id, layer, context.role_binding.role,
                            bot_id=context.scope.bot_id)
    if layer is not ConfigLayer.WINDOW:
        raise ValueError("reply configuration supports role defaults or one window")
    return ConfigTarget(context.scope.installation_id, layer, context.role_binding.role, context.scope)


def validate(values):
    if type(values) is not dict:
        raise ConfigurationError("reply_configuration_invalid", "provide the declared reply settings")
    segmentation_defaults = asdict(SegmentationPolicy())
    expected = set(segmentation_defaults) | {"streaming", "part_gap_ms"}
    legacy_required = expected - {
        "split_words", "match_width_variants", "rule_regex", "streaming_mode",
        "strip_trailing_bubble_comma", "allow_short_lead_bubble", "strip_trailing_bubble_period",
    }
    voice = set(voice_settings())
    optional_voice_fields = {
        "voice_daily_voice_probability", "voice_gate_prompt",
        "voice_conversion_scope",
        "voice_min_speech_chars",
        "voice_zh_fallback_provider_ids",
        "voice_en_fallback_provider_ids",
        "voice_asmr_enabled",
        "voice_asmr_mode",
        "voice_asmr_reference_id",
        "voice_asmr_dsp_profile",
        "voice_asmr_ear_motion",
        "voice_asmr_qq_stereo_mode",
        "voice_asmr_room_tone",
        "voice_qq_voice_normalize",
        *(name for name in voice if name.startswith("voice_prosody_")),
        "voice_drift_bridge_mode",
        "voice_group_ambient_max_stale_seconds",
        "voice_stream_read_idle_timeout_seconds",
    }
    air = set(GROUP_AIR_DEFAULTS)
    air_core = air - GROUP_AIR_OPTIONAL_FIELDS
    continuation = set(GROUP_CONTINUATION_DEFAULTS)
    group_debounce = set(GROUP_DEBOUNCE_DEFAULTS)
    private_closing = set(PRIVATE_CLOSING_DEFAULTS)
    private_debounce = set(PRIVATE_DEBOUNCE_DEFAULTS)
    private_reply_decision = set(PRIVATE_REPLY_DECISION_DEFAULTS)
    private_debounce_timing = private_debounce - {
        "private_debounce_text_enabled",
        "private_debounce_preset",
        "private_debounce_semantic_enabled",
        "private_debounce_semantic_mode",
        "private_debounce_image_enabled",
        "private_debounce_image_mode",
        "private_debounce_image_wait_ms",
        "private_debounce_image_hold_ttl_minutes",
    }
    wakeup = set(GROUP_WAKEUP_DEFAULTS)
    safety = set(GROUP_SAFETY_DEFAULTS) | set(GROUP_SHARING_DEFAULTS)
    silence = set(SILENCE_DEFAULTS)
    prompt_diet = set(PROMPT_DIET_DEFAULTS)
    thinking_monologue = set(THINKING_MONOLOGUE_DEFAULTS)
    outbound = set(OUTBOUND_DEFAULTS)
    forward = set(FORWARD_DEFAULTS)
    presentation = set(TEXT_DEFAULTS)
    presentation_core = presentation - FALLBACK_COPY_FIELDS - OPTIONAL_TEXT_FIELDS
    captions = set(CONTEXT_IMAGE_DEFAULTS)
    image_narration = set(IMAGE_NARRATION_DEFAULTS)
    understanding = set(UNDERSTANDING_DEFAULTS)
    spacing = set(SPACING_DEFAULTS)
    diagnostics = set(DIAGNOSTIC_DEFAULTS)
    t2i = set(T2I_DEFAULTS)
    private_interrupt = set(PRIVATE_INTERRUPT_DEFAULTS)
    multimodal_gate = set(MULTIMODAL_GATE_DEFAULTS)
    tool = set(GROUP_TOOL_DEFAULTS) | set(PRIVATE_TOOL_DEFAULTS)
    group_rhythm = set(GROUP_RHYTHM_DEFAULTS)
    inflight_burst = set(INFLIGHT_BURST_DEFAULTS)
    rich_send = set(RICH_SEND_DEFAULTS)
    passive_cadence = set(PASSIVE_CADENCE_DEFAULTS)
    optional = set(values) - expected - {"image_position"}
    provided = set(values)
    wakeup_fields = (optional & wakeup) - {GROUP_WAKEUP_REVIEW_FIELD}
    if (not legacy_required <= provided
            or optional - voice - air - continuation - group_debounce - private_closing - private_debounce - private_reply_decision
            - wakeup - safety - silence - prompt_diet - thinking_monologue - presentation - outbound - forward - captions - image_narration
            - understanding - spacing - diagnostics - t2i - private_interrupt - multimodal_gate - tool - group_rhythm - inflight_burst - rich_send - passive_cadence
            or (optional & voice and not (voice - optional_voice_fields) <= optional)
            or any(optional & block and not block <= optional for block in
                   (air_core, continuation, private_closing, private_debounce_timing, presentation_core))
            or optional & spacing not in (set(), spacing)
            or optional & forward not in (set(), forward)
            or wakeup_fields not in (set(), GROUP_WAKEUP_LEGACY_FIELDS, GROUP_WAKEUP_PREVIOUS_FIELDS,
                                     GROUP_WAKEUP_PROMPT_FIELDS, wakeup - {GROUP_WAKEUP_REVIEW_FIELD})):
        raise ConfigurationError("reply_configuration_invalid", "provide the declared reply settings")
    try:
        if values.get("group_tool_profile", "full") not in GROUP_TOOL_PROFILES:
            raise ValueError("invalid group tool profile")
        private_tool_settings(values)
        diagnostic_limit = values.get("reply_diagnostic_limit", DIAGNOSTIC_DEFAULTS["reply_diagnostic_limit"])
        if type(diagnostic_limit) is not int or not 10 <= diagnostic_limit <= 300:
            raise ValueError("invalid reply diagnostic limit")
        t2i_mode = values.get("t2i_segmentation_mode", T2I_DEFAULTS["t2i_segmentation_mode"])
        if t2i_mode not in T2I_SEGMENTATION_MODES:
            raise ValueError("invalid t2i segmentation mode")
        interrupt_mode = values.get("private_interrupt_mode", PRIVATE_INTERRUPT_DEFAULTS["private_interrupt_mode"])
        if interrupt_mode not in PRIVATE_INTERRUPT_MODES:
            raise ValueError("invalid private interrupt mode")
        for field, default in MULTIMODAL_GATE_DEFAULTS.items():
            engine = values.get(field, default)
            if type(engine) is not str or engine not in MULTIMODAL_GATE_ENGINES:
                raise ValueError(f"invalid engine for {field}")
        policy = SegmentationPolicy(**{key: values.get(key, default)
                                       for key, default in segmentation_defaults.items()})
        if type(values["streaming"]) is not bool or type(values["part_gap_ms"]) is not int or not 0 <= values["part_gap_ms"] <= 60000:
            raise ValueError("invalid transport or spacing")
        if values.get("image_position", "after_text") not in IMAGE_POSITIONS:
            raise ValueError("invalid image position")
        spacing_values = {**SPACING_DEFAULTS, **{name: values[name] for name in spacing if name in values}}
        if (spacing_values["part_gap_mode"] not in PART_GAP_MODES
                or type(spacing_values["part_gap_min_ms"]) is not int
                or type(spacing_values["part_gap_max_ms"]) is not int
                or not 100 <= spacing_values["part_gap_min_ms"] <= 60000
                or not 100 <= spacing_values["part_gap_max_ms"] <= 60000
                or spacing_values["part_gap_min_ms"] > spacing_values["part_gap_max_ms"]
                or type(spacing_values["part_gap_log_base"]) not in (int, float)
                or not 1.1 <= spacing_values["part_gap_log_base"] <= 5.0):
            raise ValueError("invalid part spacing settings")
        if "voice_enabled" in values:
            voice_policy(values)
        group_air_settings(values)
        group_continuation_settings(values)
        group_debounce_settings(values)
        PrivateClosingSettings.from_values(values)
        PrivateReplyDecisionSettings.from_values(values)
        private_debounce_settings(values)
        group_wakeup_settings(values)
        group_rhythm_settings(values)
        inflight_burst_settings(values)
        rich_send_settings(values)
        group_safety_settings(values)
        if values.get("group_relationship_mode", "default") not in ("default", "off", "identity", "public"):
            raise ValueError("invalid group relationship mode")
        if type(values.get("group_private_recall_enabled", False)) is not bool:
            raise ValueError("invalid group private recall switch")
        silence_settings(values)
        prompt_diet_settings(values)
        thinking_monologue_settings(values)
        passive_cadence_settings(values)
        outbound_settings(values)
        forward_values = {**FORWARD_DEFAULTS, **{name: values[name] for name in forward if name in values}}
        if type(forward_values["forward_message_adaptation_enabled"]) is not bool:
            raise ValueError("invalid forward message setting")
        text_policy(values)
        understanding_settings(values)
        if (type(values.get("enable_context_image_captioning", False)) is not bool
                or type(values.get("context_image_caption_max_items", 2)) is not int
                or not 0 <= values.get("context_image_caption_max_items", 2) <= 8):
            raise ValueError("invalid historical image caption setting")
        narration = {**IMAGE_NARRATION_DEFAULTS,
                     **{name: values[name] for name in image_narration if name in values}}
        if (type(narration["enable_private_image_self_recognition"]) is not bool
                or type(narration["enable_private_image_vision_cache"]) is not bool
                or type(narration["private_image_vision_cache_max_items"]) is not int
                or not 0 <= narration["private_image_vision_cache_max_items"] <= 2000
                or type(narration["private_image_vision_custom_prompt"]) is not str
                or len(narration["private_image_vision_custom_prompt"]) > 4000
                or type(narration["private_image_vision_max_chars"]) is not int
                or not 120 <= narration["private_image_vision_max_chars"] <= 4000
                or type(narration["private_image_vision_wait_seconds"]) is not int
                or not 1 <= narration["private_image_vision_wait_seconds"] <= 30
                or type(narration["private_image_provider_failure_cooldown_seconds"]) is not int
                or not 0 <= narration["private_image_provider_failure_cooldown_seconds"] <= 3600
                or type(narration["private_image_self_recognition_hint"]) is not str
                or len(narration["private_image_self_recognition_hint"]) > 1200):
            raise ValueError("invalid image narration setting")
    except (ValueError, TypeError) as error:
        raise ConfigurationError("reply_configuration_invalid", "invalid reply settings or prompt length") from error
    return policy


def expression_prompt_sections():
    from companion_v2.model_gateway.models import PromptSection
    return (
        PromptSection("style", "回复风格补充", TEXT_DEFAULTS["style_prompt"],
                      "填写后追加到 AstrBot 核心回复提示", GROUP, "style_prompt"),
        PromptSection("humanized", "日常表达", TEXT_DEFAULTS["humanized_expression_prompt"],
                      "开启日常表达时生效；开关在表达设置中调整", GROUP, "humanized_expression_prompt"),
    )


def configuration_fields(segmentation, streaming, gap, voice=None):
    defaults = {**asdict(segmentation), "streaming": streaming, "part_gap_ms": round(gap * 1000),
              **SPACING_DEFAULTS, "image_position": "after_text", **voice_settings(voice), **GROUP_AIR_DEFAULTS,
              **GROUP_CONTINUATION_DEFAULTS, **GROUP_DEBOUNCE_DEFAULTS, **PRIVATE_CLOSING_DEFAULTS,
              **PRIVATE_DEBOUNCE_DEFAULTS, **PRIVATE_REPLY_DECISION_DEFAULTS, **GROUP_WAKEUP_DEFAULTS,
              **GROUP_SAFETY_DEFAULTS, **SILENCE_DEFAULTS, **OUTBOUND_DEFAULTS, **TEXT_DEFAULTS}
    # The field remains in the backend contract so older snapshots can still
    # be read, but it is no longer a choice: deterministic rule completion is
    # always active whenever segmentation itself is enabled.
    defaults["rules_enabled"] = True
    defaults.update(FORWARD_DEFAULTS)
    defaults.update(CONTEXT_IMAGE_DEFAULTS)
    defaults.update(IMAGE_NARRATION_DEFAULTS)
    defaults.update(UNDERSTANDING_DEFAULTS)
    defaults.update(DIAGNOSTIC_DEFAULTS)
    defaults.update(T2I_DEFAULTS)
    defaults.update(PRIVATE_INTERRUPT_DEFAULTS)
    defaults.update(MULTIMODAL_GATE_DEFAULTS)
    defaults.update(GROUP_TOOL_DEFAULTS)
    defaults.update(GROUP_SHARING_DEFAULTS)
    defaults.update(GROUP_RHYTHM_DEFAULTS)
    defaults.update(INFLIGHT_BURST_DEFAULTS)
    defaults.update(RICH_SEND_DEFAULTS)
    defaults.update(PRIVATE_TOOL_DEFAULTS)
    defaults.update(PASSIVE_CADENCE_DEFAULTS)
    defaults.update(PROMPT_DIET_DEFAULTS)
    defaults.update(THINKING_MONOLOGUE_DEFAULTS)
    validate(defaults)
    limits = {"threshold": (1, 65536), "min_segment_chars": (1, 65536), "max_segments": (1, 64),
              "part_gap_ms": (0, 60000), "voice_cooldown_seconds": (0, 86400),
              "part_gap_min_ms": (100, 60000), "part_gap_max_ms": (100, 60000),
              "part_gap_log_base": (1.1, 5.0),
              "voice_daily_voice_probability": (-1, 100),
              "voice_min_speech_chars": (0, 200),
              "voice_max_speech_chars": (1, 10000), "voice_timeout_seconds": (1, 300),
              "voice_group_ambient_max_stale_seconds": (0, 600),
              "voice_stream_read_idle_timeout_seconds": (0, 180),
              **PROSODY_LIMITS,
              "reply_diagnostic_limit": (10, 300),
              **PRIVATE_TOOL_LIMITS,
              **INFLIGHT_BURST_LIMITS,
              **GROUP_AIR_LIMITS, **GROUP_CONTINUATION_LIMITS, **GROUP_DEBOUNCE_LIMITS, **PRIVATE_CLOSING_LIMITS,
              **PRIVATE_DEBOUNCE_LIMITS, **PRIVATE_REPLY_DECISION_LIMITS, **GROUP_WAKEUP_LIMITS, **OUTBOUND_LIMITS}
    limits.update({"voice_probability": (0, 1), "voice_primary_mention_probability": (0, 1),
                   "group_talk_value": (0, 1), "style_micro_facet_probability": (0, 1)})
    limits["context_image_caption_max_items"] = (0, 8)
    limits.update(UNDERSTANDING_LIMITS)
    limits.update({"private_image_vision_cache_max_items": (0, 2000),
                   "private_image_vision_max_chars": (120, 4000),
                   "private_image_vision_wait_seconds": (1, 30),
                   "private_image_provider_failure_cooldown_seconds": (0, 3600)})
    precision = {"part_gap_log_base": 1, **dict.fromkeys(PROSODY_LIMITS, 4)}
    return tuple(FieldDefinition(GROUP + "." + name, GROUP, GROUP,
        ValueKind.WEIGHT if name == "part_gap_log_base" or name in PROSODY_LIMITS else
        ValueKind.PROBABILITY if name in ("voice_probability", "voice_primary_mention_probability",
                                          "group_wakeup_interest_probability", "group_talk_value",
                                          "style_micro_facet_probability") else
        {bool: ValueKind.BOOLEAN, int: ValueKind.INTEGER, float: ValueKind.PROBABILITY, str: ValueKind.TEXT}[type(value)], value,
        layers=CONFIGURATION_LAYERS, owner_id=OWNER,
        **(dict(zip(("minimum", "maximum"), limits[name])) if name in limits else {}),
        decimal_places=precision.get(name, 6))
        for name, value in defaults.items())


class ReplyConfigurationOwner(RoleSharedSettingsOwner):
    owner_id = OWNER

    def is_shared(self, field):
        name = field.field_id.rsplit(".", 1)[-1]
        return name in ROLE_SHARED_FIELDS

    def role_value_overrides_window(self, field):
        return False

    def role_explicit_value_overrides_window(self, field):
        return False

    def adopt_window_value_on_write(self, field, changed_fields):
        return False

    def window_write_role_default(self, field):
        return False

    def window_reset_role_default(self, field):
        return False

    @staticmethod
    def _stable_group_target(target):
        scope = target.scope
        if (target.layer is not ConfigLayer.WINDOW or scope is None
                or scope.kind is not ScopeKind.GROUP):
            return target
        stable_session = scope.session_id or scope.native_scope_id
        stable_scope = replace(scope, conversation_id=stable_session, session_id=stable_session)
        if stable_scope == scope:
            return target
        return ConfigTarget(target.installation_id, ConfigLayer.WINDOW, target.role, stable_scope,
                            bot_id=target.bot_id)

    def _legacy_group_values(self, target, fields):
        scope = target.scope
        if (target.layer is not ConfigLayer.WINDOW or scope is None
                or scope.kind is not ScopeKind.GROUP or target.role is None):
            return {}
        identifiers = tuple(field.field_id for field in fields)
        if not identifiers:
            return {}
        placeholders = ",".join("?" for _ in identifiers)
        rows = self.store.read_all(f"""SELECT field_id, value_json, revision, target_json FROM (
                SELECT v.field_id, v.value_json, v.revision, t.target_json,
                    ROW_NUMBER() OVER (PARTITION BY v.field_id ORDER BY t.updated_at DESC, t.target_key DESC) AS rank
                FROM configuration_values v JOIN configuration_targets t USING (target_key)
                WHERE v.field_id IN ({placeholders})
                  AND json_extract(t.target_json, '$.layer') = 'window'
                  AND json_extract(t.target_json, '$.role_id') = ?
                  AND json_extract(t.target_json, '$.scope.platform') = ?
                  AND json_extract(t.target_json, '$.scope.kind') = 'group'
                  AND json_extract(t.target_json, '$.scope.native_scope_id') = ?
                  AND json_extract(t.target_json, '$.scope.bot_id') = ?
                  AND json_extract(t.target_json, '$.scope.account_id') = ?
                  AND json_extract(t.target_json, '$.scope.session_id') = ?
                  AND json_extract(t.target_json, '$.scope.conversation_id') <> ?
            ) WHERE rank = 1""",
            (*identifiers, target.role.subject_id, scope.platform, scope.native_scope_id,
             scope.bot_id, scope.account_id, scope.session_id, scope.conversation_id))
        definitions = {field.field_id: field for field in fields}
        result = {}
        for row in rows:
            definition = definitions[row["field_id"]]
            try:
                value = definition.validate(json.loads(row["value_json"]))
                document = json.loads(row["target_json"])
                legacy_scope = ScopeRef.restore(document["scope"])
                source = ConfigTarget(document["installation_id"], ConfigLayer.WINDOW,
                    target.role, legacy_scope, bot_id=document.get("bot_id"))
            except (ConfigurationError, KeyError, TypeError, ValueError):
                continue
            result[row["field_id"]] = EffectiveValue(value, source, True, row["revision"])
        return result

    def _clear_legacy_group_values(self, target, field_ids):
        scope = target.scope
        if (not field_ids or target.layer is not ConfigLayer.WINDOW or scope is None
                or scope.kind is not ScopeKind.GROUP or target.role is None):
            return ()
        rows = self.store.read_all("""SELECT target_key FROM configuration_targets
            WHERE json_extract(target_json, '$.layer') = 'window'
              AND json_extract(target_json, '$.role_id') = ?
              AND json_extract(target_json, '$.scope.platform') = ?
              AND json_extract(target_json, '$.scope.kind') = 'group'
              AND json_extract(target_json, '$.scope.native_scope_id') = ?
              AND json_extract(target_json, '$.scope.bot_id') = ?
              AND json_extract(target_json, '$.scope.account_id') = ?
              AND json_extract(target_json, '$.scope.session_id') = ?
              AND json_extract(target_json, '$.scope.conversation_id') <> ?""",
            (target.role.subject_id, scope.platform, scope.native_scope_id, scope.bot_id,
             scope.account_id, scope.session_id, scope.conversation_id))
        placeholders = ",".join("?" for _ in field_ids)
        cleared = set()
        with self.store.transaction() as connection:
            for row in rows:
                existing = connection.execute(
                    f"SELECT field_id FROM configuration_values WHERE target_key = ? AND field_id IN ({placeholders})",
                    (row["target_key"], *field_ids)).fetchall()
                if not existing:
                    continue
                cleared.update(item["field_id"] for item in existing)
                connection.execute(
                    f"DELETE FROM configuration_values WHERE target_key = ? AND field_id IN ({placeholders})",
                    (row["target_key"], *field_ids))
                connection.execute(
                    "UPDATE configuration_targets SET revision = revision + 1 WHERE target_key = ?",
                    (row["target_key"],))
        return tuple(sorted(cleared))

    def __init__(self, runtime, voice=None, *, group_debounce=None):
        super().__init__(runtime)
        self.voice = voice or VoiceReplyPolicy()
        self._group_debounce = group_debounce

    def _group_debounce_default(self):
        source = self._group_debounce
        if callable(source):
            try:
                source = source()
            except Exception:
                return None
        return source if isinstance(source, GroupDebounceSettings) else None

    def read(self, target, fields):
        storage_target = self._stable_group_target(target)
        snapshot = super().read(storage_target, fields)
        legacy = self._legacy_group_values(storage_target, fields)
        if legacy:
            effective = dict(snapshot.fields)
            for field_id, value in legacy.items():
                current = effective[field_id]
                if current.source is None or current.source.layer is ConfigLayer.ROLE:
                    effective[field_id] = value
            snapshot = replace(snapshot, fields=effective)
        rules = snapshot.fields.get(RULES_FIELD)
        if rules is not None and rules.value is not True:
            snapshot = replace(snapshot, fields={**snapshot.fields,
                RULES_FIELD: replace(rules, value=True)})
        gate = snapshot.fields.get(GROUP + ".multimodal_gate_engine")
        if gate is not None:
            media_gates = None
            for name in MEDIA_GATE_FIELDS:
                key = GROUP + "." + name
                current = snapshot.fields.get(key)
                if current is not None and current.source is None and current.value != gate.value:
                    if media_gates is None:
                        media_gates = dict(snapshot.fields)
                    media_gates[key] = replace(current, value=gate.value)
            if media_gates is not None:
                snapshot = replace(snapshot, fields=media_gates)
        key = GROUP + ".voice_probability"
        current = snapshot.fields.get(key)
        if current is not None and current.source is None and target.scope is not None:
            snapshot = replace(snapshot, fields={**snapshot.fields,
                key: replace(current, value=self.voice.chance(target.scope.kind.value))})
        key = GROUP + ".voice_cooldown_seconds"
        current = snapshot.fields.get(key)
        if current is not None and current.source is None and target.scope is not None:
            snapshot = replace(snapshot, fields={**snapshot.fields,
                key: replace(current, value=self.voice.cooldown(target.scope.kind.value))})
        formats_key = GROUP + ".file_understanding_formats"
        groups_key = GROUP + ".file_understanding_format_groups"
        legacy, groups = snapshot.fields.get(formats_key), snapshot.fields.get(groups_key)
        if legacy is not None and groups is not None and not groups.explicit:
            selected = format_groups_for_legacy(legacy.value)
            if selected:
                snapshot = replace(snapshot, fields={**snapshot.fields,
                    groups_key: replace(groups, value="\n".join(selected),
                        source=legacy.source, explicit=legacy.explicit,
                        source_revision=legacy.source_revision)})
        debounce_legacy_key = GROUP + ".private_debounce_semantic_enabled"
        debounce_mode_key = GROUP + ".private_debounce_semantic_mode"
        debounce_preset_key = GROUP + ".private_debounce_preset"
        debounce_legacy = snapshot.fields.get(debounce_legacy_key)
        debounce_mode = snapshot.fields.get(debounce_mode_key)
        if (debounce_legacy is not None and debounce_mode is not None
                and debounce_legacy.source is not None
                and (debounce_mode.source is None
                     or (debounce_legacy.explicit and not debounce_mode.explicit))):
            derived_mode = "onnx" if debounce_legacy.value else "off"
            snapshot = replace(snapshot, fields={**snapshot.fields,
                debounce_mode_key: replace(debounce_mode, value=derived_mode,
                    source=debounce_legacy.source, explicit=debounce_legacy.explicit,
                    source_revision=debounce_legacy.source_revision)})
            debounce_mode = snapshot.fields[debounce_mode_key]
        elif (debounce_legacy is not None and debounce_mode is not None
                and debounce_mode.source is not None):
            # ``private_debounce_semantic_mode`` is the single source of truth.
            # Keep the read view of legacy ``semantic_enabled`` aligned so v7.5.3
            # rows storing (mode="laya", enabled=False) at the same revision never
            # silently downgrade Laya to "off".
            aligned_legacy = debounce_mode.value != "off"
            if debounce_legacy.value is not aligned_legacy:
                snapshot = replace(snapshot, fields={**snapshot.fields,
                    debounce_legacy_key: replace(debounce_legacy, value=aligned_legacy)})
        debounce_preset = snapshot.fields.get(debounce_preset_key)
        if debounce_preset is not None:
            min_f = snapshot.fields.get(GROUP + ".private_debounce_min_ms")
            max_f = snapshot.fields.get(GROUP + ".private_debounce_max_ms")
            total_f = snapshot.fields.get(GROUP + ".private_debounce_total_ms")
            if min_f is not None and max_f is not None and total_f is not None and debounce_mode is not None:
                inferred = infer_private_debounce_preset(
                    min_f.value, max_f.value, total_f.value, debounce_mode.value
                )
                if debounce_preset.source is None:
                    if inferred != debounce_preset.value:
                        snapshot = replace(snapshot, fields={**snapshot.fields,
                            debounce_preset_key: replace(debounce_preset, value=inferred)})
                elif debounce_preset.value != "custom" and inferred != debounce_preset.value:
                    snapshot = replace(snapshot, fields={**snapshot.fields,
                        debounce_preset_key: replace(debounce_preset, value="custom")})
        group_fallback = self._group_debounce_default()
        if (target.scope is not None and target.scope.kind is ScopeKind.GROUP
                and (group_fallback is None or not group_fallback.burst_enabled)):
            wakeup = snapshot.fields.get(GROUP + ".group_wakeup_enabled")
            question_wakeup = snapshot.fields.get(GROUP + ".group_wakeup_question_enabled")
            if (wakeup is not None and wakeup.value and question_wakeup is not None and question_wakeup.value
                    and not any(item.source is not None for name, item in snapshot.fields.items()
                                if name.removeprefix(GROUP + ".") in GROUP_DEBOUNCE_DEFAULTS)):
                group_fallback = GroupDebounceSettings.from_preset("group_burst")
        if group_fallback is not None:
            fallback_values = group_fallback.to_values()
            updated_group_fields = None
            for short_name, fallback_val in fallback_values.items():
                field_id = GROUP + "." + short_name
                current_field = snapshot.fields.get(field_id)
                if current_field is not None and current_field.source is None and current_field.value != fallback_val:
                    if updated_group_fields is None:
                        updated_group_fields = dict(snapshot.fields)
                    updated_group_fields[field_id] = replace(current_field, value=fallback_val)
            if updated_group_fields is not None:
                snapshot = replace(snapshot, fields=updated_group_fields)
        group_preset_key = GROUP + ".group_debounce_preset"
        group_preset = snapshot.fields.get(group_preset_key)
        if group_preset is not None:
            g_enabled = snapshot.fields.get(GROUP + ".group_debounce_enabled")
            g_min = snapshot.fields.get(GROUP + ".group_debounce_min_ms")
            g_max = snapshot.fields.get(GROUP + ".group_debounce_max_ms")
            g_total = snapshot.fields.get(GROUP + ".group_debounce_total_ms")
            g_burst_enabled = snapshot.fields.get(GROUP + ".group_burst_enabled")
            g_burst_scope = snapshot.fields.get(GROUP + ".group_burst_merge_scope")
            g_burst_window = snapshot.fields.get(GROUP + ".group_burst_window_seconds")
            g_burst_rate = snapshot.fields.get(GROUP + ".group_burst_rate_threshold")
            g_burst_merge = snapshot.fields.get(GROUP + ".group_burst_merge_seconds")
            g_burst_max = snapshot.fields.get(GROUP + ".group_burst_max_messages")
            if all(item is not None for item in (
                g_enabled, g_min, g_max, g_total, g_burst_enabled,
                g_burst_scope, g_burst_window, g_burst_rate, g_burst_merge, g_burst_max
            )):
                inferred_group = infer_group_debounce_preset(
                    enabled=g_enabled.value,
                    min_ms=g_min.value,
                    max_ms=g_max.value,
                    total_ms=g_total.value,
                    burst_enabled=g_burst_enabled.value,
                    burst_merge_scope=g_burst_scope.value,
                    burst_window_seconds=g_burst_window.value,
                    burst_rate_threshold=g_burst_rate.value,
                    burst_merge_seconds=g_burst_merge.value,
                    burst_max_messages=g_burst_max.value,
                )
                if group_preset.source is None:
                    if inferred_group != group_preset.value:
                        snapshot = replace(snapshot, fields={**snapshot.fields,
                            group_preset_key: replace(group_preset, value=inferred_group)})
                elif (group_preset.value not in ("off", "custom")
                        and g_enabled.value is True
                        and inferred_group != group_preset.value):
                    snapshot = replace(snapshot, fields={**snapshot.fields,
                        group_preset_key: replace(group_preset, value="custom")})
        from companion_v2.relationships.account_link_settings import overlay_snapshot
        return overlay_snapshot(self.runtime, target, fields, snapshot)

    @staticmethod
    def _normalize_group_debounce_changes(normalized):
        # A named preset expands into every concrete debounce parameter it owns,
        # including ``group_debounce_enabled``: choosing "off" must persist
        # enabled=False so the stored switch and the preset label never disagree.
        # Explicit keys sent alongside the preset (e.g. a lossless undo that
        # restores custom timings) always win over the preset template.
        group_preset_key = GROUP + ".group_debounce_preset"
        if group_preset_key in normalized:
            preset_value = normalized[group_preset_key]
            preset_cfg = GROUP_DEBOUNCE_PRESET_CONFIGS.get(preset_value)
            if isinstance(preset_cfg, dict):
                for short_key, preset_field_value in preset_cfg.items():
                    full_key = GROUP + "." + short_key
                    if full_key not in normalized:
                        normalized[full_key] = preset_field_value
        return normalized

    @staticmethod
    def _normalize_semantic_debounce_changes(normalized):
        debounce_legacy_key = GROUP + ".private_debounce_semantic_enabled"
        debounce_mode_key = GROUP + ".private_debounce_semantic_mode"
        debounce_preset_key = GROUP + ".private_debounce_preset"
        if debounce_preset_key in normalized:
            preset_value = normalized[debounce_preset_key]
            preset_cfg = PRIVATE_DEBOUNCE_PRESET_CONFIGS.get(preset_value)
            if isinstance(preset_cfg, dict):
                for short_key, preset_field_value in preset_cfg.items():
                    full_key = GROUP + "." + short_key
                    if full_key not in normalized:
                        normalized[full_key] = preset_field_value
        if debounce_mode_key in normalized:
            mode_value = normalized[debounce_mode_key]
            if type(mode_value) is str and mode_value in PRIVATE_DEBOUNCE_SEMANTIC_MODES:
                normalized[debounce_legacy_key] = mode_value != "off"
        elif debounce_legacy_key in normalized:
            legacy_value = normalized[debounce_legacy_key]
            if type(legacy_value) is bool:
                normalized[debounce_mode_key] = "onnx" if legacy_value else "off"
        return normalized

    @staticmethod
    def _normalize_group_rhythm_changes(normalized):
        talk_key = GROUP + ".group_talk_value"
        if talk_key in normalized:
            raw = normalized[talk_key]
            if isinstance(raw, str):
                from .group_view_rhythm import GROUP_TALK_VALUE_PRESETS, resolve_talk_value
                if raw.strip().lower() in GROUP_TALK_VALUE_PRESETS:
                    normalized[talk_key] = resolve_talk_value(raw, default=0.0)
        return normalized

    def preview_set(self, target, fields, *, changes):
        target = self._stable_group_target(target)
        normalized = self._normalize_semantic_debounce_changes(dict(changes))
        normalized = self._normalize_group_debounce_changes(normalized)
        normalized = self._normalize_group_rhythm_changes(normalized)
        if RULES_FIELD in normalized:
            normalized[RULES_FIELD] = True
        result = super().preview_set(target, fields, changes=normalized)
        validate({key.removeprefix(GROUP + "."): item.value for key, item in result.items()})
        return result

    def write(self, target, fields, *, changes, reset, expected_revision, observed_at):
        target = self._stable_group_target(target)
        normalized = self._normalize_semantic_debounce_changes(dict(changes))
        normalized = self._normalize_group_debounce_changes(normalized)
        normalized = self._normalize_group_rhythm_changes(normalized)
        if RULES_FIELD in normalized:
            normalized[RULES_FIELD] = True
        reset_fields = list(reset)
        debounce_legacy_key = GROUP + ".private_debounce_semantic_enabled"
        debounce_mode_key = GROUP + ".private_debounce_semantic_mode"
        if debounce_mode_key in reset_fields and debounce_legacy_key not in reset_fields:
            reset_fields.append(debounce_legacy_key)
        elif debounce_legacy_key in reset_fields and debounce_mode_key not in reset_fields:
            reset_fields.append(debounce_mode_key)
        with self.store.transaction():
            result = super().write(target, fields, changes=normalized, reset=reset_fields,
                expected_revision=expected_revision, observed_at=observed_at)
            legacy_cleared = self._clear_legacy_group_values(target, reset_fields)
            if legacy_cleared:
                result = replace(result, changed_fields=tuple(sorted(set(result.changed_fields) | set(legacy_cleared))))
            validate({key.removeprefix(GROUP + "."): item.value for key, item in self.read(target, fields).fields.items()})
            return result


class ReplySettings:
    def __init__(self, configuration):
        self.configuration = configuration

    def snapshot(self, actor, context, at):
        return require(self.configuration.read(actor, target=target_for(context), group_id=GROUP, observed_at=at))

    def capture(self, context, at):
        snapshot = self.snapshot(context.actor, context, at)
        settings = {key.removeprefix(GROUP + "."): value for key, value in snapshot.values.items()}
        validate(settings)
        return {"settings": settings, "configuration_token": snapshot.resolution_token,
                "streaming_explicit": snapshot.fields[GROUP + ".streaming"].explicit}
