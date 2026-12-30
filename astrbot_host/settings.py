"""Validated settings for one explicitly selected staging profile."""

from __future__ import annotations

from dataclasses import dataclass, fields
from datetime import timedelta
import math
import re
from typing import Any

from companion_v2.adapters.astrbot.native import route_id
from companion_v2.adapters.astrbot.provider import UsageTariff
from companion_v2.adapters.astrbot.provider_catalog import TextProviderSettings
from companion_v2.conversation.flow import ConversationPolicy
from companion_v2.conversation.forwards.models import (DEFAULT_MAX_NODES, MAX_DEPTH, MAX_FORWARDS, MAX_NODES,
                                                        ForwardIntakePolicy)
from companion_v2.conversation.history_compaction import (
    CompactionConfig,
    DEFAULT_COMPACTION_MODE,
    DEFAULT_COMPACTION_TIMEOUT_SECONDS,
    DEFAULT_TRIGGER_RATIO,
    VALID_COMPACTION_MODES,
)
from companion_v2.conversation.pokes import PokePolicy
from companion_v2.conversation.segmentation import SegmentationPolicy
from companion_v2.conversation.tool_result_condenser import (
    CONSERVATIVE_LOSSLESS_MAX_CONDENSED_CHARS,
    CONSERVATIVE_LOSSLESS_THRESHOLD_CHARS,
    ToolCondenserConfig,
)
from companion_v2.conversation.voice_reply import VoiceReplyPolicy
from companion_v2.execution.models import SupervisorLimits
from companion_v2.model_gateway.budget import BudgetSoftPolicy
from companion_v2.model_gateway.fallbacks import fallback_ids
from companion_v2.model_gateway.models import Amount, BudgetPolicy, MAX_MODEL_OUTPUT_TOKENS
from .model_settings import (
    DEFAULT_BACKGROUND_REASONING_POLICY,
    DEFAULT_BACKGROUND_STREAMING_POLICY,
    normalize_background_reasoning_policy,
    normalize_background_thinking_max_output_tokens,
    normalize_background_streaming_policy,
    parse_routing,
)


PROFILE_PATTERN = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
INSTALLATION_PREFIX = "astrbot-private-companion-v2:"
# Dashboard authorization: short, because it exists to watch one exchange go out.
DELIVERY_AUTHORIZATION_TTL = timedelta(minutes=15)


class HostControlError(ValueError):
    def __init__(self, code: str, reason: str):
        super().__init__(reason)
        self.code = code


def _section(config: object, name: str) -> dict[str, Any]:
    value = config.get(name, {}) if hasattr(config, "get") else {}
    if not isinstance(value, dict):
        raise HostControlError("staging_settings_invalid",
                               f"staging settings contain an invalid section: {name}")
    return value


def _text(value: object, *, required: bool = False) -> str:
    if value is None:
        value = ""
    if not isinstance(value, (str, int)) or isinstance(value, bool):
        raise HostControlError("staging_settings_invalid", "staging settings contain an invalid text field")
    result = str(value).strip()
    if len(result) > 512 or required and not result:
        raise HostControlError("staging_settings_incomplete", "complete the staging target and model settings first")
    return result


def _integer(value: object, *, minimum: int, maximum: int) -> int:
    if type(value) is not int or not minimum <= value <= maximum:
        raise HostControlError("staging_settings_invalid", "staging settings contain an out-of-range integer")
    return value


def _boolean(value: object) -> bool:
    if type(value) is not bool:
        raise HostControlError("staging_settings_invalid", "staging settings contain an invalid switch")
    return value


def _float_in_range(value: object, *, minimum: float, maximum: float) -> float:
    if type(value) not in (int, float) or isinstance(value, bool):
        raise HostControlError("staging_settings_invalid", "staging settings contain an invalid ratio")
    numeric = float(value)
    if not math.isfinite(numeric) or not minimum <= numeric <= maximum:
        raise HostControlError("staging_settings_invalid", "staging settings contain an out-of-range ratio")
    return numeric


@dataclass(frozen=True)
class RuntimeCompactionSettings:
    """Validated opt-in runtime compaction settings (disabled by default)."""

    history: CompactionConfig = CompactionConfig()
    tool_result: ToolCondenserConfig = ToolCondenserConfig()

    @property
    def any_enabled(self) -> bool:
        return bool(self.history.is_any_scope_enabled() or self.tool_result.enabled)


