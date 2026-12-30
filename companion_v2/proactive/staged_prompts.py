"""Short planning and writing contracts for optional two-call proactive contact."""

from dataclasses import replace
import json
import math

from companion_v2.system_prompts.background_rules import (
    CONTACT_PLAN_GUIDANCE, CONTACT_PLAN_FORMAT, CONTACT_WRITE_GUIDANCE, CONTACT_WRITE_FORMAT,
    CONTACT_EVIDENCE,
)
from companion_v2.conversation.context_budgets import (
    HARD_CAP_PROACTIVE_PLAN_ITEMS,
    HARD_CAP_PROACTIVE_WRITE_ITEMS,
    clamp_budget,
)
from companion_v2.conversation.foreground import PromptMaterial, SealedForegroundContext
from companion_v2.conversation.style_context import EXPRESSION_STYLE_INSTRUCTION

from .afterglow import PROACTIVE_SHARED_SYSTEM_INSTRUCTION, UNANSWERED_AFTERGLOW_INSTRUCTION, is_unanswered_afterglow
from .cadence import CADENCE_INSTRUCTION
from .configuration import GROUP
from . import rhythm
from .official_alert_events import SOURCE_OWNER as OFFICIAL_ALERT_SOURCE_OWNER
from .prompt_templates import effective_template
from .prompts import (contact_schema, CONTACT_SELF_CHECK_INSTRUCTION, CROSS_TIMEZONE_INSTRUCTION, DIAGNOSTIC_PRESENTATION_INSTRUCTION,
                      FOLLOW_USER_TIMEZONE_INSTRUCTION, GENERATED_IMAGE_INSTRUCTION, GREETING_INSTRUCTION,
                      INSOMNIA_GREETING_INSTRUCTION,
                      ORIGIN_INSTRUCTIONS, PURPOSE_INSTRUCTIONS, SKIP_REASONS,
                      SOURCE_ORIGINS, TOPIC_CONTINUITY_INSTRUCTION, _compact_proactive_voice_extra,
                      _compact_role_expression_suffix, _dedupe_guidance_parts,
                      coerce_contact_decision_data,
                      extract_proactive_self_check,
                      normalize_contact_decision_data, parse_contact_json_object, resolve_purpose_guidance,
                      split_proactive_role_instruction)


HISTORY_PURPOSES = frozenset({"recent_private_dialogue", "dedup_candidate", "arc_continuation",
                              "confirmed_background_message", "last_confirmed_reply",
                              "confirmed_reply_context"})

ALERT_SCOPE_INSTRUCTION = ("官方预警只在通告原文明确覆盖配置城市全市或明确列出目标镇街，且没有排除目标时才能联系。"
    "仅有经纬度、级别或模糊的部分地区描述不证明覆盖。写作时从标题或正文摘录连续原文到 coverage_quote，"
    "并输出 coverage=covered；证据不支持时不得编造覆盖结论。")
WRITE_REACTION_INSTRUCTION = ("若图库表情能自然传达这次分享的语气或情绪，可增加 reaction_intent，"
    "说明想表达的画面、动作和语境；这只是检索意图，不代表图片已选中或发送。")
WRITE_POKE_INSTRUCTION = ("只有轻轻戳一下比直接开口自然时，才增加 poke_intent:true；"
    "不要声称动作已经执行。")


