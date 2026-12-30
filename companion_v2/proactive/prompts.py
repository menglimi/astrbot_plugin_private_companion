"""Contact expression remains a persona decision; evidence and intent are data."""

from collections.abc import Mapping
from datetime import datetime, time, timedelta, timezone
import json
import logging
import math
import re
from zoneinfo import ZoneInfo

from companion_v2.system_prompts.background_rules import (
    CONTACT_GUIDANCE, CONTACT_FORMAT, CONTACT_CONTINUITY, CONTACT_GREETING, CONTACT_NIGHT_GREETING,
    CONTACT_EVIDENCE, CONTACT_IMAGE_GUIDANCE as GENERATED_IMAGE_INSTRUCTION,
)
from companion_v2.conversation.date_context import WEEKDAYS, period_label, project_local_date
from companion_v2.conversation.foreground import (BackgroundPromptTrigger, ContributionState, PromptMaterial,
                                                   PromptRequest, SealedForegroundContext)
from companion_v2.delivery.history import CONTEXT_INSTRUCTION
from companion_v2.execution.sap_json_repair import parse_json_dict_tolerant
from companion_v2.conversation.private_history import INSTRUCTION as DIALOGUE_INSTRUCTION
from companion_v2.conversation.native_observations import (
    ASSISTANT_OWNER, INPUT_OWNER, REALITY_ASSISTANT_OWNER, TOGETHER_ASSISTANT_OWNER, TOGETHER_INPUT_OWNER,
)
from companion_v2.conversation.segment_control import LLM_SEGMENT_MARKER
from companion_v2.conversation.style_context import EXPRESSION_STYLE_INSTRUCTION
from companion_v2.model_gateway.models import PromptSection

from .configuration import GROUP, PURPOSES
from .afterglow import (
    AFTERGLOW_STAGE1_INSTRUCTION,
    AFTERGLOW_STAGE2_INSTRUCTION,
    PROACTIVE_SHARED_SYSTEM_INSTRUCTION,
    UNANSWERED_AFTERGLOW_INSTRUCTION,
    afterglow_stage_of,
    is_unanswered_afterglow,
)
from .cadence import CADENCE_INSTRUCTION
from .evidence_tiers import classify_evidence_tier
from . import rhythm
from .calendar_events import SOURCE_OWNER as CALENDAR_SOURCE_OWNER
from .events import SOURCE_OWNER
from .growth_events import SOURCE_OWNER as GROWTH_SOURCE_OWNER
from .journal_events import JOURNAL_SOURCE_OWNER
from .reminiscence_events import SOURCE_OWNER as REMINISCENCE_SOURCE_OWNER
from .weather_events import SOURCE_OWNER as WEATHER_SOURCE_OWNER
from .weather_change_events import SOURCE_OWNER as WEATHER_CHANGE_SOURCE_OWNER
from .official_alert_events import SOURCE_OWNER as OFFICIAL_ALERT_SOURCE_OWNER
from .balance_events import SOURCE_OWNER as BALANCE_SOURCE_OWNER
from .news_events import SOURCE_OWNER as NEWS_SOURCE_OWNER
from .reminder_events import SOURCE_OWNER as REMINDER_SOURCE_OWNER
from .prompt_templates import (EXPRESSION_INSTRUCTION, LENGTH_INSTRUCTION, NEWS_LENGTH_INSTRUCTION,
                               NEWS_SHARING_INSTRUCTION, effective_template)


logger = logging.getLogger(__name__)


def local_time_fields(at, timezone_name, annual_calendars=(), *, holiday_country="CN"):
    """Project one instant into the configured zone, in the shared prompt vocabulary.

    Compose and judge both publish a contact's own local time, so the projection
    exists once: a second copy would drift, and a drift here reads to the user as
    a wrong weekday or a greeting for the wrong part of the day.

    Holiday and makeup-workday entries from either the role's annual calendar or
    the built-in calendar replace the weekday fallback so a Saturday shift or a
    Wednesday holiday is not misread as a normal weekend/workday.
    """
    local_now = at.astimezone(ZoneInfo(timezone_name))
    fields = {
        "local_now": local_now.isoformat(), "local_date": local_now.date().isoformat(),
        "local_time": local_now.strftime("%H:%M"),
        "minutes_until_midnight": 1440 - (local_now.hour * 60 + local_now.minute),
        "weekday": WEEKDAYS[local_now.weekday()],
        "is_weekend": local_now.weekday() >= 5,
        "period": period_label(local_now.hour),
        "timezone": local_now.tzinfo.key,
    }
    try:
        projected = project_local_date(
            at, timezone_name, tuple(annual_calendars) if annual_calendars else None,
            holiday_country=holiday_country,
            lunar_enabled=False, automatic_solar_terms_enabled=False, almanac_enabled=False)
        holiday = projected.get("holiday") if isinstance(projected, dict) else None
        if isinstance(holiday, dict) and holiday.get("status") == "available":
            kind = holiday.get("kind")
            if kind in ("holiday", "makeup_workday") and holiday.get("label"):
                fields["holiday"] = holiday["label"]
            fields["is_workday"] = kind in ("workday", "makeup_workday")
            fields["is_weekend"] = not fields["is_workday"]
    except (TypeError, ValueError):
        pass
    return fields


def history_round_groups(items):
    groups = {}
    for index, item in enumerate(items):
        key = item.get("_history_round") or f"item:{index}"
        group = groups.setdefault(key, {"indices": [], "messages": [], "parts": [],
                                        "expected_parts": []})
        group["indices"].append(index)
        message = {name: value for name, value in item.items()
                   if not name.startswith("_history_")}
        group["messages"].append(message)
        part = item.get("_history_part")
        if isinstance(part, dict):
            group["parts"].append(part)
        expected_parts = item.get("_history_expected_parts")
        if type(expected_parts) is int and expected_parts > 1:
            group["expected_parts"].append(expected_parts)

    result = []
    for group in groups.values():
        messages = group["messages"]
        payload = messages[0] if len(messages) == 1 else {"messages": messages}
        if len(messages) > 1:
            owners = {message.get("owner") for message in messages if message.get("owner")}
            if len(owners) == 1:
                payload["owner"] = next(iter(owners))
            delivered = [message["delivered_at"] for message in messages if message.get("delivered_at")]
            if delivered:
                payload["delivered_at"] = max(delivered)
        if group["parts"] or group["expected_parts"]:
            expected = max((*group["expected_parts"],
                            *(part["part_count"] for part in group["parts"])))
            if expected > 1:
                received = sorted({part["sequence"] for part in group["parts"]})
                payload["message_parts"] = {"received": received, "expected": expected,
                                             "complete": len(received) == expected}
        timestamps = [message.get("delivered_at", message.get("received_at", ""))
                      for message in messages]
        result.append({"indices": tuple(group["indices"]), "item": payload,
                       "latest_at": max(timestamps, default=""),
                       "size": len(json.dumps(payload, ensure_ascii=False))})
    return tuple(result)


def history_round_materials(items):
    """Keep message-shaped prompt materials while round accounting stays separate."""
    return tuple(group["item"] for group in history_round_groups(items))


def _history_datetime(value):
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            return None
    else:
        return None
    return parsed if parsed.tzinfo is not None and parsed.utcoffset() is not None else None


def _history_started_at(item):
    """Order original exchanges without classifying their words or conclusions."""
    messages = item.get("messages", (item,))
    times = [_history_datetime(message.get("received_at", message.get("delivered_at")))
             for message in messages]
    return min((at.astimezone(timezone.utc) for at in times if at is not None),
               default=datetime.max.replace(tzinfo=timezone.utc))