def parse_runtime_compaction_settings(
    config: object,
    *,
    strict: bool = False,
) -> RuntimeCompactionSettings:
    """Read opt-in KV history & tool-result compaction settings from plugin ``runtime`` config.

    Defaults keep BOTH features strictly disabled (``False``) so existing users see
    zero behavioral change unless explicitly opted in.
    """
    if isinstance(config, RuntimeCompactionSettings):
        return config
    if not hasattr(config, "get"):
        return RuntimeCompactionSettings()
    raw_runtime = config.get("runtime", {})
    if not isinstance(raw_runtime, dict):
        if strict:
            raise HostControlError("staging_settings_invalid", "staging settings contain an invalid section: runtime")
        return RuntimeCompactionSettings()

    preset_raw = raw_runtime.get("tool_result_compaction_preset", "off")
    conservative_preset = (
        isinstance(preset_raw, str)
        and preset_raw.strip().lower() == "conservative_lossless"
    )
    default_tool_enabled = conservative_preset
    default_tool_min_chars = (
        CONSERVATIVE_LOSSLESS_THRESHOLD_CHARS if conservative_preset else 2000
    )
    default_tool_max_chars = (
        CONSERVATIVE_LOSSLESS_MAX_CONDENSED_CHARS if conservative_preset else 600
    )

    if strict:
        raw_mode = raw_runtime.get("kv_history_compaction_mode", DEFAULT_COMPACTION_MODE)
        if not isinstance(raw_mode, str) or raw_mode.strip().lower() not in VALID_COMPACTION_MODES:
            raise HostControlError(
                "staging_settings_invalid",
                "staging settings contain an invalid compaction mode",
            )
        raw_provider = raw_runtime.get("kv_history_compaction_provider_id", "")
        if raw_provider is None:
            raw_provider = ""
        if not isinstance(raw_provider, str) or len(raw_provider.strip()) > 256:
            raise HostControlError(
                "staging_settings_invalid",
                "staging settings contain an invalid compaction provider_id",
            )
        history_cfg = CompactionConfig(
            enabled=_boolean(raw_runtime.get("kv_history_compaction_enabled", False)),
            max_messages=_integer(
                raw_runtime.get("kv_history_compaction_max_messages", 40),
                minimum=2,
                maximum=500,
            ),
            max_chars=_integer(
                raw_runtime.get("kv_history_compaction_max_chars", 24000),
                minimum=500,
                maximum=500_000,
            ),
            target_retain_ratio=_float_in_range(
                raw_runtime.get("kv_history_compaction_step_ratio", 0.20),
                minimum=0.05,
                maximum=0.80,
            ),
            private_enabled=_boolean(raw_runtime.get("kv_history_compaction_private_enabled", False)),
            group_enabled=_boolean(raw_runtime.get("kv_history_compaction_group_enabled", False)),
            mode=raw_mode.strip().lower(),
            trigger_ratio=_float_in_range(
                raw_runtime.get("kv_history_compaction_trigger_ratio", DEFAULT_TRIGGER_RATIO),
                minimum=0.30,
                maximum=0.95,
            ),
            private_max_messages=_integer(
                raw_runtime.get("kv_history_compaction_private_max_messages", 0),
                minimum=0,
                maximum=2000,
            ),
            private_max_chars=_integer(
                raw_runtime.get("kv_history_compaction_private_max_chars", 0),
                minimum=0,
                maximum=4_000_000,
            ),
            group_max_messages=_integer(
                raw_runtime.get("kv_history_compaction_group_max_messages", 0),
                minimum=0,
                maximum=2000,
            ),
            group_max_chars=_integer(
                raw_runtime.get("kv_history_compaction_group_max_chars", 0),
                minimum=0,
                maximum=4_000_000,
            ),
            provider_id=raw_provider.strip(),
            timeout_seconds=_float_in_range(
                raw_runtime.get("kv_history_compaction_timeout_seconds", DEFAULT_COMPACTION_TIMEOUT_SECONDS),
                minimum=5.0,
                maximum=180.0,
            ),
        )
        raw_tool_enabled = _boolean(raw_runtime.get("tool_result_compaction_enabled", default_tool_enabled))
        raw_tool_min = _integer(
            raw_runtime.get("tool_result_compaction_min_chars", default_tool_min_chars),
            minimum=100,
            maximum=100_000,
        )
        raw_tool_max = _integer(
            raw_runtime.get("tool_result_compaction_max_chars", default_tool_max_chars),
            minimum=120,
            maximum=8_000,
        )
        from companion_v2.conversation.wire_epoch_compaction import (
            DEFAULT_TOOL_EPOCH_MIN_CHARS,
            DEFAULT_TOOL_EPOCH_MIN_ITEMS,
        )
        default_epoch_chars = (
            DEFAULT_TOOL_EPOCH_MIN_CHARS
            if (conservative_preset or raw_tool_min >= 2000)
            else 0
        )
        default_epoch_items = (
            DEFAULT_TOOL_EPOCH_MIN_ITEMS
            if (conservative_preset or raw_tool_min >= 2000)
            else 0
        )
        raw_epoch_chars = _integer(
            raw_runtime.get("tool_result_epoch_min_chars", default_epoch_chars),
            minimum=0,
            maximum=500_000,
        )
        raw_epoch_items = _integer(
            raw_runtime.get("tool_result_epoch_min_items", default_epoch_items),
            minimum=0,
            maximum=200,
        )
        if conservative_preset:
            # Selecting ``conservative_lossless`` must actively enable lossless
            # compaction with the 3500/800 floor even when legacy AstrBot JSON
            # already materialized the schema defaults (False / 2000 / 600).
            tool_cfg = ToolCondenserConfig(
                enabled=True,
                threshold_chars=max(CONSERVATIVE_LOSSLESS_THRESHOLD_CHARS, raw_tool_min),
                max_condensed_chars=max(CONSERVATIVE_LOSSLESS_MAX_CONDENSED_CHARS, raw_tool_max),
                epoch_batch_min_chars=raw_epoch_chars,
                epoch_batch_min_items=raw_epoch_items,
            )
        else:
            tool_cfg = ToolCondenserConfig(
                enabled=raw_tool_enabled,
                threshold_chars=raw_tool_min,
                max_condensed_chars=raw_tool_max,
                epoch_batch_min_chars=raw_epoch_chars,
                epoch_batch_min_items=raw_epoch_items,
            )
        return RuntimeCompactionSettings(history=history_cfg, tool_result=tool_cfg)

    def _safe_bool(key: str, default: bool = False) -> bool:
        val = raw_runtime.get(key, default)
        return val if type(val) is bool else default

    def _safe_int(key: str, default: int, *, minimum: int, maximum: int) -> int:
        val = raw_runtime.get(key, default)
        if type(val) is int and minimum <= val <= maximum:
            return val
        return default

    def _safe_float(key: str, default: float, *, minimum: float, maximum: float) -> float:
        val = raw_runtime.get(key, default)
        if type(val) in (int, float) and not isinstance(val, bool):
            numeric = float(val)
            if math.isfinite(numeric) and minimum <= numeric <= maximum:
                return numeric
        return default

    safe_tool_enabled = _safe_bool("tool_result_compaction_enabled", default_tool_enabled)
    safe_tool_min = _safe_int("tool_result_compaction_min_chars", default_tool_min_chars, minimum=100, maximum=100_000)
    safe_tool_max = _safe_int("tool_result_compaction_max_chars", default_tool_max_chars, minimum=120, maximum=8_000)
    from companion_v2.conversation.wire_epoch_compaction import (
        DEFAULT_TOOL_EPOCH_MIN_CHARS,
        DEFAULT_TOOL_EPOCH_MIN_ITEMS,
    )
    safe_default_epoch_chars = (
        DEFAULT_TOOL_EPOCH_MIN_CHARS
        if (conservative_preset or safe_tool_min >= 2000)
        else 0
    )
    safe_default_epoch_items = (
        DEFAULT_TOOL_EPOCH_MIN_ITEMS
        if (conservative_preset or safe_tool_min >= 2000)
        else 0
    )
    safe_epoch_chars = _safe_int(
        "tool_result_epoch_min_chars", safe_default_epoch_chars, minimum=0, maximum=500_000,
    )
    safe_epoch_items = _safe_int(
        "tool_result_epoch_min_items", safe_default_epoch_items, minimum=0, maximum=200,
    )
    if conservative_preset:
        tool_result_cfg = ToolCondenserConfig(
            enabled=True,
            threshold_chars=max(CONSERVATIVE_LOSSLESS_THRESHOLD_CHARS, safe_tool_min),
            max_condensed_chars=max(CONSERVATIVE_LOSSLESS_MAX_CONDENSED_CHARS, safe_tool_max),
            epoch_batch_min_chars=safe_epoch_chars,
            epoch_batch_min_items=safe_epoch_items,
        )
    else:
        tool_result_cfg = ToolCondenserConfig(
            enabled=safe_tool_enabled,
            threshold_chars=safe_tool_min,
            max_condensed_chars=safe_tool_max,
            epoch_batch_min_chars=safe_epoch_chars,
            epoch_batch_min_items=safe_epoch_items,
        )

    raw_mode_safe = raw_runtime.get("kv_history_compaction_mode", DEFAULT_COMPACTION_MODE)
    safe_mode = (
        raw_mode_safe.strip().lower()
        if isinstance(raw_mode_safe, str) and raw_mode_safe.strip().lower() in VALID_COMPACTION_MODES
        else DEFAULT_COMPACTION_MODE
    )
    raw_provider_safe = raw_runtime.get("kv_history_compaction_provider_id", "")
    safe_provider = raw_provider_safe.strip()[:256] if isinstance(raw_provider_safe, str) else ""

    return RuntimeCompactionSettings(
        history=CompactionConfig(
            enabled=_safe_bool("kv_history_compaction_enabled", False),
            max_messages=_safe_int("kv_history_compaction_max_messages", 40, minimum=2, maximum=500),
            max_chars=_safe_int("kv_history_compaction_max_chars", 24000, minimum=500, maximum=500_000),
            target_retain_ratio=_safe_float("kv_history_compaction_step_ratio", 0.20, minimum=0.05, maximum=0.80),
            private_enabled=_safe_bool("kv_history_compaction_private_enabled", False),
            group_enabled=_safe_bool("kv_history_compaction_group_enabled", False),
            mode=safe_mode,
            trigger_ratio=_safe_float(
                "kv_history_compaction_trigger_ratio",
                DEFAULT_TRIGGER_RATIO,
                minimum=0.30,
                maximum=0.95,
            ),
            private_max_messages=_safe_int("kv_history_compaction_private_max_messages", 0, minimum=0, maximum=2000),
            private_max_chars=_safe_int("kv_history_compaction_private_max_chars", 0, minimum=0, maximum=4_000_000),
            group_max_messages=_safe_int("kv_history_compaction_group_max_messages", 0, minimum=0, maximum=2000),
            group_max_chars=_safe_int("kv_history_compaction_group_max_chars", 0, minimum=0, maximum=4_000_000),
            provider_id=safe_provider,
            timeout_seconds=_safe_float(
                "kv_history_compaction_timeout_seconds",
                DEFAULT_COMPACTION_TIMEOUT_SECONDS,
                minimum=5.0,
                maximum=180.0,
            ),
        ),
        tool_result=tool_result_cfg,
    )


