"""Dashboard controls for host-wide voice, poke and forward-intake settings."""

from __future__ import annotations

import asyncio
from copy import deepcopy
from dataclasses import asdict, fields as dataclass_fields
import hmac
import json
import logging
from math import isfinite
import re

from astrbot.api.web import request

from companion_v2.conversation.forwards.models import (DEFAULT_MAX_NODES, ForwardIntakePolicy, MAX_DEPTH,
                                                        MAX_FORWARDS, MAX_NODES)
from companion_v2.conversation.pokes import PokePolicy
from companion_v2.conversation.voice_reply import VoiceReplyPolicy
from companion_v2.execution.models import TaskError, digest
from companion_v2.foundation.outcome import Outcome
from companion_v2.secret_mask import mask_proxy_url, mask_secret

from .management_identity import current_request_username, require_management_operator
from .perception_summary_cache import cache_get, cache_set, invalidate_perception_cache
from .qq_emoji_react import (
    MAX_GROUP_RATE_LIMIT_PER_MIN as QQ_EMOJI_MAX_GROUP_RATE_LIMIT,
    MAX_MAX_MESSAGES_PER_TURN as QQ_EMOJI_MAX_MESSAGES_PER_TURN,
    MAX_MAX_PER_MESSAGE as QQ_EMOJI_MAX_PER_MESSAGE,
    MAX_MAX_PER_TURN as QQ_EMOJI_MAX_PER_TURN,
    MAX_PACING_MS as QQ_EMOJI_MAX_PACING_MS,
    MIN_GROUP_RATE_LIMIT_PER_MIN as QQ_EMOJI_MIN_GROUP_RATE_LIMIT,
    MIN_MAX_MESSAGES_PER_TURN as QQ_EMOJI_MIN_MESSAGES_PER_TURN,
    MIN_MAX_PER_MESSAGE as QQ_EMOJI_MIN_PER_MESSAGE,
    MIN_MAX_PER_TURN as QQ_EMOJI_MIN_PER_TURN,
    MIN_PACING_MS as QQ_EMOJI_MIN_PACING_MS,
    read_settings as read_qq_emoji_react_settings,
)
from .qq_pre_reply_reaction import (
    PICKER_MODE_ALIASES as QQ_REACTION_PICKER_ALIASES,
    PICKER_MODES as QQ_REACTION_PICKER_MODES,
    normalize_picker_mode,
    read_settings as read_qq_pre_reply_reaction_settings,
)
from .settings import (DEFAULT_GROUP_MAX_TOOL_STEPS, GROUP_MAX_TOOL_STEPS_MAX,
                       parse_runtime_compaction_settings, read_stored_poke)
from .service_balance import (NEWAPI_DEFAULT_DIVISOR, configured_balance_port,
                              configured_balance_source,
                              balance_observation_data, balance_failure_data,
                              propagate_balance_port)
from .weather_settings import WeatherHostSettings
from .service_balance_provider import balance_provider_choices


PREFIX = "/astrbot_plugin_private_companion/host-options"
logger = logging.getLogger(__name__)
_BEARER_PREFIX_RE = re.compile(r"^(?:bearer\s+)+", re.IGNORECASE)
_BALANCE_SECRET_FIELDS = ("api_key", "advanced_api_key", "advanced_access_token", "advanced_proxy_url")


def _normalize_bearer_secret(value: str) -> str:
    cleaned = value.lstrip()
    if cleaned:
        cleaned = _BEARER_PREFIX_RE.sub("", cleaned).strip()
    return cleaned


