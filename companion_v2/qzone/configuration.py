"""Role-wide switches and throttles for the QQ Zone extension.

This group answers only two questions: whether the role may act publicly on its
own Zone, and how many public actions one turn may produce. It never holds an
account credential and it never proves the link is ready -- a real read or post
still passes capability installation, role enablement, per-conversation consent,
host credentials and the generation check.
"""

import re

from companion_v2.configuration.models import ApplyMode, ConfigLayer, ConfigTarget, ConfigurationError
from companion_v2.configuration.role_settings import RoleSharedSettingsOwner
from companion_v2.configuration.registry import FieldDefinition, ValueKind
from companion_v2.execution.models import require
from companion_v2.references.prompt_authoring import MAX_PREFERRED_ROUTE_CHARS, normalize_preferred_route

from .topics import QzoneTopic, TOPIC_SPECS, allowed_scenes


GROUP = "qzone"
OWNER = "qzone.settings"
LIFE_PUBLISH_STYLE_PRESETS = ("natural_feed", "minimal_photo", "classic_diary")
LIFE_PUBLISH_LENGTH_RHYTHMS = ("varied", "short", "medium", "long")
LIFE_PUBLISH_STYLE_PROMPT_MAX_CHARS = 1200
LIFE_PUBLISH_IMAGE_ROUTE_MAX_CHARS = MAX_PREFERRED_ROUTE_CHARS

FIELD_METADATA = {
    "life_publish_style_preset": {
        "label": "生活说说文风模式",
        "description": (
            "决定自动生活说说的整体写法：natural_feed（真人动态）偏口语碎念、少套路、不写日记总结；"
            "minimal_photo（极简晒图）主打纯图或一句超短图注；"
            "classic_diary（经典日记体）保留 60～150 字详细叙事。"
        ),
        "choices": (
            {"value": "natural_feed", "label": "真人动态（推荐）"},
            {"value": "minimal_photo", "label": "极简晒图"},
            {"value": "classic_diary", "label": "经典日记体"},
        ),
    },
    "life_publish_length_rhythm": {
        "label": "说说篇幅节奏",
        "description": (
            "控制字数怎么变化：varied（自然起伏，推荐）每次在极短一句、日常短句与偶发略长之间自然切换；"
            "short 固定 1～2 句简短表达；medium 约 25～65 字；long 约 60～140 字。"
        ),
        "choices": (
            {"value": "varied", "label": "自然起伏（推荐）"},
            {"value": "short", "label": "简短 1～2 句"},
            {"value": "medium", "label": "中等篇幅"},
            {"value": "long", "label": "较长叙事"},
        ),
    },
    "life_publish_allow_photo_only": {
        "label": "允许配图时发纯图（不配文字）",
        "description": (
            "开启后，当角色觉得这张图本身就够表达时，可以只发图片不写字；"
            "如果配图读取或生图失败，会自动改用备用短句，不会发空动态。"
        ),
    },
    "life_publish_respect_sleep": {
        "label": "角色睡眠时暂停发生活说说",
        "description": (
            "开启后，角色正在睡眠或处于休息时段时自动跳过生活说说检查，"
            "不积累补发欠账，避免睡眠期间发空间出戏。"
        ),
    },
    "life_publish_diary_lookback_days": {
        "label": "生活说说回看日记天数",
        "description": (
            "限制自动写生活说说时最多参考最近几天的日记（默认 1 天，仅参考最近 1 篇新鲜日记），"
            "避免翻出好几天前的旧日记反复发过时动态。"
        ),
    },
    "life_publish_style_prompt": {
        "label": "生活说说风格补充",
        "description": (
            "补充角色的 QQ 空间专属口吻、3～5 条范例或表达禁忌（例如不打句尾句号、别晒私聊细节）；"
            "在提示词中拥有最高风格优先级，不改主题、授权与事实边界。"
        ),
    },
    "life_publish_image_route": {
        "label": "生活说说生图路线",
        "description": (
            "为自动生活说说配图单独指定首选生图路线（例如 NovelAI、ComfyUI、SD WebUI 或指定在线模型）；"
            "留空表示跟随全局生图队列。提示词模式（标签/自然语言）会自动随所选路线切换。"
        ),
    },
}
GATE_ENGINES = ("auto_jev", "llm", "rules_only")
GATE_ENGINE_SET = frozenset(GATE_ENGINES)