@dataclass(frozen=True)
class QQEmojiReactSettings:
    """Validated QQ emoji reaction tool settings aligned with QQ native limits (0 = unlimited)."""

    max_per_turn: int = 0
    max_per_message: int = 0
    max_messages_per_turn: int = 0
    group_rate_limit_per_min: int = 40
    pacing_min_ms: int = 220
    pacing_max_ms: int = 450
    allow_private: bool = False


def parse_qq_emoji_react_settings(
    config: object,
    *,
    strict: bool = False,
) -> QQEmojiReactSettings:
    """Parse ``qq_emoji_react`` host settings supporting QQ native ~20-emoji burst ceilings."""
    if isinstance(config, QQEmojiReactSettings):
        return config
    from .qq_emoji_react import (
        DEFAULT_ALLOW_PRIVATE,
        DEFAULT_GROUP_RATE_LIMIT_PER_MIN,
        DEFAULT_MAX_MESSAGES_PER_TURN,
        DEFAULT_MAX_PER_MESSAGE,
        DEFAULT_MAX_PER_TURN,
        DEFAULT_PACING_MAX_MS,
        DEFAULT_PACING_MIN_MS,
        MAX_GROUP_RATE_LIMIT_PER_MIN,
        MAX_MAX_MESSAGES_PER_TURN,
        MAX_MAX_PER_MESSAGE,
        MAX_MAX_PER_TURN,
        MAX_PACING_MS,
        MIN_GROUP_RATE_LIMIT_PER_MIN,
        MIN_MAX_MESSAGES_PER_TURN,
        MIN_MAX_PER_MESSAGE,
        MIN_MAX_PER_TURN,
        MIN_PACING_MS,
        read_settings as read_qq_emoji_react_settings,
    )

    if strict:
        if not hasattr(config, "get"):
            return QQEmojiReactSettings()
        raw = config.get("qq_emoji_react", {})
        if not isinstance(raw, dict):
            raise HostControlError("staging_settings_invalid", "staging settings contain an invalid section: qq_emoji_react")
        p_min = _integer(raw.get("pacing_min_ms", DEFAULT_PACING_MIN_MS), minimum=MIN_PACING_MS, maximum=MAX_PACING_MS)
        p_max = _integer(raw.get("pacing_max_ms", DEFAULT_PACING_MAX_MS), minimum=MIN_PACING_MS, maximum=MAX_PACING_MS)
        if p_min > p_max:
            raise HostControlError("staging_settings_invalid", "qq_emoji_react pacing_min_ms must not exceed pacing_max_ms")
        return QQEmojiReactSettings(
            max_per_turn=_integer(raw.get("max_per_turn", DEFAULT_MAX_PER_TURN), minimum=MIN_MAX_PER_TURN, maximum=MAX_MAX_PER_TURN),
            max_per_message=_integer(raw.get("max_per_message", DEFAULT_MAX_PER_MESSAGE), minimum=MIN_MAX_PER_MESSAGE, maximum=MAX_MAX_PER_MESSAGE),
            max_messages_per_turn=_integer(
                raw.get("max_messages_per_turn", DEFAULT_MAX_MESSAGES_PER_TURN),
                minimum=MIN_MAX_MESSAGES_PER_TURN,
                maximum=MAX_MAX_MESSAGES_PER_TURN,
            ),
            group_rate_limit_per_min=_integer(
                raw.get("group_rate_limit_per_min", DEFAULT_GROUP_RATE_LIMIT_PER_MIN),
                minimum=MIN_GROUP_RATE_LIMIT_PER_MIN,
                maximum=MAX_GROUP_RATE_LIMIT_PER_MIN,
            ),
            pacing_min_ms=p_min,
            pacing_max_ms=p_max,
            allow_private=_boolean(raw.get("allow_private", DEFAULT_ALLOW_PRIVATE)),
        )
    parsed = read_qq_emoji_react_settings(config)
    return QQEmojiReactSettings(**parsed)


