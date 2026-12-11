"""Persona review of a sealed draft, with one optional wording correction."""

import asyncio
from dataclasses import dataclass
from datetime import timedelta
import json
import logging
import math

from companion_v2.conversation.foreground import (BackgroundPromptTrigger, ContributionState,
                                                  PromptMaterial, PromptRequest, SealedForegroundContext)
from companion_v2.conversation.private_history import INSTRUCTION as DIALOGUE_INSTRUCTION
from companion_v2.decision.prompt import (
    PROACTIVE_JUDGE_PRESCREEN_CHOICES,
    proactive_judge_prescreen_question,
    render_proactive_judge_prescreen_state,
)
from companion_v2.delivery.history import CONTEXT_INSTRUCTION
from companion_v2.execution.models import digest, encode, stamp
from companion_v2.execution.sap_json_repair import parse_json_dict_tolerant
from companion_v2.system_prompts.background_rules import (
    PROACTIVE_JUDGE_FORMAT,
    PROACTIVE_JUDGE_GUIDANCE,
)

from .configuration import GROUP, PURPOSES, judge_exempt_purposes
from .prompts import (MEMORY_INSTRUCTION, PROACTIVE_SHARED_SYSTEM_INSTRUCTION, TIMING_ANCHOR_INSTRUCTION,
                      TOPIC_CONTINUITY_INSTRUCTION, _recent_timing, evidence_materials, history_materials,
                      sanitize_thought_for_live_state, split_proactive_role_instruction)


KIND = "proactive.judge"
# The host owns the selectable output formats and reusing the contact format keeps
# the judgement on the same JSON-only contract; the judge prompt is distinguished by
# its own material purpose and by the judge task that issues it.
OUTPUT_FORMAT = "proactive_contact"
DRAFT_PURPOSE = "proactive_draft"
DECISIONS = ("send", "drop", "rewrite")
PRESCREEN_CHOICES = ("send", "drop", "needs_rewrite")
DEFAULT_PRESCREEN_MIN_CONFIDENCE = 0.78
DEFAULT_PRESCREEN_DROP_MIN_CONFIDENCE = 0.90
PRESCREEN_TIMEOUT_SECONDS = 1.5
REVIEW_CATEGORIES = frozenset({"timing", "wording", "boundary", "facts", "duplicate", "dangling", "cringe_self_talk"})
_logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PrescreenVerdict:
    """Fast ~30ms Laya pre-screen result before invoking full generative proactive.judge LLM."""

    resolved: bool
    triage: str
    score: int
    reason: str
    confidence: float | None = None
    engine: str = ""