def _diagnostic_guidance(job, *, writing):
    if not job.administrator_test:
        return ""
    diagnostic = (job.diagnostic_origin or {}).get("_diagnostic") or {}
    if diagnostic.get("route_id") == "synthetic_event":
        instruction = ("这是管理员确认的合成情境演练。contact_intent.thought 是本轮已知的情境前提，"
            "可以据此规划和表达，但不代表真实用户输入、外部来源或已经发生的事实；"
            "不要补造前提以外的经历。不要只因没有真实聊天或来源而跳过。")
    elif job.diagnostic_source_backed:
        instruction = ("这是管理员确认的真实来源投递测试。只依据本轮已核验来源，"
            "没有自然内容时可以跳过；不要为了通过测试改写成空泛问候或编造事实。")
    else:
        instruction = ("这是管理员确认的投递测试，不评估生产场景是否适合主动联系。"
            "没有聊天历史或真实事件不是跳过理由；围绕所选目的带来角色自己的念头，"
            "除人格边界或安全要求不合适外选择 send，不补造共同经历。")
    if job.diagnostic_image_intent:
        instruction += ("本轮还需验收授权图库的主动图片投递；除人格边界或安全要求不合适外选择 send。"
            "正文必须独立完整，图片由程序检索，不声称图片已经发送。")
    if getattr(job, "diagnostic_generated_image", False):
        instruction += ("本轮是日常静物创作分享，绘图主题由程序提供；正文独立成立，不声称已生成或发送。"
            "除角色边界不合适外选择 send。")
    if writing:
        instruction += DIAGNOSTIC_PRESENTATION_INSTRUCTION
    return instruction


def _source_guidance(job, records):
    origin = job.automatic_origin or job.diagnostic_origin or {}
    keys = set(origin) if isinstance(origin, dict) else set()
    keys.update(SOURCE_ORIGINS.get(record.reference.owner) for record in records)
    return "\n".join(ORIGIN_INSTRUCTIONS[key] for key in ORIGIN_INSTRUCTIONS if key in keys)


def _compact_materials(base, *, history_count, hard_cap=HARD_CAP_PROACTIVE_WRITE_ITEMS):
    materials = base.context.materials
    history = [item for item in materials if item.purpose in HISTORY_PURPOSES]
    other = [item for item in materials if item.purpose not in HISTORY_PURPOSES]
    effective_count = clamp_budget(history_count, hard_cap=hard_cap, default=0)
    if not effective_count:
        return tuple(other)
    selected = history[-effective_count:]
    # Keep the latest user exchange if newer assistant sends fill the budget.
    for item in reversed(history):
        if item.purpose != "recent_private_dialogue":
            continue
        dialogue = json.loads(item.payload)
        if any(message.get("role") == "user" for message in dialogue.get("messages", (dialogue,))):
            if item not in selected:
                selected = [item, *selected[1:]]
            break
    return (*other, *selected)


def plan_request_for(
    base,
    job,
    records,
    *,
    preferences=None,
    prompt_overrides=None,
    history_count=8,
    include_media_plan=False,
    voice_available=False,
    reactions_available=False,
    poke_available=False,
    generated_images_available=False,
    always_voice=False,
):
    overrides = prompt_overrides or {}
    official_alert = any(record.reference.owner == OFFICIAL_ALERT_SOURCE_OWNER for record in records)
    _guidance_mode, purpose_instruction, _ = resolve_purpose_guidance(
        getattr(preferences, "values", None), job.intent.purpose,
    )
    media_plan_hint = ""
    if include_media_plan and not official_alert:
        caps = []
        if voice_available:
            caps.append("voice(true/false" + ("，当前总是语音请设为true" if always_voice else "") + ")")
        if poke_available:
            caps.append("poke(true/false)")
        if reactions_available:
            caps.append("reaction_intent(简短表情检索词)")
        if generated_images_available:
            caps.append('image_prompt(画面描述)+visual_worthy(bool)+image_subject_mode("character"|"scene_only")')
        if caps:
            media_plan_hint = (
                "决定发送时可附可选 media_plan 对象规划附带动作："
                + "、".join(caps)
                + "；不需附带动作时省略该字段。"
            )
    has_prospective_cues = any(
        getattr(item, "purpose", "") == "prospective_cues"
        for item in getattr(getattr(base, "context", None), "materials", ())
    )
    prospective_plan_hint = (
        '若本轮采纳了 prospective_cues 中的前瞻约定/试探小念头，send 时附 "activated_intention_id":"对应id"；'
        '若某条旧约定已明显失效/过时，可附 "retire_intentions":["对应id"]；'
        '若专为某条循环小默契评估后决定本轮跳过，skip 时可附 "skipped_intention_id":"对应id"；未涉及则省略。'
        if has_prospective_cues else ""
    )
    plan_guidance = "\n".join(filter(None, (
        overrides.get("contact_plan", CONTACT_PLAN_GUIDANCE).strip(),
        CONTACT_EVIDENCE,
        CONTACT_PLAN_FORMAT,
        media_plan_hint,
        prospective_plan_hint,
        overrides.get("contact_continuity", TOPIC_CONTINUITY_INSTRUCTION),
    )))
    _, role_expression_suffix = split_proactive_role_instruction(getattr(job, "role_instruction", ""))
    cross_tz = (
        CROSS_TIMEZONE_INSTRUCTION if CROSS_TIMEZONE_INSTRUCTION in (base.user_instruction or "") else (
            FOLLOW_USER_TIMEZONE_INSTRUCTION if FOLLOW_USER_TIMEZONE_INSTRUCTION in (base.user_instruction or "") else ""
        )
    )
    variable_instruction = _dedupe_guidance_parts((
        _compact_role_expression_suffix(role_expression_suffix),
        plan_guidance,
        purpose_instruction,
        UNANSWERED_AFTERGLOW_INSTRUCTION if not job.administrator_test and is_unanswered_afterglow(job.automatic_origin) else "",
        _source_guidance(job, records),
        cross_tz,
        ALERT_SCOPE_INSTRUCTION if official_alert else "",
        _diagnostic_guidance(job, writing=False),
    ))
    return replace(base, context=SealedForegroundContext(
        _compact_materials(base, history_count=history_count, hard_cap=HARD_CAP_PROACTIVE_PLAN_ITEMS), (), ()),
                   instruction=PROACTIVE_SHARED_SYSTEM_INSTRUCTION, user_instruction=variable_instruction,
                   output_format="proactive_plan", response_schema_json=json.dumps(contact_schema(plan=True)))