def _temperature(value: object) -> float | None:
    """对话温度 0–2；空值或 -1 表示不写这个键，沿用 provider 默认。"""
    if value is None or value == "" or value == -1 or value == "-1":
        return None
    if type(value) not in (int, float) or isinstance(value, bool):
        raise HostControlError("staging_settings_invalid", "staging settings contain an invalid temperature")
    if not 0.0 <= float(value) <= 2.0:
        raise HostControlError("staging_settings_invalid", "staging settings contain an invalid temperature")
    return float(value)


def _policy_values(policy_type, section: dict[str, Any]) -> dict[str, Any]:
    """Keep only fields this policy understands.

    Legacy configuration sections may still carry renamed/removed keys after an
    upgrade.  Passing them as ``**kwargs`` made every mapping save fail with
    ``staging_settings_invalid`` even though the known fields were valid.
    """
    names = {item.name for item in fields(policy_type)}
    return {name: value for name, value in section.items() if name in names}


def _policy_parses(policy_type, section: dict[str, Any]) -> bool:
    try:
        policy_type(**_policy_values(policy_type, section))
    except (TypeError, ValueError):
        return False
    return True


def normalize_legacy_model_fallback_ids(config: dict[str, Any]) -> bool:
    """Idempotently migrate legacy string ``model.fallback_provider_ids`` to ``list[str]``.

    Older 7.6.1 configs could leave ``model.fallback_provider_ids`` as ``""`` or
    a comma/newline-separated string, which violates the ``type: "list"`` schema
    and causes AstrBot Dashboard plugin config saves to fail with HTTP 400.
    Only ``model.fallback_provider_ids`` is migrated (``voice_reply.fallback_provider_ids``
    intentionally remains a string in ``_conf_schema.json``).
    """
    if not isinstance(config, dict):
        return False
    model = config.get("model")
    if not isinstance(model, dict) or "fallback_provider_ids" not in model:
        return False
    raw = model.get("fallback_provider_ids")
    if isinstance(raw, list):
        return False
    if raw is None or isinstance(raw, (str, tuple)):
        # Replace the dict slot on ``config`` rather than mutating ``model`` in place
        # so shallow-copied parse wrappers (e.g., ``MultiHostSettings.parse``) never
        # silently mutate caller dicts before startup ``repair_legacy_config`` persists.
        config["model"] = {**model, "fallback_provider_ids": list(fallback_ids(raw, strict=False))}
        return True
    return False