DEFAULTS = {
    # Master switch: off means no Zone call at all, and no model spend on one.
    "enabled": False,
    # How far back one feed scan reads.
    "feed_recent_posts": 10,
    "auto_feed_enabled": False,
    "auto_feed_interval_minutes": 120,
    # The three public actions stay off until an operator turns them on. Being on
    # is still not consent: every single action is authorized again at call time.
    "like_enabled": False,
    "comment_enabled": False,
    "publish_enabled": False,
    # Public-action spacing and the per-turn ceiling.
    "action_min_interval_minutes": 30,
    "max_actions_per_tick": 1,
    # How many of the role's own posts a comment reply may scan.
    "comment_recent_posts": 5,
    # Hybrid gate engine for life-publish screening & ambiguous comment triage:
    # auto_jev (prefer Laya JEV ~30ms, silent fallback to Tier-1 rules),
    # llm (reuse routed lightweight LLM), or rules_only (0ms local rules only).
    "qzone_gate_engine": "auto_jev",
    # One switch governs the total, per-topic and life-publish daily ceilings.
    "daily_limits_enabled": True,
    # Daily ceiling for self-published posts when daily limits are enabled.
    "publish_max_daily": 1,
    # Topic classification is model guided.  The explicit confirmation gate
    # keeps an automatically drafted public post in a reviewable state.
    "topic_auto_enabled": False,
    "topic_require_confirmation": True,
    "topic_prompt_guidance": "",
    # V1 的「生活说说」：低频率、按概率把角色自己的生活发到空间。它不替代
    # 上面的 publish_enabled（总闸），也不绕过 policy 的间隔/每日上限/去重。
    "life_publish_enabled": False,
    "life_publish_active_hours": "9-23",
    "life_publish_probability": 0.5,
    "life_publish_min_interval_hours": 6,
    "life_publish_max_daily": 1,
    "life_publish_retry_minutes": 30,
    "life_publish_review_enabled": True,
    "life_publish_style_prompt": "",
    "life_publish_style_preset": "natural_feed",
    "life_publish_length_rhythm": "varied",
    "life_publish_allow_photo_only": False,
    "life_publish_respect_sleep": True,
    "life_publish_diary_lookback_days": 1,
    "life_publish_image_route": "",
    # 主人的 QQ 号；scope="owner" 时读取他的空间。
    "owner_uin": "",
}
for _topic in TOPIC_SPECS:
    _key = _topic.topic.value
    DEFAULTS.update({
        f"{_key}_enabled": True,
        f"{_key}_daily_max": 1,
        f"{_key}_cooldown_minutes": 30,
        f"{_key}_min_confidence": 0.65,
        f"{_key}_scenes": ",".join(scene.value for scene in _topic.scenes),
    })
LIMITS = {
    "feed_recent_posts": (1, 30),
    "auto_feed_interval_minutes": (15, 1440),
    "action_min_interval_minutes": (5, 1440),
    "max_actions_per_tick": (1, 5),
    "comment_recent_posts": (1, 20),
    "publish_max_daily": (1, 10),
    "life_publish_min_interval_hours": (1, 168),
    "life_publish_max_daily": (1, 10),
    "life_publish_retry_minutes": (5, 180),
    "life_publish_diary_lookback_days": (1, 7),
}
for _topic in TOPIC_SPECS:
    _key = _topic.topic.value
    LIMITS.update({
        f"{_key}_daily_max": (0, 10),
        f"{_key}_cooldown_minutes": (0, 1440),
    })