def _validate_media_plan(raw_media):
    if raw_media is None:
        return None
    if type(raw_media) is not dict:
        raise ValueError("media_plan must be a JSON object")
    allowed = {"voice", "poke", "reaction_intent", "image_prompt", "visual_worthy", "image_subject_mode"}
    cleaned = {}
    for key, val in raw_media.items():
        if key not in allowed or val is None:
            continue
        if key in ("voice", "poke", "visual_worthy"):
            if type(val) is not bool:
                raise ValueError(f"media_plan.{key} must be boolean")
            cleaned[key] = val
        elif key in ("reaction_intent", "image_prompt"):
            if type(val) is not str:
                raise ValueError(f"media_plan.{key} must be text")
            trimmed = val.strip()
            if trimmed:
                cleaned[key] = trimmed[:500]
        elif key == "image_subject_mode":
            if val in ("character", "scene_only"):
                cleaned[key] = val
    return cleaned or None


MIN_PLAN_DEFER_MINUTES = 15
MAX_PLAN_DEFER_MINUTES = 180


def _validate_retire_intentions(raw_ids):
    if raw_ids is None:
        return None
    if type(raw_ids) is not list or len(raw_ids) > 4:
        raise ValueError("retire_intentions must be a short list of intention IDs")
    cleaned = []
    for item in raw_ids:
        if type(item) is not str or not item.strip() or len(item.strip()) > 160:
            raise ValueError("retire_intentions entries must be non-empty short strings")
        val = item.strip()
        if val not in cleaned:
            cleaned.append(val)
    return cleaned or None


