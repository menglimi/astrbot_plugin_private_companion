"""Writing instructions driven by material meaning, not forbidden-word filters."""

import json
from zoneinfo import ZoneInfo

from companion_v2.system_prompts.background_rules import (
    JOURNAL_GUIDANCE, JOURNAL_DIARY_GUIDANCE, JOURNAL_DIARY_FORMAT, JOURNAL_DREAM_GUIDANCE,
    JOURNAL_DREAM_FORMAT, JOURNAL_DERIVE_GUIDANCE, JOURNAL_DERIVE_FORMAT, JOURNAL_EVIDENCE,
)
from companion_v2.conversation.foreground import PromptMaterial, PromptRequest, SealedForegroundContext

from .materials import material_document
from .models import JournalKind
from .writing_output import DERIVATIVES_SCHEMA, draft_schema


COMMON = JOURNAL_GUIDANCE

DIARY = JOURNAL_DIARY_GUIDANCE + JOURNAL_DIARY_FORMAT

DREAM = JOURNAL_DREAM_GUIDANCE + JOURNAL_DREAM_FORMAT

DERIVE = JOURNAL_DERIVE_GUIDANCE + JOURNAL_DERIVE_FORMAT

INLINE_DERIVATIVES_CONTRACT = (
    '若本轮需要一并提取衍生索引，可在同一 JSON 对象中附带可选字段 "derivatives"：'
    '{"summary":"简短摘要","dream_fragments":[{"text":"带必要创作/梦境语境的碎片",'
    '"material_ids":["原素材id"]}],"continuity":"仍在延续的问题或感受，可空"}。'
    "每条碎片的 material_ids 只能引用本轮 writing_materials 中真实存在的 id 且不可重复，"
    "纯主观余韵可为空数组；无合适衍生内容时可省略 derivatives 字段。"
)

INLINE_DERIVATIVES_FORMAT = (
    '若本轮需要一并提取衍生索引，可在同一 JSON 对象中附带可选字段 "derivatives"：'
    '{"summary":"简短摘要","dream_fragments":[{"text":"带必要创作/梦境语境的碎片",'
    '"material_ids":["原素材id"]}],"continuity":"仍在延续的问题或感受，可空"}。'
    "摘要保留“写到/读到/想到/梦见”等限定，不把小说或梦境写成真实经历；"
    "每条碎片的 material_ids 只能引用本轮 writing_materials 中真实存在的 id 且不可重复，"
    "纯主观余韵可为空数组；无合适衍生内容时可省略 derivatives 字段。"
)


def inline_derivatives_instruction(prompt_overrides=None):
    """Return the inline derivatives format contract without leaking default prose over overrides.

    - Default (``journal_derivatives`` absent): exact ``INLINE_DERIVATIVES_FORMAT``.
    - Overridden (custom text or explicit ``""``): ``INLINE_DERIVATIVES_CONTRACT`` only,
      preventing the built-in summary-prefix prose from leaking over the override while
      keeping the JSON schema and ``material_ids`` provenance contract intact.
    """
    overrides = prompt_overrides or {}
    if "journal_derivatives" in overrides:
        return INLINE_DERIVATIVES_CONTRACT
    return INLINE_DERIVATIVES_FORMAT


def entry_document(entry, derivatives=None, *, include_material_text=True):
    draft = entry.draft
    materials = [material_document(item) for item in draft.materials]
    if not include_material_text:
        materials = [{**item, "text": ""} for item in materials]
    document = {"date": entry.reference.key.local_date, "kind": entry.reference.key.kind.value,
                "revision": entry.reference.revision, "body": draft.body, "afterglow": draft.afterglow,
                "recall": draft.recall.value if draft.recall else None,
                "materials": materials,
                "journal_inputs": [{"date": ref.key.local_date, "kind": ref.key.kind.value,
                                    "revision": ref.revision} for ref in draft.journals]}
    if derivatives is not None:
        material = derivatives.material
        origins = material.fragment_origins or tuple(() for _ in material.dream_fragments)
        document["derivatives"] = {"summary": material.summary, "continuity": material.continuity,
            "dream_fragments": [{"text": text, "material_ids": ids}
                                for text, ids in zip(material.dream_fragments, origins)]}
    return document