BOOLEAN_FIELDS = ("enabled", "auto_feed_enabled", "like_enabled", "comment_enabled", "publish_enabled",
                  "daily_limits_enabled", "topic_auto_enabled", "topic_require_confirmation",
                  "life_publish_enabled", "life_publish_review_enabled", "life_publish_allow_photo_only",
                  "life_publish_respect_sleep") + tuple(
                      f"{item.topic.value}_enabled" for item in TOPIC_SPECS)
INTEGER_FIELDS = tuple(LIMITS)
PROBABILITY_FIELDS = ("life_publish_probability",) + tuple(
    f"{item.topic.value}_min_confidence" for item in TOPIC_SPECS)
TEXT_FIELDS = ("qzone_gate_engine", "topic_prompt_guidance", "life_publish_active_hours", "life_publish_style_prompt",
               "life_publish_style_preset", "life_publish_length_rhythm", "life_publish_image_route", "owner_uin") + tuple(
    f"{item.topic.value}_scenes" for item in TOPIC_SPECS)
_ACTIVE_HOURS_PATTERN = re.compile(r"([0-9]{1,2})(?::([0-5][0-9]))?\s*-\s*([0-9]{1,2})(?::([0-5][0-9]))?")


def parse_life_publish_active_hours(value):
    """Read one local time window as start and end minutes of day."""
    match = _ACTIVE_HOURS_PATTERN.fullmatch(value.strip()) if isinstance(value, str) else None
    if match:
        start_hour, start_minute, end_hour, end_minute = (int(part or 0) for part in match.groups())
        start = start_hour * 60 + start_minute
        end = end_hour * 60 + end_minute
        if start < 1440 and end <= 1440 and start != end:
            return start, end
    raise ConfigurationError("qzone_configuration_invalid",
                             "自动发布时段请填 9-23 或 09:30-22:30，全天可填 0-24")


def validate(values):
    if type(values) is not dict or set(values) != set(DEFAULTS):
        raise ConfigurationError("qzone_configuration_invalid", "provide the declared QQ Zone settings")
    if any(type(values[name]) is not bool for name in BOOLEAN_FIELDS):
        raise ConfigurationError("qzone_configuration_invalid", "QQ Zone switches must be boolean")
    for name in INTEGER_FIELDS:
        low, high = LIMITS[name]
        value = values[name]
        if type(value) is not int or not low <= value <= high:
            raise ConfigurationError("qzone_configuration_invalid", f"{name} must be an integer from {low} to {high}")
    for name in PROBABILITY_FIELDS:
        value = values[name]
        if (isinstance(value, bool) or type(value) not in (int, float) or not 0 <= value <= 1):
            raise ConfigurationError("qzone_configuration_invalid", f"{name} must be a confidence from 0 to 1")
    gate_engine = values["qzone_gate_engine"]
    if type(gate_engine) is not str or gate_engine not in GATE_ENGINE_SET:
        raise ConfigurationError(
            "qzone_configuration_invalid",
            "qzone_gate_engine must be one of auto_jev, llm, rules_only",
        )
    if type(values["topic_prompt_guidance"]) is not str or len(values["topic_prompt_guidance"]) > 4000:
        raise ConfigurationError("qzone_configuration_invalid", "topic_prompt_guidance is too long")
    parse_life_publish_active_hours(values["life_publish_active_hours"])
    if (type(values["life_publish_style_prompt"]) is not str
            or len(values["life_publish_style_prompt"]) > LIFE_PUBLISH_STYLE_PROMPT_MAX_CHARS):
        raise ConfigurationError("qzone_configuration_invalid", "life_publish_style_prompt is too long")
    if (type(values["life_publish_style_preset"]) is not str
            or values["life_publish_style_preset"] not in LIFE_PUBLISH_STYLE_PRESETS):
        raise ConfigurationError(
            "qzone_configuration_invalid",
            "life_publish_style_preset must be natural_feed, minimal_photo or classic_diary",
        )
    if (type(values["life_publish_length_rhythm"]) is not str
            or values["life_publish_length_rhythm"] not in LIFE_PUBLISH_LENGTH_RHYTHMS):
        raise ConfigurationError(
            "qzone_configuration_invalid",
            "life_publish_length_rhythm must be varied, short, medium or long",
        )
    raw_image_route = values["life_publish_image_route"]
    if type(raw_image_route) is not str:
        raise ConfigurationError("qzone_configuration_invalid", "life_publish_image_route must be a route id or empty")
    try:
        normalized_image_route = normalize_preferred_route(raw_image_route)
    except ValueError:
        raise ConfigurationError(
            "qzone_configuration_invalid",
            "life_publish_image_route must be at most 64 characters without newlines or control bytes",
        ) from None
    owner_uin = values["owner_uin"]
    if type(owner_uin) is not str or len(owner_uin) > 20 or (owner_uin and not owner_uin.isdigit()):
        raise ConfigurationError("qzone_configuration_invalid", "owner_uin must be a QQ number or empty")
    for item in TOPIC_SPECS:
        name = f"{item.topic.value}_scenes"
        try:
            configured = {scene.value for scene in allowed_scenes(values[name])}
        except (TypeError, ValueError):
            raise ConfigurationError("qzone_configuration_invalid", f"{name} contains an unsupported scene") from None
        allowed = {scene.value for scene in item.scenes}
        if not configured or not configured.issubset(allowed):
            raise ConfigurationError("qzone_configuration_invalid", f"{name} must use scenes allowed for its topic")
    if normalized_image_route != raw_image_route:
        return {**values, "life_publish_image_route": normalized_image_route}
    return values


