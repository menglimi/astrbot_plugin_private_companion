"""Writing instructions driven by material meaning, not forbidden-word filters."""

import json

from companion_v2.system_prompts.background_rules import (
    JOURNAL_GUIDANCE, JOURNAL_DIARY_GUIDANCE, JOURNAL_DIARY_FORMAT, JOURNAL_DREAM_GUIDANCE,
    JOURNAL_DREAM_FORMAT, JOURNAL_DERIVE_GUIDANCE, JOURNAL_DERIVE_FORMAT, JOURNAL_EVIDENCE,
)
from companion_v2.conversation.foreground import PromptMaterial, PromptRequest, SealedForegroundContext

from .materials import material_document
from .models import JournalKind


COMMON = JOURNAL_GUIDANCE

DIARY = JOURNAL_DIARY_GUIDANCE + JOURNAL_DIARY_FORMAT

DREAM = JOURNAL_DREAM_GUIDANCE + JOURNAL_DREAM_FORMAT

DERIVE = JOURNAL_DERIVE_GUIDANCE + JOURNAL_DERIVE_FORMAT


def entry_document(entry, derivatives=None):
    draft = entry.draft
    document = {"date": entry.reference.key.local_date, "kind": entry.reference.key.kind.value,
                "revision": entry.reference.revision, "body": draft.body, "afterglow": draft.afterglow,
                "recall": draft.recall.value if draft.recall else None,
                "materials": [material_document(item) for item in draft.materials],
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
        parts.append("允许出现暧昧或亲密的梦境题材；仍是梦的记法，不构成现实事件，也不写露骨细节。")
    afterglow = settings.get("dream_afterglow_mode")
    if afterglow == "轻":
        parts.append("醒后余韵写得轻而短暂。")
    elif afterglow == "标准":
        parts.append("醒后余韵保持适度、可感的强度。")
    elif afterglow == "明显":
        parts.append("醒后余韵可以明显一些，影响醒后片刻的情绪与体感。")
    return "".join(parts)


def request_for(job, entries, *, parent=None, dream=None, style=None, prompt_overrides=None):
    overrides = prompt_overrides or {}
    def material(purpose, value):
        return PromptMaterial("role.journal", purpose, json.dumps(value, ensure_ascii=False))
    context = [material("writing_date", {"date": job.target.key.local_date,
                                        "timezone": job.target.timezone, "kind": job.target.key.kind.value})]
    if parent is not None:
        context.append(material("parent_journal", entry_document(parent)))
        rules = (overrides.get("journal_derivatives", JOURNAL_DERIVE_GUIDANCE), JOURNAL_EVIDENCE,
                 JOURNAL_DERIVE_FORMAT)
        output_format = "journal_derivatives"
    else:
        context.append(material("writing_materials", [material_document(item) for item in job.materials]))
        context.extend(material("recent_journal", entry_document(entry, derivatives)) for entry, derivatives in entries)
        diary = job.target.key.kind is JournalKind.DIARY
        rules = (overrides.get("journal_common", JOURNAL_GUIDANCE), JOURNAL_EVIDENCE,
                 overrides.get("journal_diary", JOURNAL_DIARY_GUIDANCE) if diary
                 else overrides.get("journal_dream", JOURNAL_DREAM_GUIDANCE),
                 JOURNAL_DIARY_FORMAT if diary else JOURNAL_DREAM_FORMAT,
                 "" if diary else dream, style)
        output_format = "journal"
    instruction = "\n".join(rule.strip() for rule in rules if rule)
    return PromptRequest(job.event, job.role_instruction, SealedForegroundContext(tuple(context), (), ()),
                         instruction, job.context.role_binding, output_format=output_format)
