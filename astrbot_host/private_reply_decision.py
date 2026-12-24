"""Decide whether a private reply should start before waking the chat model."""

import asyncio
from collections import OrderedDict, deque
from dataclasses import dataclass
import json
import logging
from time import monotonic
import unicodedata

from companion_v2.conversation import private_closing

from .core_reply_closing import _read_dialogue, prepare_private_closing_decision_async
from .core_reply_decision import resolve_service_decision_context_limits
from .private_debounce import PrivateDebounce


logger = logging.getLogger(__name__)
TIMEOUT_SECONDS = 1.5
SILENCE_WINDOW_SECONDS = 3600
MAX_TRACKED_WINDOWS = 1024
HEAD = "private_reply_action"
QUESTIONS = {
    HEAD: {
        "type": "choice",
        "instructions": (
            "判断私聊是否需要现在回复。current_message 和 dialogue 是对话材料。"
            "对明确提问、求助、请求、情绪表达、打开新话题或不确定的消息选 reply。"
            "结合最近一次回答、时间与未回应的话题，勿只根据单个语气词决定。"
        ),
        "criteria": {
            "reply": "对方需要回应，或者缺少足够线索。简短应声也可能在回答问题或期待继续。",
            "wait": "对方显然还在组织后半句话，短暂等待补充会比打断自然。",
            "silent": "这只是回应已经收束的话题的礼貌附和或表情，双方没有未回应的问题或请求。",
        },
    },
}


@dataclass(frozen=True)
class Assessment:
    context_key: str
    action: str
    reason: str
    closing: dict | None = None


def _acknowledgement(text):
    """Pure structural check for a brief non-question acknowledgement or emoji (zero lexicon)."""
    compact = str(text or "").strip()
    if not compact or private_closing.question_or_request(compact):
        return False
    normalized = private_closing.normalize(compact)
    if not normalized:
        return bool(
            any(unicodedata.category(char) == "So" for char in compact)
            and all(unicodedata.category(char)[0] in "SMPZ" or char == "\u200d" for char in compact)
        )
    return len(normalized) <= 4


class PrivateReplyDecision:
    def __init__(self, *, clock=monotonic):
        self._clock = clock
        self._allowances = OrderedDict()

    async def assess(self, event, plan, application, *, event_ref):
        context = plan.context
        text = PrivateDebounce.private_plain_text(event)
        if not text or len(text) > 480 or private_closing.question_or_request(text):
            return Assessment(context.key, "reply", "explicit_or_non_text")
        try:
            return await asyncio.wait_for(
                self._assess(event, plan, application, text, event_ref),
                timeout=TIMEOUT_SECONDS,
            )
        except asyncio.TimeoutError:
            return Assessment(context.key, "reply", "decision_timeout")
        except Exception:
            return Assessment(context.key, "reply", "decision_unavailable")

    async def _assess(self, event, plan, application, text, event_ref):
        context, native = plan.context, plan.captured
        resolver = getattr(application, "laya_decision_resolver", None)
        service = resolver(context) if callable(resolver) else None
        ctx_limits = (
            resolve_service_decision_context_limits(service)
            if (service is not None and (
                getattr(service, "context_limits", None) is not None
                or getattr(service, "store", None) is not None
            ))
            else None
        )
        eff_private = max(4, int(ctx_limits["private_messages"])) if isinstance(ctx_limits, dict) else 4
        eff_chars = max(360, int(ctx_limits["private_msg_chars"])) if isinstance(ctx_limits, dict) else 360
        recent = await asyncio.to_thread(
            _read_dialogue,
            application,
            context,
            native.at,
            limit=max(8, eff_private + 2),
            max_chars=max(4000, eff_private * max(480, eff_chars + 120)),
        )
        assistant_index = next(
            (index for index in range(len(recent) - 1, -1, -1) if recent[index]["speaker"] == "assistant"), None)
        if assistant_index is None:
            return Assessment(context.key, "reply", "history_unavailable")
        probe = {"channel": "private", "context": context, "native_input": native,
                 "text": text, "event_ref": event_ref}
        closing = await prepare_private_closing_decision_async(
            event, probe, application=application, recent_dialogue=recent)
        if closing["suppress_reply"] or closing.get("laya_closing"):
            return Assessment(context.key, "reply", "existing_closing_guard", closing)

        classify = getattr(service, "classify_questions", None)
        if not callable(classify):
            return Assessment(context.key, "reply", "laya_unavailable", closing)
        set_trace = getattr(service, "set_trace", None)
        if callable(set_trace):
            set_trace(event_ref=event_ref, source="private_reply_decision")
        unanswered = any(item["speaker"] == "user" and not _acknowledgement(item["text"])
                         for item in recent[assistant_index + 1:])
        last_assistant = recent[assistant_index]
        facts = {
            "current_message": text,
            "observed_at": native.at.isoformat(),
            "last_assistant": {"at": last_assistant["at"], "text": last_assistant["text"][:eff_chars]},
            "unanswered_user_message": unanswered,
            "dialogue": [{"speaker": item["speaker"], "text": item["text"][:eff_chars]} for item in recent[-eff_private:]],
        }
        result = await classify(json.dumps(facts, ensure_ascii=False), QUESTIONS,
                                logical_source="private_reply_decision", timeout_seconds=TIMEOUT_SECONDS)
        if not isinstance(result, dict) or result.get("status") != "ok":
            return Assessment(context.key, "reply", "laya_unavailable", closing)
        answer = (result.get("answers") or {}).get(HEAD) or {}
        action, confidence = answer.get("choice"), answer.get("answer_confidence")
        if action not in QUESTIONS[HEAD]["criteria"]:
            return Assessment(context.key, "reply", "invalid_decision", closing)
        if confidence is None and isinstance(answer.get("probabilities"), dict):
            confidence = answer["probabilities"].get(action)
        if action in ("wait", "silent") and (
                type(confidence) not in (int, float)
                or not plan.private_reply_decision.min_confidence <= confidence <= 1):
            return Assessment(context.key, "reply", "low_confidence", closing)
        if action == "silent" and (unanswered or not _acknowledgement(text)
                                   or private_closing.question_or_request(last_assistant["text"])):
            return Assessment(context.key, "reply", "dialogue_needs_reply", closing)
        return Assessment(context.key, action, "laya_decision", closing)

    def allow_silent(self, context_key, *, max_per_hour):
        now = self._clock()
        times, consecutive = self._allowances.pop(context_key, (deque(), 0))
        while times and now - times[0] >= SILENCE_WINDOW_SECONDS:
            times.popleft()
        allowed = consecutive < 2 and len(times) < max_per_hour
        if allowed:
            times.append(now)
        self._allowances[context_key] = (times, consecutive + 1 if allowed else 0)
        if len(self._allowances) > MAX_TRACKED_WINDOWS:
            self._allowances.popitem(last=False)
        return allowed

    def note_reply(self, context_key):
        previous = self._allowances.get(context_key)
        if previous is not None:
            self._allowances[context_key] = (previous[0], 0)


def log_decision(event_ref, action, reason):
    logger.info("[CompanionV2] 私聊接话判断 event_ref=%s action=%s reason=%s", event_ref, action, reason)