def configuration_fields():
    fields = []
    for name, value in DEFAULTS.items():
        if type(value) is bool:
            kind = ValueKind.BOOLEAN
        elif type(value) is int:
            kind = ValueKind.INTEGER
        elif type(value) is float:
            kind = ValueKind.PROBABILITY
        else:
            kind = ValueKind.TEXT
        options = {"minimum": LIMITS[name][0], "maximum": LIMITS[name][1]} if name in LIMITS else {}
        if name in PROBABILITY_FIELDS:
            options["decimal_places"] = 3
        if name == "topic_prompt_guidance":
            options["maximum_chars"] = 4000
        elif name == "life_publish_style_prompt":
            options["maximum_chars"] = LIFE_PUBLISH_STYLE_PROMPT_MAX_CHARS
        elif name == "life_publish_image_route":
            options["maximum_chars"] = LIFE_PUBLISH_IMAGE_ROUTE_MAX_CHARS
        elif name in ("life_publish_style_preset", "life_publish_length_rhythm", "qzone_gate_engine"):
            options["maximum_chars"] = 32
        elif name == "life_publish_active_hours":
            options["maximum_chars"] = 16
        elif name in TEXT_FIELDS:
            options["maximum_chars"] = 512
        fields.append(FieldDefinition(GROUP + "." + name, GROUP, GROUP, kind, value,
            layers=(ConfigLayer.WINDOW, ConfigLayer.ROLE), apply_mode=ApplyMode.IMMEDIATE,
            owner_id=OWNER, **options))
    return tuple(fields)


def target_for(context):
    return ConfigTarget(context.scope.installation_id, ConfigLayer.WINDOW,
                        context.role_binding.role, context.scope)


def role_target_for(context):
    return ConfigTarget(context.scope.installation_id, ConfigLayer.ROLE,
                        context.role_binding.role, bot_id=context.scope.bot_id)