def read_stored_poke(value: object) -> tuple[PokePolicy, dict[str, Any]]:
    """Recover saved options without weakening validation of new edits."""
    if not isinstance(value, dict):
        return PokePolicy(), {}
    section = dict(value)
    try:
        return PokePolicy.parse(section), section
    except ValueError:
        pass

    # A valid pair can lie entirely outside the default pacing interval.
    pacing = {key: section.pop(key) for key in ("poke_pacing_min_ms", "poke_pacing_max_ms")
              if key in section}
    try:
        PokePolicy.parse(pacing)
        cleaned = pacing
    except ValueError:
        # Try each bound with the default for its broken counterpart.
        section.update(pacing)
        cleaned = {}
    for key, item in section.items():
        if key == "replies" and isinstance(item, list):
            item = [line for line in item if type(line) is str and line.strip() and len(line) <= 120][:20]
        try:
            PokePolicy.parse({**cleaned, key: item})
        except ValueError:
            continue
        cleaned[key] = item
    return PokePolicy.parse(cleaned), cleaned


def repair_host_policy_sections(config: dict[str, Any]) -> dict[str, list[str]]:
    """Drop known-but-invalid legacy policy values and migrate legacy model fallbacks.

    A 6.x -> 7.x upgrade can leave a single stale enum/boolean in
    ``segmentation`` or ``voice_reply``, or a legacy string in
    ``model.fallback_provider_ids`` (``""`` or comma-separated IDs).  Keep
    every valid field, migrate/remove only the incompatible fields, and return
    the repaired field names for the save receipt.
    """
    if not isinstance(config, dict):
        return {}
    repaired: dict[str, list[str]] = {}
    if normalize_legacy_model_fallback_ids(config):
        repaired["model"] = ["fallback_provider_ids"]
    if "poke" in config:
        original = config["poke"]
        _, cleaned = read_stored_poke(original)
        if original != cleaned:
            config["poke"] = cleaned
            repaired["poke"] = ([key for key in original if key not in cleaned or original[key] != cleaned[key]]
                                if isinstance(original, dict) else ["<section>"])
    for name, policy_type in (("segmentation", SegmentationPolicy),
                              ("voice_reply", VoiceReplyPolicy)):
        if name not in config:
            continue
        section = config.get(name)
        if not isinstance(section, dict):
            config[name] = {}
            repaired[name] = ["<section>"]
            continue
        candidate = _policy_values(policy_type, section)
        if _policy_parses(policy_type, candidate):
            continue
        removed: list[str] = []
        while candidate and not _policy_parses(policy_type, candidate):
            fixed = False
            for key in tuple(candidate):
                reduced = {item: value for item, value in candidate.items() if item != key}
                if _policy_parses(policy_type, reduced):
                    candidate = reduced
                    removed.append(key)
                    fixed = True
                    break
            if not fixed:
                # Several fields may be invalid at once. Drop one and retry
                # rather than discarding every valid sibling at the first miss.
                key = next(iter(candidate))
                candidate.pop(key)
                removed.append(key)
        if removed:
            config[name] = candidate
            repaired[name] = removed
    return repaired


DEFAULT_GROUP_MAX_TOOL_STEPS = 0
GROUP_MAX_TOOL_STEPS_MAX = 256
DEFAULT_ASYNC_SUBAGENT_RESEARCH_ENABLED = True
DEFAULT_ASYNC_SUBAGENT_MAX_CONCURRENT = 3
ASYNC_SUBAGENT_MAX_CONCURRENT_MIN = 1
ASYNC_SUBAGENT_MAX_CONCURRENT_MAX = 8
DEFAULT_ASYNC_SUBAGENT_TIMEOUT_SECONDS = 180
ASYNC_SUBAGENT_TIMEOUT_SECONDS_MIN = 15
ASYNC_SUBAGENT_TIMEOUT_SECONDS_MAX = 600
DEFAULT_ASYNC_SUBAGENT_MAX_STEPS = 8
ASYNC_SUBAGENT_MAX_STEPS_MIN = 1
ASYNC_SUBAGENT_MAX_STEPS_MAX = 20


def read_group_max_tool_steps(config: object) -> int:
    """Read optional group-only soft tool-step cap (0 = follow AstrBot global limit)."""
    if not isinstance(config, dict):
        return DEFAULT_GROUP_MAX_TOOL_STEPS
    runtime = config.get("runtime")
    if not isinstance(runtime, dict):
        return DEFAULT_GROUP_MAX_TOOL_STEPS
    raw = runtime.get("group_max_tool_steps", DEFAULT_GROUP_MAX_TOOL_STEPS)
    if type(raw) is not int or isinstance(raw, bool):
        return DEFAULT_GROUP_MAX_TOOL_STEPS
    if raw <= 0:
        return 0
    return min(raw, GROUP_MAX_TOOL_STEPS_MAX)


def read_async_subagent_research_settings(config: object) -> tuple[bool, int]:
    """Read validated ``(async_subagent_research_enabled, async_subagent_max_concurrent)``."""
    enabled, max_concurrent, _timeout, _max_steps = read_async_subagent_research_full_settings(config)
    return enabled, max_concurrent