async def prescreen_proactive_draft(
    entry: dict,
    *,
    laya_service=None,
    min_confidence: float = DEFAULT_PRESCREEN_MIN_CONFIDENCE,
    threshold: int = 70,
    timeout_seconds: float = PRESCREEN_TIMEOUT_SECONDS,
) -> PrescreenVerdict:
    """Triage a proactive draft into send / drop / needs_rewrite via Laya before calling LLM.

    - High-confidence ``send`` (score >= threshold and confidence >= min_confidence)
      resolves immediately without spending generative ``proactive.judge`` tokens.
    - High-confidence ``drop`` (confidence >= min_confidence) short-circuits safely.
    - ``needs_rewrite``, low-confidence results, or any Laya unavailability/error
      silently escalate (``resolved=False``) to the full generative ``proactive.judge`` LLM.
    """
    classify_fn = getattr(laya_service, "classify_questions", None)
    if not callable(classify_fn):
        return PrescreenVerdict(False, "unavailable", 0, "laya_unavailable")
    try:
        state = render_proactive_judge_prescreen_state(entry)
        questions = proactive_judge_prescreen_question()
        result = await asyncio.wait_for(
            classify_fn(
                state,
                questions,
                logical_source="proactive_judge_prescreen",
                timeout_seconds=timeout_seconds,
            ),
            timeout=max(0.2, float(timeout_seconds) + 0.2),
        )
    except asyncio.CancelledError:
        raise
    except Exception as error:
        _logger.debug("[CompanionV2] 主动人格自检 Laya 预筛降级 error_type=%s", type(error).__name__)
        return PrescreenVerdict(False, "unavailable", 0, f"prescreen_error:{type(error).__name__}")

    if not isinstance(result, dict) or result.get("status") != "ok":
        return PrescreenVerdict(False, "unavailable", 0, str((result or {}).get("reason") or "prescreen_skipped"))
    answer = (result.get("answers") or {}).get("proactive_judge_triage")
    if not isinstance(answer, dict):
        return PrescreenVerdict(False, "unavailable", 0, "prescreen_answer_missing")
    triage = str(answer.get("choice") or "").strip()
    if triage not in PROACTIVE_JUDGE_PRESCREEN_CHOICES:
        return PrescreenVerdict(False, "unavailable", 0, "prescreen_choice_invalid")
    raw_conf = answer.get("answer_confidence")
    confidence = (
        float(raw_conf)
        if type(raw_conf) in (int, float) and not isinstance(raw_conf, bool) and math.isfinite(raw_conf)
        else None
    )
    engine = f"laya:{result.get('mode') or 'laya'}"
    if triage == "needs_rewrite":
        return PrescreenVerdict(False, "needs_rewrite", 0, "需要完整复核模型润色与判定", confidence=confidence, engine=engine)
    if confidence is None or confidence < float(min_confidence):
        return PrescreenVerdict(False, triage, round((confidence or 0.0) * 100), "预筛置信度不足，交由完整复核模型", confidence=confidence, engine=engine)
    if triage == "send":
        score = max(0, min(100, round(confidence * 100)))
        if score < int(threshold):
            return PrescreenVerdict(False, "send", score, "预筛得分低于发送阈值，交由完整复核模型", confidence=confidence, engine=engine)
        return PrescreenVerdict(True, "send", score, "Laya 快速预筛通过：草稿自然合时宜", confidence=confidence, engine=engine)
    # Unilateral drop requires higher confidence so spoken edges, playful retorts,
    # or brief name-call openers are reviewed by the full persona judge instead of
    # being prematurely killed by a fast classifier.
    drop_floor = max(float(min_confidence), DEFAULT_PRESCREEN_DROP_MIN_CONFIDENCE)
    if confidence < drop_floor:
        return PrescreenVerdict(
            False,
            "drop",
            max(0, min(100, round((1.0 - confidence) * 100))),
            "预筛拦截置信度未达硬拦截线，交由完整复核模型确认",
            confidence=confidence,
            engine=engine,
        )
    drop_score = max(0, min(100, round((1.0 - confidence) * 100)))
    return PrescreenVerdict(True, "drop", drop_score, "Laya 快速预筛拦截：草稿不合时宜或重复打扰", confidence=confidence, engine=engine)
INSTRUCTION = PROACTIVE_JUDGE_GUIDANCE + "\n" + PROACTIVE_JUDGE_FORMAT + "\n"
EXPRESSION_REVIEW_INSTRUCTION = (
    "若本轮提供 expression_style_rule，一并核对草稿是否生硬照搬、照抄用户或泄露内部规则。"
    "只要表达自然贴合角色性格（含口语停顿、傲娇毛边或俏皮反问），直接输出 send，绝不把鲜活个性改写成平庸礼貌客服腔；"
    "仅在确有机械套话或语病时输出 rewrite（category=wording）。protected_statements 中每项原文必须逐字保留。"
)
CROSS_TIMEZONE_JUDGE_INSTRUCTION = (
    "当前处于异地时区模式：local_time / period / timezone 是用户当地时间，"
    "role_local_time / role_period / role_timezone 是角色自身当地时间。"
    "请严格核对作息与时间一致性：若角色当地时间是深夜/凌晨或刚发过准备去睡的消息，"
    "而草稿声称角色「刚醒」「刚起床」「准备吃早饭」，或与刚发出的主动消息/私聊直接自相矛盾，"
    "必须输出 drop（category=facts 或 timing）。"
)
MERGED_REPLY_TURN_INSTRUCTION = (
    "最近一条普通回复材料已按发送顺序合并同一触发轮的全部已发分段（见 segments 与 text）；"
    "若主动草稿与其中任意一段重复或衔接突兀，给出 drop 或 rewrite。"
)


