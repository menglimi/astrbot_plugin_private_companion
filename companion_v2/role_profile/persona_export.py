"""Deterministic, zero-LLM compiler from role_profile fields to AstrBot persona text.

Pure domain module (zero AstrBot / astrbot_host imports).

Design invariants:
- Never writes back to or mutates the host's live AstrBot persona; only produces
  reviewable text that the operator copies manually or sends to the persona workshop.
- Strictly excludes all ``CONTROL_FIELDS`` (avatars, expression learning scopes,
  worldview adaptation enums, and inner-voice prompts).
- Aligns 1:1 with the 8 standard sections used by ``persona_craft.long_standardizer``
  (``STANDARD_SECTIONS``) so the output drops seamlessly into both AstrBot's persona
  settings and the side-by-side Persona Workshop editor.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from companion_v2.persona_craft.models import MAX_DRAFT_CHARS
from companion_v2.role_profile.configuration import CONTROL_FIELDS


EXPORT_STYLES = ("full", "concise")

# 1:1 aligned with companion_v2.persona_craft.long_standardizer.STANDARD_SECTIONS:
# (section_key, section_title, ((field_key, label_zh), ...))
PERSONA_EXPORT_SECTIONS: tuple[tuple[str, str, tuple[tuple[str, str], ...]], ...] = (
    (
        "identity",
        "基本信息",
        (
            ("name", "姓名"),
            ("species", "种族"),
            ("gender", "性别"),
            ("birthday", "生日"),
            ("age", "年龄感"),
            ("occupation", "职业"),
            ("identity", "身份经历"),
        ),
    ),
    (
        "appearance",
        "外貌特征",
        (
            ("appearance_points", "外貌识别点"),
            ("hair", "发型与发色"),
            ("eyes", "瞳色"),
            ("clothing", "服饰风格"),
            ("appearance", "外貌补充"),
            ("image_identity_hint", "图像识别线索"),
        ),
    ),
    (
        "personality",
        "性格特质",
        (
            ("personality", "性格描述"),
            ("emotional_style", "情绪表达"),
            ("reaction_patterns", "反应倾向"),
        ),
    ),
    (
        "habits",
        "兴趣习惯与表达",
        (
            ("first_person", "自称与代词"),
            ("speech_style", "说话风格"),
            ("voice_examples", "口吻示例"),
            ("signature_phrases", "标志性表达"),
            ("daily_habits", "日常习惯"),
            ("hobbies", "兴趣爱好"),
        ),
    ),
    (
        "motivations",
        "价值、目标与关系",
        (
            ("core_values", "重视的事"),
            ("desire", "核心目标与欲望"),
            ("motivations", "行动动机"),
        ),
    ),
    (
        "boundaries",
        "社交距离与边界",
        (
            ("social_distance", "社交距离"),
            ("boundaries", "互动边界"),
            ("taboos", "禁忌"),
        ),
    ),
    (
        "world",
        "世界设定",
        (
            ("world_name", "所处世界"),
            ("era", "时代背景"),
            ("tone", "基调与法则"),
            ("rules", "特殊规则"),
            ("scenes", "主要活动场景"),
            ("network", "关系网"),
            ("world_extra", "世界补充"),
            ("world", "世界蓝图"),
        ),
    ),
    (
        "supplement",
        "长期补充条件",
        (
            ("key_lore", "关键设定"),
            ("character_extra", "其他补充"),
        ),
    ),
)

_OPTIONAL_ENGINEERING_FIELDS = frozenset({"image_identity_hint"})


def _clean_text(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    lines = [line.rstrip() for line in value.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    return "\n".join(lines).strip()


def _format_full_field(label: str, text: str) -> str:
    if "\n" not in text:
        return f"- {label}：{text}"
    indented = "\n".join(f"  {line}" if line.strip() else "" for line in text.split("\n"))
    return f"- {label}：\n{indented}"


def _format_concise_field(label: str, text: str) -> str:
    compact = " / ".join(line.strip() for line in text.split("\n") if line.strip())
    return f"{label}：{compact}"


def compile_role_profile_to_persona_text(
    values: Mapping[str, Any],
    *,
    style: str = "full",
    include_image_hint: bool = False,
) -> dict[str, Any]:
    """Deterministically compile role-profile values into AstrBot persona text.

    Args:
        values: Mapping of role-profile field names to string values (may include
            unsaved drafts or raw profile snapshots containing control fields).
        style: ``"full"`` (8-section structured Markdown aligned with Persona Workshop)
            or ``"concise"`` (compact plain paragraphs without Markdown headings).
        include_image_hint: When False (default), excludes engineering-oriented
            ``image_identity_hint``; when True, includes it under ``外貌特征``.
    """
    if style not in EXPORT_STYLES:
        raise ValueError(f"unsupported persona export style: {style!r}")
    if not isinstance(values, Mapping):
        raise ValueError("role profile values must be a mapping")

    sections_meta: list[dict[str, Any]] = []
    blocks: list[str] = []
    field_count = 0

    for section_key, section_title, field_specs in PERSONA_EXPORT_SECTIONS:
        rendered_items: list[str] = []
        included_fields: list[str] = []
        for field_key, field_label in field_specs:
            if field_key in CONTROL_FIELDS:
                continue
            if field_key in _OPTIONAL_ENGINEERING_FIELDS and not include_image_hint:
                continue
            cleaned = _clean_text(values.get(field_key, ""))
            if not cleaned:
                continue
            included_fields.append(field_key)
            if style == "concise":
                rendered_items.append(_format_concise_field(field_label, cleaned))
            else:
                rendered_items.append(_format_full_field(field_label, cleaned))
        if not rendered_items:
            continue
        field_count += len(included_fields)
        sections_meta.append({
            "key": section_key,
            "title": section_title,
            "fields": included_fields,
        })
        if style == "concise":
            blocks.append(f"【{section_title}】" + "；".join(rendered_items) + "。")
        else:
            blocks.append(f"## {section_title}\n" + "\n".join(rendered_items))

    text = "\n\n".join(blocks)
    return {
        "style": style,
        "include_image_hint": bool(include_image_hint),
        "text": text,
        "char_count": len(text),
        "max_draft_chars": MAX_DRAFT_CHARS,
        "section_count": len(sections_meta),
        "field_count": field_count,
        "sections": sections_meta,
    }
