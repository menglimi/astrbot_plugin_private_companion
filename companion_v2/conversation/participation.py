"""Original-role group participation using the existing model and tool receipts.

Accepted input remains group history whether the role speaks or keeps listening.
This owner performs no model or platform I/O and does not invent an empty reply.

It also owns the registered ``conversation.group_participation`` settings group:
the group observation family, the self-initiated interjection budget and the
repeat settings are read here. Ordinary participation contributes references to
the role prompt; literal follow/interrupt actions are decided in repeat_actions
and sent by the AstrBot host after authorization, without ordinary generation.
"""

from dataclasses import replace
from datetime import datetime
import json
import logging
import math

from companion_v2.configuration.models import ApplyMode, ConfigLayer, ConfigTarget, ConfigurationError
from companion_v2.configuration.owners import SparseConfigurationOwner
from companion_v2.configuration.registry import FieldDefinition, ValueKind
from companion_v2.diagnostics.inbound import InboundNoReplyLedger, UNMET
from companion_v2.execution.models import TaskError, encode, require, stamp
from companion_v2.foundation.refs import ScopeKind
from companion_v2.memory.group.access import owner_key
from companion_v2.model_gateway.models import ToolSpec
from .group_interjection import (
    DEFAULT_INTERJECT_STYLE_PRESET,
    DEFAULT_REPLY_NOW_THRESHOLD,
    GROUP_INTERJECT_STYLE_PRESET_IDS,
    INTERJECTION,
    REPEAT_FOLLOW,
    REPEAT_INTERRUPT,
    GroupSpeechLedger,
    InterjectionPolicy,
    addresses_role,
    best_burst,
    day_key,
    interjection_state,
    openings,
    repeat_state,
    resolve_interjection_preset,
)
from .group_observation import GroupPresenceStore, parse_moment, history_items, observe
from .group_admission import GroupReplyAdmission, REASONS
from .group_timing import ADDRESS_MARKERS, RepeatPolicy, clean_group_text
from .participation_prompts import (group_hints, interjection_instruction, observation_instruction,
                                    repeat_instruction)
from .reply_settings import (group_air_settings, group_safety_settings,
                             group_wakeup_settings, validate as validate_reply_settings)
from . import group_high_intensity


ACTION = "group.participation.choose"
VERSION = "conversation.group_participation.v1"
SKIPPED = "group_participation_skipped"
logger = logging.getLogger(__name__)
INSTRUCTION = """以原人格旁听群聊，收到消息不等于有人在问你。结合话题、发言对象、已有回答和最近参与情况，判断此刻接话是否自然、有内容；他人之间的交流可以安静听着，不依赖固定关键词或回复配额。
明确 @ 你时结合原句判断你是回答者、听众还是被谈论对象；决定接话时直接写出回复，不要先调用 group.participation.choose，也不向群里发判断过程；随后按需使用工具与回复。
只有不适合参与或需要等待时才调用 choose，mode=skip，reason 可省略。本轮到此结束，不发空消息、占位或“我选择不回复”。可以同时记录已授权的互动学习或反馈，不能先做业务操作再旁听，也不能用 skip 撤销已发生的操作。这个决定只针对本轮，不建立长期拒绝规则，不在无新消息时另起对话。
未点名、专名不明或缺少媒体内容时可以 skip；明确向你求助但材料不足时简短问清。若本轮有合适表情原图且足够表达即时态度，可直接用工具选发该图；表情不能代替问题答案。"""

CONFIG_GROUP = "conversation.group_participation"
CONFIG_OWNER = "conversation.group_participation"
# V1 kept these in its flat config and its group observation page. Defaults are
# V1's own, so an installation that never edits them behaves as before; the
# repeat window is V1's hard-coded 120 seconds made explicit, because V2 does not
# leave adjustable windows in code.
CONFIG_DEFAULTS = {
    "enable_group_social_context": False,
    "mention_force_reply_enabled": False,
    "enable_group_topic_threads": True,
    "group_topic_thread_max": 12,
    "enable_group_mood_detection": False,
    "enable_group_roleplay_strength": False,
    "enable_group_moments": False,
    "enable_group_moment_portrait": False,
    "enable_group_joke_guard": False,
    "enable_group_persona_denoise": True,
    "enable_group_interjection": False,
    "group_interject_style_preset": DEFAULT_INTERJECT_STYLE_PRESET,
    "group_interject_dynamic_decay_enabled": False,
    "group_interject_reply_now_threshold": DEFAULT_REPLY_NOW_THRESHOLD,
    "group_interject_min_interval_minutes": 180,
    "group_interject_max_daily": 2,
    "enable_group_interjection_feedback": True,
    "group_interject_feedback_window_seconds": 600,
    "enable_group_repeat_follow": True,
    "group_repeat_count_distinct_users_only": False,
    "group_repeat_trigger_threshold": 4,
    "group_repeat_follow_probability": 0.18,
    "group_repeat_interrupt_probability": 0.10,
    "group_repeat_interrupt_probability_step": 0.12,
    "group_repeat_interrupt_text": "禁止复读",
    "group_repeat_interrupt_mode": "pool",
    "group_repeat_interrupt_provider_id": "",
    "group_repeat_interrupt_thinking_effort": "follow",
    "group_repeat_interrupt_timeout_seconds": 8.0,
    "group_repeat_interrupt_speculative_prefetch": True,
    "group_repeat_interrupt_prewarm_enabled": True,
    "group_repeat_interrupt_cancel_after_other_msgs": 2,
    "group_repeat_interrupt_quote_on_interleave": True,
    "group_repeat_interrupt_image_path": "",
    "group_repeat_interrupt_images": "[]",
    "group_repeat_interrupt_media_strategy": "image_only",
    "group_repeat_decision_engine": "probability",
    "group_repeat_laya_confidence_threshold": 0.60,
    "group_repeat_interrupt_cooldown_minutes": 5,
    "group_repeat_window_seconds": 120,
    "group_context_max_age_hours": 12,
    "group_lurking_history_enabled": False,
    "group_lurking_persist_max_messages": 700,
    "group_lurking_inject_max_messages": 300,
    "group_lurking_dedupe_host_icl": True,
    "group_vision_caption_mode": "off",
    "group_vision_provider_id": "",
    "group_vision_timeout_seconds": 75,
    "group_vision_max_concurrency": 3,
    "group_vision_sticker_policy": "dedup_once",
    "group_vision_thumb_cache_mb": 256,
    "group_vision_thumb_ttl_days": 7,
    "group_vision_coexistence_mode": "auto_yield",
    "enable_group_behavior_learning": True,
    "enable_group_behavior_imitation": True,
    "enable_group_behavior_feedback": True,
    "group_behavior_guidance": "",
    "sleep_mute_group_enabled": True,
    "sleep_mute_group_allow_wake": "none",
}
CONFIG_LIMITS = {"group_topic_thread_max": (3, 40),
                 "group_interject_min_interval_minutes": (0, 1440),
                 "group_interject_max_daily": (0, 200),
                 "group_interject_reply_now_threshold": (0.15, 0.95),
                 "group_interject_feedback_window_seconds": (60, 86400),
                 "group_repeat_trigger_threshold": (3, 20),
                 "group_repeat_interrupt_timeout_seconds": (1.0, 30.0),
                 "group_repeat_interrupt_cancel_after_other_msgs": (0, 10),
                 "group_repeat_laya_confidence_threshold": (0.30, 0.95),
                 "group_repeat_interrupt_cooldown_minutes": (0, 60),
                 "group_repeat_window_seconds": (10, 600),
                 "group_context_max_age_hours": (1, 168),
                 "group_lurking_persist_max_messages": (50, 10000),
                 "group_lurking_inject_max_messages": (16, 2000),
                 "group_vision_timeout_seconds": (30, 300),
                 "group_vision_max_concurrency": (1, 16),
                 "group_vision_thumb_cache_mb": (32, 4096),
                 "group_vision_thumb_ttl_days": (1, 90)}