def dream_instruction(settings):
    """V1 dream-theme preferences as an optional writing instruction suffix."""
    parts = []
    raw = str(settings.get("dream_theme_candidates") or "")
    candidates = [item.strip() for item in raw.replace("，", "、").replace(",", "、").split("、") if item.strip()]
    if candidates:
        parts.append("题材参考（可选，不必全用）：" + "、".join(candidates[:6]) + "。")
    if settings.get("dream_mixed_themes_enabled"):
        parts.append("允许题材轻微混搭，但保持叙述自然连贯。")
    if settings.get("dream_intimate_theme_enabled"):
        parts.append("允许出现暧昧或亲密的梦境题材；按梦境本身的氛围与张力自然书写，仍是梦的记法，不构成现实事件。")
    afterglow = settings.get("dream_afterglow_mode")
    if afterglow == "轻":
        parts.append("醒后余韵写得轻而短暂。")
    elif afterglow == "标准":
        parts.append("醒后余韵保持适度、可感的强度。")
    elif afterglow == "明显":
        parts.append("醒后余韵可以明显一些，影响醒后片刻的情绪与体感。")
    return "".join(parts)


def request_for(job, entries, *, parent=None, dream=None, dream_fragments=(), style=None, prompt_overrides=None,
                inline_derivatives=False, inner_voice=None, worldview=None):
    overrides = prompt_overrides or {}
    def material(purpose, value):
        return PromptMaterial("role.journal", purpose, json.dumps(value, ensure_ascii=False))
    writing_date_payload = {
        "date": job.target.key.local_date,
        "timezone": job.target.timezone,
        "kind": job.target.key.kind.value,
    }
    if job.target.key.kind is JournalKind.DIARY and getattr(job.event, "received_at", None) is not None:
        try:
            event_day = job.event.received_at.astimezone(ZoneInfo(job.target.timezone)).date().isoformat()
            if job.target.key.local_date < event_day:
                writing_date_payload["is_backfill"] = True
        except Exception:
            pass
    context = [material("writing_date", writing_date_payload)]
    dream_guidance = ""
    if parent is not None:
        context.append(material("parent_journal", entry_document(parent)))
        rules = (overrides.get("journal_derivatives", JOURNAL_DERIVE_GUIDANCE), JOURNAL_EVIDENCE,
                 JOURNAL_DERIVE_FORMAT)
        output_format = "journal_derivatives"
        schema = DERIVATIVES_SCHEMA
    else:
        context.append(material("writing_materials", [material_document(item) for item in job.materials]))
        context.extend(material("recent_journal", entry_document(
            entry, derivatives, include_material_text=False,
        )) for entry, derivatives in entries)
        diary = job.target.key.kind is JournalKind.DIARY
        format_rule = JOURNAL_DIARY_FORMAT if diary else JOURNAL_DREAM_FORMAT
        if inline_derivatives:
            format_rule = format_rule.replace("本轮不附摘要、连续性总结或梦境素材。", "").strip()
        # Put the inner voice and sampled fragments after the static system prefix.
        rules = (overrides.get("journal_common", JOURNAL_GUIDANCE), JOURNAL_EVIDENCE,
                 overrides.get("journal_diary", JOURNAL_DIARY_GUIDANCE) if diary
                 else overrides.get("journal_dream", JOURNAL_DREAM_GUIDANCE),
                 format_rule,
                 overrides.get("journal_derivatives", JOURNAL_DERIVE_GUIDANCE) if inline_derivatives else "",
                 inline_derivatives_instruction(overrides) if inline_derivatives else "",
                 worldview,
                 style,
                 "" if diary else dream)
        if not diary and dream_fragments:
            from companion_v2.role_work.life.dream_fragments import build_dream_material_prompt

            dream_guidance = build_dream_material_prompt(dream_fragments)
        output_format = "journal"
        schema = draft_schema(job.target.key.kind, inline_derivatives=inline_derivatives)
    instruction = "\n".join(rule.strip() for rule in rules if rule)
    user_instruction = "\n".join(part.strip() for part in (inner_voice, dream_guidance) if part) if parent is None else ""
    request = PromptRequest(job.event, job.role_instruction, SealedForegroundContext(tuple(context), (), ()),
                            instruction, job.context.role_binding, output_format=output_format,
                            response_schema_json=json.dumps(schema), user_instruction=user_instruction)
    from companion_v2.role_work.background_prefix import PrefixChannel, apply_background_zone_prefix
    channel = PrefixChannel.JOURNAL_DIARY if job.target.key.kind is JournalKind.DIARY else PrefixChannel.JOURNAL_DREAM
    return apply_background_zone_prefix(
        request,
        channel=channel,
        role_instruction=job.role_instruction,
    )