class QzoneConfigurationOwner(RoleSharedSettingsOwner):
    """The Zone account belongs to the role, so every field is role-shared.

    A window may still hold its own pre-existing value as the legacy fallback;
    that is exactly what ``RoleSharedSettingsOwner`` already does for other
    role-wide groups, so no extra rule is invented here.
    """

    owner_id = OWNER

    def is_shared(self, field):
        return field.group_id == GROUP

    def preview_set(self, target, fields, *, changes):
        result = super().preview_set(target, fields, changes=changes)
        validate({key.removeprefix(GROUP + "."): item.value for key, item in result.items()})
        return result

    def write(self, target, fields, *, changes, reset, expected_revision, observed_at):
        with self.store.transaction():
            result = super().write(target, fields, changes=changes, reset=reset,
                                   expected_revision=expected_revision, observed_at=observed_at)
            validate({key.removeprefix(GROUP + "."): item.value
                      for key, item in self.read(target, fields).fields.items()})
            return result


class QzoneSettings:
    """Read one role's Zone options without inventing a second scope."""

    def __init__(self, configuration):
        self.configuration = configuration
        self.generation: int | None = None

    def start(self) -> int:
        """Register the active runtime consumer generation for ``qzone`` settings."""
        row = self.configuration.store.read_one(
            "SELECT generation FROM configuration_consumers WHERE consumer_id = ?",
            (GROUP,),
        )
        self.generation = self.configuration.start_consumer(
            GROUP, expected_generation=row["generation"] if row else 0,
        )
        return self.generation

    def is_started(self) -> bool:
        """Whether this process currently owns the active ``qzone`` consumer generation."""
        active = getattr(self.configuration, "_active_generations", None)
        return (
            self.generation is not None
            and isinstance(active, dict)
            and active.get(GROUP) == self.generation
        )

    def read(self, context, at):
        snapshot = require(self.configuration.read(context.actor, target=target_for(context),
                                                   group_id=GROUP, observed_at=at))
        return validate({key.removeprefix(GROUP + "."): value for key, value in snapshot.values.items()})

    def adopt(self, context, at) -> bool:
        """Idempotently attest adoption of the current window and role ``qzone`` snapshots.

        Must be called outside read-only snapshots. Performs a fast read check
        first so steady-state turns never contend for SQLite's writer lock.
        """
        if not self.is_started():
            return False
        adopted_any = False
        for target in (role_target_for(context), target_for(context)):
            outcome = self.configuration.read(
                context.actor, target=target, group_id=GROUP, observed_at=at,
            )
            if not outcome.is_success:
                continue
            snapshot = outcome.unwrap()
            row = self.configuration.store.read_one(
                """SELECT a.state, a.resolution_token, a.generation
                   FROM configuration_applications a
                   JOIN configuration_consumers c
                     ON c.consumer_id = a.consumer_id AND c.generation = a.generation
                   WHERE a.target_key = ? AND a.group_id = ? AND a.consumer_id = ?""",
                (snapshot.target.key, GROUP, GROUP),
            )
            if (row is not None and row["generation"] == self.generation
                    and row["state"] == "applied"
                    and row["resolution_token"] == snapshot.resolution_token):
                continue
            reported = self.configuration.report_application(
                context.actor, snapshot=snapshot, generation=self.generation,
                succeeded=True, observed_at=at,
            )
            if reported.is_success:
                adopted_any = True
        return adopted_any


__all__ = ["BOOLEAN_FIELDS", "DEFAULTS", "FIELD_METADATA", "GATE_ENGINES", "GATE_ENGINE_SET", "GROUP", "INTEGER_FIELDS",
           "LIFE_PUBLISH_IMAGE_ROUTE_MAX_CHARS", "LIFE_PUBLISH_LENGTH_RHYTHMS", "LIFE_PUBLISH_STYLE_PRESETS",
           "LIFE_PUBLISH_STYLE_PROMPT_MAX_CHARS", "LIMITS", "OWNER",
           "QzoneConfigurationOwner", "QzoneSettings", "configuration_fields", "role_target_for",
           "target_for", "validate"]