CONFIG_INTERRUPT_TEXT = "group_repeat_interrupt_text"
CONFIG_INTERRUPT_MODE = "group_repeat_interrupt_mode"
CONFIG_INTERRUPT_PROVIDER_ID = "group_repeat_interrupt_provider_id"
CONFIG_INTERRUPT_THINKING_EFFORT = "group_repeat_interrupt_thinking_effort"
CONFIG_INTERRUPT_TIMEOUT = "group_repeat_interrupt_timeout_seconds"
CONFIG_INTERRUPT_SPECULATIVE_PREFETCH = "group_repeat_interrupt_speculative_prefetch"
CONFIG_INTERRUPT_PREWARM_ENABLED = "group_repeat_interrupt_prewarm_enabled"
CONFIG_INTERRUPT_CANCEL_AFTER = "group_repeat_interrupt_cancel_after_other_msgs"
CONFIG_INTERRUPT_QUOTE_INTERLEAVE = "group_repeat_interrupt_quote_on_interleave"
CONFIG_INTERRUPT_IMAGE = "group_repeat_interrupt_image_path"
CONFIG_INTERRUPT_IMAGES = "group_repeat_interrupt_images"
CONFIG_INTERRUPT_MEDIA_STRATEGY = "group_repeat_interrupt_media_strategy"
CONFIG_DECISION_ENGINE = "group_repeat_decision_engine"
CONFIG_LAYA_CONFIDENCE_THRESHOLD = "group_repeat_laya_confidence_threshold"
CONFIG_INTERRUPT_COOLDOWN_MINUTES = "group_repeat_interrupt_cooldown_minutes"
CONFIG_SLEEP_MUTE_ALLOW_WAKE = "sleep_mute_group_allow_wake"
CONFIG_VISION_CAPTION_MODE = "group_vision_caption_mode"
CONFIG_VISION_PROVIDER_ID = "group_vision_provider_id"
CONFIG_VISION_STICKER_POLICY = "group_vision_sticker_policy"
CONFIG_VISION_COEXISTENCE_MODE = "group_vision_coexistence_mode"
CONFIG_INTERJECT_STYLE_PRESET = "group_interject_style_preset"
CONFIG_INTERJECT_REPLY_NOW_THRESHOLD = "group_interject_reply_now_threshold"
CONFIG_WEIGHTS = (CONFIG_INTERRUPT_TIMEOUT, CONFIG_LAYA_CONFIDENCE_THRESHOLD, CONFIG_INTERJECT_REPLY_NOW_THRESHOLD)
CONFIG_SWITCHES = tuple(key for key, value in CONFIG_DEFAULTS.items() if type(value) is bool)
CONFIG_COUNTS = tuple(key for key, value in CONFIG_DEFAULTS.items() if type(value) is int)
CONFIG_PROBABILITIES = tuple(
    key for key, value in CONFIG_DEFAULTS.items()
    if type(value) is float and key not in CONFIG_WEIGHTS
)
GROUP_REPEAT_INTERRUPT_MODES = ("pool", "llm", "hybrid")
GROUP_REPEAT_INTERRUPT_THINKING_EFFORTS = ("follow", "off", "minimal", "low", "medium", "high")
GROUP_REPEAT_INTERRUPT_MEDIA_STRATEGIES = ("image_only", "mixed", "text_then_image")
GROUP_REPEAT_DECISION_ENGINES = ("probability", "auto_jev", "laya_only")
GROUP_REPEAT_IMAGE_SOURCES = ("upload", "sticker", "manual")
SLEEP_MUTE_ALLOW_WAKE_MODES = ("none", "mention", "urgent_mention")
GROUP_VISION_CAPTION_MODES = ("eager_background", "pre_expiry_lazy", "off")
GROUP_VISION_STICKER_POLICIES = ("dedup_once", "skip", "always")
GROUP_VISION_COEXISTENCE_MODES = ("auto_yield", "companion_primary")
_TUNING_LINKED_KEYS = frozenset({
    "group_lurking_history_enabled",
    "group_lurking_persist_max_messages",
    "group_lurking_inject_max_messages",
    "group_vision_caption_mode",
    "group_vision_timeout_seconds",
    "group_vision_max_concurrency",
    "group_vision_thumb_cache_mb",
})
MAX_INTERRUPT_TEXT = 80
MAX_INTERRUPT_LINES = 20
MAX_INTERRUPT_TEXT_TOTAL = 1600
MAX_INTERRUPT_PROVIDER_ID = 128
MAX_INTERRUPT_IMAGE_PATH = 4096
MAX_INTERRUPT_IMAGES = 10
MAX_INTERRUPT_IMAGE_LABEL = 60
MAX_INTERRUPT_IMAGE_ID = 128
MAX_INTERRUPT_IMAGES_JSON = 16384


def configuration_fields():
    """The settings this owner reads, declared once in the unified registry."""
    fields = []
    for name, default in CONFIG_DEFAULTS.items():
        low, high = CONFIG_LIMITS.get(name, (None, None))
        if name in CONFIG_WEIGHTS:
            kind = ValueKind.WEIGHT
        else:
            kind = {bool: ValueKind.BOOLEAN, int: ValueKind.INTEGER, float: ValueKind.PROBABILITY,
                    str: ValueKind.TEXT}[type(default)]
        max_chars = (
            1200 if name == "group_behavior_guidance"
            else MAX_INTERRUPT_TEXT_TOTAL if name == CONFIG_INTERRUPT_TEXT
            else MAX_INTERRUPT_PROVIDER_ID if name in (CONFIG_INTERRUPT_PROVIDER_ID, CONFIG_VISION_PROVIDER_ID)
            else MAX_INTERRUPT_IMAGES_JSON if name == CONFIG_INTERRUPT_IMAGES
            else None
        )
        decimal_places = 2 if kind is ValueKind.WEIGHT else 6
        fields.append(FieldDefinition(
            CONFIG_GROUP + "." + name, CONFIG_GROUP, CONFIG_GROUP,
            kind, default,
            minimum=low, maximum=high, maximum_chars=max_chars,
            decimal_places=decimal_places,
            apply_mode=ApplyMode.IMMEDIATE, core_only=True, owner_id=CONFIG_OWNER))
    return tuple(fields)


def parse_interrupt_text_pool(raw: str) -> tuple[str, ...]:
    """Split multi-line interrupt text into clean unique non-empty lines."""
    if type(raw) is not str or not raw:
        return ()
    seen: list[str] = []
    for part in raw.splitlines():
        line = part.strip()
        if line and line not in seen:
            seen.append(line)
    return tuple(seen)


def validate_interrupt_text(text):
    """Validate 1..20 printable interrupt lines (each <= 80 chars, total <= 1600).

    100% backward-compatible with legacy single-line strings like ``"禁止复读"``.
    Allows ``\\n`` / ``\\r`` as line delimiters while continuing to reject all
    other control characters (``ord(c) < 32`` or ``ord(c) == 127``).
    """
    if (type(text) is not str or len(text) > MAX_INTERRUPT_TEXT_TOTAL
            or any((ord(char) < 32 and char not in ("\n", "\r")) or ord(char) == 127 for char in text)):
        raise ConfigurationError(
            "group_participation_configuration",
            "the repeat interrupt text must be 1 to 20 printable lines (each at most 80 chars, total at most 1600 chars)",
        )
    lines = [part.strip() for part in text.splitlines() if part.strip()]
    if not lines or len(lines) > MAX_INTERRUPT_LINES or any(len(line) > MAX_INTERRUPT_TEXT for line in lines):
        raise ConfigurationError(
            "group_participation_configuration",
            "the repeat interrupt text must be 1 to 20 printable lines (each at most 80 chars, total at most 1600 chars)",
        )
    return text


def validate_interrupt_mode(mode):
    """Closed enum for group repeat interruption mode."""
    if type(mode) is not str or mode not in GROUP_REPEAT_INTERRUPT_MODES:
        raise ConfigurationError(
            "group_participation_configuration",
            "group_repeat_interrupt_mode must be one of: pool, llm, hybrid",
        )
    return mode


def validate_interrupt_provider_id(provider_id):
    """Optional live AstrBot text provider ID (blank means auto-follow)."""
    if (type(provider_id) is not str or len(provider_id) > MAX_INTERRUPT_PROVIDER_ID
            or any(ord(char) < 32 or ord(char) == 127 for char in provider_id)):
        raise ConfigurationError(
            "group_participation_configuration",
            "group_repeat_interrupt_provider_id must be a printable provider ID (at most 128 chars)",
        )
    return provider_id


def validate_interrupt_thinking_effort(effort):
    """Closed enum for user-selected repeat interruption thinking effort."""
    if type(effort) is not str or effort not in GROUP_REPEAT_INTERRUPT_THINKING_EFFORTS:
        raise ConfigurationError(
            "group_participation_configuration",
            "group_repeat_interrupt_thinking_effort must be one of: follow, off, minimal, low, medium, high",
        )
    return effort


def validate_interrupt_timeout_seconds(timeout):
    """User-selected repeat interruption timeout in seconds (1.0..30.0)."""
    low, high = CONFIG_LIMITS[CONFIG_INTERRUPT_TIMEOUT]
    if (type(timeout) not in (int, float) or isinstance(timeout, bool)
            or not math.isfinite(timeout) or not low <= float(timeout) <= high):
        raise ConfigurationError(
            "group_participation_configuration",
            f"{CONFIG_INTERRUPT_TIMEOUT} must be between {low} and {high} seconds",
        )
    return float(timeout)