def merge_trigger_turn_reply(last_reply, *, extra_segments=()):
    """Normalize or merge multiple confirmed segments belonging to one trigger reply turn."""
    if last_reply is None and not extra_segments:
        return None
    base = dict(last_reply) if isinstance(last_reply, dict) else {}
    collected = []
    seen = set()

    def _add_segment(text, delivered_at):
        if not isinstance(text, str) or not text.strip():
            return
        stamp_text = delivered_at if isinstance(delivered_at, str) else ""
        key = (stamp_text, text)
        if key in seen:
            return
        seen.add(key)
        collected.append({"text": text, "delivered_at": stamp_text})

    raw_segments = base.get("segments")
    if isinstance(raw_segments, (list, tuple)) and raw_segments:
        for seg in raw_segments:
            if isinstance(seg, dict):
                _add_segment(seg.get("text"), seg.get("delivered_at") or base.get("delivered_at"))
            elif isinstance(seg, str):
                _add_segment(seg, base.get("delivered_at"))
    elif isinstance(base.get("text"), str) and base["text"].strip():
        _add_segment(base["text"], base.get("delivered_at"))

    for seg in extra_segments or ():
        if isinstance(seg, dict):
            _add_segment(seg.get("text"), seg.get("delivered_at") or base.get("delivered_at"))
        elif isinstance(seg, str):
            _add_segment(seg, base.get("delivered_at"))

    if len(collected) <= 1:
        return last_reply

    collected.sort(key=lambda item: item["delivered_at"])
    merged = dict(base)
    merged["text"] = "\n".join(item["text"] for item in collected)
    merged["segments"] = collected
    merged["segment_count"] = len(collected)
    latest_ts = max((item["delivered_at"] for item in collected if item["delivered_at"]), default="")
    if latest_ts:
        merged["delivered_at"] = latest_ts
    return merged


@dataclass(frozen=True)
class JudgeVerdict:
    """One bounded judgement; ``model_call_id`` is empty for a cached answer.

    ``pending`` marks the state between the sealed draft and the model's answer:
    the contact exists, its body is final, and nothing may leave until the
    judgement resolves.
    """

    decision: str
    score: int
    reason: str
    signature: str
    allowed: bool
    cached: bool = False
    profile: str = KIND
    model_call_id: str = ""
    failure: str = ""
    pending: bool = False
    task_id: str = ""
    category: str | None = None

    def document(self):
        return {"state": "pending" if self.pending else "resolved", "signature": self.signature,
                "decision": self.decision or None, "score": self.score, "reason": self.reason,
                "allowed": self.allowed, "cached": self.cached, "profile": self.profile,
                "model_call_id": self.model_call_id or None, "failure": self.failure or None,
                "task_id": self.task_id or None, "category": self.category}


JUDGE_DIALOGUE_TURN_LIMIT = 6
JUDGE_DIALOGUE_MAX_CHARS = 1800
JUDGE_HISTORY_ITEM_LIMIT = 3


def _slim_judge_dialogue(dialogue):
    """Bound judge dialogue input to the most recent turns so judge stays lean without losing context."""
    if not isinstance(dialogue, (list, tuple)) or not dialogue:
        return ()
    tail = list(dialogue)[-JUDGE_DIALOGUE_TURN_LIMIT:]
    kept = []
    remaining = JUDGE_DIALOGUE_MAX_CHARS
    for item in reversed(tail):
        if isinstance(item, dict):
            text = str(item.get("text") or "")
            if remaining <= 0:
                break
            if len(text) > remaining:
                item = {**item, "text": text[:remaining].rstrip() + "…"}
            remaining -= len(str(item.get("text") or ""))
            kept.append(item)
        else:
            kept.append(item)
    return tuple(reversed(kept))


