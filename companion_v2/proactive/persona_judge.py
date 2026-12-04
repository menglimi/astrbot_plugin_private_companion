"""Persona review of a sealed draft, with one optional wording correction."""

from dataclasses import dataclass
from datetime import timedelta
import json

from companion_v2.conversation.foreground import (BackgroundPromptTrigger, ContributionState,
                                                  PromptMaterial, PromptRequest, SealedForegroundContext)
from companion_v2.conversation.private_history import INSTRUCTION as DIALOGUE_INSTRUCTION
from companion_v2.delivery.history import CONTEXT_INSTRUCTION
from companion_v2.execution.models import digest, encode, stamp
from companion_v2.system_prompts.background_rules import (
    PROACTIVE_JUDGE_FORMAT,
    PROACTIVE_JUDGE_GUIDANCE,
)

from .configuration import GROUP, PURPOSES, judge_exempt_purposes
from .prompts import (MEMORY_INSTRUCTION, TIMING_ANCHOR_INSTRUCTION, TOPIC_CONTINUITY_INSTRUCTION,
                      _recent_timing, evidence_materials, history_materials)


KIND = "proactive.judge"
# The host owns the selectable output formats and reusing the contact format keeps
# the judgement on the same JSON-only contract; the judge prompt is distinguished by
# its own material purpose and by the judge task that issues it.
OUTPUT_FORMAT = "proactive_contact"
DRAFT_PURPOSE = "proactive_draft"
DECISIONS = ("send", "drop", "rewrite")
REVIEW_CATEGORIES = frozenset({"timing", "wording", "boundary", "facts", "duplicate", "dangling"})
INSTRUCTION = PROACTIVE_JUDGE_GUIDANCE + "\n" + PROACTIVE_JUDGE_FORMAT + "\n"
EXPRESSION_REVIEW_INSTRUCTION = (
    "若本轮同时提供 expression_style_rule，一并完成表达润色复核：检查草稿是否生硬套用、"
    "照抄用户、标点或表情堆叠或泄露内部学习、审核与规则。若话题、时机、事实和边界都合适且表达已自然，"
    "直接输出 send，无需额外改写；只在确有表达生硬或上述问题时输出 rewrite（category=wording）"
    "给出小幅润色后的完整正文。若提供 protected_statements，其中每项原文必须逐字保留，"
    "不改事实、时间、数字、名称、引用、承诺边界和不确定性，不扩写新内容。"
)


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


def judge_request(job, *, prompt_overrides=None):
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
    if job.get("role_state"):
        draft["role_state"] = job["role_state"]
    if job.get("invitation_schedule") is not None:
        draft["invitation_schedule"] = job["invitation_schedule"]
    if job.get("thought"):
        draft["thought"] = job["thought"]
    if job.get("awaiting_user_reply") is not None:
        draft["awaiting_user_reply"] = bool(job["awaiting_user_reply"])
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
    materials.extend(history_materials(slim_history, dialogue=slim_dialogue,
                                       last_reply=job.get("last_reply"), dedup_active=bool(dedup_instruction),
                                       sent_cutoff=job.get("dedup_cutoff"), reply_for_dedup=bool(dedup_instruction)))
    if expression_rules:
        materials.extend(PromptMaterial("role.expression", "expression_style_rule", payload)
                         for payload in expression_rules)
    trigger = BackgroundPromptTrigger(job["cause_id"], job["context"].actor.principal,
                                      job["context"].scope, job["observed_at"])
    judge_guidance = overrides.get("proactive_judge", PROACTIVE_JUDGE_GUIDANCE).strip()
    continuity = overrides.get("contact_continuity", TOPIC_CONTINUITY_INSTRUCTION).strip()
    instruction = "\n".join(filter(None, (
        judge_guidance,
        PROACTIVE_JUDGE_FORMAT,
        continuity,
        DIALOGUE_INSTRUCTION,
        CONTEXT_INSTRUCTION,
        MEMORY_INSTRUCTION if memory_materials else "",
        TIMING_ANCHOR_INSTRUCTION if recent_timing else "",
        EXPRESSION_REVIEW_INSTRUCTION if expression_rules else "",
        (dedup_instruction + "确认草稿只是重述时，给出 drop。") if dedup_instruction else "",
    )))
    return PromptRequest(trigger, job["role_instruction"],
                         SealedForegroundContext(tuple(materials), (), ()),
                         instruction,
                         job["context"].role_binding, output_format=OUTPUT_FORMAT)


def judge_output(text):
    """A strictly bounded judgement; anything else is an unusable answer."""
    data = json.loads(text)
    required = {"decision", "score", "reason"}
    if (not isinstance(data, dict) or not required <= set(data) <= required | {"category", "text"}
            or data["decision"] not in DECISIONS or type(data["score"]) is not int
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
        raise ValueError("only wording revisions may supply body text")
    return decision, data["score"], data["reason"].strip(), category, revision


def signature_for(purpose, body, *, review_context):
    return "judge-" + digest([purpose, body, review_context])


def exempt_purposes(preferences):
    return judge_exempt_purposes(preferences.values["proactive_persona_judge_exempt_purposes"])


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
            previous = json.loads(row["record_json"])["judge"]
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

    def withheld(self, origin_key, contact_id, failure, *, reason):
        """Mark one unresolved draft as withheld, without touching its sealed body.

        Used when a judgement can no longer be completed: an unknown judgement is
        never a pass, so the draft stays archived as a skip and is not delivered
        or replayed.
        """
        with self.runtime.transaction() as connection:
            row = connection.execute("""SELECT origin_key, record_json FROM proactive_contacts
                WHERE contact_id = ?""", (contact_id,)).fetchone()
            if row is None or row["origin_key"] != origin_key:
                return False
            data = json.loads(row["record_json"])
            if data.get("decision") != "judge_pending":
                return False
            data["decision"] = "skip"
            data["skip_reason"] = data.get("skip_reason") or (
                "proactive_disabled" if failure == "proactive_disabled" else "persona_review"
            )
            data["judge"] = {**(data.get("judge") or {}), "state": "resolved", "decision": "drop",
                             "score": 0, "allowed": False, "reason": reason, "failure": failure,
                             "cached": False}
            connection.execute("UPDATE proactive_contacts SET record_json = ? WHERE contact_id = ?",
                               (encode(data), contact_id))
        return True