def validate_interrupt_image_path(path):
    """An optional local host path, never a URL or a member-provided attachment."""
    if (type(path) is not str or len(path) > MAX_INTERRUPT_IMAGE_PATH
            or any(ord(char) < 32 or ord(char) == 127 for char in path)):
        raise ConfigurationError("group_participation_configuration",
                                 "the repeat interrupt image must be a printable local path")
    return path


def validate_interrupt_images(raw):
    """Validate up to 10 interrupt gallery entries and return canonical JSON string.

    Accepts either a JSON array string (storage/API wire form) or a Python list/tuple
    of dicts. Each item must carry ``{id, path, source, label}`` with strict bounds.
    """
    if isinstance(raw, (list, tuple)):
        items = list(raw)
    elif type(raw) is str:
        if len(raw) > MAX_INTERRUPT_IMAGES_JSON:
            raise ConfigurationError(
                "group_participation_configuration",
                "group_repeat_interrupt_images exceeds maximum serialized length",
            )
        if not raw.strip():
            items = []
        else:
            try:
                parsed = json.loads(raw)
            except (TypeError, ValueError) as error:
                raise ConfigurationError(
                    "group_participation_configuration",
                    "group_repeat_interrupt_images must be a valid JSON list",
                ) from error
            if type(parsed) is not list:
                raise ConfigurationError(
                    "group_participation_configuration",
                    "group_repeat_interrupt_images must be a list of image entries",
                )
            items = parsed
    else:
        raise ConfigurationError(
            "group_participation_configuration",
            "group_repeat_interrupt_images must be a JSON string or list of image entries",
        )
    if len(items) > MAX_INTERRUPT_IMAGES:
        raise ConfigurationError(
            "group_participation_configuration",
            f"group_repeat_interrupt_images allows at most {MAX_INTERRUPT_IMAGES} images",
        )
    normalized = []
    seen_ids = set()
    allowed_keys = {"id", "path", "source", "label"}
    for entry in items:
        if type(entry) is not dict or set(entry) - allowed_keys:
            raise ConfigurationError(
                "group_participation_configuration",
                "each repeat interrupt image entry must be an object with id, path, source, and optional label",
            )
        item_id = entry.get("id")
        if (type(item_id) is not str or not item_id.strip() or len(item_id) > MAX_INTERRUPT_IMAGE_ID
                or any(ord(ch) < 32 or ord(ch) == 127 for ch in item_id)):
            raise ConfigurationError(
                "group_participation_configuration",
                "each repeat interrupt image id must be a non-empty printable string",
            )
        item_id = item_id.strip()
        if item_id in seen_ids:
            raise ConfigurationError(
                "group_participation_configuration",
                "repeat interrupt image ids must be unique",
            )
        seen_ids.add(item_id)
        item_path = entry.get("path")
        if (type(item_path) is not str or not item_path.strip() or len(item_path) > MAX_INTERRUPT_IMAGE_PATH
                or any(ord(ch) < 32 or ord(ch) == 127 for ch in item_path)):
            raise ConfigurationError(
                "group_participation_configuration",
                "each repeat interrupt image path must be a non-empty printable local path",
            )
        item_path = item_path.strip()
        lower_path = item_path.lower()
        if lower_path.startswith(("http://", "https://", "data:", "file://")):
            raise ConfigurationError(
                "group_participation_configuration",
                "repeat interrupt image path must be a local file or sticker reference, never a URL",
            )
        source = entry.get("source", "upload")
        if type(source) is not str or source not in GROUP_REPEAT_IMAGE_SOURCES:
            raise ConfigurationError(
                "group_participation_configuration",
                "repeat interrupt image source must be one of: upload, sticker, manual",
            )
        label = entry.get("label", "")
        if (type(label) is not str or len(label) > MAX_INTERRUPT_IMAGE_LABEL
                or any(ord(ch) < 32 or ord(ch) == 127 for ch in label)):
            raise ConfigurationError(
                "group_participation_configuration",
                f"repeat interrupt image label must be printable text (at most {MAX_INTERRUPT_IMAGE_LABEL} chars)",
            )
        normalized.append({
            "id": item_id,
            "path": item_path,
            "source": source,
            "label": label.strip(),
        })
    encoded = json.dumps(normalized, ensure_ascii=False, separators=(",", ":"))
    if len(encoded) > MAX_INTERRUPT_IMAGES_JSON:
        raise ConfigurationError(
            "group_participation_configuration",
            "group_repeat_interrupt_images exceeds maximum serialized length",
        )
    return encoded


def parse_interrupt_images(raw) -> list[dict]:
    """Parse ``group_repeat_interrupt_images`` into clean normalized dicts."""
    if raw is None or raw == "" or raw == "[]":
        return []
    canonical = validate_interrupt_images(raw)
    return json.loads(canonical)


def resolve_interrupt_image_candidates(settings) -> list[dict]:
    """Return deduplicated candidate interrupt images, transparently honoring legacy single path."""
    candidates: list[dict] = []
    seen_paths: set[str] = set()
    raw_gallery = settings.get(CONFIG_INTERRUPT_IMAGES) if isinstance(settings, dict) else None
    if raw_gallery:
        try:
            for item in parse_interrupt_images(raw_gallery):
                path = str(item.get("path") or "").strip()
                if path and path not in seen_paths:
                    seen_paths.add(path)
                    candidates.append(dict(item))
        except ConfigurationError:
            pass
    legacy_path = str((settings or {}).get(CONFIG_INTERRUPT_IMAGE) or "").strip() if isinstance(settings, dict) else ""
    if legacy_path and legacy_path not in seen_paths:
        candidates.append({
            "id": "legacy",
            "path": legacy_path,
            "source": "manual",
            "label": "",
        })
    return candidates


def validate_interrupt_media_strategy(strategy):
    """Closed enum for group repeat text/image media strategy."""
    if type(strategy) is not str or strategy not in GROUP_REPEAT_INTERRUPT_MEDIA_STRATEGIES:
        raise ConfigurationError(
            "group_participation_configuration",
            "group_repeat_interrupt_media_strategy must be one of: image_only, mixed, text_then_image",
        )
    return strategy


def validate_repeat_decision_engine(engine):
    """Closed enum for group repeat trigger decision engine."""
    if type(engine) is not str or engine not in GROUP_REPEAT_DECISION_ENGINES:
        raise ConfigurationError(
            "group_participation_configuration",
            "group_repeat_decision_engine must be one of: probability, auto_jev, laya_only",
        )
    return engine


def validate_laya_confidence_threshold(threshold):
    """User-configurable Laya confidence floor for group repeat decisions (0.30..0.95)."""
    low, high = CONFIG_LIMITS[CONFIG_LAYA_CONFIDENCE_THRESHOLD]
    if (type(threshold) not in (int, float) or isinstance(threshold, bool)
            or not math.isfinite(threshold) or not low <= float(threshold) <= high):
        raise ConfigurationError(
            "group_participation_configuration",
            f"{CONFIG_LAYA_CONFIDENCE_THRESHOLD} must be between {low} and {high}",
        )
    return float(threshold)


def validate_sleep_mute_allow_wake(mode):
    """Closed wake-override enum for sleeping group-chat muting."""
    if type(mode) is not str or mode not in SLEEP_MUTE_ALLOW_WAKE_MODES:
        raise ConfigurationError(
            "group_participation_configuration",
            "sleep_mute_group_allow_wake must be one of: none, mention, urgent_mention",
        )
    return mode


def validate_vision_caption_mode(mode):
    """Closed enum for companion-owned group image vision mode."""
    if type(mode) is not str or mode not in GROUP_VISION_CAPTION_MODES:
        raise ConfigurationError(
            "group_participation_configuration",
            "group_vision_caption_mode must be one of: eager_background, pre_expiry_lazy, off",
        )
    return mode


def validate_vision_provider_id(provider_id):
    """Optional provider ID for group image pre-captioning (empty = active multimodal main model)."""
    if type(provider_id) is not str or len(provider_id) > MAX_INTERRUPT_PROVIDER_ID or any(
        ord(char) < 32 or ord(char) == 127 for char in provider_id
    ):
        raise ConfigurationError(
            "group_participation_configuration",
            f"group_vision_provider_id must be a single-line string of at most {MAX_INTERRUPT_PROVIDER_ID} chars",
        )
    return provider_id


def validate_vision_sticker_policy(policy):
    """Closed enum for sticker caption deduplication policy."""
    if type(policy) is not str or policy not in GROUP_VISION_STICKER_POLICIES:
        raise ConfigurationError(
            "group_participation_configuration",
            "group_vision_sticker_policy must be one of: dedup_once, skip, always",
        )
    return policy