def judge_request(job, *, prompt_overrides=None, shared_system_prefix=None, multi_turn_history=()):
    """Review the finished body against the verified conversation."""
    overrides = prompt_overrides or {}
    local_fields = job.get("local") or {}
    draft = {
        "purpose": PURPOSES[job["purpose"]], "purpose_id": job["purpose"],
        "draft_body": job["body"], "contact_now": job["at"],
        # Judging "may this leave now" needs the same local vocabulary compose
        # used. A bare UTC stamp is not that: the judge has to turn a wrong part
        # of the day into a wrong verdict about a correct body.
        **local_fields,
        "draft_decision_confidence": job["confidence"],
        "preference_note": job["note"]}
    recent_timing = job.get("recent_timing")
    if recent_timing is None and job.get("observed_at") is not None:
        timezone_name = local_fields.get("timezone") if isinstance(local_fields, dict) else None
        recent_timing = _recent_timing(
            job.get("dialogue", ()),
            job.get("history", ()),
            job.get("last_reply"),
            job["observed_at"],
            timezone_name=timezone_name,
        )
    if recent_timing:
        draft["recent_timing"] = recent_timing
    role_local = job.get("role_local")
    if isinstance(role_local, dict) and role_local.get("timezone"):
        draft.update({
            "timezone_mode": job.get("timezone_mode", "role_city"),
            "role_timezone": role_local["timezone"],
            "role_local_now": role_local["local_now"],
            "role_local_date": role_local["local_date"],
            "role_local_time": role_local["local_time"],
            "role_weekday": role_local["weekday"],
            "role_period": role_local["period"],
        })
    live_role_state = job.get("role_state")
    if live_role_state:
        draft["role_state"] = live_role_state
    if job.get("recent_life") is not None:
        draft["recent_life"] = job["recent_life"]
    if job.get("daily_schedule") is not None:
        draft["daily_schedule"] = job["daily_schedule"]
    if job.get("invitation_schedule") is not None:
        draft["invitation_schedule"] = job["invitation_schedule"]
    clean_thought = sanitize_thought_for_live_state(job.get("thought"), live_role_state)
    if clean_thought:
        draft["thought"] = clean_thought
    if job.get("awaiting_user_reply") is not None:
        draft["awaiting_user_reply"] = bool(job["awaiting_user_reply"])
    if job.get("unanswered_afterglow"):
        draft["unanswered_afterglow"] = True
    if job.get("unanswered_streak") is not None:
        draft["unanswered_streak"] = int(job["unanswered_streak"])
    expression_rules = tuple(str(item) for item in (job.get("expression_rules") or ())
                             if isinstance(item, str) and item)
    protected_statements = tuple(item for item in (job.get("protected_statements") or ())
                                 if isinstance(item, str) and item)
    if protected_statements:
        draft["protected_statements"] = list(protected_statements)
    dedup_instruction = job.get("dedup_instruction", "")
    materials = [PromptMaterial(GROUP, DRAFT_PURPOSE, json.dumps(draft, ensure_ascii=False))]
    materials.extend(evidence_materials(job.get("records", ())))
    memory_materials = tuple(
        item if isinstance(item, PromptMaterial) else PromptMaterial(item.owner, item.purpose, item.payload)
        for item in (job.get("memory") or ())
        if isinstance(item, PromptMaterial) or getattr(item, "state", None) is ContributionState.READY
    )
    materials.extend(memory_materials)
    raw_history = job.get("history", ())
    slim_history = tuple(raw_history)[-JUDGE_HISTORY_ITEM_LIMIT:] if isinstance(raw_history, (list, tuple)) else raw_history
    slim_dialogue = _slim_judge_dialogue(job.get("dialogue", ()))
    timezone_name = local_fields.get("timezone") if isinstance(local_fields, dict) else None
    history_anchor = job.get("history_anchor_at") or job.get("observed_at")
    merged_last_reply = merge_trigger_turn_reply(
        job.get("last_reply"),
        extra_segments=job.get("last_reply_segments") or (),
    )
    has_merged_reply_segments = (
        isinstance(merged_last_reply, dict)
        and int(merged_last_reply.get("segment_count") or 0) > 1
    )
    materials.extend(history_materials(slim_history, dialogue=slim_dialogue,
                                       last_reply=merged_last_reply, dedup_active=bool(dedup_instruction),
                                       sent_cutoff=job.get("dedup_cutoff"), reply_for_dedup=bool(dedup_instruction),
                                       now=history_anchor, timezone_name=timezone_name))
    if expression_rules:
        materials.extend(PromptMaterial("role.expression", "expression_style_rule", payload)
                         for payload in expression_rules)
    trigger = BackgroundPromptTrigger(job["cause_id"], job["context"].actor.principal,
                                      job["context"].scope, job["observed_at"])
    stable_role_instruction, role_expression_suffix = split_proactive_role_instruction(job["role_instruction"])
    judge_guidance = overrides.get("proactive_judge", PROACTIVE_JUDGE_GUIDANCE).strip()
    continuity = overrides.get("contact_continuity", TOPIC_CONTINUITY_INSTRUCTION).strip()
    # Keep system prompt (`instruction`) byte-identical to `proactive.plan` and
    # `proactive.compose` so `proactive.judge` reuses 100% of the cached persona
    # + stable-profile prefix; all judge-specific and per-turn conditional rules
    # ride in `user_instruction` (`round_guidance`).
    round_guidance = "\n".join(filter(None, (
        role_expression_suffix,
        judge_guidance,
        PROACTIVE_JUDGE_FORMAT,
        continuity,
        DIALOGUE_INSTRUCTION if slim_dialogue else "",
        CONTEXT_INSTRUCTION,
        MEMORY_INSTRUCTION if memory_materials else "",
        TIMING_ANCHOR_INSTRUCTION if recent_timing else "",
        CROSS_TIMEZONE_JUDGE_INSTRUCTION if isinstance(role_local, dict) and role_local.get("timezone") else "",
        MERGED_REPLY_TURN_INSTRUCTION if has_merged_reply_segments else "",
        EXPRESSION_REVIEW_INSTRUCTION if expression_rules else "",
        (dedup_instruction + "确认草稿只是重述时，给出 drop。") if dedup_instruction else "",
    )))
    request = PromptRequest(trigger, stable_role_instruction,
                            SealedForegroundContext(tuple(materials), (), ()),
                            PROACTIVE_SHARED_SYSTEM_INSTRUCTION,
                            job["context"].role_binding, output_format=OUTPUT_FORMAT,
                            user_instruction=round_guidance)
    if shared_system_prefix:
        from .cache_sharing import apply_cache_sharing
        request = apply_cache_sharing(
            request,
            shared_system_prefix=shared_system_prefix,
            multi_turn_history=multi_turn_history,
        )
    return request