def plan_output(text):
    raw_data = parse_contact_json_object(text, required_keys=("decision", "decision_confidence"))
    allowed_keys = {
        "decision", "decision_confidence", "skip_reason", "defer_minutes",
        "angle", "facts", "avoid", "media_plan",
        "retire_intentions", "activated_intention_id", "skipped_intention_id",
    }
    if type(raw_data) is not dict or set(raw_data) - allowed_keys or raw_data.get("decision") not in ("send", "skip"):
        raise ValueError("contact plan requires send or skip")
    data = normalize_contact_decision_data(raw_data, required_keys=("decision", "decision_confidence"))
    confidence = data.get("decision_confidence")
    if type(confidence) not in (int, float) or not 0 <= confidence <= 1:
        raise ValueError("contact plan requires bounded confidence")
    raw_retire = data.pop("retire_intentions", None)
    validated_retire = _validate_retire_intentions(raw_retire)
    raw_activated = data.pop("activated_intention_id", None)
    validated_activated = None
    if raw_activated is not None:
        if type(raw_activated) is not str:
            raise ValueError("activated_intention_id must be a string")
        trimmed_act = raw_activated.strip()
        if trimmed_act:
            if len(trimmed_act) > 160:
                raise ValueError("activated_intention_id is too long")
            validated_activated = trimmed_act
    raw_skipped_id = data.pop("skipped_intention_id", None)
    validated_skipped_id = None
    if raw_skipped_id is not None:
        if type(raw_skipped_id) is not str:
            raise ValueError("skipped_intention_id must be a string")
        trimmed_skip_id = raw_skipped_id.strip()
        if trimmed_skip_id:
            if len(trimmed_skip_id) > 160:
                raise ValueError("skipped_intention_id is too long")
            validated_skipped_id = trimmed_skip_id
    if data["decision"] == "skip":
        # Tolerate empty brief placeholders ("", [], {}) alongside null emitted by
        # strict-schema providers on skip, and accept optional bounded avoid lists
        # (e.g. recording a vetoed/retired topic) while rejecting non-empty angle/facts/media_plan.
        validated_skip_avoid = None
        if "avoid" in data:
            raw_avoid = data.pop("avoid")
            if raw_avoid is None or raw_avoid == []:
                validated_skip_avoid = None
            elif (
                type(raw_avoid) is list
                and len(raw_avoid) <= 6
                and all(type(item) is str and item.strip() and len(item) <= 300 for item in raw_avoid)
            ):
                validated_skip_avoid = [item.strip() for item in raw_avoid]
            else:
                raise ValueError("skipped contact plan requires one reason")
        for key in ("angle", "facts", "media_plan"):
            if key in data:
                val = data[key]
                if (key == "angle" and val == "") or (key == "facts" and val == []) or (key == "media_plan" and val == {}):
                    data.pop(key)
                else:
                    raise ValueError("skipped contact plan requires one reason")
        raw_defer = data.pop("defer_minutes", None)
        validated_defer = None
        if raw_defer is not None and raw_defer != "":
            if type(raw_defer) is bool or not isinstance(raw_defer, (int, float)) or not math.isfinite(raw_defer):
                raise ValueError("contact plan defer_minutes must be a finite number")
            if raw_defer < 0:
                raise ValueError("contact plan defer_minutes cannot be negative")
            if isinstance(raw_defer, float) and not raw_defer.is_integer():
                raise ValueError("contact plan defer_minutes must be an integer value")
            numeric_defer = int(raw_defer)
            if numeric_defer > 0:
                validated_defer = max(MIN_PLAN_DEFER_MINUTES, min(MAX_PLAN_DEFER_MINUTES, numeric_defer))
        if set(data) != {"decision", "decision_confidence", "skip_reason"} or data["skip_reason"] not in SKIP_REASONS:
            raise ValueError("skipped contact plan requires one reason")
        if validated_defer is not None:
            data["defer_minutes"] = validated_defer
        if validated_skip_avoid is not None:
            data["avoid"] = validated_skip_avoid
        if validated_retire is not None:
            data["retire_intentions"] = validated_retire
        if validated_skipped_id is not None:
            data["skipped_intention_id"] = validated_skipped_id
    else:
        raw_media = data.pop("media_plan", None)
        validated_media = _validate_media_plan(raw_media)
        raw_defer = data.pop("defer_minutes", None)
        if raw_defer is not None and raw_defer != "":
            if type(raw_defer) is bool or raw_defer not in (0, 0.0):
                raise ValueError("sendable contact plan requires a brief")
        if set(data) != {"decision", "decision_confidence", "angle", "facts", "avoid"}:
            raise ValueError("sendable contact plan requires a brief")
        if (type(data["angle"]) is not str or not 1 <= len(data["angle"].strip()) <= 500
                or any(type(data[key]) is not list or len(data[key]) > 6
                       or any(type(item) is not str or not item.strip() or len(item) > 300
                              for item in data[key]) for key in ("facts", "avoid"))):
            raise ValueError("contact brief must be short text")
        if validated_media is not None:
            data["media_plan"] = validated_media
        if validated_retire is not None:
            data["retire_intentions"] = validated_retire
        if validated_activated is not None:
            data["activated_intention_id"] = validated_activated
    return data