def read_async_subagent_research_full_settings(config: object) -> tuple[bool, int, int, int]:
    """Read validated ``(enabled, max_concurrent, timeout_seconds, max_steps)``.

    Explicit child timeout (``async_subagent_timeout_seconds``) is strictly
    preserved and NEVER clipped by a shorter parent ``turn_timeout_seconds``.
    """
    enabled = DEFAULT_ASYNC_SUBAGENT_RESEARCH_ENABLED
    max_concurrent = DEFAULT_ASYNC_SUBAGENT_MAX_CONCURRENT
    timeout_seconds = DEFAULT_ASYNC_SUBAGENT_TIMEOUT_SECONDS
    max_steps = DEFAULT_ASYNC_SUBAGENT_MAX_STEPS
    if not isinstance(config, dict):
        return enabled, max_concurrent, timeout_seconds, max_steps
    sources = []
    conv = config.get("conversation")
    if isinstance(conv, dict) and isinstance(conv.get("runtime"), dict):
        sources.append(conv["runtime"])
    runtime = config.get("runtime")
    if isinstance(runtime, dict):
        sources.append(runtime)
    for src in sources:
        raw_enabled = src.get("async_subagent_research_enabled")
        if type(raw_enabled) is bool:
            enabled = raw_enabled
            break
    for src in sources:
        raw_max = src.get("async_subagent_max_concurrent")
        if type(raw_max) is int and not isinstance(raw_max, bool):
            max_concurrent = max(
                ASYNC_SUBAGENT_MAX_CONCURRENT_MIN,
                min(ASYNC_SUBAGENT_MAX_CONCURRENT_MAX, raw_max),
            )
            break
    for src in sources:
        raw_timeout = src.get("async_subagent_timeout_seconds")
        if type(raw_timeout) is int and not isinstance(raw_timeout, bool):
            timeout_seconds = max(
                ASYNC_SUBAGENT_TIMEOUT_SECONDS_MIN,
                min(ASYNC_SUBAGENT_TIMEOUT_SECONDS_MAX, raw_timeout),
            )
            break
    for src in sources:
        raw_steps = src.get("async_subagent_max_steps")
        if type(raw_steps) is int and not isinstance(raw_steps, bool):
            max_steps = max(
                ASYNC_SUBAGENT_MAX_STEPS_MIN,
                min(ASYNC_SUBAGENT_MAX_STEPS_MAX, raw_steps),
            )
            break
    return enabled, max_concurrent, timeout_seconds, max_steps