def validate_vision_coexistence_mode(mode):
    """Closed enum for coexistence with AstrBot built-in image_caption."""
    if type(mode) is not str or mode not in GROUP_VISION_COEXISTENCE_MODES:
        raise ConfigurationError(
            "group_participation_configuration",
            "group_vision_coexistence_mode must be one of: auto_yield, companion_primary",
        )
    return mode


def validate_interject_style_preset(preset):
    """Closed enum for group interjection style preset."""
    if type(preset) is not str or preset not in GROUP_INTERJECT_STYLE_PRESET_IDS:
        raise ConfigurationError(
            "group_participation_configuration",
            "group_interject_style_preset must be one of: " + ", ".join(GROUP_INTERJECT_STYLE_PRESET_IDS),
        )
    return preset


def validate_interject_reply_now_threshold(value):
    low, high = CONFIG_LIMITS[CONFIG_INTERJECT_REPLY_NOW_THRESHOLD]
    if (
        type(value) not in (int, float)
        or isinstance(value, bool)
        or not math.isfinite(value)
        or not low <= float(value) <= high
    ):
        raise ConfigurationError(
            "group_participation_configuration",
            f"{CONFIG_INTERJECT_REPLY_NOW_THRESHOLD} must be between {low} and {high}",
        )
    return float(value)


class GroupParticipationConfigurationOwner(SparseConfigurationOwner):
    """Window-scoped group participation settings.

    The open fields already carry their bounds in the registry, but
    ``group_repeat_interrupt_text`` does not: its rule also bans control
    characters and a blank line, and the contract publishes no string lengths.
    ``group_participation_settings`` re-checks it on every read, so without the
    two overrides below an out-of-range line would be accepted here and then make
    the whole group unreadable on the next turn.
    """

    owner_id = CONFIG_OWNER

    @staticmethod
    def _normalize_changes(changes):
        if not changes:
            return changes
        full_key = CONFIG_GROUP + "." + CONFIG_INTERRUPT_IMAGES
        if full_key in changes and isinstance(changes[full_key], (list, tuple)):
            updated = dict(changes)
            updated[full_key] = validate_interrupt_images(changes[full_key])
            return updated
        return changes

    def preview_set(self, target, fields, *, changes):
        result = super().preview_set(target, fields, changes=self._normalize_changes(changes))
        _check_interrupt_text(result)
        return result

    def write(self, target, fields, *, changes, reset, expected_revision, observed_at):
        with self.store.transaction():
            result = super().write(target, fields, changes=self._normalize_changes(changes), reset=reset,
                                   expected_revision=expected_revision, observed_at=observed_at)
            _check_interrupt_text(self.read(target, fields).fields)
            return result


def _check_interrupt_text(fields):
    """Validate group repeat interruption and enum settings before storing a snapshot."""
    item = fields.get(CONFIG_GROUP + "." + CONFIG_INTERRUPT_TEXT)
    if item is not None:
        validate_interrupt_text(item.value)
    mode = fields.get(CONFIG_GROUP + "." + CONFIG_INTERRUPT_MODE)
    if mode is not None:
        validate_interrupt_mode(mode.value)
    provider_id = fields.get(CONFIG_GROUP + "." + CONFIG_INTERRUPT_PROVIDER_ID)
    if provider_id is not None:
        validate_interrupt_provider_id(provider_id.value)
    effort = fields.get(CONFIG_GROUP + "." + CONFIG_INTERRUPT_THINKING_EFFORT)
    if effort is not None:
        validate_interrupt_thinking_effort(effort.value)
    timeout = fields.get(CONFIG_GROUP + "." + CONFIG_INTERRUPT_TIMEOUT)
    if timeout is not None:
        validate_interrupt_timeout_seconds(timeout.value)
    image = fields.get(CONFIG_GROUP + "." + CONFIG_INTERRUPT_IMAGE)
    if image is not None:
        validate_interrupt_image_path(image.value)
    images = fields.get(CONFIG_GROUP + "." + CONFIG_INTERRUPT_IMAGES)
    if images is not None:
        validate_interrupt_images(images.value)
    media_strategy = fields.get(CONFIG_GROUP + "." + CONFIG_INTERRUPT_MEDIA_STRATEGY)
    if media_strategy is not None:
        validate_interrupt_media_strategy(media_strategy.value)
    decision_engine = fields.get(CONFIG_GROUP + "." + CONFIG_DECISION_ENGINE)
    if decision_engine is not None:
        validate_repeat_decision_engine(decision_engine.value)
    laya_conf = fields.get(CONFIG_GROUP + "." + CONFIG_LAYA_CONFIDENCE_THRESHOLD)
    if laya_conf is not None:
        validate_laya_confidence_threshold(laya_conf.value)
    guidance = fields.get(CONFIG_GROUP + ".group_behavior_guidance")
    if guidance is not None and (type(guidance.value) is not str or len(guidance.value) > 1200):
        raise ConfigurationError("group_participation_configuration", "behavior guidance must be at most 1200 characters")
    allow_wake = fields.get(CONFIG_GROUP + "." + CONFIG_SLEEP_MUTE_ALLOW_WAKE)
    if allow_wake is not None:
        validate_sleep_mute_allow_wake(allow_wake.value)
    vision_mode = fields.get(CONFIG_GROUP + "." + CONFIG_VISION_CAPTION_MODE)
    if vision_mode is not None:
        validate_vision_caption_mode(vision_mode.value)
    vision_provider = fields.get(CONFIG_GROUP + "." + CONFIG_VISION_PROVIDER_ID)
    if vision_provider is not None:
        validate_vision_provider_id(vision_provider.value)
    sticker_policy = fields.get(CONFIG_GROUP + "." + CONFIG_VISION_STICKER_POLICY)
    if sticker_policy is not None:
        validate_vision_sticker_policy(sticker_policy.value)
    coexistence = fields.get(CONFIG_GROUP + "." + CONFIG_VISION_COEXISTENCE_MODE)
    if coexistence is not None:
        validate_vision_coexistence_mode(coexistence.value)
    interject_preset = fields.get(CONFIG_GROUP + "." + CONFIG_INTERJECT_STYLE_PRESET)
    if interject_preset is not None:
        validate_interject_style_preset(interject_preset.value)
    reply_now_thresh = fields.get(CONFIG_GROUP + "." + CONFIG_INTERJECT_REPLY_NOW_THRESHOLD)
    if reply_now_thresh is not None:
        validate_interject_reply_now_threshold(reply_now_thresh.value)


def group_participation_settings(runtime, context):
    """The effective settings for this exact group window.

    Read through the owner directly, exactly like the memory episode settings:
    the values are bounded reference material for one group turn, and the
    registered definitions are what the configuration surface validates.
    Untouched default fields seamlessly inherit smart defaults from the active
    5-tier performance tuning plan while 100% honoring explicit user overrides.
    """
    from companion_v2.storage.tuning_config import active_performance_plan

    target = ConfigTarget(context.scope.installation_id, ConfigLayer.WINDOW,
                          context.role_binding.role, context.scope)
    snapshot = GroupParticipationConfigurationOwner(runtime).read(target, configuration_fields())
    plan = active_performance_plan()
    plan_values = plan.values if plan is not None else None
    settings = {}
    for key, item in snapshot.fields.items():
        short_key = key.removeprefix(CONFIG_GROUP + ".")
        val = item.value
        if (
            not item.explicit
            and short_key in _TUNING_LINKED_KEYS
            and isinstance(plan_values, dict)
            and short_key in plan_values
        ):
            val = plan_values[short_key]
        settings[short_key] = val
    for name in CONFIG_SWITCHES:
        if type(settings[name]) is not bool:
            raise ConfigurationError("group_participation_configuration", "group participation switches must be boolean")
    for name in CONFIG_COUNTS:
        if type(settings[name]) is not int or isinstance(settings[name], bool) or not CONFIG_LIMITS[name][0] <= settings[name] <= CONFIG_LIMITS[name][1]:
            raise ConfigurationError("group_participation_configuration", f"{name} is outside its declared range")
    for name in CONFIG_PROBABILITIES:
        value = settings[name]
        if type(value) not in (int, float) or isinstance(value, bool) or not 0 <= value <= 1:
            raise ConfigurationError("group_participation_configuration", f"{name} must be a fraction between 0 and 1")
    validate_interrupt_timeout_seconds(settings[CONFIG_INTERRUPT_TIMEOUT])
    validate_interrupt_text(settings[CONFIG_INTERRUPT_TEXT])
    validate_interrupt_mode(settings[CONFIG_INTERRUPT_MODE])
    validate_interrupt_provider_id(settings[CONFIG_INTERRUPT_PROVIDER_ID])
    validate_interrupt_thinking_effort(settings[CONFIG_INTERRUPT_THINKING_EFFORT])
    validate_interrupt_image_path(settings[CONFIG_INTERRUPT_IMAGE])
    settings[CONFIG_INTERRUPT_IMAGES] = parse_interrupt_images(settings[CONFIG_INTERRUPT_IMAGES])
    validate_interrupt_media_strategy(settings[CONFIG_INTERRUPT_MEDIA_STRATEGY])
    validate_repeat_decision_engine(settings[CONFIG_DECISION_ENGINE])
    validate_laya_confidence_threshold(settings[CONFIG_LAYA_CONFIDENCE_THRESHOLD])
    if type(settings["group_behavior_guidance"]) is not str or len(settings["group_behavior_guidance"]) > 1200:
        raise ConfigurationError("group_participation_configuration", "behavior guidance must be at most 1200 characters")
    validate_sleep_mute_allow_wake(settings[CONFIG_SLEEP_MUTE_ALLOW_WAKE])
    validate_vision_caption_mode(settings[CONFIG_VISION_CAPTION_MODE])
    validate_vision_provider_id(settings[CONFIG_VISION_PROVIDER_ID])
    validate_vision_sticker_policy(settings[CONFIG_VISION_STICKER_POLICY])
    validate_vision_coexistence_mode(settings[CONFIG_VISION_COEXISTENCE_MODE])
    validate_interject_style_preset(settings[CONFIG_INTERJECT_STYLE_PRESET])
    validate_interject_reply_now_threshold(settings[CONFIG_INTERJECT_REPLY_NOW_THRESHOLD])
    return settings