def _material_has_cadence(materials):
    for item in materials:
        if item.purpose != "contact_intent":
            continue
        try:
            parsed = json.loads(item.payload)
        except (TypeError, ValueError):
            continue
        if isinstance(parsed, dict) and parsed.get("cadence") is not None:
            return True
    return False


_PLAN_ONLY_BRIEF_KEYS = frozenset({"activated_intention_id", "retire_intentions", "skipped_intention_id"})


def write_request_for(base, job, records, preferences, *, reactions_available, voice_available,
                      poke_available, extra_instruction, variable_extra_instruction="",
                      generated_images_available=False, prompt_overrides=None):
    overrides = prompt_overrides or {}
    brief_payload = (
        {k: v for k, v in job.plan.items() if k not in _PLAN_ONLY_BRIEF_KEYS}
        if isinstance(job.plan, dict)
        else job.plan
    )
    brief = PromptMaterial(GROUP, "contact_brief", json.dumps(brief_payload, ensure_ascii=False))
    materials = (*_compact_materials(
        base,
        history_count=preferences.values.get("writing_history_material_limit", 5),
        hard_cap=HARD_CAP_PROACTIVE_WRITE_ITEMS,
    ), brief)
    has_cadence = _material_has_cadence(materials)
    news = job.intent.purpose == "news" or "news_event" in (job.automatic_origin or {})
    greeting_event = (job.automatic_origin or {}).get("greeting_event")
    greeting = job.intent.purpose == "greeting" or greeting_event
    official_alert = any(record.reference.owner == OFFICIAL_ALERT_SOURCE_OWNER for record in records)
    length = rhythm.body_chars(preferences)
    base_length_template = effective_template(preferences.values, "length_prompt")
    base_length = base_length_template.format(chars=length) if length and base_length_template else ""
    news_length_template = effective_template(preferences.values, "news_length_prompt") if news else ""
    news_length = (news_length_template.format(chars=length)
                   if length and news_length_template and news_length_template != base_length_template else "")
    write_guidance = "\n".join(part for part in (
        overrides.get("contact_write", CONTACT_WRITE_GUIDANCE).strip(),
        CONTACT_EVIDENCE,
        CONTACT_WRITE_FORMAT,
        effective_template(preferences.values, "expression_prompt"),
        base_length,
        preferences.values.get("style_prompt") or "",
        extra_instruction,
    ) if part)
    _guidance_mode, purpose_instruction, _ = resolve_purpose_guidance(
        preferences.values, job.intent.purpose,
    )
    _, role_expression_suffix = split_proactive_role_instruction(getattr(job, "role_instruction", ""))
    effective_voice_available = (
        voice_available
        and not official_alert
        and (job.administrator_test or job.intent.purpose not in ("news", "environment", "screen"))
    )
    variable_instruction = _dedupe_guidance_parts((
        _compact_role_expression_suffix(role_expression_suffix),
        write_guidance,
        purpose_instruction,
        UNANSWERED_AFTERGLOW_INSTRUCTION if not job.administrator_test and is_unanswered_afterglow(job.automatic_origin) else "",
        _source_guidance(job, records),
        effective_template(preferences.values, "news_sharing_prompt") if news else "",
        news_length,
        overrides.get("contact_greeting", GREETING_INSTRUCTION) if greeting else "",
        overrides.get("contact_night_greeting", INSOMNIA_GREETING_INSTRUCTION) if isinstance(greeting_event, dict)
            and greeting_event.get("kind") == "insomnia_night" else "",
        ALERT_SCOPE_INSTRUCTION if official_alert else "",
        WRITE_REACTION_INSTRUCTION if reactions_available else "",
        overrides.get("contact_image", GENERATED_IMAGE_INSTRUCTION) if generated_images_available else "",
        (
            (
                "当前角色已开启「总是语音」模式，请在本轮 JSON 中输出 voice_intent:true；中文直接朗读 text，外语配音务必同时给出自然口语的 voice_text，"
                if getattr(job, "voice_reply_always", False)
                else "声音更适合这句轻唤或亲近短话时可增加 voice_intent:true（可附 voice_worthy:true/false）；中文直接朗读 text，只有外语配音才增加 voice_text，"
            )
            + "不补充新问题或事实；语音使用"
            + {"zh": "中文", "ja": "日语", "en": "英语"}.get(getattr(job.voice_policy, "language", "zh"), "中文")
            + "，参考长度约 " + str(preferences.values["voice_action_max_chars"]) + " 字。"
            + (
                "\n语音表达偏好：" + _compact_proactive_voice_extra(getattr(job.voice_policy, "extra_prompt", ""))
                if _compact_proactive_voice_extra(getattr(job.voice_policy, "extra_prompt", ""))
                else ""
            )
        ) if effective_voice_available else "",
        WRITE_POKE_INSTRUCTION if poke_available else "",
        EXPRESSION_STYLE_INSTRUCTION if any(item.purpose == "learned_style" for item in materials) else "",
        CADENCE_INSTRUCTION if has_cadence else "",
        variable_extra_instruction,
        (CROSS_TIMEZONE_INSTRUCTION if CROSS_TIMEZONE_INSTRUCTION in (base.user_instruction or "") else (
            FOLLOW_USER_TIMEZONE_INSTRUCTION if FOLLOW_USER_TIMEZONE_INSTRUCTION in (base.user_instruction or "") else ""
        )),
        CONTACT_SELF_CHECK_INSTRUCTION if preferences.values.get("enable_llm_proactive_persona_judge") else "",
        _diagnostic_guidance(job, writing=True),
        "官方预警正文还须输出 coverage=covered 与从预警原文摘录的 coverage_quote。" if official_alert else "",
    ))
    return replace(base, context=SealedForegroundContext(materials, (), ()),
                   instruction=PROACTIVE_SHARED_SYSTEM_INSTRUCTION, user_instruction=variable_instruction,
                   output_format="proactive_contact", response_format="json_object",
                   response_schema_json=json.dumps(contact_schema(staged_write=True, official_alert=official_alert)))