def judge_output(text):
    """A strictly bounded judgement; anything else is an unusable answer."""
    if not isinstance(text, str):
        raise ValueError("judgement must use its explicit decision, score and reason contract")
    try:
        raw_data = json.loads(text)
    except ValueError as strict_error:
        sap = parse_json_dict_tolerant(
            text,
            schema_hint={"type": "object", "required": ["decision", "score", "reason"]},
        )
        if not sap.ok or type(sap.value) is not dict:
            raise ValueError("judgement must use its explicit decision, score and reason contract") from strict_error
        raw_data = sap.value
    required = {"decision", "score", "reason"}
    if not isinstance(raw_data, dict) or not required <= set(raw_data) <= required | {"category", "text"}:
        raise ValueError("judgement must use its explicit decision, score and reason contract")
    data = {
        key: value
        for key, value in raw_data.items()
        if key in required or value is not None
    }
    if (data["decision"] not in DECISIONS or type(data["score"]) is not int
            or not 0 <= data["score"] <= 100
            or type(data["reason"]) is not str or not 1 <= len(data["reason"].strip()) <= 200):
        raise ValueError("judgement must use its explicit decision, score and reason contract")
    decision = data["decision"]
    category, revision = data.get("category"), data.get("text")
    if category is not None and (type(category) is not str or category not in REVIEW_CATEGORIES):
        raise ValueError("unknown persona review category")
    if decision == "rewrite":
        if category != "wording" or type(revision) is not str or not 1 <= len(revision.strip()) <= 2000:
            raise ValueError("a wording revision requires one bounded body")
        revision = revision.strip()
    elif "text" in data:
        if revision is None or (type(revision) is str and not revision.strip()):
            revision = None
        else:
            raise ValueError("only wording revisions may supply body text")
    return decision, data["score"], data["reason"].strip(), category, revision