def _format_relative_age(delta_seconds: float) -> str:
    minutes = max(0, int(delta_seconds // 60))
    if minutes < 1:
        return "刚刚"
    if minutes < 60:
        return f"{minutes}分钟前"
    hours = minutes // 60
    if hours < 24:
        return f"{hours}小时前"
    days = hours // 24
    if days == 1:
        return "昨天"
    return f"{days}天前"


def _annotate_local_time(item, *, now=None, local_zone=None):
    if now is None or not isinstance(item, dict):
        return item
    now_utc = now.astimezone(timezone.utc)

    def _enrich_msg(msg):
        if not isinstance(msg, dict):
            return msg
        raw_ts = msg.get("received_at") or msg.get("delivered_at")
        parsed = _history_datetime(raw_ts)
        if parsed is None:
            return msg
        enriched = dict(msg)
        if local_zone is not None:
            enriched["local_time"] = parsed.astimezone(local_zone).strftime("%H:%M")
        enriched["age"] = _format_relative_age((now_utc - parsed.astimezone(timezone.utc)).total_seconds())
        return enriched

    if isinstance(item.get("messages"), list):
        updated = dict(item)
        updated["messages"] = [_enrich_msg(msg) for msg in item["messages"]]
        if updated.get("delivered_at"):
            parsed = _history_datetime(updated["delivered_at"])
            if parsed is not None:
                if local_zone is not None:
                    updated["local_time"] = parsed.astimezone(local_zone).strftime("%H:%M")
                updated["age"] = _format_relative_age((now_utc - parsed.astimezone(timezone.utc)).total_seconds())
        return updated
    return _enrich_msg(item)


ARC_CONTINUATION_PURPOSE = "arc_continuation"
ARC_CONTINUATION_WINDOW_MINUTES = 90


def history_materials(history=(), *, dialogue=(), last_reply=None, dedup_active=False,
                      sent_cutoff=None, reply_for_dedup=False, now=None, timezone_name=None):
    """Share the same attributed, chronological exchanges with compose and judge.

    Fresh own proactive messages within ``ARC_CONTINUATION_WINDOW_MINUTES`` (90m)
    are framed as ``arc_continuation`` thread context (allowing natural follow-up,
    mind-change, or shy add-on while forbidding verbatim repetition) rather than a
    pure negative ``dedup_candidate`` blacklist.
    """
    local_zone = None
    if isinstance(timezone_name, str) and timezone_name:
        try:
            local_zone = ZoneInfo(timezone_name)
        except Exception:
            local_zone = None
    arc_cutoff = (
        now.astimezone(timezone.utc) - timedelta(minutes=ARC_CONTINUATION_WINDOW_MINUTES)
        if now is not None and now.tzinfo is not None
        else None
    )
    dialogue_rounds = history_round_materials(dialogue)
    latest_dialogue_user_dt = None
    for d_item in dialogue_rounds:
        if _DIALOGUE_ROLES.get(d_item.get("owner")) == "user":
            d_dt = _history_datetime(d_item.get("received_at") or d_item.get("delivered_at"))
            if d_dt is not None and (latest_dialogue_user_dt is None or d_dt > latest_dialogue_user_dt):
                latest_dialogue_user_dt = d_dt
        for msg in d_item.get("messages") or ():
            if isinstance(msg, dict) and msg.get("role") == "user":
                m_dt = _history_datetime(msg.get("received_at") or msg.get("at") or d_item.get("received_at") or d_item.get("delivered_at"))
                if m_dt is not None and (latest_dialogue_user_dt is None or m_dt > latest_dialogue_user_dt):
                    latest_dialogue_user_dt = m_dt
    past = [(_history_started_at(item), PromptMaterial("conversation.private_history", "recent_private_dialogue",
                                                       json.dumps(_annotate_local_time(item, now=now, local_zone=local_zone),
                                                                  ensure_ascii=False)))
            for item in dialogue_rounds]
    for item in history_round_materials(history):
        delivered_raw = item.get("delivered_at")
        delivered_dt = _history_datetime(delivered_raw) if isinstance(delivered_raw, str) else None
        in_dedup_window = bool(
            dedup_active
            and item.get("owner") == GROUP
            and (sent_cutoff is None or (delivered_dt is not None and delivered_dt >= sent_cutoff))
        )
        in_arc_window = bool(
            item.get("owner") == GROUP
            and arc_cutoff is not None
            and delivered_dt is not None
            and delivered_dt >= arc_cutoff
            and (latest_dialogue_user_dt is None or delivered_dt >= latest_dialogue_user_dt)
        )
        annotated = _annotate_local_time(item, now=now, local_zone=local_zone)
        if in_dedup_window and in_arc_window:
            purpose = ARC_CONTINUATION_PURPOSE
            if isinstance(annotated, dict):
                annotated = {**annotated, "arc_role": "recent_self_thought"}
        elif in_dedup_window:
            purpose = "dedup_candidate"
        else:
            purpose = "confirmed_background_message"
        past.append((_history_started_at(item),
                     PromptMaterial("delivery.history", purpose, json.dumps(annotated, ensure_ascii=False))))
    if last_reply is not None:
        cleaned_reply = {key: value for key, value in last_reply.items() if key != "reference"}
        annotated_reply = _annotate_local_time(cleaned_reply, now=now, local_zone=local_zone)
        past.append((_history_started_at(last_reply), PromptMaterial("delivery.history",
            "last_confirmed_reply" if reply_for_dedup else "confirmed_reply_context",
            json.dumps(annotated_reply, ensure_ascii=False))))
    return tuple(material for _, material in sorted(past, key=lambda item: item[0]))


_DIALOGUE_ROLES = {
    "conversation.host_input": "user",
    INPUT_OWNER: "user",
    TOGETHER_INPUT_OWNER: "user",
    ASSISTANT_OWNER: "assistant",
    TOGETHER_ASSISTANT_OWNER: "assistant",
    REALITY_ASSISTANT_OWNER: "assistant",
}


def evidence_materials(records):
    """Expose the same source facts to compose and judge, without internal receipts."""
    materials = []
    for record in records:
        payload = record.payload
        role = _DIALOGUE_ROLES.get(record.reference.owner)
        if role:
            payload = json.dumps({"role": role, "text": payload}, ensure_ascii=False, separators=(",", ":"))
        elif record.reference.owner in (SOURCE_OWNER, GROWTH_SOURCE_OWNER, JOURNAL_SOURCE_OWNER, CALENDAR_SOURCE_OWNER,
                                      REMINISCENCE_SOURCE_OWNER, WEATHER_SOURCE_OWNER, WEATHER_CHANGE_SOURCE_OWNER,
                                      OFFICIAL_ALERT_SOURCE_OWNER, BALANCE_SOURCE_OWNER, NEWS_SOURCE_OWNER,
                                      REMINDER_SOURCE_OWNER):
            body = json.loads(payload)
            body.pop("_receipt", None)
            body.setdefault("evidence_tier", classify_evidence_tier(record.reference.owner, body))
            payload = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        materials.append(PromptMaterial(record.reference.owner, "contact_evidence", payload, record.reference))
    return tuple(materials)


TOPIC_CONTINUITY_INSTRUCTION = CONTACT_CONTINUITY


INSTRUCTION = CONTACT_GUIDANCE + CONTACT_FORMAT
_PROACTIVE_EXPRESSION_SECTION_RE = re.compile(
    r"(?:\n\n|\n|^)(【(?:回复表达|表达偏好)】[\s\S]*?)(?=\n\n【|\Z)"
)


_STALE_THOUGHT_ROLE_STATE_RE = re.compile(r"（角色当前自身状态参考：[^）]*）")


def sanitize_thought_for_live_state(thought_text, role_state):
    """Strip point-in-time role_state parentheticals from ``thought`` when live ``role_state`` is supplied."""
    if not isinstance(thought_text, str) or not thought_text:
        return thought_text
    if not role_state:
        return thought_text
    cleaned = _STALE_THOUGHT_ROLE_STATE_RE.sub("", thought_text).strip()
    return cleaned or thought_text


def split_proactive_role_instruction(role_instruction: str) -> tuple[str, str]:
    """Keep the stable persona + 【角色稳定档案】 prefix identical across proactive stages.

    Any trailing 【回复表达】 / 【表达偏好】 block attached to ``role_instruction`` is
    extracted into ``user_instruction`` (``round_guidance``) so ``proactive.compose``
    and ``proactive.judge`` share a byte-identical system prompt prefix.
    """
    if not isinstance(role_instruction, str) or not role_instruction:
        return role_instruction, ""
    if "【回复表达】" not in role_instruction and "【表达偏好】" not in role_instruction:
        return role_instruction, ""
    extracted = []

    def _collect(match):
        block = match.group(1).strip()
        if block:
            extracted.append(block)
        return ""

    cleaned = _PROACTIVE_EXPRESSION_SECTION_RE.sub(_collect, role_instruction).strip()
    if not extracted or not cleaned:
        return role_instruction, ""
    return cleaned, "\n\n".join(extracted)
SKIP_REASONS = frozenset({"insufficient_context", "no_natural_opening", "purpose_mismatch",
                          "repetitive", "respect_user_boundary", "other"})
PROACTIVE_IMAGE_SUBJECT_MODES = ("character", "scene_only")

RHYTHM_FACTS_INSTRUCTION = (
    "contact_intent.rhythm 为真实送达节奏参考，每日上限是边界非指标。"
)
RHYTHM_INSTRUCTION = (
    "rhythm参考，每日上限是保护边界不是指标；联系偏密时以轻巧短句为主，紧急信息按时机。"
)
GREETING_INSTRUCTION = CONTACT_GREETING
INSOMNIA_GREETING_INSTRUCTION = CONTACT_NIGHT_GREETING
PURPOSE_INSTRUCTIONS = {
    "affection": "顺着角色性格自然流露此刻浮现的好感、想念、轻唤或小别扭；结合最近互动拿捏分寸，不要求对方先说亲近的话，不把短间隔写成久别，也不虚构共同经历或索取回应。",
    "care": "顺着对方提过的小事或昨夜余温轻声关心或好奇问一句，也可分享自己的温柔念头，无需先假定对方难过；已收尾的事自然翻篇，不拿作息健康当默认说教。",
    "play": "趁近期对话、记忆或眼前生活里有好玩的话头，用角色口吻轻松打趣或拌嘴一句；不编自言自语的冷笑话或无聊小游戏，不假定对方刚刚或经常有某种饮食、作息习惯，无切口就 skip。",
    "repair": "只回应可核验的具体失误与对方明确表达的不适，简短坦诚承担，不辩解也不求原谅；对方要求停止联系或依据不足时 skip。",
    "chat": "从角色真实的兴趣、念头、当前活动或仍相关的对话自然开口：可轻唤或问一个具体、轻巧、尚未回答的问题，不编刚做过的事、共同经历或用户现状，重复 skip。",
    "greeting": "日期或时段本身就可成为问候由头，不必硬套早安/午安/晚安打卡词：可带着角色此刻真实的睡眠余温、手边日常或窗外体感随口搭一句，也可接回之前的话题，分清是谁的经历，不预设对方刚醒或刚吃饭。",
    "life": "把角色此刻生活里的一个小画面、小偏爱或小抱怨顺手分享给对方，重点是角色对这件事的真实态度与小脾气而非报备进度；日记和梦保留主观语境，不改写成对方经历。",
    "creation": "只谈回执覆盖的阅读、创作或练习片段，聊出角色自己的真实手感或小感悟，不把未记录部分说成已完成，也不替对方代答感受。",
    "news": "从标题与摘要里挑一个亮点用聊天口吻分享并带一句自己的真实态度；出处留到被追问时再给，不声称亲历或读完全文。",
    "followup": "顺着仍有效且未被新消息覆盖的话头或方才拌嘴余温自然接一句，给对方留出自由回应的空间；每个未完话头最多跟进一次，对方已回、话题已结束或显打扰时 skip。",
    "invitation": "先从角色此刻的空闲兴致、日程（invitation_schedule / daily_schedule）或先前聊过的提议里找一个想约对方的由头，只问一个轻巧具体的选择；说出想法时保持提议的语气，缺少依据时别说今天放假、对方有空或已答应，旧邀约未回或无由头时留白。",
    "reminder": "仅围绕证据确认仍有效的约定时间与事项简短提醒，不说成已发生，也不预设对方已读或必须赴约。",
    "environment": "辨明材料属于天气观测、天气变化、官方预警还是余额提醒，按各自边界自然表达，不推断对方所在地或扩大风险建议。",
    "meal": "饭点只是角色自己的生活节奏背景，不必每顿打卡。优先分享角色手边的食物细节、嘴馋小吐槽、图片/表情，或偶尔让对方猜一句；“我正在吃饭”也不是不能说，顺手带出具体滋味或心情就好，对方已答过同一餐就不重问。",
    "screen": "只提授权屏幕分析明确支持且与当前话头相关的一点观察，不暴露无关窗口隐私，也不揣测用户意图。",
}


def resolve_purpose_guidance(preferences_values, purpose):
    """Resolve per-purpose round_guidance mode, copy, and rhythm-nudge policy.

    - ``"default"``: inherits built-in v7.4.0 purpose & rhythm guidance unchanged.
    - ``"custom"``: injects custom guidance text and keeps factual rhythm bounds only.
    - ``"off"``: omits built-in questioning/example/cadence nudges while preserving
      factual rhythm bounds, contact origin, source checks, and JSON contract.
    """
    values = preferences_values if isinstance(preferences_values, Mapping) else {}
    mode = values.get(f"{purpose}.guidance_mode", "default")
    if mode not in ("default", "custom", "off"):
        mode = "default"
    if mode == "off":
        return "off", "", False
    if mode == "custom":
        custom = str(values.get(f"{purpose}.guidance_prompt") or "").strip()
        return "custom", custom, False
    return "default", PURPOSE_INSTRUCTIONS[purpose], True
ORIGIN_INSTRUCTIONS = {
    "outfit_event": "分享角色当天已经生成的穿搭图，正文自然说出一点搭配想法。行程素材只表示计划，画面是角色创作；不补写未发生的出行或体验。",
    "relationship_event": "这是主动表达方向，不代表用户说过特定关键词或当前有同等意愿。关系修复须有可核验分歧，否则改为自然表达或 skip。",
    "activity_event": "只分享回执明确确认的角色活动、阅读或作品片段与时间范围；计划、准备和设想不是完成回执，缺少结果不补过程或感受。",
    "growth_event": "只分享已确认记录的角色技能练习手感、阶段进展或已达成的长期目标；保持日常聊天的真实摸索感或小确幸，不编造考级、分数或未记录的成果。",
    "journal_event": "日记或梦只取适合分享的一点，保留主观书写语境；梦非现实、预兆或用户经历，不暴露整篇或补写缺失细节。",
    "calendar_event": "先区分是即将开始的约定提醒、约定时间已过的余温回访，还是角色自身日程已走完预定时间段；均沿用原时间与事项，不把时间开始或结束说成线下已见面或已拿到完成回执，描述有歧义时 skip。",
    "reminiscence_event": "这是角色对过往已确认关系理解或情绪片段的偶然回想；带着熟稔余温顺口提起或轻轻挂念，不把过去那次情绪当成对方此刻正在经历的现状，也不背诵记录原文。",
    "date_event": "日期本身不证明对方生日，也不证明日期属于对方、双方有约定或正在庆祝；关系和称谓未明确时不祝生日或赋予个人意义。",
    "meal_event": "饭点只表示角色自己的时间背景，不证明对方时区、是否吃过或正在用餐，也不是必须询问饮食的理由；优先说角色自己的具体日常或接回原话题，没有自然内容就 skip。",
    "weather_event": "天气是角色配置地点的当前观测，不是对方所在地天气、预报或预警；不推断对方出行或要求采取行动。",
    "weather_change_event": "只描述角色地点两次带时间戳观测支持的变化，不称灾害、预警或趋势，也不推断用户所在地或行动。",
    "balance_event": "这是面向管理员/使用者的服务余额低额提醒：默认以简洁、客观、如实的通知口吻说明当前站点/来源与余额状态，不要用「零花钱见底」或撒娇哭穷等方式偏离角色人设；仅当素材明确配置了自定义比喻（metaphor）时才按性格自然顺口带过。不催款、不编造停服期限，不适合打扰就 skip。",
    "news_event": "新闻按来源标题、摘要与发布时间分享，不表示亲历、读完全文或独立核实。正文只聊内容和感受，出处与链接留给追问。",
    "screen_event": "屏幕内容仅以本次授权分析明确支持的观察为准，只提一项相关细节；不暴露无关隐私或断言用户意图、身份和行为。",
    "reality_location_event": "手机陪伴终端上报的当前地点标签只代表经授权共享的地点线索，不是用户行为、心情、行程意图或安全状态的证明；只在自然适合关心时轻声提起，不追问行踪、不表现出监控感，没有自然话头就 skip。",
    "reminder_voice_event": "这是用户明确设定的私聊提醒（reminder_due）或未回复后的温和追催（reminder_followup）。围绕来源中的原提醒事项（reason）与到期时间（due_at），结合近期聊天语境用角色自然口吻开口，不照搬机械通知模板、不暴露内部字段。reminder_due 应主动发出提醒（优先 decision=send，不无故 skip）；reminder_followup 时参考已发送背景中此前发过的提醒与 followup_index / max_followups（是否为最后一次追催），温和自然地换一种说法轻轻提一句，不逐字重复上一句、不指责施压、不假设对方已读或故意不回；若近期对话里对方已明确回应或办妥，选择 skip。",
}
SOURCE_ORIGINS = {
    SOURCE_OWNER: "activity_event",
    GROWTH_SOURCE_OWNER: "growth_event",
    JOURNAL_SOURCE_OWNER: "journal_event",
    CALENDAR_SOURCE_OWNER: "calendar_event",
    REMINISCENCE_SOURCE_OWNER: "reminiscence_event",
    WEATHER_SOURCE_OWNER: "weather_event",
    WEATHER_CHANGE_SOURCE_OWNER: "weather_change_event",
    BALANCE_SOURCE_OWNER: "balance_event",
    NEWS_SOURCE_OWNER: "news_event",
    REMINDER_SOURCE_OWNER: "reminder_voice_event",
    "reality.location": "reality_location_event",
}
DEDUP_INSTRUCTION = (
    "dedup去重：别重复刚刚已经聊过或被回应过的同一件事，比较真正表达的事件、动作或请求，不要只看字面，"
    "即使更换比喻、句式、视角或细节修饰也属重述；有真实新进展或对方重提再续，也允许沿着近期 arc_continuation 自己刚发的微碎片自然推进新进展、转念想通或找个独立新切口轻巧补刀。"
)


def dedup_guidance(preferences, purpose, origin):
    """Use the same time window and configured guidance in compose and review."""
    if not preferences.dedup_applies(purpose, origin):
        return "", None
    weather = origin and any(key in origin for key in ("weather_event", "weather_change_event", "official_alert_event"))
    values = preferences.values
    window = values["dedup_weather_window_minutes" if weather else "dedup_sent_window_minutes"]
    cutoff = preferences.observed_at - timedelta(minutes=window) if window else None
    return (DEDUP_INSTRUCTION
            + f"({window}分/{values['dedup_last_message_window_minutes']}分)", cutoff)
REACTION_INSTRUCTION = (
    "配表情填reaction_intent，无省略；正文独立完整，不声称已发图。"
)

VOICE_INSTRUCTION = (
    "默认发文字即可；发声加voice_intent:true(voice_worthy)，中文直接朗读 text，不要另写 voice_text；外语 voice_text 只能表达正文里已有的意思，不要写 Markdown。"
)

VOICE_ALWAYS_INSTRUCTION = (
    "主动语音已启用且当前角色处于「总是语音」模式：本条消息请附带语音（在 send JSON 中输出 voice_intent:true）。"
    "中文直接朗读 text，不要另写 voice_text；外语配音请同时给出自然口语的 voice_text，且外语 voice_text 只能表达正文里已有的意思。自然口语，不要写 Markdown、链接或舞台说明。"
)

_NON_VOICE_PROACTIVE_PURPOSES = frozenset({"news", "environment", "screen"})
_FOREGROUND_VOICE_TAG_RE = re.compile(r"</?\s*(?:pc_tts|pc_voice|pc_instr)\b[^>]*>", re.IGNORECASE)
_PROACTIVE_VOICE_EXTRA_MAX_CHARS = 240


def _compact_proactive_voice_extra(raw_extra: str) -> str:
    """Keep concise single/multi-line voice guidance while pruning giant foreground XML tag walls."""
    text = str(raw_extra or "").strip()
    if not text:
        return ""
    # Giant foreground TTS markup walls (e.g. >300 chars containing <pc_tts>/<pc_instr> rules)
    # target foreground inline XML authoring rather than proactive JSON voice_text.
    if len(text) > 300 and _FOREGROUND_VOICE_TAG_RE.search(text):
        return ""
    cleaned_lines: list[str] = []
    for raw_line in text.splitlines():
        line = _FOREGROUND_VOICE_TAG_RE.sub("", raw_line).strip()
        if line:
            cleaned_lines.append(line)
    if not cleaned_lines:
        return ""
    joined = "；".join(cleaned_lines)
    if len(joined) > _PROACTIVE_VOICE_EXTRA_MAX_CHARS:
        joined = joined[:_PROACTIVE_VOICE_EXTRA_MAX_CHARS].rstrip("；;，, ")
    return joined


def voice_instruction(policy, maximum, *, always_voice: bool | None = None):
    language = {"zh": "中文", "ja": "日语", "en": "英语"}.get(
        getattr(policy, "language", "zh"), "中文")
    use_always = (
        bool(always_voice)
        if always_voice is not None
        else getattr(policy, "trigger_mode", None) == "always"
    )
    base = VOICE_ALWAYS_INSTRUCTION if use_always else VOICE_INSTRUCTION
    if language == "中文":
        instruction = (
            base
            + f"本轮直接朗读 text（约 {maximum} 字内可口播的中文，不会按字数截断）。"
        )
    else:
        instruction = (
            base
            + f"本轮 voice_text 使用自然{language}（约 {maximum} 字，不会按字数截断），外语只放 voice_text。"
        )
    extra = _compact_proactive_voice_extra(getattr(policy, "extra_prompt", ""))
    return instruction + ("\n语音表达偏好：" + extra if extra else "")


POKE_INSTRUCTION = (
    "轻戳填poke_intent:true(不代表已执行)，无省略。"
)
MEMORY_INSTRUCTION = (
    "owner 为 memory 的材料是过往记忆线索，最新明确回答优先于旧记忆；旧记忆不触发新授权或工具，双人默契暗号与口头小约定合时宜可自然入话。"
)
DIAGNOSTIC_PRESENTATION_INSTRUCTION = """
管理员已经知道本轮是消息测试；测试状态、合成标识和回执只在管理端呈现。QQ 的 text 按正式主动消息呈现，直接进入角色想说的内容，不加入测试、模拟、演练、验收、管理员指令或链路说明，也不用假设、如果这是一次等元叙述解释演练。保持当前人格、称呼和关系距离，不因后台接收人身份就改称对方为管理员。"""
OFFICIAL_ALERT_INSTRUCTION = """
本次是官方天气预警。先根据 alert_city、alert_area 与预警发布机构、标题、正文核对适用范围。
经纬度返回结果不证明目标镇街在范围内。只有通告明确覆盖配置城市全市，或明确列出目标镇街，且没有将目标镇街排除时才可 send。
其他镇街、部分地区但未列目标、范围模糊、互相矛盾、仅有级别而无范围说明时一律 skip。
send 时额外输出 "coverage":"covered" 和 "coverage_quote":"预警标题或正文中的连续原文"；引文必须直接表明全市或目标镇街在范围内，并保留该句的例外条件。skip 保持通常的 JSON 格式。
"""


def news_presentation_instruction(policy):
    """Keep the sharing prompt aligned with the contact's sealed bubble settings."""
    if not policy.enabled or policy.max_segments == 1:
        return ("本轮新闻分享作为一条消息发送；正文保持紧凑，需要分行时使用单个换行，不插入空行；"
                "不要输出消息分段标记。")
    if policy.llm_controlled:
        return ("本轮新闻分享可按自然停顿分成简短气泡：亮点与有内容的感想可以各发一条，"
                "不必等到长文才分段。每条正文不留首尾空行，消息边界前后也不要填充空白行。"
                "每个气泡边界在 text 内用 " + LLM_SEGMENT_MARKER +
                " 单独占一行，普通空格和换行不能代替它。即使正文偏好少标点，仍用该标记保留消息边界；"
                "不要把称呼、事实、数值或紧密相连的解释拆开，也不强制凑够固定段数。")
    boundary_instruction = ("只在亮点与感想的自然转折处用一个空行作为分段边界；"
        "程序会裁掉各条消息首尾的空行，不添加其他空白行。"
        if policy.rule_mode == "paragraphs" else
        "在自然停顿处保留正常标点和换行，不用空格代替标点，也不额外添加空白行。")
    return ("本轮新闻分享由程序按已配置规则分段。" + boundary_instruction +
            "不要输出模型分段标记，不改写数字、引文或来源来凑分段。")


def prompt_sections():
    """Publish the same templates used by generation, without conversation material."""
    from companion_v2.conversation.segmentation import DEFAULT_PROMPT, SegmentationPolicy
    from companion_v2.conversation.humanized_expression import DEFAULT_PROMPT as HUMANIZED_PROMPT
    from companion_v2.model_gateway.prompt_composer import FINAL_PROMPT_GUARD

    sections = [
        PromptSection("expression", "主动表达", EXPRESSION_INSTRUCTION, "每次主动联系", GROUP, "expression_prompt"),
        PromptSection("news_sharing", "新闻分享", NEWS_SHARING_INSTRUCTION,
                      "联系目的为外部资讯，或由新闻事件触发", GROUP, "news_sharing_prompt"),
        PromptSection("length", "主动篇幅", LENGTH_INSTRUCTION,
                      "非新闻联系，且强度档位或自定义字数生效", GROUP, "length_prompt", ("chars",)),
        PromptSection("news_length", "新闻篇幅", NEWS_LENGTH_INSTRUCTION,
                      "新闻联系，且强度档位或自定义字数生效", GROUP, "news_length_prompt", ("chars",)),
        PromptSection("style", "主动风格补充", "", "填写后追加到主动业务提示末尾", GROUP, "style_prompt"),
        PromptSection("business", "联系由头、事实与输出规则", INSTRUCTION, "每次主动联系"),
    ]
    sections.extend(PromptSection("purpose." + key, "联系目的 · " + PURPOSES[key], text,
                                 "本轮选中该联系目的") for key, text in PURPOSE_INSTRUCTIONS.items())
    sections.extend(PromptSection("origin." + key, "来源规则 · " + key.removesuffix("_event"), text,
                                 "本轮来源包含 " + key) for key, text in ORIGIN_INSTRUCTIONS.items())
    sections.extend(PromptSection(key, label, text, condition) for key, label, text, condition in (
        ("greeting", "日常问候", GREETING_INSTRUCTION, "问候目的或日常问候窗口"),
        ("insomnia", "夜间问候", INSOMNIA_GREETING_INSTRUCTION, "夜间低压力问候窗口"),
        ("reaction", "表情图片", REACTION_INSTRUCTION, "本轮可附表情图片"),
        ("voice", "主动语音", VOICE_INSTRUCTION, "本轮允许且支持主动语音"),
        ("poke", "主动戳一戳", POKE_INSTRUCTION, "本轮允许且支持戳一戳"),
        ("memory", "记忆材料", MEMORY_INSTRUCTION, "本轮有已封存的记忆材料"),
        ("diagnostic_presentation", "测试消息呈现", DIAGNOSTIC_PRESENTATION_INSTRUCTION, "管理员确认的消息测试"),
        ("learned_style", "表达学习", EXPRESSION_STYLE_INSTRUCTION, "本轮有人工采纳的表达规则"),
        ("official_alert", "官方天气预警", OFFICIAL_ALERT_INSTRUCTION, "官方预警来源"),
        ("history", "已发送背景", CONTEXT_INSTRUCTION, "每次主动联系"),
        ("dedup", "话题去重", DEDUP_INSTRUCTION, "当前用途启用去重；窗口、锚点及比例随后按配置追加"),
        ("segmentation", "模型分段默认模板", DEFAULT_PROMPT,
         "开启模型分段且分段提示留空；自定义分段在表达设置生效"),
        ("humanized", "日常表达默认模板", HUMANIZED_PROMPT,
         "开启日常表达且使用默认提示；开关与覆盖文本在表达设置生效"),
        ("output", "JSON 输出格式", "仅输出任务要求的 JSON 对象，不添加 Markdown 围栏。", "每次主动联系"),
        ("terminal", "请求末尾约束", FINAL_PROMPT_GUARD, "每次模型请求的最后一个 system 消息"),
    ))
    for key, label, policy in (
        ("news_single", "新闻排版 · 单条消息", SegmentationPolicy(enabled=False)),
        ("news_bubbles", "新闻排版 · 模型分段", SegmentationPolicy(llm_controlled=True)),
        ("news_rules", "新闻排版 · 规则分段默认值", SegmentationPolicy()),
    ):
        sections.append(PromptSection(key, label, news_presentation_instruction(policy),
                                      "本轮新闻按对应分段模式发送"))
    return tuple(sections)


def proactive_segmentation_instruction(segmentation) -> str:
    """Crisp proactive bubble-split rule without foreground tutorial/code/claims walls."""
    if segmentation is None or not getattr(segmentation, "enabled", False) or not getattr(segmentation, "llm_controlled", False):
        return ""
    return f"分泡用 {LLM_SEGMENT_MARKER} 占行。"


def proactive_presentation_instruction(presentation, *, role_expression_suffix: str = "") -> str:
    """Keep concise custom operator expression cues while dropping redundant foreground walls.

    Drops foreground-only passive-reply defaults (``humanized_expression.DEFAULT_PROMPT``
    about tutorials/code/group lurking) and duplicate ``reply_length_instruction`` /
    ``style_prompt`` blocks that already ride in proactive ``LENGTH_INSTRUCTION`` and
    ``role_expression_suffix``.
    """
    if presentation is None:
        return ""
    from companion_v2.conversation import humanized_expression

    blocks: list[str] = []
    seen_norm: set[str] = set()
    if isinstance(role_expression_suffix, str) and role_expression_suffix.strip():
        seen_norm.add(re.sub(r"\s+", "", role_expression_suffix))

    raw_style = str(getattr(presentation, "style_prompt", "") or "").strip()
    if raw_style:
        style_norm = re.sub(r"\s+", "", raw_style)
        if style_norm and style_norm not in seen_norm and not any(style_norm in s or s in style_norm for s in seen_norm):
            clipped_style = raw_style[:160].rstrip("；;，, ")
            blocks.append("表达风格补充：" + clipped_style)
            seen_norm.add(style_norm)

    humanized = getattr(presentation, "humanized", None)
    if humanized is not None and getattr(humanized, "enabled", False):
        custom_prompt = str(getattr(humanized, "prompt", "") or "").strip()
        if custom_prompt and custom_prompt != humanized_expression.DEFAULT_PROMPT.strip():
            clipped_humanized = custom_prompt[:160].rstrip("；;，, ")
            norm = re.sub(r"\s+", "", clipped_humanized)
            if norm and norm not in seen_norm:
                blocks.append("日常表达要求：" + clipped_humanized)
                seen_norm.add(norm)
    return "\n".join(blocks)


def _compact_role_expression_suffix(suffix: str, *, max_chars: int = 160) -> str:
    text = str(suffix or "").strip()
    if not text:
        return ""
    if len(text) <= max_chars:
        return text
    return text[:max_chars].rstrip("；;，,。\n ") + "…"


def _dedupe_guidance_parts(parts) -> str:
    """Join non-empty guidance parts while dropping duplicate lines."""
    seen: set[str] = set()
    result_lines: list[str] = []
    for part in parts:
        if not isinstance(part, str) or not part.strip():
            continue
        for raw_line in part.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            norm = re.sub(r"\s+", "", line)
            if norm in seen:
                continue
            seen.add(norm)
            result_lines.append(line)
    return "\n".join(result_lines)


def request_for(job, records, preferences, history=(), *, last_reply=None, reply_for_dedup=True,
                reactions_available=False, generated_images_available=False,
                voice_available=False, poke_available=False, memory=(), expression=(), dialogue=(),
                rhythm_snapshot=None, role_state=None, recent_life=None, invitation_schedule=None,
                daily_schedule=None, annual_calendars=(), cadence=None, prompt_overrides=None,
                role_timezone_policy=None, linked_activity=None):
    """One proactive prompt; memory is optional material, never a requirement.

    The proactive path had no memory entry point at all, so a stored fact (for
    example a diet the user stated) could not reach a proactive body and the role
    could contradict what it remembers. ``memory`` carries the contact's own
    read-only snapshot contributions when a memory service is wired; an unwired
    or unavailable one leaves this prompt byte-for-byte as before.
    """
    overrides = prompt_overrides or {}
    thought, context = job.intent.thought, job.context
    administrator_test = getattr(job, "administrator_test", False) is True
    if administrator_test:
        history, last_reply, memory, expression, dialogue = (), None, (), (), ()
    dedup_instruction, sent_cutoff = (("", None) if administrator_test else
        dedup_guidance(preferences, job.intent.purpose, job.automatic_origin))
    dedup_active = bool(dedup_instruction)
    # A model cannot turn 2026-10-18 into "星期日" reliably, and a wrong
    # weekday reads to the user as the clock being wrong. Publish the labels
    # instead of the arithmetic: the reply path already ships weekday/period.
    effective_thought = (
        thought.summary
        if administrator_test
        else sanitize_thought_for_live_state(thought.summary, role_state)
    )
    contact_intent = {
        "purpose": PURPOSES[job.intent.purpose], "thought": effective_thought,
        "preference_note": preferences.values["note"],
        "opportunity_opened_at": thought.opportunity.opened_at.isoformat(),
        "now": preferences.observed_at.isoformat(),
        **local_time_fields(preferences.observed_at, preferences.values["quiet_timezone"],
                            annual_calendars),
    }
    cross_timezone = (
        role_timezone_policy is not None
        and getattr(role_timezone_policy, "is_cross_timezone", False)
    )
    follow_user_mode = (
        role_timezone_policy is not None
        and not cross_timezone
        and getattr(role_timezone_policy, "effective_mode", None) == "follow_user"
    )
    if role_timezone_policy is not None:
        contact_intent["timezone_mode"] = role_timezone_policy.effective_mode
    if cross_timezone:
        role_local = local_time_fields(
            preferences.observed_at,
            role_timezone_policy.effective_role_timezone,
            annual_calendars,
        )
        contact_intent.update({
            "role_timezone": role_local["timezone"],
            "role_local_now": role_local["local_now"],
            "role_local_date": role_local["local_date"],
            "role_local_time": role_local["local_time"],
            "role_weekday": role_local["weekday"],
            "role_period": role_local["period"],
        })
    recent_timing = _recent_timing(
        dialogue, history, last_reply, preferences.observed_at,
        timezone_name=preferences.values["quiet_timezone"],
        interaction=None if administrator_test else job.interaction,
        linked_activity=None if administrator_test else linked_activity,
    )
    if recent_timing:
        contact_intent["recent_timing"] = recent_timing
    if rhythm_snapshot is not None and not administrator_test:
        contact_intent["rhythm"] = rhythm_snapshot
    if role_state is not None and not administrator_test:
        contact_intent["role_state"] = role_state
    if recent_life is not None and not administrator_test:
        contact_intent["recent_life"] = recent_life
    if invitation_schedule is not None and not administrator_test:
        contact_intent["invitation_schedule"] = invitation_schedule
    if daily_schedule is not None and not administrator_test:
        contact_intent["daily_schedule"] = daily_schedule
    if cadence is not None and not administrator_test:
        contact_intent["cadence"] = cadence
    materials = [PromptMaterial(GROUP, "contact_intent", json.dumps(contact_intent, ensure_ascii=False))]
    materials.extend(evidence_materials(records))
    if job.interaction is not None and not administrator_test:
        materials.append(PromptMaterial(GROUP, "communication_state", json.dumps(
            {key: value for key, value in job.interaction.items() if key != "latest_input"}, ensure_ascii=False)))
    # Recalled memory keeps the same owner and purpose the reply path publishes,
    # so a model reads one material vocabulary on both paths. Only a ready
    # contribution becomes material; every budget was already applied above.
    memory_materials = tuple(PromptMaterial(item.owner, item.purpose, item.payload)
                             for item in memory if item.state is ContributionState.READY)
    materials.extend(memory_materials)
    expression_materials = tuple(PromptMaterial(item.owner, item.purpose, item.payload)
                                for item in expression if item.state is ContributionState.READY)
    materials.extend(expression_materials)
    materials.extend(history_materials(
        history, dialogue=dialogue, last_reply=last_reply,
        dedup_active=dedup_active, sent_cutoff=sent_cutoff, reply_for_dedup=reply_for_dedup,
        now=preferences.observed_at, timezone_name=preferences.values["quiet_timezone"],
    ))
    trigger = BackgroundPromptTrigger(thought.opportunity.opportunity_id, context.actor.principal,
                                      context.scope, preferences.observed_at)
    official_alert = any(record.reference.owner == OFFICIAL_ALERT_SOURCE_OWNER for record in records)
    greeting_event = job.automatic_origin and job.automatic_origin.get("greeting_event")
    greeting_instruction = ""
    if job.intent.purpose == "greeting" or greeting_event:
        greeting_instruction = overrides.get("contact_greeting", GREETING_INSTRUCTION)
    if isinstance(greeting_event, dict) and greeting_event.get("kind") == "insomnia_night":
        greeting_instruction = "\n".join(filter(None, (
            greeting_instruction, overrides.get("contact_night_greeting", INSOMNIA_GREETING_INSTRUCTION))))
    _guidance_mode, purpose_instruction, full_rhythm_guidance = resolve_purpose_guidance(
        preferences.values, job.intent.purpose,
    )
    origin = job.automatic_origin or getattr(job, "diagnostic_origin", None) or {}
    relationship = origin.get("relationship_event") if isinstance(origin, dict) else None
    if isinstance(relationship, dict):
        relationship_purposes = relationship.get("purposes")
        if not isinstance(relationship_purposes, list):
            purpose = relationship.get("purpose")
            relationship_purposes = [purpose] if isinstance(purpose, str) else []
        if job.intent.purpose not in relationship_purposes:
            origin = {key: value for key, value in origin.items() if key != "relationship_event"}
    # Source-backed manual contacts need the same guidance as automatic events.
    source_origins = {SOURCE_ORIGINS.get(record.reference.owner) for record in records}
    origin_instructions = tuple(ORIGIN_INSTRUCTIONS[key] for key in ORIGIN_INSTRUCTIONS
                                if key in origin or key in source_origins)
    news_instruction = (effective_template(preferences.values, "news_sharing_prompt")
                        if job.intent.purpose == "news" or "news_event" in origin
                        or "news_event" in source_origins else "")
    style = str(preferences.values.get("style_prompt") or "").strip()
    length = rhythm.body_chars(preferences)
    base_length_instruction = effective_template(preferences.values, "length_prompt")
    news_length_instruction = effective_template(preferences.values, "news_length_prompt") if news_instruction else ""
    diagnostic_origin = getattr(job, "diagnostic_origin", None) or {}
    synthetic_event = (diagnostic_origin.get("_diagnostic") or {}).get("route_id") == "synthetic_event"
    if administrator_test and synthetic_event:
        diagnostic_instruction = ("\n这是管理员已确认且知情的合成情境演练。contact_intent.thought 给出这一次的情境前提，"
            "不是用户刚发来的消息；按角色身处该情境时会主动发出的消息来写。场景明确给出的活动、旧话题或约定"
            "只在这一次已知演练中作为表达前提，不代表真实用户输入、日历、活动或采集来源，不新增情节、来源、授权或承诺，"
            "也不声称程序取得了真实资讯、天气或屏幕。不要因未读真实聊天、记忆或外部来源而跳过，"
            "除非角色边界或安全要求确实不适合发送。")
    elif administrator_test and getattr(job, "diagnostic_source_backed", False):
        diagnostic_instruction = ("\n这是管理员确认的真实投递链路测试，但本轮素材仍来自所选目的的真实生产器。"
            "只使用本次提供的已核验来源，保持该来源的事实边界和目的表达约束；不要因为这是测试就改写成想念、空泛问候或无来源的关系话术。"
            "没有自然且值得发送的内容时仍可选择 skip，不能为了通过测试补造事实。")
    else:
        diagnostic_instruction = ("\n这是管理员确认的真实投递链路测试，不是在判定生产场景是否适合主动联系。"
            "测试不读取聊天历史、记忆或真实事件；不要把缺少这些材料判为重复、缺少开场或上下文不足。"
            "只围绕所选目的，由角色自己带来想法、话题或具体邀请，可以自然提问；不依赖共同经历、不补造事实、不催促回复。"
            "目的只限定表达氛围，不要求引用真实事件。除程序负责的授权和安全检查外，请选择 send。"
            if administrator_test else "")
    if administrator_test:
        diagnostic_instruction += DIAGNOSTIC_PRESENTATION_INSTRUCTION
    rhythm_instruction = (
        (RHYTHM_INSTRUCTION if full_rhythm_guidance else RHYTHM_FACTS_INSTRUCTION)
        if rhythm_snapshot is not None and not administrator_test else ""
    )
    if getattr(job, "diagnostic_image_intent", None):
        diagnostic_instruction += (
            "\n管理员已确认这是一次主动图片发送验收。请写一段简短、自然、完整且适合 QQ 的主动正文，"
            "不必等待真实事件或近期话题，也不要声称刚发生了某件事；除角色边界或安全要求不适合外，选择 send。"
            "不要提测试或图片链路；程序会按管理员指定的沟通意图从当前授权图库检索原图并附在正文之后。"
            "图片仍须符合角色和当前语气，检索不到合适素材时系统会如实报告失败，不会改成纯文本通过。")
    if getattr(job, "diagnostic_generated_image", False):
        diagnostic_instruction += (
            "\n管理员已确认本次创作新图。请写一段简短的创作分享，正文独立成立，不声称已生成或发送。"
            "绘图主题由程序提供，围绕日常静物提起随手画画的想法；除角色边界不合适外选择 send。")
    # Cache boundary: proactive.plan / proactive.compose / proactive.judge ALL
    # share the exact byte-identical persona + 【角色稳定档案】 +
    # ``PROACTIVE_SHARED_SYSTEM_INSTRUCTION`` system prefix so KV prompt cache
    # hits stay high across every stage. Stage rules and extracted expression
    # preferences ride first inside ``user_instruction`` (round_guidance),
    # ordered before volatile dynamic dialogue & trigger materials on the wire.
    stable_role_instruction, role_expression_suffix = split_proactive_role_instruction(job.role_instruction)
    compact_role_suffix = _compact_role_expression_suffix(role_expression_suffix)
    afterglow_active = not administrator_test and is_unanswered_afterglow(origin)
    afterglow_stage = 0 if administrator_test else afterglow_stage_of(origin)
    afterglow_instruction = (
        AFTERGLOW_STAGE1_INSTRUCTION if afterglow_stage == 1 else
        AFTERGLOW_STAGE2_INSTRUCTION if afterglow_stage == 2 else
        UNANSWERED_AFTERGLOW_INSTRUCTION if afterglow_active else ""
    )
    compose_guidance = "\n".join(filter(None, (
        overrides.get("contact_compose", CONTACT_GUIDANCE).strip(),
        CONTACT_EVIDENCE,
        CONTACT_FORMAT.strip(),
        overrides.get("contact_continuity", TOPIC_CONTINUITY_INSTRUCTION),
        effective_template(preferences.values, "expression_prompt"),
        base_length_instruction.format(chars=length) if length and base_length_instruction else "",
        ("主动表达风格补充：" + style[:160].rstrip()) if style else "",
    )))
    effective_voice_available = (
        voice_available
        and not official_alert
        and (administrator_test or job.intent.purpose not in _NON_VOICE_PROACTIVE_PURPOSES)
    )
    variable_parts = [
        compact_role_suffix,
        compose_guidance,
        purpose_instruction,
        afterglow_instruction,
        "\n".join(origin_instructions) if origin_instructions else "",
        dedup_instruction,
        news_instruction,
        (news_length_instruction.format(chars=length)
         if length and news_length_instruction and news_length_instruction != base_length_instruction else ""),
        greeting_instruction,
        rhythm_instruction,
        OFFICIAL_ALERT_INSTRUCTION if official_alert else "",
        REACTION_INSTRUCTION if reactions_available else "",
        overrides.get("contact_image", GENERATED_IMAGE_INSTRUCTION) if generated_images_available else "",
        voice_instruction(
            getattr(job, "voice_policy", None),
            preferences.values["voice_action_max_chars"],
            always_voice=bool(getattr(job, "voice_reply_always", False)),
        ) if effective_voice_available else "",
        POKE_INSTRUCTION if poke_available else "",
        MEMORY_INSTRUCTION if memory_materials else "",
        EXPRESSION_STYLE_INSTRUCTION if expression_materials else "",
        DIALOGUE_INSTRUCTION if dialogue else "",
        TIMING_ANCHOR_INSTRUCTION if recent_timing else "",
        CADENCE_INSTRUCTION if cadence is not None and not administrator_test else "",
        CROSS_TIMEZONE_INSTRUCTION if cross_timezone else (
            FOLLOW_USER_TIMEZONE_INSTRUCTION if follow_user_mode else ""
        ),
        CONTACT_SELF_CHECK_INSTRUCTION if preferences.values.get("enable_llm_proactive_persona_judge") else "",
        diagnostic_instruction.strip(),
    ]
    variable_instruction = _dedupe_guidance_parts(variable_parts)
    return PromptRequest(trigger, stable_role_instruction, SealedForegroundContext(tuple(materials), (), ()),
                          PROACTIVE_SHARED_SYSTEM_INSTRUCTION,
                          context.role_binding, output_format="proactive_contact",
                          response_format="json_object",
                          response_schema_json=json.dumps(contact_schema(official_alert=official_alert)),
                          user_instruction=variable_instruction)


CONTACT_SELF_CHECK_INSTRUCTION = (
    '可选self_check:{in_character:bool,intrusive_risk:"low|mid|high",send_decision:"send|defer",reason}；仅作保守早停，不跳过独立终审。'
)

CROSS_TIMEZONE_INSTRUCTION = (
    "异地时区：local_time/period 为对方当地时间，role_local_time/role_period 为角色当地时间；"
    "角色自身困意、起床与活动严格以角色当地时间与近聊为准，深夜不写成刚醒，不把用户早起当角色刚醒。"
)


FOLLOW_USER_TIMEZONE_INSTRUCTION = (
    '同频陪伴（follow_user）：昼夜作息按 contact_intent.local_now/period；异地天气仅借气温降水，夜间不写异地日照。'
)


TIMING_ANCHOR_INSTRUCTION = (
    "时间区分真实私聊（minutes_since_latest_dialogue）与上次主动（minutes_since_latest_proactive），勿把刚发主动当刚聊完；"
    "私聊比 role_state 更新时以最新对话为准，近聊自述优先于 daily_schedule，切场留自然过渡。"
)


def _parse_timing_entries(raw):
    parsed = []
    for role, value in raw:
        try:
            at = value if isinstance(value, datetime) else datetime.fromisoformat(value)
            if at.tzinfo is not None and at.utcoffset() is not None:
                parsed.append((role, at))
        except (TypeError, ValueError):
            continue
    return parsed


def _recent_timing(dialogue, history, last_reply, now, *, timezone_name=None,
                   interaction=None, linked_activity=None):
    if now.tzinfo is None or now.utcoffset() is None:
        return None
    dialogue_raw = []
    for item in dialogue:
        role = item.get("role")
        field = "delivered_at" if role == "assistant" else "received_at" if role == "user" else None
        if field is not None:
            dialogue_raw.append((role, item.get(field)))
    if last_reply is not None:
        dialogue_raw.append(("assistant", last_reply.get("delivered_at")))
    if isinstance(interaction, Mapping) and interaction.get("last_input_at"):
        dialogue_raw.append(("user", interaction.get("last_input_at")))
    if isinstance(linked_activity, Mapping):
        if linked_activity.get("latest_input_at"):
            dialogue_raw.append(("user", linked_activity.get("latest_input_at")))
        if linked_activity.get("latest_reply_at"):
            dialogue_raw.append(("assistant", linked_activity.get("latest_reply_at")))
    proactive_raw = [("assistant", item.get("delivered_at")) for item in history]

    dialogue_parsed = _parse_timing_entries(dialogue_raw)
    proactive_parsed = _parse_timing_entries(proactive_raw)
    all_parsed = dialogue_parsed + proactive_parsed
    if not all_parsed:
        return None

    def latest(entries, role=None):
        candidates = [item for item in entries if role is None or item[0] == role]
        return max(candidates, key=lambda item: item[1].astimezone(timezone.utc)) if candidates else None

    def age_minutes(item):
        elapsed = now.astimezone(timezone.utc) - item[1].astimezone(timezone.utc)
        return max(0, int(elapsed.total_seconds() // 60))

    most_recent = latest(all_parsed)
    latest_assistant = latest(all_parsed, "assistant")
    latest_dialogue = latest(dialogue_parsed)
    latest_user = latest(dialogue_parsed, "user")
    latest_proactive = latest(proactive_parsed)
    gap_anchor = latest_dialogue or most_recent
    gap_minutes = age_minutes(gap_anchor) if gap_anchor is not None else 0
    crossed_local_day = False
    crossed_overnight = False
    timing = {
        "latest_message_role": most_recent[0],
        "latest_message_at": most_recent[1].isoformat(),
        "minutes_since_latest_message": age_minutes(most_recent),
        "latest_assistant_message_at": latest_assistant[1].isoformat() if latest_assistant else None,
        "minutes_since_latest_assistant_message": age_minutes(latest_assistant) if latest_assistant else None,
        "latest_dialogue_role": latest_dialogue[0] if latest_dialogue else None,
        "latest_dialogue_at": latest_dialogue[1].isoformat() if latest_dialogue else None,
        "minutes_since_latest_dialogue": age_minutes(latest_dialogue) if latest_dialogue else None,
        "latest_user_message_at": latest_user[1].isoformat() if latest_user else None,
        "minutes_since_latest_user_message": age_minutes(latest_user) if latest_user else None,
        "latest_proactive_at": latest_proactive[1].isoformat() if latest_proactive else None,
        "minutes_since_latest_proactive": age_minutes(latest_proactive) if latest_proactive else None,
    }
    if isinstance(timezone_name, str) and timezone_name:
        try:
            local_zone = ZoneInfo(timezone_name)
        except Exception:
            local_zone = None
        if local_zone is not None:
            now_local = now.astimezone(local_zone)
            anchor_local = gap_anchor[1].astimezone(local_zone) if gap_anchor is not None else now_local
            crossed_local_day = now_local.date() > anchor_local.date()
            crossed_overnight = bool(
                (crossed_local_day and gap_minutes >= 240)
                or (
                    not crossed_local_day
                    and anchor_local.time() < time(5, 30)
                    and now_local.hour >= 6
                    and gap_minutes >= 240
                )
            )
            timing.update({
                "latest_message_local_at": most_recent[1].astimezone(local_zone).isoformat(),
                "latest_assistant_message_local_at": (
                    latest_assistant[1].astimezone(local_zone).isoformat() if latest_assistant else None
                ),
                "latest_dialogue_local_at": (
                    latest_dialogue[1].astimezone(local_zone).isoformat() if latest_dialogue else None
                ),
                "latest_user_message_local_at": (
                    latest_user[1].astimezone(local_zone).isoformat() if latest_user else None
                ),
                "latest_proactive_local_at": (
                    latest_proactive[1].astimezone(local_zone).isoformat() if latest_proactive else None
                ),
            })
    if gap_minutes > 720:
        dialogue_gap_band = "long"
    elif crossed_overnight:
        dialogue_gap_band = "overnight"
    elif gap_minutes < 30:
        dialogue_gap_band = "fresh"
    elif gap_minutes < 120:
        dialogue_gap_band = "short"
    elif gap_minutes < 360:
        dialogue_gap_band = "medium"
    else:
        dialogue_gap_band = "long"
    timing["crossed_local_day"] = crossed_local_day
    timing["crossed_overnight"] = crossed_overnight
    timing["dialogue_gap_band"] = dialogue_gap_band
    return timing


def extract_proactive_media_hints(data):
    """Extract optional structured media-worthiness hints from proactive contact JSON."""
    if not isinstance(data, dict):
        return {
            "visual_worthy": None,
            "visual_scene_worthy": None,
            "image_subject_mode": None,
            "voice_worthy": None,
        }
    raw_visual = data.get("visual_worthy") if type(data.get("visual_worthy")) is bool else None
    raw_scene_visual = data.get("visual_scene_worthy") if type(data.get("visual_scene_worthy")) is bool else None
    visual = raw_visual if raw_visual is not None else raw_scene_visual
    mode = data.get("image_subject_mode")
    subject_mode = mode if type(mode) is str and mode in PROACTIVE_IMAGE_SUBJECT_MODES else None
    voice = data.get("voice_worthy") if type(data.get("voice_worthy")) is bool else None
    return {
        "visual_worthy": visual,
        "visual_scene_worthy": visual,
        "image_subject_mode": subject_mode,
        "voice_worthy": voice,
    }


def is_proactive_visual_scene_worthy(body, image_prompt=None, *, visual_worthy=None, visual_scene_worthy=None):
    """Decide whether a proactive message merits an accompanying generated image.

    Strictly structured without keyword wordlists: authoritative
    ``visual_worthy`` / ``visual_scene_worthy`` booleans win; otherwise a
    non-empty explicit ``image_prompt`` qualifies.
    """
    if type(visual_worthy) is bool:
        return visual_worthy
    if type(visual_scene_worthy) is bool:
        return visual_scene_worthy
    if isinstance(image_prompt, str) and image_prompt.strip():
        return True
    return False


def parse_contact_json_object(text, *, required_keys=("decision", "text")):
    """Decode a proactive JSON object with SAP fallback when strict json.loads fails.

    Re-raises the original ``json.JSONDecodeError`` (a ``ValueError`` subclass) when
    no recoverable JSON object exists so callers that degrade unreadable prose keep
    exact error semantics.
    """
    if not isinstance(text, str):
        raise ValueError("contact output must use its explicit decision and bounded text contract")
    try:
        return json.loads(text)
    except json.JSONDecodeError as strict_error:
        schema_hint = (
            {"type": "object", "required": list(required_keys)}
            if required_keys
            else {"type": "object"}
        )
        sap = parse_json_dict_tolerant(text, schema_hint=schema_hint)
        if not sap.ok or type(sap.value) is not dict:
            raise strict_error
        return sap.value


def normalize_contact_decision_data(raw_data, *, required_keys=("decision", "text")):
    """Drop optional keys explicitly emitted as None while keeping required keys intact."""
    if not isinstance(raw_data, dict):
        return raw_data
    required = set(required_keys)
    return {
        key: value
        for key, value in raw_data.items()
        if key in required or value is not None
    }


SELF_CHECK_RISKS = frozenset({"low", "mid", "high"})
SELF_CHECK_DECISIONS = frozenset({"send", "defer"})


def extract_proactive_self_check(data):
    """Extract and validate optional hitchhiking ``self_check`` object from compose JSON."""
    if not isinstance(data, Mapping):
        return None
    raw = data.get("self_check")
    if not isinstance(raw, Mapping):
        return None
    in_char = raw.get("in_character")
    risk = raw.get("intrusive_risk")
    decision = raw.get("send_decision")
    reason = raw.get("reason", "")
    if type(risk) is str:
        risk = risk.strip().lower()
    if type(decision) is str:
        decision = decision.strip().lower()
    if reason is None:
        reason = ""
    if (type(in_char) is not bool
            or type(risk) is not str or risk not in SELF_CHECK_RISKS
            or type(decision) is not str or decision not in SELF_CHECK_DECISIONS
            or type(reason) is not str):
        return None
    return {
        "in_character": in_char,
        "intrusive_risk": risk,
        "send_decision": decision,
        "reason": reason.strip()[:240],
    }


_PROACTIVE_BOOL_FIELDS = (
    "voice_intent", "poke_intent", "visual_worthy", "visual_scene_worthy", "voice_worthy",
)
_PROACTIVE_OPTIONAL_TEXT_FIELDS = (
    "reaction_intent", "image_prompt", "voice_text", "image_subject_mode", "skip_reason",
    "coverage", "coverage_quote",
)


_SELF_CHECK_SCHEMA = {
    "type": "object",
    "properties": {
        "in_character": {"type": "boolean"},
        "intrusive_risk": {"type": "string", "enum": sorted(SELF_CHECK_RISKS)},
        "send_decision": {"type": "string", "enum": sorted(SELF_CHECK_DECISIONS)},
        "reason": {"type": "string", "maxLength": 240},
    },
    "required": ["in_character", "intrusive_risk", "send_decision", "reason"],
    "additionalProperties": False,
}


def contact_schema(*, plan=False, staged_write=False, official_alert=False):
    properties = {
        "decision": {"type": "string", "enum": ["send", "skip"]},
        "decision_confidence": {"type": "number", "minimum": 0, "maximum": 1},
        "skip_reason": {"type": "string", "enum": sorted(SKIP_REASONS)},
    }
    required = [] if staged_write else ["decision", "decision_confidence"]
    if plan:
        properties["angle"] = {"type": "string"}
        for key in ("facts", "avoid"):
            properties[key] = {"type": "array", "items": {"type": "string"}, "maxItems": 6}
    else:
        required.append("text")
        allowed = set(_allowed_contact_fields(official_alert=official_alert or None, staged_write=staged_write))
        if staged_write and not official_alert:
            allowed.difference_update({"coverage", "coverage_quote"})
        properties["self_check"] = _SELF_CHECK_SCHEMA
        properties["image_subject_mode"] = {"type": "string", "enum": list(PROACTIVE_IMAGE_SUBJECT_MODES)}
        properties.update({key: {"type": "boolean"} for key in _PROACTIVE_BOOL_FIELDS})
        properties = {key: properties.get(key, {"type": "string"}) for key in sorted(allowed)}
    return {"type": "object", "properties": properties, "required": required, "additionalProperties": False}


def _allowed_contact_fields(*, official_alert=None, staged_write=False):
    if staged_write:
        return {
            "text", "reaction_intent", "image_prompt", "voice_intent", "voice_text", "poke_intent",
            "visual_worthy", "visual_scene_worthy", "image_subject_mode", "voice_worthy",
            "coverage", "coverage_quote", "self_check",
        }
    allowed = {
        "decision", "text", "reaction_intent", "image_prompt", "voice_intent", "voice_text", "poke_intent",
        "visual_worthy", "visual_scene_worthy", "image_subject_mode", "voice_worthy", "self_check",
        "decision_confidence", "skip_reason",
    }
    if official_alert is not None:
        allowed.update({"coverage", "coverage_quote"})
    return allowed


def _coerce_bool_flag(raw):
    if type(raw) is bool:
        return raw
    if type(raw) is str:
        cleaned = raw.strip().lower()
        if cleaned in ("true", "1", "yes"):
            return True
        if cleaned in ("false", "0", "no"):
            return False
    return None


def _coerce_confidence(raw):
    if raw is None or type(raw) is bool:
        return None
    numeric = None
    if type(raw) in (int, float):
        numeric = float(raw)
    elif type(raw) is str:
        cleaned = raw.strip()
        if cleaned:
            try:
                numeric = float(cleaned)
            except ValueError:
                numeric = None
    if numeric is None or not math.isfinite(numeric):
        return None
    if numeric > 1.0 and numeric <= 100.0:
        numeric = numeric / 100.0
    return max(0.0, min(1.0, numeric))


def coerce_contact_decision_data(raw_data, *, official_alert=None, staged_write=False):
    """Leniently normalize minor LLM wire drift in proactive contact JSON.

    Strips unknown auxiliary keys, drops empty optional placeholders emitted by
    strict-schema relays (e.g. ``skip_reason: ""``, ``voice_text: ""``), coerces
    boolean/confidence formatting, drops malformed optional ``self_check`` /
    media hints, and preserves explicit ``send`` vs ``skip`` intent cleanly.
    """
    if not isinstance(raw_data, dict):
        return raw_data
    allowed = _allowed_contact_fields(official_alert=official_alert, staged_write=staged_write)
    unknown = sorted(set(raw_data) - allowed)
    if unknown:
        logger.debug("ignoring unknown proactive contact keys: %s", unknown)
    filtered = {key: value for key, value in raw_data.items() if key in allowed}
    required = {"text"} if staged_write else {"decision", "text"}
    data = normalize_contact_decision_data(filtered, required_keys=required)

    if not staged_write:
        raw_decision = data.get("decision")
        if type(raw_decision) is str:
            data["decision"] = raw_decision.strip().lower()
        if "decision_confidence" in data:
            coerced_conf = _coerce_confidence(data["decision_confidence"])
            if coerced_conf is None:
                logger.debug("dropping malformed proactive decision_confidence=%r", data["decision_confidence"])
                data.pop("decision_confidence", None)
            else:
                data["decision_confidence"] = coerced_conf

    if "self_check" in data:
        extracted_check = extract_proactive_self_check(data)
        if extracted_check is None:
            logger.debug("dropping malformed optional proactive self_check")
            data.pop("self_check", None)
        else:
            data["self_check"] = extracted_check

    for flag_name in _PROACTIVE_BOOL_FIELDS:
        if flag_name not in data:
            continue
        coerced_flag = _coerce_bool_flag(data[flag_name])
        if coerced_flag is None:
            logger.debug("dropping malformed proactive boolean flag %s=%r", flag_name, data[flag_name])
            data.pop(flag_name, None)
        else:
            data[flag_name] = coerced_flag

    for text_field in _PROACTIVE_OPTIONAL_TEXT_FIELDS:
        if text_field not in data:
            continue
        val = data[text_field]
        if type(val) is not str or not val.strip():
            data.pop(text_field, None)
        else:
            cleaned = val.strip()
            limit = 1024 if text_field == "coverage_quote" else 2000
            data[text_field] = cleaned[:limit]

    effective_decision = "send" if staged_write else data.get("decision")
    if effective_decision == "skip":
        if isinstance(data.get("text"), str) and data["text"]:
            if data["text"].strip():
                logger.debug("clearing model commentary text on explicit proactive skip")
            data["text"] = ""
        elif "text" not in data or data.get("text") is None:
            data["text"] = ""
        if "skip_reason" in data:
            reason_val = str(data["skip_reason"]).strip().lower()
            data["skip_reason"] = reason_val if reason_val in SKIP_REASONS else "other"
        for field_name in (*_PROACTIVE_BOOL_FIELDS, "reaction_intent", "voice_text",
                           "image_prompt", "image_subject_mode"):
            data.pop(field_name, None)
    elif effective_decision == "send":
        data.pop("skip_reason", None)
        if isinstance(data.get("text"), str) and len(data["text"]) > 65536:
            data["text"] = data["text"][:65536]
        if "image_subject_mode" in data:
            mode_val = data["image_subject_mode"].strip().lower()
            if mode_val in PROACTIVE_IMAGE_SUBJECT_MODES:
                data["image_subject_mode"] = mode_val
            else:
                logger.debug("dropping unknown proactive image_subject_mode=%r", data["image_subject_mode"])
                data.pop("image_subject_mode", None)
        if "voice_text" in data and data.get("voice_intent") is not True and data.get("voice_worthy") is not True:
            logger.debug("dropping orphan voice_text because voice_intent/voice_worthy are not true")
            data.pop("voice_text", None)

    return data


def contact_output(text, *, official_alert=None, require_confidence=False, tolerate_minor=False):
    try:
        raw_data = parse_contact_json_object(text, required_keys=("decision", "text"))
    except ValueError as error:
        raise ValueError("contact output must use its explicit decision and bounded text contract") from error
    if not isinstance(raw_data, dict):
        raise ValueError("contact output must use its explicit decision and bounded text contract")
    allowed = _allowed_contact_fields(official_alert=official_alert, staged_write=False)
    required = {"decision", "text"}
    if tolerate_minor:
        data = coerce_contact_decision_data(raw_data, official_alert=official_alert, staged_write=False)
    else:
        filtered_raw = raw_data
        # Tolerate optional bounded ``avoid`` list on explicit ``skip`` so prompts
        # shared between two-stage planning and single-stage contact never trip schema validation.
        if (
            raw_data.get("decision") == "skip"
            and "avoid" in raw_data
            and (
                raw_data["avoid"] is None
                or (
                    type(raw_data["avoid"]) is list
                    and len(raw_data["avoid"]) <= 6
                    and all(type(item) is str and len(item) <= 300 for item in raw_data["avoid"])
                )
            )
        ):
            filtered_raw = {k: v for k, v in raw_data.items() if k != "avoid"}
        if set(filtered_raw) - allowed:
            raise ValueError("contact output must use its explicit decision and bounded text contract")
        # Normalize optional fields explicitly emitted as null/None by strict-schema or
        # degraded providers while keeping required keys strictly validated.
        data = normalize_contact_decision_data(filtered_raw, required_keys=required)
    confidence = data.get("decision_confidence")
    if (not required.issubset(data)
            or data["decision"] not in ("send", "skip") or not isinstance(data["text"], str)
            or (require_confidence and type(confidence) not in (int, float))
            or (confidence is not None and (type(confidence) not in (int, float) or not 0 <= confidence <= 1))
            or len(data["text"]) > 65536
            or ("skip_reason" in data and (data["decision"] != "skip"
                or type(data["skip_reason"]) is not str or data["skip_reason"] not in SKIP_REASONS))
            or ("self_check" in data and extract_proactive_self_check(data) is None)
            or any(type(data[name]) is not bool
                   for name in ("voice_intent", "poke_intent", "visual_worthy", "visual_scene_worthy", "voice_worthy")
                   if name in data)):
        raise ValueError("contact output must use its explicit decision and bounded text contract")
    if data["decision"] == "skip":
        for name in ("reaction_intent", "voice_text", "image_prompt", "image_subject_mode"):
            if name in data and (type(data[name]) is not str or len(data[name]) > 2000):
                raise ValueError("contact output must use its explicit decision and bounded text contract")
        if (data["text"]
                or any(data.get(name) is True
                       for name in ("voice_intent", "poke_intent", "visual_worthy", "visual_scene_worthy", "voice_worthy"))
                or any(bool(data.get(name, "").strip())
                       for name in ("reaction_intent", "voice_text", "image_prompt", "image_subject_mode"))):
            raise ValueError("skipped contact must not contain a delivery body")
        return None, None
    if (("image_subject_mode" in data and (
            type(data["image_subject_mode"]) is not str
            or data["image_subject_mode"] not in PROACTIVE_IMAGE_SUBJECT_MODES))
            or ("voice_text" in data and (data.get("voice_intent") is not True and data.get("voice_worthy") is not True
                or type(data["voice_text"]) is not str or not data["voice_text"].strip()
                or len(data["voice_text"]) > 2000))
            or ("reaction_intent" in data and
                (not isinstance(data["reaction_intent"], str) or len(data["reaction_intent"]) > 2000))):
        raise ValueError("contact output must use its explicit decision and bounded text contract")
    if not data["text"].strip():
        raise ValueError("contact body cannot be empty")
    if official_alert is not None:
        quote = data.get("coverage_quote")
        alert = official_alert.get("alert", {})
        area = official_alert.get("alert_area")
        if (data.get("coverage") != "covered" or type(quote) is not str
                or not 1 <= len(quote) <= 1024 or type(area) is not str or not area
                or not _coverage_supported(alert, area, quote)):
            return None, None
    return data["text"], (data.get("reaction_intent") or "").strip() or None


# 排除说法两个方向都要认得：「除目标镇街外」和「目标镇街之外」是同一句话，
# 只认其中一侧就会把明确排除了目标镇街的原文当成覆盖证据。这里保持显式动词表
# 而不改成正向声明白名单：真实的官方标题常常只有「大风蓝色预警」这类没有覆盖
# 动词的句子，正向白名单会误伤它们；维持「出现排除即拒绝」的关闭式判定，只会
# 更保守，不会多发送。
#
# 但「就近」必须真的是目标镇街自己在被否定，不能顺带扫到隔壁那一句去：
# 目标在后时，否定词到目标之间不能跨句（「本次预警不包含台风影响，目标镇街需
# 防范大风」否定的是台风，目标只是下一句的主语）；目标在前时，两者中间不能夹
# 「其他/周边/其余」这类指别处的区域词（「目标镇街发布大风预警，周边地区不受
# 影响」否定的是周边）。否则目标镇街明明在预警里，却被当成未覆盖而漏发。
_EXCLUSION_BEFORE = r"(?:除|不含|不包括|不包含|未覆盖|未涵盖|不覆盖|不涉及|不在|排除)"
_EXCLUSION_AFTER = (
    r"(?:除外|以外|之外|不在|不包含|不包括|不含|不涉及|不属于|不适用"
    r"|未覆盖|未涵盖|未列入|未被.{0,8}覆盖|不受影响|未受影响|(?<![未不没])被排除|排除在外|剔除)")
_EXCLUSION_EN = (
    r"\b(?:outside|except(?:ing)?|excluding|excludes?"
    r"|unaffected|excluded|not\s+(?:covered|included|applicable|affected))")
# 指向别处的区域词：出现就说明被否定的是它们，目标镇街不跟着一起被排除。
# 「局部/部分」不算——它们说的是目标镇街自己的一部分，仍属于排除目标。
_OTHER_AREA = r"(?:其他|其它|其余|周边|附近|邻近|临近|相邻|外围|别处|别的)"
_OTHER_AREA_EN = r"\b(?:other|others|elsewhere|surrounding|nearby|neighbou?ring)\b"
_CLAUSE_BREAK = r"[，。；！？\n]"
_CLAUSE_BREAK_EN = r"[.,;!?\n]"


def _excludes_target(original, target):
    """排除说法只认落在目标地点自己身上的那一种。"""
    return bool(
        re.search(rf"{target}(?:(?!{_OTHER_AREA}).){{0,12}}{_EXCLUSION_AFTER}", original)
        or re.search(rf"{_EXCLUSION_BEFORE}(?:(?!{_CLAUSE_BREAK}).){{0,16}}{target}", original)
        or re.search(rf"{target}(?:(?!{_OTHER_AREA_EN}).){{0,12}}{_EXCLUSION_EN}",
                     original, re.IGNORECASE)
        or re.search(rf"{_EXCLUSION_EN}(?:(?!{_CLAUSE_BREAK_EN}).){{0,24}}{target}",
                     original, re.IGNORECASE))


def _coverage_supported(alert, area, quote):
    target = re.escape(area)
    sources = tuple(alert.get(field, "") for field in ("headline", "description", "instruction"))
    if any(type(source) is not str for source in sources):
        return False
    original = "\n".join(sources)
    if _excludes_target(original, target):
        return False
    for field in ("headline", "description", "instruction"):
        source = alert.get(field, "")
        if quote not in source:
            continue
        start = source.find(quote)
        left = max(source.rfind(separator, 0, start) for separator in "。！？\n") + 1
        ends = [source.find(separator, start + len(quote)) for separator in "。！？\n"]
        end = min((position for position in ends if position >= 0), default=len(source))
        sentence = source[left:end]
        if area in quote:
            return True
        if "全市" in quote and not re.search(r"全市.{0,12}(?:部分|局部|个别)", sentence):
            return True
    return False