def write_output(text, confidence, *, tolerate_minor=False):
    raw_data = parse_contact_json_object(text, required_keys=("text",))
    if type(raw_data) is not dict:
        raise ValueError("contact writing requires a body without a send decision")
    if tolerate_minor:
        raw_decision = raw_data.get("decision")
        if type(raw_decision) is str and raw_decision.strip().lower() == "skip":
            raw_reason = raw_data.get("skip_reason")
            reason_val = raw_reason.strip().lower() if type(raw_reason) is str else ""
            skip_doc = {
                "decision": "skip",
                "text": "",
                "decision_confidence": confidence,
                "skip_reason": reason_val if reason_val in SKIP_REASONS else "other",
            }
            return skip_doc
        data = coerce_contact_decision_data(raw_data, staged_write=True)
    else:
        allowed = {"text", "reaction_intent", "image_prompt", "voice_intent", "voice_text", "poke_intent",
                   "visual_worthy", "visual_scene_worthy", "image_subject_mode", "voice_worthy",
                   "coverage", "coverage_quote", "self_check"}
        if set(raw_data) - allowed:
            raise ValueError("contact writing requires a body without a send decision")
        data = normalize_contact_decision_data(raw_data, required_keys=("text",))
        if "self_check" in data and extract_proactive_self_check(data) is None:
            raise ValueError("contact writing requires a body without a send decision")
    if type(data.get("text")) is not str or not data["text"].strip():
        raise ValueError("contact writing requires a body without a send decision")
    return {"decision": "send", "decision_confidence": confidence, **data}