def _redact_balance_error(error: object, config: object = None) -> str:
    text = f"{type(error).__name__}: {error}"
    if isinstance(config, dict):
        group = config.get("service_balance")
        if isinstance(group, dict):
            secrets = [
                str(group.get(name)) for name in _BALANCE_SECRET_FIELDS
                if isinstance(group.get(name), str) and group.get(name)
            ]
            for secret in sorted(set(secrets), key=len, reverse=True):
                text = text.replace(secret, "[REDACTED]")
    text = re.sub(r"https?://[^\s]+", "[URL]", text, flags=re.I)
    text = re.sub(r"(?i)\b(?:api[_-]?key|token|secret|password|authorization)\b\s*[:=]\s*\S+", "[REDACTED]", text)
    text = re.sub(r"\bBearer\s+\S+", "Bearer [REDACTED]", text, flags=re.I)
    text = re.sub(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{12,}", "[REDACTED]", text)
    return " ".join(text.replace("\r", " ").replace("\n", " ").split())[:320]
VOICE_SWITCHES = ("enabled", "singsing_enabled")
VOICE_FIELDS = frozenset((*VOICE_SWITCHES, "probability", "private_probability", "group_probability"))
POKE_FIELDS = frozenset(("enabled", "trigger_probability", "replies", "back_probability", "back_times",
                         "model_reply_enabled", "model_reply_probability",
                         "context_reply_enabled", "context_delay_seconds",
                         "poke_response_mode", "poke_decision_engine",
                         "super_poke_enabled", "super_poke_probability",
                         "super_poke_times", "super_poke_cooldown_seconds",
                         "super_poke_back_only_enabled",
                         "super_poke_trigger_mode",
                         "tool_max_times", "tool_rate_limit_per_min",
                         "poke_pacing_min_ms", "poke_pacing_max_ms"))
FORWARD_FIELDS = frozenset(("max_forwards", "max_nodes", "max_depth", "parse_nested"))
TOOL_RESULT_LIMITS = {
    "tool_result_compaction_min_chars": (100, 100_000),
    "tool_result_compaction_max_chars": (120, 8_000),
}
GROUP_TOOL_BUDGET_FIELDS = frozenset(("group_max_tool_steps", "group_tool_discovery_enabled",
                                      "tool_result_compaction_preset", "tool_result_compaction_enabled",
                                      *TOOL_RESULT_LIMITS))
TOOL_RESULT_COMPACTION_PRESETS = ("off", "conservative_lossless")
QQ_REACTION_FIELDS = frozenset((
    "enabled",
    "semantics_mode",
    "emoji_id",
    "scope",
    "channel_scope",
    "clear_after_reply",
    "picker_mode",
    "turn_note_enabled",
))
QQ_REACTION_SCOPES = frozenset(("all", "companion"))
QQ_REACTION_SEMANTICS_MODES = frozenset(("auto", "emotional_keep", "processing_ack", "keep", "ack", "indicator"))
QQ_REACTION_CHANNEL_SCOPES = frozenset(("group_only", "all"))
QQ_EMOJI_REACT_FIELDS = frozenset((
    "max_per_turn",
    "max_per_message",
    "max_messages_per_turn",
    "group_rate_limit_per_min",
    "pacing_min_ms",
    "pacing_max_ms",
    "allow_private",
))
QQ_EMOJI_REACT_INT_BOUNDS = {
    "max_per_turn": (QQ_EMOJI_MIN_PER_TURN, QQ_EMOJI_MAX_PER_TURN),
    "max_per_message": (QQ_EMOJI_MIN_PER_MESSAGE, QQ_EMOJI_MAX_PER_MESSAGE),
    "max_messages_per_turn": (QQ_EMOJI_MIN_MESSAGES_PER_TURN, QQ_EMOJI_MAX_MESSAGES_PER_TURN),
    "group_rate_limit_per_min": (QQ_EMOJI_MIN_GROUP_RATE_LIMIT, QQ_EMOJI_MAX_GROUP_RATE_LIMIT),
    "pacing_min_ms": (QQ_EMOJI_MIN_PACING_MS, QQ_EMOJI_MAX_PACING_MS),
    "pacing_max_ms": (QQ_EMOJI_MIN_PACING_MS, QQ_EMOJI_MAX_PACING_MS),
}
# Laya Control Center runtime knobs: flat API key -> (config section, config key, kind, low, high, default).
# kind: "bool" | "enum" (string in low tuple) | "unit" (float in [low, high]) | "open_unit" (float in (low, high]) | "int" (int in [low, high]).
LAYA_RUNTIME_SPECS = {
    "post_reply_sticker_enabled": ("runtime", "post_reply_sticker_enabled", "bool", None, None, False),
    "post_reply_sticker_min_score": ("runtime", "post_reply_sticker_min_score", "unit", 0.0, 1.0, 0.74),
    "post_reply_sticker_probability": ("runtime", "post_reply_sticker_probability", "unit", 0.0, 1.0, 0.38),
    "post_reply_sticker_placement_mode": (
        "runtime",
        "post_reply_sticker_placement_mode",
        "enum",
        ("after_text", "natural_mixed"),
        None,
        "after_text",
    ),
    "post_reply_sticker_inline_after_text": (
        "runtime",
        "post_reply_sticker_inline_after_text",
        "bool",
        None,
        None,
        False,
    ),
    "post_reply_sticker_context_borrow_enabled": (
        "runtime",
        "post_reply_sticker_context_borrow_enabled",
        "bool",
        None,
        None,
        False,
    ),
    "post_reply_sticker_aesthetic_gate_enabled": (
        "runtime",
        "post_reply_sticker_aesthetic_gate_enabled",
        "bool",
        None,
        None,
        True,
    ),
    "post_reply_sticker_aesthetic_min_alignment": (
        "runtime",
        "post_reply_sticker_aesthetic_min_alignment",
        "unit",
        0.0,
        1.0,
        0.32,
    ),
    "semantic_debounce_maximum_wait_ms": ("private_debounce_semantic", "maximum_wait_ms", "int", 10, 120000, 15000),
    "semantic_debounce_threshold": ("private_debounce_semantic", "threshold", "open_unit", 0.0, 1.0, 0.8),
    "semantic_debounce_inference_timeout_ms": ("private_debounce_semantic", "inference_timeout_ms", "int", 10, 10000, 1500),
    "semantic_debounce_model_dir": ("private_debounce_semantic", "model_dir", "str", 0, 512, ""),
}
LAYA_RUNTIME_FIELDS = frozenset(LAYA_RUNTIME_SPECS)

# Model & runtime global knobs exposed for Smart Upgrade and lossless undo.
# section_name=None denotes a top-level plugin config key.
MODEL_RUNTIME_SPECS = {
    "background_streaming_policy": ("model", "background_streaming_policy", "enum", ("inherit", "on", "off"), None, "inherit"),
    "background_reasoning_policy": ("model", "background_reasoning_policy", "enum", ("inherit", "smart", "low", "off"), None, "inherit"),
    "background_temperature_locked": ("model", "background_temperature_locked", "bool", None, None, False),
    "thinking_empty_reply_continuation_enabled": ("model", "thinking_empty_reply_continuation_enabled", "bool", None, None, True),
    "trim_historical_reasoning": (None, "trim_historical_reasoning", "bool", None, None, True),
    "trim_signed_historical_reasoning": (None, "trim_signed_historical_reasoning", "bool", None, None, False),
    "keep_recent_reasoning_turns": (None, "keep_recent_reasoning_turns", "int", 0, 20, 0),
    "layered_image_decay_enabled": ("media", "layered_image_decay_enabled", "bool", None, None, True),
    "layered_image_active_max_edge": ("media", "layered_image_active_max_edge", "int", 256, 1024, 640),
    "group_vision_thinking_effort": ("media", "group_vision_thinking_effort", "enum", ("follow", "off", "minimal", "low", "medium", "high"), None, "minimal"),
    "pre_first_token_steering_enabled": ("runtime", "pre_first_token_steering_enabled", "bool", None, None, True),
    "tool_result_epoch_min_chars": ("runtime", "tool_result_epoch_min_chars", "int", 0, 500_000, 24000),
    "tool_result_epoch_min_items": ("runtime", "tool_result_epoch_min_items", "int", 0, 200, 6),
    "async_subagent_research_enabled": ("runtime", "async_subagent_research_enabled", "bool", None, None, True),
    "async_subagent_max_concurrent": ("runtime", "async_subagent_max_concurrent", "int", 1, 8, 3),
    "async_subagent_timeout_seconds": ("runtime", "async_subagent_timeout_seconds", "int", 15, 600, 180),
    "async_subagent_max_steps": ("runtime", "async_subagent_max_steps", "int", 1, 20, 8),
    "self_profile_proactive_enabled": ("self_profile", "proactive_enabled", "bool", None, None, False),
    "self_profile_allow_avatar": ("self_profile", "allow_avatar", "bool", None, None, False),
    "self_profile_allow_signature": ("self_profile", "allow_signature", "bool", None, None, False),
    "self_profile_allow_nickname": ("self_profile", "allow_nickname", "bool", None, None, False),
    "self_profile_allow_group_card": ("self_profile", "allow_group_card", "bool", None, None, False),
    "sqlite_low_io": ("storage", "sqlite_low_io", "bool", None, None, False),
}
GROUP_BANTER_FAST_PATH_SPECS = {
    "group_banter_fast_path_enabled": ("runtime", "group_banter_fast_path_enabled", "bool", None, None, False),
    "group_banter_fast_path_provider_id": ("runtime", "group_banter_fast_path_provider_id", "str", 0, 256, ""),
    "group_banter_fast_path_thinking_mode": (
        "runtime",
        "group_banter_fast_path_thinking_mode",
        "enum",
        ("inherit", "low", "minimal", "off"),
        None,
        "inherit",
    ),
    "group_banter_fast_path_max_turns": ("runtime", "group_banter_fast_path_max_turns", "int", 12, 60, 30),
}
KV_HISTORY_COMPACTION_SPECS = {
    "kv_history_compaction_enabled": ("runtime", "kv_history_compaction_enabled", "bool", None, None, False),
    "kv_history_compaction_private_enabled": ("runtime", "kv_history_compaction_private_enabled", "bool", None, None, False),
    "kv_history_compaction_group_enabled": ("runtime", "kv_history_compaction_group_enabled", "bool", None, None, False),
    "kv_history_compaction_mode": ("runtime", "kv_history_compaction_mode", "enum", ("warm_llm", "extractive"), None, "warm_llm"),
    "kv_history_compaction_trigger_ratio": ("runtime", "kv_history_compaction_trigger_ratio", "unit", 0.3, 0.95, 0.75),
    "kv_history_compaction_provider_id": ("runtime", "kv_history_compaction_provider_id", "str", 0, 256, ""),
    "kv_history_compaction_timeout_seconds": ("runtime", "kv_history_compaction_timeout_seconds", "unit", 5.0, 180.0, 45.0),
    "kv_history_compaction_private_max_messages": ("runtime", "kv_history_compaction_private_max_messages", "int", 0, 2000, 0),
    "kv_history_compaction_private_max_chars": ("runtime", "kv_history_compaction_private_max_chars", "int", 0, 4_000_000, 0),
    "kv_history_compaction_group_max_messages": ("runtime", "kv_history_compaction_group_max_messages", "int", 0, 2000, 0),
    "kv_history_compaction_group_max_chars": ("runtime", "kv_history_compaction_group_max_chars", "int", 0, 4_000_000, 0),
    "kv_history_compaction_max_messages": ("runtime", "kv_history_compaction_max_messages", "int", 2, 500, 40),
    "kv_history_compaction_max_chars": ("runtime", "kv_history_compaction_max_chars", "int", 500, 500_000, 24000),
    "kv_history_compaction_step_ratio": ("runtime", "kv_history_compaction_step_ratio", "unit", 0.05, 0.80, 0.20),
}
_KV_COMPACTION_SCOPE_KEYS = (
    "kv_history_compaction_group_enabled",
    "kv_history_compaction_private_enabled",
)

# Smart Upgrade exposes a subset of the same controls as the dedicated editors.
MODEL_RUNTIME_SPECS.update({
    name: GROUP_BANTER_FAST_PATH_SPECS[name] for name in (
        "group_banter_fast_path_enabled", "group_banter_fast_path_thinking_mode", "group_banter_fast_path_max_turns",
    )
})
MODEL_RUNTIME_SPECS.update({
    name: KV_HISTORY_COMPACTION_SPECS[name] for name in (
        *_KV_COMPACTION_SCOPE_KEYS, "kv_history_compaction_mode", "kv_history_compaction_trigger_ratio",
    )
})
_KV_MASTER = "kv_history_compaction_enabled"
_MODEL_EDIT_SPECS = {**MODEL_RUNTIME_SPECS, _KV_MASTER: KV_HISTORY_COMPACTION_SPECS[_KV_MASTER]}
_RUNTIME_EDITORS = {
    "model_runtime": _MODEL_EDIT_SPECS,
    "group_banter_fast_path": GROUP_BANTER_FAST_PATH_SPECS,
    "kv_history_compaction": KV_HISTORY_COMPACTION_SPECS,
}
RESETTABLE_HOST_GROUPS = frozenset((
    "voice",
    "poke",
    "group_tool_budget",
    "group_banter_fast_path",
    "kv_history_compaction",
    "qq_pre_reply_reaction",
    "qq_emoji_react",
    "laya_runtime",
    "model_runtime",
))


def _sync_kv_compaction_master_flag(candidate, *, touched_fields, explicit_master=False):
    """Keep legacy ``kv_history_compaction_enabled`` aligned with private/group toggles."""
    if explicit_master or touched_fields.isdisjoint(_KV_COMPACTION_SCOPE_KEYS):
        return
    runtime_section = candidate.setdefault("runtime", {})
    if type(runtime_section) is not dict:
        raise TaskError("host_options_invalid", "the runtime settings section has an invalid shape")
    group_on = runtime_section.get("kv_history_compaction_group_enabled") is True
    private_on = runtime_section.get("kv_history_compaction_private_enabled") is True
    runtime_section["kv_history_compaction_enabled"] = bool(group_on or private_on)


_POKE_POLICY_FIELDS = frozenset(f.name for f in dataclass_fields(PokePolicy))
_EXTENDED_POKE_TRIGGER_MODES = frozenset(("laya_semantic", "hybrid", "probability"))


def _validate_and_parse_poke(raw_poke):
    if raw_poke is None:
        raw_poke = {}
    if type(raw_poke) is not dict:
        raise ValueError("poke settings must be a mapping")
    if set(raw_poke) - POKE_FIELDS:
        raise ValueError("poke settings contain unknown fields")
    back_only = raw_poke.get("super_poke_back_only_enabled", False)
    trigger_mode = raw_poke.get("super_poke_trigger_mode", "laya_semantic")
    tool_max = raw_poke.get("tool_max_times", 5)
    tool_rate = raw_poke.get("tool_rate_limit_per_min", 12)
    pace_min = raw_poke.get("poke_pacing_min_ms", 350)
    pace_max = raw_poke.get("poke_pacing_max_ms", 700)
    if (
        type(back_only) is not bool
        or type(trigger_mode) is not str
        or trigger_mode not in _EXTENDED_POKE_TRIGGER_MODES
        or type(tool_max) is not int or not 0 <= tool_max <= 50
        or type(tool_rate) is not int or not 0 <= tool_rate <= 300
        or type(pace_min) is not int or not 100 <= pace_min <= 2000
        or type(pace_max) is not int or not 100 <= pace_max <= 3000
        or pace_min > pace_max
    ):
        raise ValueError("extended poke settings are invalid")
    core_section = {k: v for k, v in raw_poke.items() if k in _POKE_POLICY_FIELDS}
    try:
        return PokePolicy.parse(core_section)
    except ValueError:
        # Compat guard when reading/saving widened tool_max_times (0=unlimited, 1..50)
        # or tool_rate_limit_per_min (0..300) against older PokePolicy.parse bounds.
        if tool_max == 0 or tool_max > 5 or tool_rate > 60:
            compat = dict(core_section)
            if "tool_max_times" in compat:
                compat["tool_max_times"] = 5
            if "tool_rate_limit_per_min" in compat:
                compat["tool_rate_limit_per_min"] = min(60, max(0, tool_rate))
            return PokePolicy.parse(compat)
        raise


def _spec_runtime_view(config, specs):
    """Read typed knobs declared in a spec map; malformed stored values fall back to defaults."""
    view = {}
    for name, (section_name, key, kind, low, high, default) in specs.items():
        if section_name is None:
            value = config.get(key, default)
        else:
            section = config.get(section_name)
            value = section.get(key, default) if isinstance(section, dict) else default
        if not _laya_runtime_value_ok(kind, value, low, high):
            value = default
        view[name] = float(value) if kind in ("unit", "open_unit") else value
    return view


def _spec_override_fields(config, specs):
    return sorted(
        name for name, (section_name, key, *_) in specs.items()
        if (key in config if section_name is None else (isinstance(config.get(section_name), dict) and key in config[section_name]))
    )


def _laya_runtime_value_ok(kind, value, low, high):
    if kind == "bool":
        return type(value) is bool
    if kind == "enum":
        return type(value) is str and value in low
    if kind == "int":
        return type(value) is int and low <= value <= high
    if kind == "str":
        return type(value) is str and low <= len(value) <= high
    if type(value) not in (int, float) or not isfinite(value):
        return False
    return (low < value <= high) if kind == "open_unit" else (low <= value <= high)


def _laya_runtime_view(config):
    """Read the Laya runtime knobs; malformed stored values fall back to their defaults."""
    return _spec_runtime_view(config, LAYA_RUNTIME_SPECS)


def _model_runtime_view(config):
    """Read model & runtime knobs exposed to Smart Upgrade and host options."""
    return _spec_runtime_view(config, _MODEL_EDIT_SPECS)


def _apply_live_semantic_debounce(controller):
    """Push saved semantic-debounce knobs into the plugin's cached private debounce manager."""
    from .private_semantic_debounce import apply_semantic_debounce_options

    options = controller.config.get("private_debounce_semantic")
    seen = set()
    for owner in (getattr(controller, "plugin", None),
                  getattr(getattr(controller, "save_plugin_config", None), "__self__", None)):
        if owner is None or id(owner) in seen:
            continue
        seen.add(id(owner))
        manager = getattr(owner, "_private_debounce", None)
        if manager is not None:
            try:
                apply_semantic_debounce_options(manager, options)
            except Exception:
                # Best effort: the saved config is authoritative and a reload re-reads it.
                pass


def _document(raw, *, allow_reset=False):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate field")
            result[key] = value
        return result

    value = json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
                       parse_constant=lambda _: (_ for _ in ()).throw(ValueError("nonfinite value")))
    if type(value) is not dict or set(value) - ({"reset"} if allow_reset else set()) != {"edit_token", "changes"}:
        raise ValueError("unexpected fields")
    reset = value.get("reset", [])
    if (type(value["edit_token"]) is not str or len(value["edit_token"]) != 64
            or type(value["changes"]) is not dict or type(reset) is not list
            or (not value["changes"] and not reset) or any(type(key) is not str for key in reset)
            or set(reset).intersection(value["changes"]) or len(set(reset)) != len(reset)):
        raise ValueError("invalid edit token or changes")
    return value