def group_participation_explicit_fields(runtime, context) -> frozenset[str]:
    """Return field names explicitly configured (not falling back to defaults) for this group."""
    target = ConfigTarget(context.scope.installation_id, ConfigLayer.WINDOW,
                          context.role_binding.role, context.scope)
    snapshot = GroupParticipationConfigurationOwner(runtime).read(target, configuration_fields())
    return frozenset(
        key.removeprefix(CONFIG_GROUP + ".")
        for key, item in snapshot.fields.items()
        if getattr(item, "source", None) is not None or getattr(item, "explicit", False)
    )


class GroupParticipation:
    actions = frozenset({ACTION})
    catalog = (ToolSpec(ACTION, "按原人格决定本轮群聊参与或安静旁听；skip 可与互动学习、反馈笔记同批调用，不能与业务操作同批或在其后调用。",
        encode({"type": "object", "properties": {
            "mode": {"type": "string", "enum": ["reply", "skip"]},
            "reason": {"type": "string", "maxLength": 256}},
            "required": ["mode"], "additionalProperties": False})),)

    def __init__(self, messages):
        self.messages, self.runtime, self.tasks = messages, messages.runtime, messages.tasks
        self.records = GroupPresenceStore(self.runtime)
        self.speech = GroupSpeechLedger(self.runtime)
        self.admission = GroupReplyAdmission(messages)
        from .behavior import GroupBehavior
        self.behavior = GroupBehavior(messages)
        self._frozen_turns = {}
        self._reflection_day = ""

    def advance_reflection(self):
        """Clean recoverable placeholder artifacts once per group-local day."""
        day = day_key(self.tasks.now(), self.messages.timezone_name)
        if day == self._reflection_day:
            return 0
        self._reflection_day = day
        try:
            return self.records.clean_media_placeholders()
        except Exception:
            return 0

    def catalog_for(self, context):
        if context.scope.kind is not ScopeKind.GROUP:
            return ()
        self.messages.group_context.authorize(context, self.tasks.now())
        return self.catalog

    def augment(self, batch, context, request, at):
        self.messages.group_context.authorize(context, at)
        instruction = request.instruction + "\n" + INSTRUCTION
        admission = self.admission.recorded(context, batch["batch_id"])
        if (admission is not None and not admission["mentioned"]
                and any(reason != "role_choice" for reason in admission["reasons"])):
            reasons = "、".join(REASONS[reason] for reason in admission["reasons"] if reason in REASONS)
            instruction += ("\n本轮没有明确 @，入站候选依据是：" + reasons
                            + "。候选只表示可以考虑参与；仍须按当前语境判断，不适合就调用 choose(mode=skip)，"
                            "决定接话时直接写出回复，不要先调用 group.participation.choose。")
            if any(reason in ("active_follow_up", "reply_follow_up") for reason in admission["reasons"]):
                instruction += ("这是机器人上一轮互动后的非点名接话候选，发言者可能是另一位群成员；结合上一轮群聊上下文，"
                                "若仍在回答你的追问、补充刚才未说完的信息或顺着刚才与你的话头继续交流，可直接自然接住回复；"
                                "若对话已收尾或对方已转向他人，则选择 skip。时间接近和话题相关都不等于仍在向你说话，"
                                "不要为了保持对话而逐句跟答，也不必反复回应礼貌收尾。")
        saved = json.loads(batch["contributions_json"])
        captured = saved.get("reply_settings") if isinstance(saved, dict) else None
        if captured is not None:
            if type(captured) is not dict or type(captured.get("settings")) is not dict:
                raise TaskError("group_participation_settings", "original reply settings are invalid")
            validate_reply_settings(captured["settings"])
        settings = captured["settings"] if captured is not None else {}
        # The hints freeze on their first build for this batch. A mid-turn
        # group-memory write may retire dependent history materials, and
        # recomputing derived guidance from the shrunken snapshot would break the
        # turn's instruction prefix contract. Request builds run inside a read
        # snapshot, so the freeze lives in memory; a restart recovers with a new
        # session that re-anchors its own first build.
        frozen = self._frozen_turns.get(batch["batch_id"])
        if frozen is None:
            frozen = self._build_turn(context, request, settings)
            if len(self._frozen_turns) >= 32:
                self._frozen_turns.pop(next(iter(self._frozen_turns)))
            self._frozen_turns[batch["batch_id"]] = frozen
        return replace(request, instruction=instruction + frozen["hints"])

    def air_settings(self, settings):
        """Expose the air-guard values the high-intensity gate reads.

        The topic gate needs the same window/threshold as the closeout; keeping
        one reader avoids a second, drifting copy of those defaults.
        """
        return group_air_settings(settings)

    def high_intensity_state(self, context, instruction, *, at, settings):
        """Read the opt-in hard closeout from confirmed role turns.

        The window/threshold/cooldown live in the air-guard group so V2 does not
        grow a second set of near-identical settings.  No merge queue is kept
        here: the ordinary group turn path still owns message batching.
        """
        air = group_air_settings(settings)
        if not air["group_high_intensity_enabled"]:
            return {"active": False, "recent_wakeups": 0, "threshold": 0,
                    "window_seconds": 0, "cooldown_seconds": 0, "until": "",
                    "remaining_seconds": 0}
        _, turns = self.admission.native_participation_history(
            context, instruction, at=at)
        rounds = [when for turn in turns
                  if (when := parse_moment(turn.get("returned_at"))) is not None]
        return group_high_intensity.state(
            rounds, at,
            window_seconds=air["group_air_guard_window_seconds"],
            threshold=max(2, air["group_air_guard_max_bot_replies"]),
            cooldown_seconds=air["group_air_guard_cooldown_seconds"],
        )

    def evaluate_air_guard(
        self,
        context,
        instruction,
        *,
        at,
        settings,
        reason: str,
        addressed: bool,
        event_id: str = "",
        closeout=None,
        is_known_peer_bot: bool = False,
    ):
        """Evaluate ``group_air_guard_mode`` via ``group_high_intensity`` reusing ``GroupSpeechLedger``."""
        air = group_air_settings(settings)
        mode = air.get("group_air_guard_mode", group_high_intensity.DEFAULT_GROUP_AIR_GUARD_MODE)
        if not air["group_air_guard_enabled"]:
            mode = "prompt_hint"
        active_closeout = (
            closeout
            if closeout is not None
            else self.high_intensity_state(context, instruction, at=at, settings=settings)
        )
        echo_backoff = False
        echo_breaker = getattr(self.admission, "echo_breaker", None)
        if echo_breaker is not None and hasattr(context, "scope"):
            sender_id = str(getattr(getattr(getattr(context, "actor", None), "principal", None), "native_account_id", "") or "").strip()
            extra_peers = ()
            if isinstance(settings, dict):
                cfg_peers = settings.get("group_peer_bot_ids")
                if isinstance(cfg_peers, (list, tuple, set, frozenset)):
                    extra_peers = tuple(str(x).strip() for x in cfg_peers if str(x).strip())
            if sender_id:
                echo_dec = echo_breaker.evaluate(
                    self.admission._echo_group_key(context),
                    sender_id,
                    now=at.timestamp() if hasattr(at, "timestamp") else float(at),
                    addressed_bot=addressed,
                    is_known_peer_bot=bool(is_known_peer_bot),
                    extra_peer_ids=extra_peers,
                )
                echo_backoff = echo_dec.action == "backoff"
        if mode == "prompt_hint":
            return group_high_intensity.evaluate_group_air_guard(
                mode,
                group_high_intensity.GroupAirGuardInput(
                    reason=reason,
                    addressed=addressed,
                    at=at,
                    closeout=active_closeout,
                    window_seconds=air["group_air_guard_window_seconds"],
                    max_bot_replies=air["group_air_guard_max_bot_replies"],
                    owner_key=owner_key(context),
                    event_id=str(event_id or ""),
                    echo_loop_backoff=echo_backoff,
                ),
            )
        items, turns = self.admission.native_participation_history(context, instruction, at=at)
        bot_rounds = tuple(
            when for turn in turns
            if (when := parse_moment(turn.get("returned_at"))) is not None
        )
        member_timestamps = tuple(
            when for item in items
            if item.get("kind") == "member"
            and (when := parse_moment(item.get("received_at"))) is not None
        )
        owner = owner_key(context)
        ledger_record = self.speech.load(owner)
        return group_high_intensity.evaluate_group_air_guard(
            mode,
            group_high_intensity.GroupAirGuardInput(
                reason=reason,
                addressed=addressed,
                at=at,
                closeout=active_closeout,
                bot_rounds=bot_rounds,
                recent_member_timestamps=member_timestamps,
                ledger_record=ledger_record,
                window_seconds=air["group_air_guard_window_seconds"],
                max_bot_replies=air["group_air_guard_max_bot_replies"],
                owner_key=owner,
                event_id=str(event_id or ""),
                echo_loop_backoff=echo_backoff,
            ),
        )

    def _build_turn(self, context, request, settings):
        """Derive every participation reference for one group turn, without writing.

        The repeated-history read stays exactly as it was; the observation,
        interjection and repeat references are additive and derive only from that
        same admitted material plus the registered settings.
        """
        # The original input time is the time base on every continuation and recovery.
        at = request.event.received_at
        recent = tuple(json.loads(material.payload) for material in request.context.materials
            if material.purpose == "group_conversation_history")
        parts = tuple(item["part_id"] for item in recent if item.get("type") == "confirmed_group_reply")
        batches = {row["part_id"]: row["batch_id"] for row in self.runtime.read_all(
            "SELECT part_id, batch_id FROM conversation_parts WHERE part_id IN ("
            + ",".join("?" for _ in parts) + ")", parts)} if parts else {}
        if set(batches) != set(parts):
            raise TaskError("group_participation_history", "confirmed reply history lost its original batch")
        texts = [clean_group_text(material.payload) for material in request.context.materials
                 if material.purpose == "current_source" or material.purpose.startswith("merged_input:")]
        current = " ".join(texts)
        hints = group_hints(request, context, settings, recent, batches, current_text=current)
        values = group_participation_settings(self.runtime, context)
        explicit_fields = group_participation_explicit_fields(self.runtime, context)
        interjection = self._interjection_policy(values, settings, explicit_fields=explicit_fields)
        repeat_policy = self._repeat_policy(values)
        owner = owner_key(context)
        speaker = context.actor.principal.native_account_id
        visible = (*history_items(recent),
                   *({"kind": "member", "speaker_id": speaker, "received_at": at.isoformat(), "text": text}
                     for text in texts))
        safety = group_safety_settings(settings)
        observation = observe(self.records, owner=owner, settings=values, items=visible,
                              at=at, current_speaker=speaker)
        hints += observation_instruction(values, observation["facts"], safety)
        resolved = self.speech.resolve(self.speech.load(owner), at=at, day=day_key(at, self.messages.timezone_name),
                                       policy=interjection, items=visible, origin_key=context.key,
                                       timezone_name=self.messages.timezone_name)
        mood = (observation["facts"].get("mood") or {}).get("top_mood", "")
        facts = interjection_state(interjection, resolved["record"], at=at,
                                   initiative=bool(current) and not addresses_role(current, self._address_words(settings)),
                                   reasons=openings(current, mood_top=mood),
                                   interest_probability=group_wakeup_settings(settings)["group_wakeup_interest_probability"])
        hints += interjection_instruction(facts)
        repeat = repeat_state(repeat_policy, resolved["record"], at=at,
                              burst=best_burst(visible, texts, at=at, policy=repeat_policy))
        hints += repeat_instruction(repeat)
        act, signature = self._act_for(repeat, facts)
        return {"hints": hints, "owner": owner, "observation": observation["records"], "speech": resolved["record"],
                "mentioned": any(marker in text for text in texts for marker in ADDRESS_MARKERS),
                "day": day_key(at, self.messages.timezone_name), "act": act, "act_signature": signature}

    def observe_early(self, context, *, text, speaker_id, received_at, event_id=None, turn_intent_bundle=None,
                      reply_ids=(), speaker_name="", speaker_role="", components=None, media_refs=(),
                      message_id="", persist_records: bool = True,
                      peer_bot_ids=(), is_known_peer_bot: bool = False):
        """Fold one authenticated group message before reply admission.

        V1's observation hook ran even when its later reply path chose to stay
        quiet or could not prepare an optional attachment.  V2 used to defer
        this fold until ``_record`` after a generation turn, which meant a
        failed reply made the group invisible to the next turn.  This method is
        intentionally model-free and send-free: it only writes the bounded
        observation records that are enabled for this group window.  When
        ``persist_records`` is ``False`` (temporary non-whitelisted group turns),
        only the in-memory admission buffer is populated.
        """
        if context.scope.kind is not ScopeKind.GROUP:
            return False
        raw_text = str(text or "")
        cleaned_text = clean_group_text(raw_text)
        if type(speaker_id) is not str or not speaker_id.strip():
            return False
        if not isinstance(received_at, datetime) or received_at.tzinfo is None:
            return False
        from .reset import boundary
        reset = boundary(self.runtime, context.scope)
        if reset is not None and stamp(received_at) <= reset["reset_at"]:
            return False
        try:
            settings = group_participation_settings(self.runtime, context)
        except Exception:
            settings = dict(CONFIG_DEFAULTS)
        self.admission.observe(
            context,
            text=raw_text if (components or media_refs) else cleaned_text,
            speaker_id=speaker_id,
            received_at=received_at,
            event_id=event_id,
            reply_ids=reply_ids,
            speaker_name=speaker_name,
            speaker_role=speaker_role,
            components=components,
            media_refs=media_refs,
            message_id=message_id,
            persist_max_messages=settings.get("group_lurking_persist_max_messages", 700),
            persist_lurking=bool(persist_records) and bool(settings.get("group_lurking_history_enabled", False)),
            peer_bot_ids=peer_bot_ids,
            is_known_peer_bot=is_known_peer_bot,
        )
        text = cleaned_text
        if not text:
            return False  # media-only messages break the burst, without becoming expression evidence
        if not persist_records:
            return True
        try:
            self.behavior.observe(context, text=text, speaker_id=speaker_id, received_at=received_at, event_id=event_id)
            item = history_items(({
                "type": "group_member_message",
                "speaker_id": speaker_id,
                "received_at": stamp(received_at),
                "text": text,
            },))[0]
            observation = observe(self.records, owner=owner_key(context), settings=settings,
                                  items=(item,), at=received_at, current_speaker=speaker_id,
                                  turn_intent_bundle=turn_intent_bundle)
            records = observation["records"]
            if not records:
                return False
            with self.runtime.transaction() as connection:
                for kind, document in records.items():
                    self.records.write(connection, owner_key(context), kind, document)
            return True
        except Exception as error:
            from companion_v2.storage.runtime import StorageWriterBusyError
            if isinstance(error, StorageWriterBusyError):
                raise
            # Observation is an additive reference. A malformed optional setting
            # or a transient metadata write must never reject the authenticated
            # group route or change the reply decision.
            return False

    @staticmethod
    def _address_words(settings):
        wakeup = group_wakeup_settings(settings)
        name = wakeup["group_wakeup_bot_name"] if wakeup["group_wakeup_bot_name_enabled"] else ""
        return tuple(dict.fromkeys((*wakeup["group_wakeup_direct_words"], *((name,) if name else ()))))

    @staticmethod
    def _interjection_policy(values, settings, *, explicit_fields=None):
        preset = resolve_interjection_preset(values.get(CONFIG_INTERJECT_STYLE_PRESET))
        raw_interval = values["group_interject_min_interval_minutes"]
        raw_max_daily = values["group_interject_max_daily"]
        raw_dynamic = bool(values.get("group_interject_dynamic_decay_enabled", False))
        raw_threshold = float(values.get(CONFIG_INTERJECT_REPLY_NOW_THRESHOLD, DEFAULT_REPLY_NOW_THRESHOLD))
        if preset.id not in ("classic", "custom"):
            if explicit_fields is not None:
                effective_interval = (
                    raw_interval
                    if "group_interject_min_interval_minutes" in explicit_fields
                    else preset.base_interval_minutes
                )
                effective_daily = (
                    raw_max_daily
                    if "group_interject_max_daily" in explicit_fields
                    else preset.soft_daily_cap
                )
                effective_dynamic = (
                    raw_dynamic
                    if "group_interject_dynamic_decay_enabled" in explicit_fields
                    else preset.dynamic_decay_enabled
                )
                effective_threshold = (
                    raw_threshold
                    if CONFIG_INTERJECT_REPLY_NOW_THRESHOLD in explicit_fields
                    else preset.reply_now_threshold
                )
            else:
                effective_interval = (
                    preset.base_interval_minutes
                    if raw_interval == CONFIG_DEFAULTS["group_interject_min_interval_minutes"]
                    else raw_interval
                )
                effective_daily = (
                    preset.soft_daily_cap
                    if raw_max_daily == CONFIG_DEFAULTS["group_interject_max_daily"]
                    else raw_max_daily
                )
                effective_dynamic = preset.dynamic_decay_enabled or raw_dynamic
                effective_threshold = (
                    preset.reply_now_threshold
                    if abs(raw_threshold - DEFAULT_REPLY_NOW_THRESHOLD) < 1e-9
                    else raw_threshold
                )
        else:
            effective_interval = raw_interval
            effective_daily = raw_max_daily
            effective_dynamic = raw_dynamic
            effective_threshold = raw_threshold
        return InterjectionPolicy(
            enabled=values["enable_group_interjection"],
            min_interval_seconds=effective_interval * 60,
            max_daily=effective_daily,
            feedback_enabled=values["enable_group_interjection_feedback"],
            feedback_window_seconds=values["group_interject_feedback_window_seconds"],
            address_words=GroupParticipation._address_words(settings),
            style_preset=preset.id,
            dynamic_decay_enabled=effective_dynamic,
            reply_now_threshold=effective_threshold,
        )

    def interjection_runtime_policy(self, context, *, values, settings, at):
        """Build the runtime dynamic-decay + speech-ledger snapshot for admission/Laya gating."""
        try:
            explicit_fields = group_participation_explicit_fields(self.runtime, context)
        except Exception:
            explicit_fields = None
        policy = self._interjection_policy(values, settings, explicit_fields=explicit_fields)
        preset = resolve_interjection_preset(policy.style_preset)
        used_today = 0
        recent_acts: tuple[str, ...] = ()
        try:
            owner = owner_key(context)
            record = self.speech.load(owner)
            day = day_key(at, self.messages.timezone_name)
            used_today = int(record.get("used_today") or 0) if record.get("day") == day else 0
            raw_recent = list(record.get("recent_acts") or ())
            if not raw_recent and record.get("last_act_at"):
                raw_recent = [record["last_act_at"]]
            recent_acts = tuple(raw_recent)
        except Exception:
            pass
        return {
            "dynamic_decay_enabled": policy.dynamic_decay_enabled,
            "style_preset": policy.style_preset,
            "reply_now_threshold": policy.reply_now_threshold,
            "min_interval_minutes": round(policy.min_interval_seconds / 60),
            "max_daily": policy.max_daily,
            "used_today": used_today,
            "recent_acts": recent_acts,
            "recent_threshold_step": preset.recent_threshold_step,
            "max_multiplier": preset.max_cooldown_multiplier,
        }

    @staticmethod
    def _repeat_policy(values):
        return RepeatPolicy(
            enabled=values["enable_group_repeat_follow"],
            threshold=values["group_repeat_trigger_threshold"],
            distinct_users_only=values["group_repeat_count_distinct_users_only"],
            follow_probability=values["group_repeat_follow_probability"],
            interrupt_probability=values["group_repeat_interrupt_probability"],
            interrupt_step=values["group_repeat_interrupt_probability_step"],
            interrupt_text=values["group_repeat_interrupt_text"],
            window_seconds=values["group_repeat_window_seconds"],
            cooldown_seconds=values["group_interject_min_interval_minutes"] * 60,
            max_daily=values["group_interject_max_daily"],
            interrupt_media_strategy=values.get(CONFIG_INTERRUPT_MEDIA_STRATEGY, "image_only"),
            decision_engine=values.get(CONFIG_DECISION_ENGINE, "probability"),
            laya_confidence_threshold=float(values.get(CONFIG_LAYA_CONFIDENCE_THRESHOLD, 0.60)),
            interrupt_cooldown_minutes=int(values.get(CONFIG_INTERRUPT_COOLDOWN_MINUTES, 5)),
            interrupt_images=tuple(resolve_interrupt_image_candidates(values)))

    @staticmethod
    def _act_for(repeat, facts):
        """Which self-initiated act this turn would count as, and its burst.

        The switch stays the feature gate: with interjection off, an ordinary
        unaddressed reply is not booked as an interjection. Repeat acts are
        booked whenever their own rule fired, because V1 counted both kinds
        against the one per-group daily budget.
        """
        action = repeat["decision"].get("action")
        if action == "follow":
            return REPEAT_FOLLOW, repeat["burst"]["signature"]
        if action == "interrupt":
            return REPEAT_INTERRUPT, repeat["burst"]["signature"]
        if facts["enabled"] and facts["initiative"]:
            return INTERJECTION, ""
        return None, ""

    def _record(self, context, batch_id, *, replied):
        """Fold this turn's bounded observation and self-speech bookkeeping.

        Derived material only: it is written once the turn really decided
        something, and a storage failure here is skipped rather than allowed to
        reject a reply that already passed every governance check.
        """
        if context.scope.kind is not ScopeKind.GROUP:
            return
        frozen = self._frozen_turns.get(batch_id)
        if frozen is None:
            return
        try:
            at = self.tasks.now()
            with self.runtime.transaction() as connection:
                for kind, document in frozen["observation"].items():
                    self.records.write(connection, frozen["owner"], kind, document)
                speech = frozen["speech"]
                if replied and frozen["act"] is not None:
                    speech = self.speech.act(speech, kind=frozen["act"], batch_id=batch_id, at=at,
                                             day=frozen["day"], signature=frozen["act_signature"])
                self.speech.persist(connection, frozen["owner"], speech)
        except Exception:
            return  # optional derived material never rejects a decided group turn
        self._frozen_turns.pop(batch_id, None)

    def record_no_reply(self, context, batch_id):
        """Persist a completed silent group turn without counting bot speech."""
        self._record(context, batch_id, replied=False)

    def diagnostics(self, scope, role, limit):
        """Projection for an authorized manager; never trims receipts or exposes message bodies."""
        rows = self.runtime.read_all("""SELECT b.batch_id, b.created_at, b.part_count,
            COALESCE(f.state, b.state) AS state, f.reason,
            (SELECT json_extract(c.result_json, '$.payload.mode') FROM conversation_tool_calls c
             WHERE c.batch_id = b.batch_id AND c.action = ? AND c.state = 'succeeded'
             ORDER BY c.sequence LIMIT 1) AS choice
            FROM conversation_batches b LEFT JOIN conversation_flows f ON f.batch_id = b.batch_id
            WHERE json_extract(b.context_json, '$.role_binding.scope') = ?
              AND json_extract(b.context_json, '$.role_binding.role') = ?
            ORDER BY b.created_at DESC, b.rowid DESC LIMIT ?""", (ACTION, encode(scope), encode(role), limit))
        return tuple({"batch_id": row["batch_id"], "created_at": row["created_at"], "state": row["state"],
            "reason": row["reason"], "mode": row["choice"] or ("reply" if row["part_count"] else "pending")}
            for row in rows)

    @staticmethod
    def _arguments(arguments):
        if (type(arguments) is not dict or set(arguments) - {"mode", "reason"}
                or arguments.get("mode") not in ("reply", "skip")
                or type(arguments.get("reason", "")) is not str or len(arguments.get("reason", "")) > 256):
            raise TaskError("group_participation_arguments", "participation requires its bounded explicit choice")
        return arguments["mode"], arguments.get("reason", "")

    def _rows(self, batch_id):
        return self.runtime.read_all("SELECT * FROM conversation_tool_calls WHERE batch_id = ? ORDER BY sequence", (batch_id,))

    def _proof(self, row, context):
        batch = self.messages.owned(context, row["batch_id"])
        if row["action"] != ACTION or row["task_id"] != batch["generation_task_id"]:
            raise TaskError("group_participation_changed", "the choice must belong to the original group generation")
        arguments = json.loads(row["arguments_json"])
        mode, reason = self._arguments(arguments)
        original = self.runtime.read_one("""SELECT tool_calls_json FROM model_rounds
            WHERE task_id = ? AND call_id = ? AND attempt_id = ? AND state = 'tools'""",
            (row["task_id"], row["model_call_id"], row["attempt_id"]))
        call = {"call_id": row["tool_call_id"], "action": ACTION, "arguments_json": row["arguments_json"]}
        calls = json.loads(original["tool_calls_json"]) if original else []
        if call not in calls:
            raise TaskError("group_participation_unproven", "the choice requires its original model request")
        if mode == "skip" and calls != [call]:
            raise TaskError("group_participation_mixed", "listening must be selected without another tool in the same round")
        return {"state": "succeeded", "effect": "none", "payload": {
            "version": VERSION, "batch_id": row["batch_id"], "context_key": context.key,
            "mode": mode, "reason": reason}}

    def execute(self, context, batch_id, call_id, action, arguments):
        self.messages.group_context.authorize(context, self.tasks.now())
        if action != ACTION:
            raise TaskError("group_participation_action", "the action is not owned by group participation")
        mode, _ = self._arguments(arguments)
        rows = self._rows(batch_id)
        current = next((r for r in rows if r["tool_call_id"] == call_id), None)
        if current is None or json.loads(current["arguments_json"]) != arguments:
            raise TaskError("group_participation_unproven", "the choice needs an admitted original tool call")
        result = self._proof(current, context)
        previous = self._decision(context, batch_id, tuple(r for r in rows if r["sequence"] < current["sequence"]))
        if previous["mode"] == "skip" or mode == "skip" and previous["mode"] == "reply":
            raise TaskError("group_participation_fixed", "the original participation choice cannot be reversed")
        return result, None

    def validate(self, row, context, result):
        self.messages.group_context.authorize(context, self.tasks.now())
        if row["state"] != "succeeded":
            return result, None
        if result != self._proof(row, context) or row["effect"] != "none" or row["operation_id"] is not None:
            raise TaskError("group_participation_changed", "the original participation receipt changed")
        return result, None

    def _decision(self, context, batch_id, rows):
        selected = None
        for row in rows:
            if row["action"] != ACTION:
                if selected is not None and selected["mode"] == "skip":
                    raise TaskError("group_participation_changed", "business work cannot follow an original skip")
                if selected is None:
                    selected = {"mode": "reply", "basis": "business_tool", "call_id": row["model_call_id"]}
            elif row["state"] == "succeeded":
                result, _ = self.validate(row, context, json.loads(row["result_json"]))
                mode = result["payload"]["mode"]
                if selected is not None and (selected["mode"] == "skip" or mode == "skip"):
                    raise TaskError("group_participation_changed", "the original participation choice cannot be replaced")
                if selected is None:
                    selected = {"mode": mode, "basis": "role_choice", "call_id": row["model_call_id"]}
            elif row["state"] == "failed" and selected is None:
                arguments = json.loads(row["arguments_json"])
                if arguments.get("mode") != "skip":
                    continue
                if row["effect"] != "none" or row["operation_id"] is not None:
                    raise TaskError("group_participation_changed", "a failed silent choice cannot carry an effect")
                try:
                    result = self._proof(row, context)
                except TaskError as error:
                    if error.code == "group_participation_mixed":
                        continue
                    raise
                if result["payload"]["mode"] == "skip":
                    selected = {"mode": "skip", "basis": "failed_role_choice",
                                "call_id": row["model_call_id"]}
        return selected or {"mode": "pending", "basis": "no_decision"}

    def decision(self, context, batch_id):
        """Read control metadata through the original group authority, not model prose."""
        self.messages.group_context.authorize(context, self.tasks.now())
        batch = self.messages.owned(context, batch_id)
        selected = self._decision(context, batch_id, self._rows(batch_id))
        final = self.runtime.read_one("SELECT call_id FROM model_rounds WHERE task_id = ? AND state = 'final' ORDER BY round_no LIMIT 1",
                                      (batch["generation_task_id"],))
        if final:
            if selected["mode"] == "skip" and selected["basis"] != "failed_role_choice":
                raise TaskError("group_participation_changed", "an original skip cannot contain a final reply")
            if selected["mode"] == "pending":
                selected = {"mode": "reply", "basis": "final_reply", "call_id": final["call_id"]}
        return selected

    def finish_if_skipped(self, context, batch_id):
        """Complete only a proven silent choice; recovery never invokes the model again."""
        if context.scope.kind is not ScopeKind.GROUP:
            return False
        with self.runtime.transaction() as connection:
            decision = self.decision(context, batch_id)
            if decision["mode"] != "skip":
                return False
            require(self.tasks.check_generation())
            batch = self.messages.owned(context, batch_id)
            if batch["state"] != "sealed" or connection.execute(
                    "SELECT 1 FROM conversation_parts WHERE batch_id = ?", (batch_id,)).fetchone():
                raise TaskError("group_participation_changed", "a silent choice cannot contain a reply manifest")
            # Recheck the same sealed sources, member grants and persona. The
            # skip is durable metadata, never permission to use revoked context.
            self.messages._request(batch, context, self.tasks.now(), include_tools=False)
            connection.execute("""UPDATE conversation_flows SET state = 'complete', reason = ?, due_at = ?
                WHERE batch_id = ? AND state IN ('collecting', 'generating', 'delivering')""",
                (SKIPPED, stamp(self.tasks.now()), batch_id))
        self._record(context, batch_id, replied=False)
        self._resolve_silence(batch, context, batch_id, decision)
        return True

    def _resolve_silence(self, batch, context, batch_id, decision):
        """Report the role's own decision to keep listening, and nothing else.

        This is a legitimate decision, so it is logged as information with the
        evidence that produced it: which control path proved the choice, the
        bounded reason the model itself wrote, and how long the turn took.
        """
        try:
            reason = self._silence_reason(context, batch_id)
            at = self.tasks.now()
            started_at = datetime.fromisoformat(batch["created_at"])
            InboundNoReplyLedger(self.runtime).emit(
                expectation=UNMET, stage="silence", turn=batch_id, reason_code="silence",
                observed_at=at, origin_key=batch["origin_key"], level="info",
                code="basis_" + str(decision["basis"]),
                ms=max(0.0, (at - started_at).total_seconds() * 1000))
        except Exception:
            return  # diagnosis is additive: a silent turn is already complete

    def _silence_reason(self, context, batch_id):
        """The model's own bounded skip reason, or ``None`` when it wrote none."""
        row = self.runtime.read_one("""SELECT result_json FROM conversation_tool_calls
            WHERE batch_id = ? AND action = ? AND state = 'succeeded'
            ORDER BY sequence LIMIT 1""", (batch_id, ACTION))
        document = json.loads(row["result_json"]) if row is not None else {}
        reason = document.get("payload", {}).get("reason") if isinstance(document, dict) else None
        return " ".join(reason.split())[:64] if isinstance(reason, str) else None

    def allow_reply(self, context, batch_id):
        if context.scope.kind is ScopeKind.GROUP and self.decision(context, batch_id)["mode"] == "skip":
            raise TaskError("group_participation_fixed", "a skipped group turn cannot produce a reply")
        self.log_reply_reason(context, batch_id, stage="decision")
        self._record(context, batch_id, replied=True)

    def log_reply_reason(self, context, batch_id, *, stage):
        if context.scope.kind is not ScopeKind.GROUP:
            return
        saved = self.admission.recorded(context, batch_id)
        if saved is None:
            frozen = self._frozen_turns.get(batch_id, {})
            self.admission.record(context, batch_id, reason="role_choice", mentioned=frozen.get("mentioned", False))
            saved = self.admission.recorded(context, batch_id)
        if saved["mentioned"]:
            return
        choice = self.runtime.read_one("""SELECT result_json FROM conversation_tool_calls
            WHERE batch_id = ? AND action = ? AND state = 'succeeded'
              AND json_extract(result_json, '$.payload.mode') = 'reply'
              AND trim(json_extract(result_json, '$.payload.reason')) != ''
            ORDER BY sequence LIMIT 1""", (batch_id, ACTION))
        model_reason = json.loads(choice["result_json"])["payload"]["reason"] if choice else ""
        policy_reason = "、".join(REASONS[reason] for reason in saved["reasons"] if reason in REASONS)
        reason = " ".join((model_reason or policy_reason or REASONS["role_choice"]).split())[:256]
        if self.admission.mark_logged(context, batch_id, stage):
            logger.info("[CompanionV2] 非@群回复原因 batch_ref=%s stage=%s trigger=%s reason=%s reason_source=%s",
                        batch_id, stage, ",".join(saved["reasons"]), json.dumps(reason, ensure_ascii=False),
                        "model" if model_reason else "policy")