@dataclass(frozen=True)
class HostSettings:
    enabled: bool
    profile_id: str
    delivery_mode: str
    platform_id: str
    account_id: str
    participant_id: str
    bot_id: str
    role_id: str
    persona_id: str
    provider_id: str
    task_prompt: str
    max_output_tokens: int
    maximum_input_estimate: int
    output_parameter: str
    tariff: UsageTariff
    budget: BudgetPolicy
    policy: ConversationPolicy
    limits: SupervisorLimits
    budget_soft: BudgetSoftPolicy = BudgetSoftPolicy()
    streaming: bool = False
    conversation_temperature: float | None = None
    background_temperature_locked: bool = False
    background_reasoning_policy: str = DEFAULT_BACKGROUND_REASONING_POLICY
    background_thinking_max_output_tokens: int | None = None
    background_streaming_policy: str = DEFAULT_BACKGROUND_STREAMING_POLICY
    segmentation: SegmentationPolicy = SegmentationPolicy()
    voice_reply_enabled: bool = False
    voice_singsing_enabled: bool = False
    voice_reply_policy: VoiceReplyPolicy = VoiceReplyPolicy()
    additional_providers: tuple[TextProviderSettings, ...] = ()
    fallback_provider_id: str = ""
    replacement_rules: str = "[]"
    fallback_on_refusal: bool = False
    forward_intake: ForwardIntakePolicy = ForwardIntakePolicy()
    group_max_tool_steps: int = DEFAULT_GROUP_MAX_TOOL_STEPS
    compaction: RuntimeCompactionSettings = RuntimeCompactionSettings()
    async_subagent_research_enabled: bool = DEFAULT_ASYNC_SUBAGENT_RESEARCH_ENABLED
    async_subagent_max_concurrent: int = DEFAULT_ASYNC_SUBAGENT_MAX_CONCURRENT
    async_subagent_timeout_seconds: int = DEFAULT_ASYNC_SUBAGENT_TIMEOUT_SECONDS
    async_subagent_max_steps: int = DEFAULT_ASYNC_SUBAGENT_MAX_STEPS

    @property
    def installation_id(self) -> str:
        return INSTALLATION_PREFIX + self.profile_id

    @classmethod
    def parse(cls, config: object) -> "HostSettings":
        staging = _section(config, "staging")
        target = _section(config, "target")
        model = _section(config, "model")
        runtime = _section(config, "runtime")
        try:
            additional_providers, fallback_provider_id, replacement_rules = parse_routing(model)
        except (TypeError, ValueError, AttributeError) as error:
            raise HostControlError("host_model_routes_invalid", "check additional providers, fallback and replacement rules") from error
        try:
            segmentation = SegmentationPolicy(**_policy_values(SegmentationPolicy,
                                                                _section(config, "segmentation")))
        except (TypeError, ValueError) as error:
            raise HostControlError("staging_settings_invalid",
                                   f"reply segmentation settings are invalid: {error}") from error
        voice_section = _section(config, "voice_reply")
        try:
            voice_policy = VoiceReplyPolicy(**_policy_values(VoiceReplyPolicy, voice_section))
        except (TypeError, ValueError) as error:
            raise HostControlError("staging_settings_invalid",
                                   f"voice reply settings are invalid: {error}") from error
        # 与 _conf_schema.json 的默认 profile_id 对齐（同为 "main"）。
        # 原先这里是 "preview-1"：缺键时安装标识会变成
        # 「astrbot-private-companion-v2:preview-1」，与界面显示、文档和她自己的数据根对不上。
        profile_id = _text(staging.get("profile_id", "main"), required=True)
        if PROFILE_PATTERN.fullmatch(profile_id) is None:
            raise HostControlError("staging_profile_invalid", "profile_id must use lowercase letters, digits, underscores or hyphens")
        legacy_delivery_mode = _text(staging.get("delivery_mode", "onebot_private"), required=True)
        if legacy_delivery_mode not in ("preview", "onebot_private"):
            raise HostControlError("staging_delivery_invalid", "the legacy delivery field is invalid")
        # Older installations may still carry "preview". The formal host always
        # uses the native OneBot sender; the legacy value only remains readable.
        delivery_mode = "onebot_private"
        output_parameter = _text(model.get("output_parameter", "max_tokens"), required=True)
        if output_parameter not in ("max_tokens", "max_completion_tokens"):
            raise HostControlError("staging_settings_invalid", "select a supported output token parameter")
        try:
            background_reasoning_policy = normalize_background_reasoning_policy(
                model.get("background_reasoning_policy", DEFAULT_BACKGROUND_REASONING_POLICY),
                strict=True,
            )
            background_thinking_max_output_tokens = normalize_background_thinking_max_output_tokens(
                model.get("background_thinking_max_output_tokens"),
                strict=True,
            )
            background_streaming_policy = normalize_background_streaming_policy(
                model.get("background_streaming_policy", DEFAULT_BACKGROUND_STREAMING_POLICY),
                strict=True,
            )
        except ValueError as error:
            raise HostControlError("staging_settings_invalid", str(error)) from error

        budget_tokens = _integer(runtime.get("budget_tokens", 1_000_000), minimum=1, maximum=10**12)
        budget_cost = _integer(runtime.get("budget_cost_microusd", 100_000_000), minimum=0, maximum=10**12)
        amount = Amount(budget_tokens, budget_cost)
        soft_kinds = tuple(kind.strip() for kind in
                           _text(runtime.get("daily_token_soft_deferred_kinds", "")).replace(",", "\n").split("\n")
                           if kind.strip())
        soft = BudgetSoftPolicy(enabled=_boolean(runtime.get("enable_daily_token_soft_limit", False)),
            # 缺键时的默认值必须与 _conf_schema.json 的 800000 一致。
            # 原先写 0，而 0 在软限额里的含义是「不设限额」：一份没有这个键的
            # 旧数据根，一旦把开关打开，看上去开了限额、实际什么都没限。
            tokens=_integer(runtime.get("daily_token_soft_limit", 800_000), minimum=0, maximum=10**12),
            kinds=soft_kinds)
        resolved_background_slots = _integer(runtime.get("background_slots", 3), minimum=1, maximum=32)
        if isinstance(config, dict):
            perf_cfg = config.get("performance")
            if isinstance(perf_cfg, dict):
                from companion_v2.storage.tuning_config import (
                    DEFAULT_PROFILE,
                    normalize_tuning_config,
                    resolve_performance_plan,
                )
                prof, overrides = normalize_tuning_config(perf_cfg)
                if prof != DEFAULT_PROFILE or "background_slots" in overrides:
                    resolved_background_slots = int(resolve_performance_plan(perf_cfg).values["background_slots"])

        return cls(
            enabled=_boolean(staging.get("enabled", False)),
            profile_id=profile_id,
            delivery_mode=delivery_mode,
            platform_id=_text(target.get("platform_id", "")),
            account_id=_text(target.get("account_id", "")),
            participant_id=_text(target.get("participant_id", "")),
            bot_id=_text(target.get("bot_id", "staging-bot"), required=True),
            role_id=_text(target.get("role_id", "staging-role"), required=True),
            persona_id=_text(target.get("persona_id", "")),
            provider_id=_text(model.get("provider_id", "")),
            additional_providers=additional_providers,
            fallback_provider_id=fallback_provider_id,
            replacement_rules=replacement_rules,
            fallback_on_refusal=_boolean(model.get("fallback_on_refusal", False)),
            task_prompt=_text(model.get("task_prompt", "沿用当前 AstrBot 人格，先回应本轮真正的问题或话题。自然、具体地说清意思；只使用本轮输入和有依据的材料，不补造事实。按任务需要调整长短与格式，闲聊不复述、不写客服式收尾。")),
            max_output_tokens=_integer(model.get("max_output_tokens", 2048), minimum=1, maximum=MAX_MODEL_OUTPUT_TOKENS),
            maximum_input_estimate=_integer(
                model.get("maximum_input_estimate", 131_072), minimum=1_024, maximum=1_000_000
            ),
            output_parameter=output_parameter,
            streaming=_boolean(model.get("streaming", False)),
            conversation_temperature=_temperature(model.get("conversation_temperature", None)),
            background_temperature_locked=_boolean(model.get("background_temperature_locked", False)),
            background_reasoning_policy=background_reasoning_policy,
            background_thinking_max_output_tokens=background_thinking_max_output_tokens,
            background_streaming_policy=background_streaming_policy,
            segmentation=segmentation,
            voice_reply_enabled=_boolean(voice_section.get("enabled", False)),
            voice_singsing_enabled=_boolean(voice_section.get("singsing_enabled", False)),
            voice_reply_policy=voice_policy,
            tariff=(lambda inp, cached, out: UsageTariff(inp, cached, out, configured=any((inp, cached, out))))(
                _integer(model.get("input_microusd_per_million", 0), minimum=0, maximum=10**12),
                _integer(model.get("cached_input_microusd_per_million", 0), minimum=0, maximum=10**12),
                _integer(model.get("output_microusd_per_million", 0), minimum=0, maximum=10**12),
            ),
            budget=BudgetPolicy(amount, amount, amount, amount, amount,
                                enabled=_boolean(runtime.get("enable_daily_model_hard_limit", False))),
            budget_soft=soft,
            policy=ConversationPolicy(
                _integer(runtime.get("quiet_seconds", 0), minimum=0, maximum=300),
                _integer(runtime.get("maximum_wait_seconds", 0), minimum=0, maximum=600),
                _integer(runtime.get("turn_timeout_seconds", 300), minimum=1, maximum=600),
                _integer(runtime.get("part_gap_seconds", 0), minimum=0, maximum=60),
            ),
            forward_intake=ForwardIntakePolicy(
                _integer(runtime.get("forward_max_forwards", MAX_FORWARDS), minimum=1, maximum=MAX_FORWARDS),
                _integer(runtime.get("forward_max_nodes", DEFAULT_MAX_NODES), minimum=1, maximum=MAX_NODES),
                _integer(runtime.get("forward_max_depth", MAX_DEPTH), minimum=1, maximum=MAX_DEPTH),
                _boolean(runtime.get("forward_parse_nested", True)),
            ),
            group_max_tool_steps=_integer(
                runtime.get("group_max_tool_steps", DEFAULT_GROUP_MAX_TOOL_STEPS),
                minimum=0,
                maximum=GROUP_MAX_TOOL_STEPS_MAX,
            ),
            compaction=parse_runtime_compaction_settings(config, strict=True),
            async_subagent_research_enabled=_boolean(
                runtime.get("async_subagent_research_enabled", DEFAULT_ASYNC_SUBAGENT_RESEARCH_ENABLED)
            ),
            async_subagent_max_concurrent=_integer(
                runtime.get("async_subagent_max_concurrent", DEFAULT_ASYNC_SUBAGENT_MAX_CONCURRENT),
                minimum=ASYNC_SUBAGENT_MAX_CONCURRENT_MIN,
                maximum=ASYNC_SUBAGENT_MAX_CONCURRENT_MAX,
            ),
            async_subagent_timeout_seconds=_integer(
                runtime.get("async_subagent_timeout_seconds", DEFAULT_ASYNC_SUBAGENT_TIMEOUT_SECONDS),
                minimum=ASYNC_SUBAGENT_TIMEOUT_SECONDS_MIN,
                maximum=ASYNC_SUBAGENT_TIMEOUT_SECONDS_MAX,
            ),
            async_subagent_max_steps=_integer(
                runtime.get("async_subagent_max_steps", DEFAULT_ASYNC_SUBAGENT_MAX_STEPS),
                minimum=ASYNC_SUBAGENT_MAX_STEPS_MIN,
                maximum=ASYNC_SUBAGENT_MAX_STEPS_MAX,
            ),
            limits=SupervisorLimits(
                _integer(runtime.get("foreground_slots", 2), minimum=1, maximum=32),
                resolved_background_slots,
                _integer(runtime.get("queued_per_lane", 64), minimum=1, maximum=10_000),
                _integer(runtime.get("retained_tasks", 10_000), minimum=1, maximum=100_000),
            ),
        )

    def require_ready(self, *, require_enabled: bool = True) -> None:
        if require_enabled and not self.enabled:
            raise HostControlError("staging_disabled", "enable the staging profile before using the control plane")
        for value in (self.platform_id, self.account_id, self.participant_id, self.provider_id):
            if not value:
                raise HostControlError("staging_settings_incomplete", "complete the staging target and model settings first")
        route_id(self.account_id)
        route_id(self.participant_id)

    def with_identity(self, identity: dict[str, str]) -> "HostSettings":
        """The same settings carrying a conversation target derived at binding time.

        Single-target mode no longer reads platform/account/target/bot/role out of the
        plugin config: the operator binds them from the chat instead, and the values
        arrive here afterwards. Everything else -- model, budget, policy, limits --
        stays exactly as configured, so this only ever fills the identity fields.

        Returning a new instance rather than mutating keeps ``HostSettings`` frozen and
        makes the substitution explicit at the one call site that does it.
        """
        from dataclasses import replace

        known = ("platform_id", "account_id", "participant_id", "bot_id", "role_id", "persona_id")
        unknown = set(identity) - set(known)
        if unknown:
            raise HostControlError("host_identity_invalid", "the derived identity carries unknown fields")
        return replace(self, **{name: identity[name] for name in known if name in identity})

    @property
    def has_target(self) -> bool:
        """Whether a conversation target is known yet.

        Separated from ``require_ready`` because the two answer different questions:
        this one is "is there something to talk to", which is false during first-run
        binding and which the setup progress reports as a step. Trying to run with no
        target still fails loudly through ``require_ready``.
        """
        return bool(self.platform_id and self.account_id and self.participant_id)
