"""Role-owned canon fields used by the dashboard and conversation runtime."""

import base64
import binascii
import json
import re

from companion_v2.configuration.models import ApplyMode, ConfigLayer, ConfigTarget, ConfigurationError
from companion_v2.configuration.owners import SparseConfigurationOwner
from companion_v2.configuration.registry import FieldDefinition, ValueKind
from companion_v2.role_work.worldview import (
    DEFAULT_WORLDVIEW_MODE,
    INNER_VOICE_MAX_CHARS,
    WORLDVIEW_CUSTOM_MAX_CHARS,
    WORLDVIEW_MODES,
)


GROUP = "role.profile"
OWNER = "role.profile.settings"
MAX_AVATAR_BYTES = 24 * 1024
MAX_AVATAR_DATA_URL_CHARS = len("data:image/jpeg;base64,") + ((MAX_AVATAR_BYTES + 2) // 3) * 4
FIELD_LIMITS = {
    "name": 80,
    "species": 120,
    "birthday": 120,
    "age": 80,
    "gender": 60,
    "occupation": 240,
    "identity": 2000,
    "appearance_points": 700,
    "hair": 240,
    "eyes": 200,
    "clothing": 420,
    "image_identity_hint": 600,
    "appearance": 1800,
    "personality": 2400,
    "first_person": 80,
    "speech_style": 700,
    "emotional_style": 700,
    "social_distance": 1000,
    "reaction_patterns": 1400,
    "voice_examples": 1800,
    "signature_phrases": 320,
    "daily_habits": 400,
    "key_lore": 1000,
    "character_extra": 700,
    "motivations": 1800,
    "core_values": 700,
    "desire": 700,
    "hobbies": 500,
    "boundaries": 1800,
    "taboos": 600,
    "world_name": 700,
    "era": 360,
    "tone": 520,
    "rules": 900,
    "scenes": 650,
    "network": 750,
    "world_extra": 600,
    "world": 4200,
    "main_companion_subject": 256,
    "expression_private_source_mode": 16,
    "expression_private_source_subject_ids": 4000,
    "expression_private_application_mode": 16,
    "expression_private_application_subject_ids": 4000,
    "worldview_adaptation": 16,
    "worldview_custom_note": WORLDVIEW_CUSTOM_MAX_CHARS,
    "persona_inner_voice_prompt": INNER_VOICE_MAX_CHARS,
    "avatar_data_url": MAX_AVATAR_DATA_URL_CHARS,
}
FIELD_DEFAULTS = {
    "expression_private_source_mode": "owner",
    "expression_private_source_subject_ids": "[]",
    "expression_private_application_mode": "all",
    "expression_private_application_subject_ids": "[]",
    "worldview_adaptation": DEFAULT_WORLDVIEW_MODE,
    "worldview_custom_note": "",
    "persona_inner_voice_prompt": "",
    "avatar_data_url": "",
}
FIELD_LABELS = {
    "name": "姓名",
    "species": "种族",
    "birthday": "生日",
    "age": "年龄感",
    "gender": "性别",
    "occupation": "职业与身份",
    "identity": "身份经历补充",
    "appearance_points": "外貌识别点",
    "hair": "发型发色",
    "eyes": "瞳色",
    "clothing": "服饰风格",
    "image_identity_hint": "图像识别线索",
    "appearance": "外貌补充",
    "personality": "性格描述",
    "first_person": "自称与代词",
    "speech_style": "说话方式",
    "emotional_style": "情绪表达",
    "social_distance": "社交距离与熟悉后的变化",
    "reaction_patterns": "典型反应倾向",
    "voice_examples": "口吻示例",
    "signature_phrases": "标志性表达",
    "daily_habits": "日常习惯",
    "key_lore": "关键设定",
    "character_extra": "其他角色补充",
    "motivations": "价值与目标补充",
    "core_values": "重视的事",
    "desire": "核心欲望与长期目标",
    "hobbies": "爱好",
    "boundaries": "互动边界",
    "taboos": "禁忌",
    "world_name": "所处世界",
    "era": "时代背景",
    "tone": "基本法则 / 基调",
    "rules": "特殊规则",
    "scenes": "主要活动场景",
    "network": "世界观关系网",
    "world_extra": "其他世界补充",
    "world": "世界设定补充",
    "main_companion_subject": "主要陪伴对象",
    "expression_private_source_mode": "私聊学习来源",
    "expression_private_source_subject_ids": "指定学习来源",
    "expression_private_application_mode": "私聊规则应用范围",
    "expression_private_application_subject_ids": "指定规则应用对象",
    "worldview_adaptation": "世界观适配模式",
    "worldview_custom_note": "世界观自定义说明",
    "persona_inner_voice_prompt": "角色内心独白提示",
    "avatar_data_url": "角色头像",
}
CONTROL_FIELDS = frozenset({"main_companion_subject", "expression_private_source_mode",
    "expression_private_source_subject_ids", "expression_private_application_mode",
    "expression_private_application_subject_ids", "worldview_adaptation",
    "worldview_custom_note", "persona_inner_voice_prompt", "avatar_data_url"})
TOTAL_CHAR_LIMIT = 30000


def configuration_fields():
    return tuple(
        FieldDefinition(
            f"{GROUP}.{name}", GROUP, GROUP, ValueKind.TEXT, FIELD_DEFAULTS.get(name, ""),
            layers=(ConfigLayer.ROLE,), apply_mode=ApplyMode.IMMEDIATE,
            owner_id=OWNER, core_only=True,
        )
        for name in FIELD_LIMITS
    )


def target_for(context):
    return ConfigTarget(
        context.scope.installation_id,
        ConfigLayer.ROLE,
        context.role_binding.role,
        bot_id=context.scope.bot_id,
    )


def validate_values(values):
    """Validate role profile fields tolerantly: fill omitted optional fields with defaults
    and report every failing field with a plain-Chinese reason."""
    if type(values) is not dict:
        raise ConfigurationError(
            "role_profile_configuration_invalid",
            "role profile fields must be a mapping",
            details={"field_errors": {}, "field_error_list": []},
        )
    unknown = sorted(set(values) - set(FIELD_LIMITS))
    if unknown:
        field_errors = {key: f"包含未知字段「{key}」，无法保存" for key in unknown}
        field_error_list = [
            {"field": key, "label": key, "message": message}
            for key, message in field_errors.items()
        ]
        raise ConfigurationError(
            "role_profile_configuration_invalid",
            f"unknown role profile fields: {', '.join(unknown)}",
            details={"field_errors": field_errors, "field_error_list": field_error_list},
        )
    normalized = {
        name: (values[name] if name in values else FIELD_DEFAULTS.get(name, ""))
        for name in FIELD_LIMITS
    }
    field_errors: dict[str, str] = {}
    field_error_list: list[dict[str, str]] = []
    reasons: list[str] = []

    def add_error(field_key: str, chinese_msg: str, english_reason: str) -> None:
        if field_key in field_errors:
            return
        label = FIELD_LABELS.get(field_key, field_key)
        field_errors[field_key] = chinese_msg
        field_error_list.append({"field": field_key, "label": label, "message": chinese_msg})
        reasons.append(english_reason)

    total = 0
    for name, limit in FIELD_LIMITS.items():
        value = normalized[name]
        label = FIELD_LABELS.get(name, name)
        if type(value) is not str:
            add_error(
                name,
                f"「{label}」需要填写文字内容",
                f"{name} must be text no longer than {limit} characters",
            )
            continue
        if len(value) > limit:
            if name == "avatar_data_url":
                add_error(
                    name,
                    "「角色头像」体积超过 24 KB 上限，请重新选择或压缩为 JPEG 头像",
                    "avatar_data_url must be a bounded JPEG data URL",
                )
            else:
                add_error(
                    name,
                    f"「{label}」超过 {limit} 字上限（当前 {len(value)} 字），请精简后再保存",
                    f"{name} must be text no longer than {limit} characters",
                )
            continue
        if name != "avatar_data_url":
            total += len(value)

    avatar = normalized["avatar_data_url"]
    if type(avatar) is str and avatar and "avatar_data_url" not in field_errors:
        prefix = "data:image/jpeg;base64,"
        if (not avatar.startswith(prefix) or len(avatar) > MAX_AVATAR_DATA_URL_CHARS
                or not re.fullmatch(r"data:image/jpeg;base64,[A-Za-z0-9+/]+={0,2}", avatar)):
            add_error(
                "avatar_data_url",
                "「角色头像」仅支持 24 KB 以内的 JPEG 图片，请重新选择头像",
                "avatar_data_url must be a bounded JPEG data URL",
            )
        else:
            try:
                image_bytes = base64.b64decode(avatar[len(prefix):], validate=True)
            except (binascii.Error, ValueError):
                image_bytes = b""
                add_error(
                    "avatar_data_url",
                    "「角色头像」图片编码损坏，请重新上传 JPEG 图片",
                    "avatar_data_url is invalid",
                )
            if ("avatar_data_url" not in field_errors
                    and (not image_bytes or len(image_bytes) > MAX_AVATAR_BYTES
                         or not image_bytes.startswith(b"\xff\xd8\xff")
                         or not image_bytes.endswith(b"\xff\xd9"))):
                add_error(
                    "avatar_data_url",
                    "「角色头像」不是有效的 24 KB 以内 JPEG 图片，请重新选择头像",
                    "avatar_data_url is not a bounded JPEG image",
                )

    for name in ("expression_private_source_mode", "expression_private_application_mode"):
        val = normalized[name]
        if type(val) is str and val not in ("owner", "selected", "all"):
            label = FIELD_LABELS.get(name, name)
            add_error(
                name,
                f"「{label}」的选项不受支持，请重新选择",
                f"{name} is unsupported",
            )
    if type(normalized["worldview_adaptation"]) is str and normalized["worldview_adaptation"] not in WORLDVIEW_MODES:
        label = FIELD_LABELS.get("worldview_adaptation", "世界观适配模式")
        add_error(
            "worldview_adaptation",
            f"「{label}」的选项不受支持，请重新选择",
            "worldview_adaptation is unsupported",
        )
    for name in ("worldview_custom_note", "persona_inner_voice_prompt"):
        val = normalized[name]
        if type(val) is str and "\x00" in val:
            label = FIELD_LABELS.get(name, name)
            add_error(
                name,
                f"「{label}」包含不支持的控制字符，请清理后再保存",
                f"{name} contains unsupported control characters",
            )
    for name in ("expression_private_source_subject_ids", "expression_private_application_subject_ids"):
        val = normalized[name]
        if type(val) is not str:
            continue
        label = FIELD_LABELS.get(name, name)
        try:
            ids = json.loads(val)
        except (TypeError, ValueError):
            add_error(name, f"「{label}」的对象列表格式有误，请重新勾选", f"{name} must be a JSON array")
            continue
        if (type(ids) is not list or len(ids) > 100
                or any(type(item) is not str or not item or item != item.strip() or len(item) > 256 for item in ids)
                or len(set(ids)) != len(ids)):
            add_error(name, f"「{label}」包含无效或重复的对象 ID，请重新勾选", f"{name} contains invalid IDs")

    if total > TOTAL_CHAR_LIMIT:
        add_error(
            "_total",
            f"整份角色档案总字数超过 {TOTAL_CHAR_LIMIT} 字上限（当前 {total} 字），请适当精简较长的段落",
            f"the complete role profile must be no longer than {TOTAL_CHAR_LIMIT} characters",
        )

    if field_errors:
        raise ConfigurationError(
            "role_profile_configuration_invalid",
            reasons[0],
            details={"field_errors": field_errors, "field_error_list": field_error_list},
        )
    return normalized


class RoleProfileConfigurationOwner(SparseConfigurationOwner):
    """Keep every write path within the same bounded role-profile contract."""

    owner_id = OWNER

    @staticmethod
    def _values(snapshot, fields):
        prefix = GROUP + "."
        values = {name: FIELD_DEFAULTS.get(name, "") for name in FIELD_LIMITS}
        for field in fields:
            item = snapshot.fields.get(field.field_id)
            if item is not None:
                values[field.field_id.removeprefix(prefix)] = item.value
        return values

    def validate_patch_values(self, snapshot, fields, changes, reset_to_inherit=()):
        values = self._values(snapshot, fields)
        prefix = GROUP + "."
        values.update({name.removeprefix(prefix): value for name, value in changes.items()})
        for name in reset_to_inherit:
            short_name = name.removeprefix(prefix)
            values[short_name] = FIELD_DEFAULTS.get(short_name, "")
        return validate_values(values)

    def read(self, target, fields):
        snapshot = super().read(target, fields)
        validate_values(self._values(snapshot, fields))
        return snapshot

    def preview_set(self, target, fields, *, changes):
        current = super().read(target, fields)
        values = self._values(current, fields)
        prefix = GROUP + "."
        values.update({name.removeprefix(prefix): value for name, value in changes.items()})
        validate_values(values)
        return super().preview_set(target, fields, changes=changes)

    def write(self, target, fields, *, changes, reset, expected_revision, observed_at):
        current = super().read(target, fields)
        values = self._values(current, fields)
        prefix = GROUP + "."
        values.update({name.removeprefix(prefix): value for name, value in changes.items()})
        for name in reset:
            short_name = name.removeprefix(prefix)
            values[short_name] = FIELD_DEFAULTS.get(short_name, "")
        validate_values(values)
        return super().write(
            target, fields, changes=changes, reset=reset,
            expected_revision=expected_revision, observed_at=observed_at,
        )