class HostOptionsWebAPI:
    """Keep this narrow write surface separate from arbitrary plugin config edits."""

    def __init__(self, controller):
        self.controller = controller

    def routes(self):
        return [(PREFIX, self.status, ["GET"], "Read host-wide settings"),
                (PREFIX + "/voice", self.voice, ["POST"], "Save host voice defaults"),
                (PREFIX + "/poke", self.poke, ["POST"], "Save received-poke replies"),
                (PREFIX + "/forward_intake", self.forward_intake, ["POST"], "Save forward intake limits"),
                (PREFIX + "/group_tool_budget", self.group_tool_budget, ["POST"], "Save group tool step cap"),
                (PREFIX + "/group_banter_fast_path", self.group_banter_fast_path, ["POST"],
                 "Save group banter fast-path settings"),
                (PREFIX + "/qq_pre_reply_reaction", self.qq_pre_reply_reaction, ["POST"],
                 "Save QQ pre-reply reaction settings"),
                (PREFIX + "/qq_emoji_react", self.qq_emoji_react, ["POST"],
                 "Save QQ emoji react tool settings"),
                (PREFIX + "/laya_runtime", self.laya_runtime, ["POST"],
                 "Save Laya Control Center runtime thresholds"),
                (PREFIX + "/model_runtime", self.model_runtime, ["POST"],
                 "Save model and runtime defaults"),
                (PREFIX + "/kv_history_compaction", self.kv_history_compaction, ["POST"],
                 "Save KV-cache warm history compaction settings"),
                (PREFIX + "/balance", self.balance_status, ["GET"], "Read service balance source status"),
                (PREFIX + "/balance", self.balance, ["POST"], "Save service balance source"),
                (PREFIX + "/balance/test", self.balance_test, ["POST"], "Test a service balance source"),
                (PREFIX + "/weather", self.weather_status, ["GET"], "Read host weather source settings"),
                (PREFIX + "/weather", self.weather, ["POST"], "Save host weather source settings")]

    def _operator(self):
        username = current_request_username(request)
        if type(username) is not str or not username.strip() or username.startswith("api_key:"):
            raise TaskError("dashboard_identity_required", "sign in to the AstrBot Dashboard")
        if request.query:
            raise TaskError("host_options_request_invalid", "host settings do not accept query overrides")
        controller = self.controller
        if getattr(controller, "_terminated", False):
            raise TaskError("staging_host_terminated", "plugin is stopped")
        if controller.runtime is None:
            raise TaskError("staging_not_initialized", "load the V2 profile first")
        return require_management_operator(controller.runtime, username, at=controller.now())

    @staticmethod
    def _config_group(config, name):
        value = config.get(name, {})
        if type(value) is not dict:
            raise TaskError("host_options_invalid", "a host settings section has an invalid shape")
        return value

    def _view(self):
        config = self.controller.config
        if not isinstance(config, dict):
            raise TaskError("host_options_unavailable", "the plugin settings cannot be read here")
        voice_config = self._config_group(config, "voice_reply")
        voice_defaults = asdict(VoiceReplyPolicy())
        voice_values = {key: voice_config.get(key, default) for key, default in voice_defaults.items()}
        try:
            policy = VoiceReplyPolicy(**voice_values)
            voice_switches = {key: voice_config.get(key, False) for key in VOICE_SWITCHES}
            if any(type(value) is not bool for value in voice_switches.values()):
                raise ValueError("voice switches must be boolean")
            poke_policy, raw_poke = read_stored_poke(config.get("poke"))
            runtime_config = self._config_group(config, "runtime")
            defaults = ForwardIntakePolicy()
            forward_policy = ForwardIntakePolicy(
                max_forwards=runtime_config.get("forward_max_forwards", defaults.max_forwards),
                max_nodes=runtime_config.get("forward_max_nodes", defaults.max_nodes),
                max_depth=runtime_config.get("forward_max_depth", defaults.max_depth),
                parse_nested=runtime_config.get("forward_parse_nested", defaults.parse_nested),
            )
            raw_group_steps = runtime_config.get("group_max_tool_steps", DEFAULT_GROUP_MAX_TOOL_STEPS)
            if type(raw_group_steps) is not int or not 0 <= raw_group_steps <= GROUP_MAX_TOOL_STEPS_MAX:
                raise ValueError("group_max_tool_steps must be an integer within supported range")
            # Mirror settings.parse_runtime_compaction_settings: anything
            # other than an exact true / "conservative_lossless" behaves as off, so a
            # hand-edited config never takes the whole host-options page down.
            discovery = runtime_config.get("group_tool_discovery_enabled", False) is True
            raw_compaction = runtime_config.get("tool_result_compaction_preset", "off")
            compaction = ("conservative_lossless"
                          if isinstance(raw_compaction, str)
                          and raw_compaction.strip().lower() == "conservative_lossless" else "off")
            tool = parse_runtime_compaction_settings(config).tool_result
            group_tool_budget = {"group_max_tool_steps": raw_group_steps,
                                 "group_tool_discovery_enabled": discovery,
                                 "tool_result_compaction_enabled": tool.enabled,
                                 "tool_result_compaction_min_chars": tool.threshold_chars,
                                 "tool_result_compaction_max_chars": tool.max_condensed_chars,
                                 "tool_result_compaction_preset": compaction}
        except (TaskError, TypeError, ValueError) as error:
            raise TaskError("host_options_invalid", "check the host voice, received-poke and forward settings") from error

        voice = {**voice_switches, "probability": policy.probability,
                 "private_probability": policy.private_probability,
                 "group_probability": policy.group_probability}
        poke = {"enabled": poke_policy.enabled, "trigger_probability": poke_policy.trigger_probability,
                "replies": list(poke_policy.replies), "back_probability": poke_policy.back_probability,
                "back_times": poke_policy.back_times, "model_reply_enabled": poke_policy.model_reply_enabled,
                "model_reply_probability": poke_policy.model_reply_probability,
                "context_reply_enabled": poke_policy.context_reply_enabled,
                "context_delay_seconds": poke_policy.context_delay_seconds,
                "poke_response_mode": poke_policy.poke_response_mode,
                "poke_decision_engine": poke_policy.poke_decision_engine,
                "super_poke_enabled": poke_policy.super_poke_enabled,
                "super_poke_probability": poke_policy.super_poke_probability,
                "super_poke_times": poke_policy.super_poke_times,
                "super_poke_cooldown_seconds": poke_policy.super_poke_cooldown_seconds,
                "super_poke_back_only_enabled": getattr(
                    poke_policy, "super_poke_back_only_enabled",
                    bool(raw_poke.get("super_poke_back_only_enabled", False)),
                ),
                "super_poke_trigger_mode": getattr(
                    poke_policy, "super_poke_trigger_mode",
                    raw_poke.get("super_poke_trigger_mode", "laya_semantic")
                    if raw_poke.get("super_poke_trigger_mode") in ("laya_semantic", "hybrid", "probability")
                    else "laya_semantic",
                ),
                "tool_max_times": (
                    raw_poke["tool_max_times"]
                    if type(raw_poke.get("tool_max_times")) is int and 0 <= raw_poke["tool_max_times"] <= 50
                    else getattr(poke_policy, "tool_max_times", 5)
                ),
                "tool_rate_limit_per_min": (
                    raw_poke["tool_rate_limit_per_min"]
                    if type(raw_poke.get("tool_rate_limit_per_min")) is int and 0 <= raw_poke["tool_rate_limit_per_min"] <= 300
                    else getattr(poke_policy, "tool_rate_limit_per_min", 12)
                ),
                "poke_pacing_min_ms": getattr(
                    poke_policy, "poke_pacing_min_ms",
                    raw_poke.get("poke_pacing_min_ms", 350)
                    if type(raw_poke.get("poke_pacing_min_ms")) is int else 350,
                ),
                "poke_pacing_max_ms": getattr(
                    poke_policy, "poke_pacing_max_ms",
                    raw_poke.get("poke_pacing_max_ms", 700)
                    if type(raw_poke.get("poke_pacing_max_ms")) is int else 700,
                )}
        forward_intake = asdict(forward_policy)
        raw_qq_reaction = self._config_group(config, "qq_pre_reply_reaction")
        parsed_qq_reaction = read_qq_pre_reply_reaction_settings({"qq_pre_reply_reaction": raw_qq_reaction})
        qq_pre_reply_reaction = {
            "enabled": parsed_qq_reaction["enabled"],
            "semantics_mode": parsed_qq_reaction["semantics_mode"],
            "emoji_id": parsed_qq_reaction["emoji_id"],
            "scope": parsed_qq_reaction["scope"],
            "channel_scope": parsed_qq_reaction["channel_scope"],
            "clear_after_reply": parsed_qq_reaction["clear_after_reply"],
            "picker_mode": parsed_qq_reaction["picker_mode"],
            "supported_picker_modes": list(QQ_REACTION_PICKER_MODES),
            "turn_note_enabled": parsed_qq_reaction["turn_note_enabled"],
        }
        raw_qq_emoji_react = self._config_group(config, "qq_emoji_react")
        qq_emoji_react = read_qq_emoji_react_settings({"qq_emoji_react": raw_qq_emoji_react})
        laya_runtime = _laya_runtime_view(config)
        model_runtime = _model_runtime_view(config)
        group_banter_fast_path = _spec_runtime_view(config, GROUP_BANTER_FAST_PATH_SPECS)
        kv_history_compaction = _spec_runtime_view(config, KV_HISTORY_COMPACTION_SPECS)
        overrides = {
            "voice": sorted(VOICE_FIELDS.intersection(voice_config)),
            "poke": sorted(POKE_FIELDS.intersection(raw_poke)),
            "qq_pre_reply_reaction": sorted(QQ_REACTION_FIELDS.intersection(raw_qq_reaction)),
            "qq_emoji_react": sorted(QQ_EMOJI_REACT_FIELDS.intersection(raw_qq_emoji_react)),
            "group_tool_budget": sorted(GROUP_TOOL_BUDGET_FIELDS.intersection(runtime_config)),
            "group_banter_fast_path": _spec_override_fields(config, GROUP_BANTER_FAST_PATH_SPECS),
            "kv_history_compaction": _spec_override_fields(config, KV_HISTORY_COMPACTION_SPECS),
            "laya_runtime": _spec_override_fields(config, LAYA_RUNTIME_SPECS),
            "model_runtime": _spec_override_fields(config, _MODEL_EDIT_SPECS),
        }
        raw_dsh = config.get("dsh_tasks")
        dsh_tasks = {"enabled": isinstance(raw_dsh, dict) and raw_dsh.get("enabled") is True}
        installation_id = self.controller.runtime.installation_id
        balance_config = self._config_group(config, "service_balance")
        balance_key = balance_config.get("api_key", "")
        balance_url = balance_config.get("url", "")
        balance_user_id = balance_config.get("user_id", "")
        balance_divisor = balance_config.get("value_divisor", NEWAPI_DEFAULT_DIVISOR)
        if (type(balance_key) is not str or type(balance_url) is not str
                or type(balance_user_id) is not str or type(balance_divisor) not in (str, int, float)):
            raise TaskError("host_options_invalid", "the service balance settings have an invalid shape")
        try:
            port = configured_balance_port(config, context=getattr(self.controller, "context", None))
            source = configured_balance_source(config)
        except (ValueError, TypeError, KeyError, UnicodeError, OverflowError):
            port = None
            source = configured_balance_source(config)
            balance_state = "invalid"
        else:
            balance_state = "configured" if port is not None else "not_configured"
        plugin_source = bool(source and source["source"] == "plugin")
        balance = {"source": source["source"] if source else "none",
                   "source_state": balance_state,
                   "provider": ("script" if balance_config.get("advanced_enabled") else "newapi")
                       if plugin_source else getattr(port, "provider", "newapi"),
                   "url": balance_url if plugin_source else "",
                   "user_id": balance_user_id if plugin_source else "",
                   "value_divisor": str(balance_divisor) if plugin_source else NEWAPI_DEFAULT_DIVISOR,
                   "has_api_key": bool(balance_key),
                   "api_key_hint": mask_secret(balance_key) if balance_key else "",
                   **balance_provider_choices(getattr(self.controller, "context", None)),
                   "advanced_from_astrbot": balance_config.get("advanced_from_astrbot", False),
                   "advanced_provider_id": balance_config.get("advanced_provider_id", ""),
                   "advanced_enabled": balance_config.get("advanced_enabled", False),
                   "advanced_base_url": balance_config.get("advanced_base_url", ""),
                   "advanced_script": balance_config.get("advanced_script", ""),
                   "has_advanced_api_key": bool(balance_config.get("advanced_api_key")),
                   "advanced_api_key_hint": mask_secret(balance_config.get("advanced_api_key", "")),
                   "has_advanced_access_token": bool(balance_config.get("advanced_access_token")),
                   "advanced_access_token_hint": mask_secret(balance_config.get("advanced_access_token", "")),
                   "advanced_user_id": balance_config.get("advanced_user_id", ""),
                   "has_advanced_proxy_url": bool(balance_config.get("advanced_proxy_url")),
                   "advanced_proxy_url_hint": mask_proxy_url(balance_config.get("advanced_proxy_url", "")),
                   "edit_token": digest([installation_id, "service_balance", balance_config])}
        return {"voice_reply": voice, "poke": poke, "forward_intake": forward_intake,
                "group_tool_budget": group_tool_budget,
                "group_banter_fast_path": group_banter_fast_path,
                "qq_pre_reply_reaction": qq_pre_reply_reaction,
                "qq_emoji_react": qq_emoji_react,
                "service_balance": balance,
                "laya_runtime": laya_runtime,
                "model_runtime": model_runtime,
                "kv_history_compaction": kv_history_compaction,
                "dsh_tasks": dsh_tasks,
                "forward_bounds": {"max_forwards": MAX_FORWARDS, "max_nodes": MAX_NODES, "max_depth": MAX_DEPTH},
                "override_fields": overrides,
                "group_tool_budget_bounds": {"max_steps": GROUP_MAX_TOOL_STEPS_MAX},
                "edit_tokens": {"voice": digest([installation_id, "voice_reply", voice, overrides["voice"]]),
                                "poke": digest([installation_id, "poke", poke, overrides["poke"]]),
                                "forward_intake": digest([installation_id, "forward_intake", forward_intake]),
                                "group_tool_budget": digest([installation_id, "group_tool_budget", group_tool_budget,
                                                             overrides["group_tool_budget"]]),
                                "group_banter_fast_path": digest([installation_id, "group_banter_fast_path",
                                                                  group_banter_fast_path,
                                                                  overrides["group_banter_fast_path"]]),
                                "kv_history_compaction": digest([installation_id, "kv_history_compaction",
                                                                 kv_history_compaction,
                                                                 overrides["kv_history_compaction"]]),
                                "qq_pre_reply_reaction": digest([installation_id, "qq_pre_reply_reaction",
                                                                 qq_pre_reply_reaction,
                                                                 overrides["qq_pre_reply_reaction"]]),
                                "qq_emoji_react": digest([installation_id, "qq_emoji_react", qq_emoji_react,
                                                          overrides["qq_emoji_react"]]),
                                "laya_runtime": digest([installation_id, "laya_runtime", laya_runtime,
                                                        overrides["laya_runtime"]]),
                                "model_runtime": digest([installation_id, "model_runtime", model_runtime,
                                                         overrides["model_runtime"]]),
                                "balance": balance["edit_token"]},
                "apply_modes": {"voice": "restart_host", "poke": "immediate",
                                "forward_intake": "immediate_next_input",
                                "group_tool_budget": "immediate_next_input",
                                "group_banter_fast_path": "immediate_next_input",
                                "kv_history_compaction": "immediate_next_input",
                                "qq_pre_reply_reaction": "immediate",
                                "qq_emoji_react": "immediate",
                                "laya_runtime": "immediate_next_input",
                                "model_runtime": "immediate_next_input",
                                "balance": "immediate"}}

    def read_balance_config_cached(self, *, bypass_cache: bool = False):
        if not bypass_cache:
            hit, cached = cache_get(self.controller, "balance_config", "balance")
            if hit:
                return cached
        view = self._view()
        payload = {
            "service_balance": view["service_balance"],
            "edit_tokens": {"balance": view["edit_tokens"]["balance"]},
        }
        cache_set(self.controller, "balance_config", "balance", payload)
        return payload

    async def _run(self, group):
        from .web_api import outcome_response

        try:
            if group in {"weather_status", "status", "balance_status"}:
                username = current_request_username(request)
                if type(username) is not str or not username.strip() or username.startswith("api_key:"):
                    raise TaskError("dashboard_identity_required", "sign in to the AstrBot Dashboard")
                if request.query:
                    raise TaskError("host_options_request_invalid", "host settings do not accept query overrides")
                controller = self.controller
                async with controller._control_lock:
                    if getattr(controller, "_terminated", False):
                        raise TaskError("staging_host_terminated", "plugin is stopped")
                    runtime = controller.runtime
                    if runtime is None:
                        raise TaskError("staging_not_initialized", "load the V2 profile first")
                    at = controller.now()

                def _read_options():
                    require_management_operator(runtime, username, at=at)
                    if group == "weather_status":
                        return Outcome.success(WeatherHostSettings(controller).view())
                    if group == "balance_status":
                        hit, cached = cache_get(controller, "balance_config", "view")
                        if hit:
                            return Outcome.success(cached)
                        view = self._view()
                        cache_set(controller, "balance_config", "view", view)
                        return Outcome.success(view)
                    return Outcome.success(self._view())

                result = await asyncio.to_thread(_read_options)
                return outcome_response(result)
            pending_low_io_config = None
            async with self.controller._control_lock:
                operator = self._operator()
                raw = await request.body()
                if len(raw) > (65536 if group == "balance" else 8192):
                    raise ValueError("request is too large")
                data = _document(raw, allow_reset=group in RESETTABLE_HOST_GROUPS)
                result = Outcome.success(WeatherHostSettings(self.controller).configure(data)
                    if group == "weather" else self._configure(operator, group, data))
                cache_keys = ("model", "balance_config", "native_perception") if group == "model_runtime" else ("balance_config", "native_perception")
                invalidate_perception_cache(self.controller, *cache_keys)
                if group == "model_runtime" and (
                    "sqlite_low_io" in data.get("changes", {})
                    or "sqlite_low_io" in data.get("reset", ())
                ):
                    pending_low_io_config = deepcopy(dict(self.controller.config))
            if pending_low_io_config is not None:
                try:
                    from .tuning_api import apply_host_performance_tuning
                    await asyncio.to_thread(
                        apply_host_performance_tuning,
                        self.controller,
                        config=pending_low_io_config,
                    )
                except Exception:
                    logger.warning("[CompanionV2] 模型运行时保存低 IO 开关后热应用 SQLite 调优失败", exc_info=True)
            return outcome_response(result)
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return outcome_response(Outcome.failed("host_options_request_invalid", "check the host settings and retry"))
        except OSError:
            return outcome_response(Outcome.failed("host_options_save_failed", "the host settings could not be saved"))

    def _configure(self, operator, group, data):
        if group not in {"voice", "poke", "forward_intake", "group_tool_budget", "group_banter_fast_path", "kv_history_compaction",
                         "qq_pre_reply_reaction", "qq_emoji_react", "laya_runtime", "model_runtime", "balance"}:
            raise TaskError("host_options_request_invalid", "unknown host settings group")
        current = self._view()
        token = current["edit_tokens"][group]
        if data["edit_token"] != token:
            raise TaskError("host_options_conflict", "settings changed in another editor; reload before saving")
        changes = data["changes"]
        reset = data.get("reset", ())
        if group == "balance":
            return self._configure_balance(changes)
        if group == "laya_runtime":
            return self._configure_laya_runtime(changes, reset)
        if group in _RUNTIME_EDITORS:
            return self._configure_runtime_fields(group, changes, reset)
        allowed = {"voice": VOICE_FIELDS, "poke": POKE_FIELDS,
                   "forward_intake": FORWARD_FIELDS,
                   "group_tool_budget": GROUP_TOOL_BUDGET_FIELDS,
                   "qq_pre_reply_reaction": QQ_REACTION_FIELDS,
                   "qq_emoji_react": QQ_EMOJI_REACT_FIELDS}[group]
        if set(changes).union(reset) - allowed:
            raise TaskError("host_options_request_invalid", "only the listed host settings can be changed here")

        candidate = deepcopy(dict(self.controller.config))
        if group == "qq_emoji_react":
            section = candidate.setdefault("qq_emoji_react", {})
            if type(section) is not dict:
                raise TaskError("host_options_invalid", "the QQ emoji react section has an invalid shape")
            for field in reset:
                section.pop(field, None)
            normalized_changes = {}
            for key, value in changes.items():
                if key == "allow_private":
                    if type(value) is not bool:
                        raise TaskError("host_options_invalid", "QQ emoji react allow_private must be boolean")
                    normalized_changes[key] = value
                elif key in QQ_EMOJI_REACT_INT_BOUNDS:
                    low, high = QQ_EMOJI_REACT_INT_BOUNDS[key]
                    if type(value) is not int or value < low or value > high:
                        raise TaskError(
                            "host_options_invalid",
                            f"QQ emoji react {key} must be an integer between {low} and {high}",
                        )
                    normalized_changes[key] = value
            baseline_after_reset = read_qq_emoji_react_settings({"qq_emoji_react": section})
            effective_min = normalized_changes.get("pacing_min_ms", baseline_after_reset["pacing_min_ms"])
            effective_max = normalized_changes.get("pacing_max_ms", baseline_after_reset["pacing_max_ms"])
            if effective_min > effective_max:
                raise TaskError("host_options_invalid", "QQ emoji react pacing_min_ms must not exceed pacing_max_ms")
            section.update(normalized_changes)
            save = getattr(self.controller, "save_plugin_config", None)
            if not callable(save):
                raise TaskError("host_options_save_unavailable", "restart with Dashboard configuration support")
            save(candidate)
            return {"saved": True, "apply_mode": "immediate", **self._view()}
        if group == "group_tool_budget":
            section = candidate.setdefault("runtime", {})
            if type(section) is not dict:
                raise TaskError("host_options_invalid", "the runtime settings section has an invalid shape")
            for field in reset:
                section.pop(field, None)
            if "group_max_tool_steps" in changes:
                steps = changes["group_max_tool_steps"]
                if type(steps) is not int or not 0 <= steps <= GROUP_MAX_TOOL_STEPS_MAX:
                    raise TaskError("host_options_invalid", "group_max_tool_steps must be an integer between 0 and 256")
                section["group_max_tool_steps"] = steps
            for key in ("group_tool_discovery_enabled", "tool_result_compaction_enabled"):
                if key in changes:
                    if type(changes[key]) is not bool:
                        raise TaskError("host_options_invalid", f"{key} must be boolean")
                    section[key] = changes[key]
            for key, (low, high) in TOOL_RESULT_LIMITS.items():
                if key in changes:
                    if type(changes[key]) is not int or not low <= changes[key] <= high:
                        raise TaskError("host_options_invalid", f"{key} must be an integer between {low} and {high}")
                    section[key] = changes[key]
            if "tool_result_compaction_preset" in changes:
                if changes["tool_result_compaction_preset"] not in TOOL_RESULT_COMPACTION_PRESETS:
                    raise TaskError("host_options_invalid",
                                    "tool_result_compaction_preset must be off or conservative_lossless")
                section["tool_result_compaction_preset"] = changes["tool_result_compaction_preset"]
                if (
                    changes["tool_result_compaction_preset"] == "conservative_lossless"
                    and "tool_result_compaction_enabled" not in changes
                    and section.get("tool_result_compaction_enabled") is False
                ):
                    section["tool_result_compaction_enabled"] = True
            elif (
                changes.get("tool_result_compaction_enabled") is False
                and isinstance(section.get("tool_result_compaction_preset"), str)
                and section["tool_result_compaction_preset"].strip().lower() == "conservative_lossless"
            ):
                section["tool_result_compaction_preset"] = "off"
            try:
                self._validate_host_settings(candidate)
            except (TaskError, TypeError, ValueError) as error:
                raise TaskError("host_options_invalid", "group tool step limit cannot be applied with the current host settings") from error
            save = getattr(self.controller, "save_plugin_config", None)
            if not callable(save):
                raise TaskError("host_options_save_unavailable", "restart with Dashboard configuration support")
            save(candidate)
            refresh = getattr(self.controller, "refresh_settings", None)
            if callable(refresh):
                refresh()
            settings_error = getattr(self.controller, "settings_error", None)
            if settings_error is not None:
                raise TaskError(settings_error.code, str(settings_error))
            return {"saved": True, "apply_mode": "immediate_next_input", **self._view()}
        if group == "qq_pre_reply_reaction":
            section = candidate.setdefault("qq_pre_reply_reaction", {})
            if type(section) is not dict:
                raise TaskError("host_options_invalid", "the QQ pre-reply reaction section has an invalid shape")
            for field in reset:
                section.pop(field, None)
            normalized_changes = {}
            for key, value in changes.items():
                if key in ("enabled", "clear_after_reply", "turn_note_enabled"):
                    if type(value) is not bool:
                        raise TaskError("host_options_invalid", "QQ reaction switches must be boolean")
                    normalized_changes[key] = value
                elif key == "emoji_id":
                    if type(value) is not int or value < 0 or value > 0x10FFFF:
                        raise TaskError("host_options_invalid", "QQ reaction emoji_id must be a valid non-negative integer")
                    normalized_changes[key] = value
                elif key == "scope":
                    if type(value) is not str or value not in QQ_REACTION_SCOPES:
                        raise TaskError("host_options_invalid", "QQ reaction scope must be all or companion")
                    normalized_changes[key] = value
                elif key == "channel_scope":
                    if type(value) is not str or value.strip().lower() not in QQ_REACTION_CHANNEL_SCOPES:
                        raise TaskError("host_options_invalid", "QQ reaction channel_scope must be group_only or all")
                    normalized_changes[key] = value.strip().lower()
                elif key == "semantics_mode":
                    if type(value) is not str or value.strip().lower() not in QQ_REACTION_SEMANTICS_MODES:
                        raise TaskError(
                            "host_options_invalid",
                            "QQ reaction semantics_mode must be auto, emotional_keep, or processing_ack",
                        )
                    cleaned_sem = value.strip().lower()
                    if cleaned_sem in ("emotional_keep", "keep"):
                        normalized_changes[key] = "emotional_keep"
                    elif cleaned_sem in ("processing_ack", "ack", "indicator"):
                        normalized_changes[key] = "processing_ack"
                    else:
                        normalized_changes[key] = "auto"
                elif key == "picker_mode":
                    cleaned = value.strip().lower() if type(value) is str else ""
                    if cleaned not in QQ_REACTION_PICKER_MODES and cleaned not in QQ_REACTION_PICKER_ALIASES:
                        raise TaskError("host_options_invalid", "QQ reaction picker_mode is unsupported")
                    normalized_changes[key] = normalize_picker_mode(cleaned)
            section.update(normalized_changes)
            apply_mode = "immediate"
            save = getattr(self.controller, "save_plugin_config", None)
            if not callable(save):
                raise TaskError("host_options_save_unavailable", "restart with Dashboard configuration support")
            save(candidate)
            return {"saved": True, "apply_mode": apply_mode, **self._view()}
        if group == "voice":
            section = candidate.setdefault("voice_reply", {})
            if type(section) is not dict:
                raise TaskError("host_options_invalid", "a host settings section has an invalid shape")
            for field in reset:
                section.pop(field, None)
            section.update(changes)
            if any(key in changes and type(changes[key]) is not bool for key in VOICE_SWITCHES):
                raise TaskError("host_options_invalid", "voice switches must be boolean")
            for key in ("probability", "private_probability", "group_probability"):
                if key not in changes:
                    continue
                value = changes[key]
                minimum = -1 if key != "probability" else 0
                if (type(value) not in (int, float) or not isfinite(value)
                        or not minimum <= value <= 1):
                    raise TaskError("host_options_invalid", "voice probabilities must be 0–1, or -1 to inherit")
            defaults = asdict(VoiceReplyPolicy())
            values = {key: section.get(key, default) for key, default in defaults.items()}
            try:
                VoiceReplyPolicy(**values)
            except (TypeError, ValueError) as error:
                raise TaskError("host_options_invalid", "check the host voice settings") from error
            apply_mode = "restart_host"
        else:
            if group == "poke":
                _, section = read_stored_poke(candidate.get("poke"))
                candidate["poke"] = section
                for field in reset:
                    section.pop(field, None)
                section.update(changes)
            else:
                section = candidate.setdefault("runtime", {})
                if type(section) is not dict:
                    raise TaskError("host_options_invalid", "the runtime settings section has an invalid shape")
                names = {"max_forwards": "forward_max_forwards", "max_nodes": "forward_max_nodes",
                         "max_depth": "forward_max_depth", "parse_nested": "forward_parse_nested"}
                section.update({names[key]: value for key, value in changes.items()})
                try:
                    policy = ForwardIntakePolicy(
                        max_forwards=section.get("forward_max_forwards", MAX_FORWARDS),
                        max_nodes=section.get("forward_max_nodes", DEFAULT_MAX_NODES),
                        max_depth=section.get("forward_max_depth", MAX_DEPTH),
                        parse_nested=section.get("forward_parse_nested", True),
                    )
                except (TaskError, TypeError, ValueError) as error:
                    raise TaskError("host_options_invalid", "forward limits must be integers within the structural ceilings") from error
                try:
                    self._validate_host_settings(candidate)
                except (TaskError, TypeError, ValueError) as error:
                    raise TaskError("host_options_invalid", "forward limits cannot be applied with the current host settings") from error
                apply_mode = "immediate_next_input"
            if group == "poke":
                try:
                    policy = _validate_and_parse_poke(section)
                except (TypeError, ValueError) as error:
                    raise TaskError("host_options_invalid", "check the received-poke replies, probabilities and back count") from error
                apply_mode = "immediate"

        save = getattr(self.controller, "save_plugin_config", None)
        if not callable(save):
            raise TaskError("host_options_save_unavailable", "restart with Dashboard configuration support")
        save(candidate)
        if group == "voice":
            refresh = getattr(self.controller, "refresh_settings", None)
            if callable(refresh):
                refresh()
            settings_error = getattr(self.controller, "settings_error", None)
            if settings_error is not None:
                raise TaskError(settings_error.code, str(settings_error))
        else:
            if group == "poke":
                self.controller.poke_policy = policy
            else:
                refresh = getattr(self.controller, "refresh_settings", None)
                if callable(refresh):
                    refresh()
                settings_error = getattr(self.controller, "settings_error", None)
                if settings_error is not None:
                    raise TaskError(settings_error.code, str(settings_error))
                settings = self.controller.settings
                policy = settings.forward_intake if hasattr(settings, "forward_intake") else settings.common.forward_intake
                for name in ("session", "last_session"):
                    session = getattr(self.controller, name, None)
                    bridge = getattr(session, "bridge", None)
                    if bridge is not None:
                        bridge.forward_intake = policy
        return {"saved": True, "apply_mode": apply_mode, **self._view()}

    def _configure_laya_runtime(self, changes, reset=()):
        if set(changes).union(reset) - LAYA_RUNTIME_FIELDS:
            raise TaskError("host_options_request_invalid", "only the listed Laya runtime settings can be changed here")
        candidate = deepcopy(dict(self.controller.config))
        for name in reset:
            section_name, key, *_ = LAYA_RUNTIME_SPECS[name]
            section = candidate.get(section_name)
            if type(section) is dict:
                section.pop(key, None)
        for name, value in changes.items():
            section_name, key, kind, low, high, _default = LAYA_RUNTIME_SPECS[name]
            if kind == "str" and isinstance(value, str):
                value = value.strip()
            if not _laya_runtime_value_ok(kind, value, low, high):
                bounds = (
                    "true or false" if kind == "bool"
                    else f"one of {', '.join(low)}" if kind == "enum"
                    else f"a string up to {high} chars" if kind == "str"
                    else f"an integer between {low} and {high}" if kind == "int"
                    else f"a number greater than {low} and at most {high}" if kind == "open_unit"
                    else f"a number between {low} and {high}"
                )
                raise TaskError("host_options_invalid", f"{name} must be {bounds}")
            section = candidate.setdefault(section_name, {})
            if type(section) is not dict:
                raise TaskError("host_options_invalid", f"the {section_name} settings section has an invalid shape")
            section[key] = float(value) if kind in ("unit", "open_unit") else value
        save = getattr(self.controller, "save_plugin_config", None)
        if not callable(save):
            raise TaskError("host_options_save_unavailable", "restart with Dashboard configuration support")
        save(candidate)
        refresh = getattr(self.controller, "refresh_settings", None)
        if callable(refresh):
            refresh()
        settings_error = getattr(self.controller, "settings_error", None)
        if settings_error is not None:
            raise TaskError(settings_error.code, str(settings_error))
        if any(LAYA_RUNTIME_SPECS[name][0] == "private_debounce_semantic" for name in set(changes).union(reset)):
            _apply_live_semantic_debounce(self.controller)
        return {"saved": True, "apply_mode": "immediate_next_input", **self._view()}

    def _configure_runtime_fields(self, group, changes, reset):
        specs = _RUNTIME_EDITORS[group]
        touched = set(changes).union(reset)
        if touched.difference(specs):
            raise TaskError("host_options_request_invalid", "only the listed settings can be changed here")
        candidate = deepcopy(dict(self.controller.config))
        runtime = candidate.get("runtime")
        before_master = isinstance(runtime, dict) and runtime.get(_KV_MASTER) is True
        for name in reset:
            section_name, key, *_ = specs[name]
            if section_name is None:
                candidate.pop(key, None)
            else:
                section = candidate.get(section_name)
                if type(section) is dict:
                    section.pop(key, None)
        for name, value in changes.items():
            section_name, key, kind, low, high, _default = specs[name]
            if kind == "str" and isinstance(value, str):
                value = value.strip()
            if not _laya_runtime_value_ok(kind, value, low, high):
                bounds = (
                    "true or false" if kind == "bool"
                    else f"one of {', '.join(low)}" if kind == "enum"
                    else f"a string up to {high} chars" if kind == "str"
                    else f"an integer between {low} and {high}" if kind == "int"
                    else f"a number between {low} and {high}"
                )
                raise TaskError("host_options_invalid", f"{name} must be {bounds}")
            if section_name is None:
                candidate[key] = float(value) if kind in ("unit", "open_unit") else value
            else:
                section = candidate.setdefault(section_name, {})
                if type(section) is not dict:
                    raise TaskError("host_options_invalid", f"the {section_name} settings section has an invalid shape")
                section[key] = float(value) if kind in ("unit", "open_unit") else value
        # A Smart Upgrade undo restores the legacy master flag including its absence.
        explicit_master = _KV_MASTER in reset or (
            _KV_MASTER in changes and (group == "model_runtime" or changes[_KV_MASTER] != before_master)
        )
        _sync_kv_compaction_master_flag(candidate, touched_fields=touched, explicit_master=explicit_master)
        save = getattr(self.controller, "save_plugin_config", None)
        if not callable(save):
            raise TaskError("host_options_save_unavailable", "restart with Dashboard configuration support")
        save(candidate)
        if any(name.startswith("self_profile_") for name in touched):
            try:
                from companion_v2.ports.self_profile import _bump_self_profile_policy_epoch
                session = getattr(self.controller, "session", None) or getattr(self.controller, "last_session", None)
                app = getattr(session, "application", None) if session is not None else None
                rt = getattr(self.controller, "runtime", None) or (getattr(app, "runtime", None) if app is not None else None)
                if rt is not None:
                    _bump_self_profile_policy_epoch(rt)
            except Exception:
                logger.warning("[CompanionV2] 刷新自主资料策略版本号失败", exc_info=True)
        refresh = getattr(self.controller, "refresh_settings", None)
        if callable(refresh):
            refresh()
        settings_error = getattr(self.controller, "settings_error", None)
        if settings_error is not None:
            raise TaskError(settings_error.code, str(settings_error))
        return {"saved": True, "apply_mode": "immediate_next_input", **self._view()}

    def _configure_balance(self, changes):
        clear = changes.get("clear_configuration", False)
        if type(clear) is not bool:
            raise TaskError("host_options_invalid", "the service balance clear option must be boolean")
        if clear:
            if set(changes) != {"clear_configuration"}:
                raise TaskError("host_options_request_invalid", "clear the service balance source separately")
            candidate = deepcopy(dict(self.controller.config))
            candidate.pop("service_balance", None)
            try:
                balance_port = configured_balance_port(
                    candidate,
                    context=getattr(self.controller, "context", None),
                    runtime_root=getattr(getattr(self.controller, "runtime", None), "data_root", None),
                    controller=self.controller,
                )
            except (ValueError, TypeError, KeyError, UnicodeError, OverflowError):
                balance_port = None
        else:
            candidate, balance_port = self._balance_candidate(changes)

        save = getattr(self.controller, "save_plugin_config", None)
        if not callable(save):
            raise TaskError("host_options_save_unavailable", "restart with Dashboard configuration support")
        save(candidate)
        propagate_balance_port(self.controller, balance_port)
        return {"saved": True, "apply_mode": "immediate", **self._view()}

    def _balance_test_port(self, data):
        token = self._view()["edit_tokens"]["balance"]
        if not hmac.compare_digest(data["edit_token"], token):
            raise TaskError("host_options_conflict", "settings changed in another editor; reload before testing")
        changes = data["changes"]
        if changes.get("use_current") is True:
            if set(changes) != {"use_current"}:
                raise TaskError("host_options_request_invalid", "test the current source separately")
            port = configured_balance_port(self.controller.config, context=getattr(self.controller, "context", None))
            if port is None:
                raise TaskError("host_options_invalid", "there is no configured balance source to test")
            return port

        return self._balance_candidate(changes)[1]

    def _balance_candidate(self, changes):
        # Save and draft-test share precisely the same active-mode construction.
        allowed = {"url", "api_key", "user_id", "value_divisor", "advanced_enabled",
                   "advanced_from_astrbot", "advanced_provider_id",
                   "advanced_base_url", "advanced_api_key", "advanced_script", "advanced_proxy_url",
                   "advanced_access_token", "advanced_user_id", "clear_advanced_access_token",
                   "clear_api_key", "clear_advanced_api_key", "clear_advanced_proxy_url"}
        if set(changes) - allowed:
            raise TaskError("host_options_request_invalid", "only balance source fields can be changed")
        candidate = deepcopy(dict(self.controller.config))
        settings = deepcopy(self._config_group(candidate, "service_balance"))
        enabled = changes.get("advanced_enabled", settings.get("advanced_enabled", False))
        if type(enabled) is not bool:
            raise TaskError("host_options_invalid", "advanced balance mode must be boolean")
        settings["advanced_enabled"] = enabled
        def secret(name, limit, *, strip_bearer=True):
            value = changes.get(name, "")
            clear = changes.get("clear_" + name, False)
            if (type(clear) is not bool or type(value) is not str or len(value) > limit
                    or any(ord(char) < 32 for char in value)):
                raise TaskError("host_options_invalid", "check the balance credential fields")
            cleaned = _normalize_bearer_secret(value) if strip_bearer else value.strip()
            if clear and cleaned:
                raise TaskError("host_options_invalid", "check the balance credential fields")
            if clear:
                return ""
            if cleaned:
                return cleaned
            existing = settings.get(name, "")
            if isinstance(existing, str) and existing:
                return _normalize_bearer_secret(existing) if strip_bearer else existing.strip()
            return ""
        if enabled:
            binding = changes.get("advanced_from_astrbot", settings.get("advanced_from_astrbot", False))
            identifier = changes.get("advanced_provider_id", settings.get("advanced_provider_id", ""))
            if type(binding) is not bool or type(identifier) is not str or len(identifier) > 256:
                raise TaskError("host_options_invalid", "check the AstrBot balance provider selection")
            settings.update(advanced_from_astrbot=binding, advanced_provider_id=identifier)
            if binding and any(changes.get(key) for key in (
                    "advanced_base_url", "advanced_api_key", "advanced_proxy_url",
                    "clear_advanced_api_key", "clear_advanced_proxy_url")):
                raise TaskError("host_options_invalid", "AstrBot binding and manual connection edits are exclusive")
            for name, limit in (("advanced_base_url", 2048), ("advanced_script", 16384)):
                value = changes.get(name, settings.get(name, ""))
                if type(value) is not str or len(value.encode("utf-8")) > limit:
                    raise TaskError("host_options_invalid", "check the advanced balance settings")
                if name != "advanced_base_url" or not binding:
                    settings[name] = value.strip()
            user_id = changes.get("advanced_user_id", settings.get("advanced_user_id", ""))
            if (type(user_id) is not str or len(user_id) > 19 or user_id and not user_id.isascii()
                    or user_id and not user_id.isdecimal()):
                raise TaskError("host_options_invalid", "check the advanced NewAPI user ID")
            settings["advanced_user_id"] = user_id
            settings["advanced_access_token"] = secret("advanced_access_token", 4096)
            if not binding:
                settings["advanced_api_key"] = secret("advanced_api_key", 4096)
                settings["advanced_proxy_url"] = secret("advanced_proxy_url", 2048, strip_bearer=False)
        else:
            url = changes.get("url", settings.get("url", ""))
            user_id = changes.get("user_id", settings.get("user_id", ""))
            divisor = changes.get("value_divisor", settings.get("value_divisor", NEWAPI_DEFAULT_DIVISOR))
            if (type(url) is not str or len(url) > 2048 or type(user_id) is not str
                    or len(user_id) > 19 or user_id and not user_id.isdecimal()
                    or type(divisor) is not str or len(divisor) > 64 or not divisor.strip()):
                raise TaskError("host_options_invalid", "check the NewAPI URL, user ID and quota divisor")
            settings.update(url=url.strip(), user_id=user_id, value_divisor=divisor.strip(),
                            api_key=secret("api_key", 4096))
        candidate["service_balance"] = settings
        try:
            port = configured_balance_port(candidate, context=getattr(self.controller, "context", None))
            if port is None:
                raise ValueError("no active balance source")
        except (ValueError, TypeError, KeyError, UnicodeError, OverflowError) as error:
            message = ("请检查 AstrBot 供应商是否存在且已启用、默认模型归属、HTTPS 地址、Key、脚本、代理及 quickjs-ng / aiohttp-socks 依赖。" if enabled
                       else "check the HTTPS URL and NewAPI profile:read token")
            raise TaskError("host_options_invalid", message) from error
        return candidate, port

    async def balance_test(self):
        from .web_api import outcome_response

        try:
            raw = await request.body()
            if len(raw) > 65536:
                raise ValueError("request is too large")
            data = _document(raw)
            async with self.controller._control_lock:
                self._operator()
                port = self._balance_test_port(data)
            try:
                observation = await asyncio.wait_for(port.fetch(), timeout=12)
            except asyncio.TimeoutError as error:
                logger.warning(
                    "[CompanionV2] 余额查询测试超时 provider=%s timeout=12s",
                    getattr(port, "provider", "unknown"),
                )
                raise TaskError("balance_test_timeout", "余额查询超时，请核对地址、服务状态或代理。") from error
            except Exception as error:
                failure = balance_failure_data(error)
                logger.warning(
                    "[CompanionV2] 余额查询测试失败 provider=%s state=%s error=%s",
                    getattr(port, "provider", "unknown"),
                    failure.get("state", "unavailable"),
                    _redact_balance_error(error, getattr(self.controller, "config", None)),
                )
                if port.provider == "script":
                    return outcome_response(Outcome.success({"tested": True, "available": False,
                        "provider": port.provider, "provider_label": port.provider_label,
                        "amount": None, "observed_at": None, **failure}))
                raise TaskError("balance_test_failed", "NewAPI 未返回有效余额；请检查令牌权限、用户 ID 和地址。") from error
            return outcome_response(Outcome.success({
                "tested": True, "available": True, "provider": port.provider,
                "provider_label": port.provider_label,
                **balance_observation_data(port, observation),
            }))
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return outcome_response(Outcome.failed("host_options_request_invalid", "check the balance test request"))
        except OSError as error:
            logger.warning(
                "[CompanionV2] 余额查询测试网络异常 error=%s",
                _redact_balance_error(error, getattr(self.controller, "config", None)),
            )
            return outcome_response(Outcome.failed("balance_test_failed", "NewAPI could not be reached."))

    @staticmethod
    def _validate_host_settings(candidate):
        from .multi_settings import MultiHostSettings
        from .settings import HostSettings

        multi = candidate.get("multi_host", {})
        if isinstance(multi, dict) and multi.get("enabled", False):
            MultiHostSettings.parse(candidate)
        else:
            HostSettings.parse(candidate)

    async def status(self):
        return await self._run("status")

    async def voice(self):
        return await self._run("voice")

    async def poke(self):
        return await self._run("poke")

    async def forward_intake(self):
        return await self._run("forward_intake")

    async def group_tool_budget(self):
        return await self._run("group_tool_budget")

    async def qq_pre_reply_reaction(self):
        return await self._run("qq_pre_reply_reaction")

    async def qq_emoji_react(self):
        return await self._run("qq_emoji_react")

    async def laya_runtime(self):
        return await self._run("laya_runtime")

    async def model_runtime(self):
        return await self._run("model_runtime")

    async def group_banter_fast_path(self):
        return await self._run("group_banter_fast_path")

    async def kv_history_compaction(self):
        return await self._run("kv_history_compaction")

    async def balance(self):
        return await self._run("balance")

    async def test_balance(self):
        return await self.balance_test()

    async def balance_status(self):
        return await self._run("balance_status")

    async def weather_status(self):
        return await self._run("weather_status")

    async def weather(self):
        return await self._run("weather")