def signature_for(purpose, body, *, review_context):
    return "judge-" + digest([purpose, body, review_context])


def exempt_purposes(preferences):
    return judge_exempt_purposes(preferences.values["proactive_persona_judge_exempt_purposes"])


_WITHHELD_SKIP_REASON_MAP = {
    "proactive_disabled": "proactive_disabled",
    "superseded_by_user_input": "superseded_by_user_input",
    "contact_conversation_changed": "superseded_by_user_input",
    "permission_changed": "judge_interrupted",
    "supervisor_fenced": "judge_interrupted",
    "supervisor_generation_conflict": "judge_interrupted",
    "task_cancelled": "judge_interrupted",
    "judge_expired": "judge_expired",
    "deadline_before_start": "judge_expired",
    "judge_unknown": "judge_unavailable",
    "judge_timeout": "judge_unavailable",
    "attempt_budget_exhausted": "judge_unavailable",
    "provider_wait_timed_out": "judge_unavailable",
}


class PersonaJudge:
    """Cache and daily allowance for the judged contacts, read from existing records."""

    def __init__(self, runtime):
        self.runtime = runtime

    def cached(self, context, signature, at, *, ttl_minutes, threshold):
        if ttl_minutes <= 0:
            return None
        row = self.runtime.read_one("""SELECT record_json FROM proactive_contacts
            WHERE origin_key = ? AND created_at >= ?
            AND json_extract(record_json, '$.judge.signature') = ?
            ORDER BY created_at DESC, contact_id DESC LIMIT 1""",
            (context.key, stamp(at - timedelta(minutes=ttl_minutes)), signature))
        if row is None:
            return None
        try:
            record = json.loads(row["record_json"])
            previous = record["judge"] if isinstance(record, dict) else None
        except (KeyError, TypeError, ValueError):
            return None
        if (not isinstance(previous, dict) or previous.get("failure")
                or previous.get("decision") not in ("send", "drop") or type(previous.get("score")) is not int):
            return None
        return JudgeVerdict(previous["decision"], previous["score"], previous.get("reason", ""), signature,
                            previous["decision"] == "send" and previous["score"] >= threshold
                            and previous.get("category") != "duplicate", cached=True,
                            category=previous.get("category"))

    @staticmethod
    def denied(signature, failure, *, reason):
        return JudgeVerdict("drop", 0, reason, signature, False, failure=failure)

    @staticmethod
    def pending(signature, task_id):
        return JudgeVerdict("", 0, "已封存草稿，等待主动人格判定", signature, False,
                            pending=True, task_id=task_id)

    def withheld(self, origin_key, contact_id, failure, *, reason, skip_reason=None):
        """Mark one unresolved draft as withheld without faking a ``persona_review`` score-0 drop.

        Used when a judgement task could not complete (user input superseded the
        draft, permission revision bumped, task expired, or model/source failed).
        """
        with self.runtime.transaction() as connection:
            row = connection.execute("""SELECT origin_key, record_json FROM proactive_contacts
                WHERE contact_id = ?""", (contact_id,)).fetchone()
            if row is None or row["origin_key"] != origin_key:
                return False
            try:
                data = json.loads(row["record_json"])
            except (TypeError, ValueError):
                return False
            if not isinstance(data, dict) or data.get("decision") != "judge_pending":
                return False
            failure_code = str(failure or "judge_unknown").strip() or "judge_unknown"
            resolved_skip_reason = (
                skip_reason
                or data.get("skip_reason")
                or _WITHHELD_SKIP_REASON_MAP.get(failure_code, failure_code)
            )
            data["decision"] = "skip"
            data["skip_reason"] = resolved_skip_reason
            existing_judge = data.get("judge") if isinstance(data.get("judge"), dict) else {}
            data["judge"] = {
                **existing_judge,
                "state": "resolved",
                "decision": "withheld",
                "score": None,
                "allowed": False,
                "reason": reason,
                "failure": failure_code,
                "cached": False,
            }
            connection.execute("UPDATE proactive_contacts SET record_json = ? WHERE contact_id = ?",
                               (encode(data), contact_id))
        return True
