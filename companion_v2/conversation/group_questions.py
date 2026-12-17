"""Semantic-first public-help references with a zero-wordlist structural fallback."""

import re

from companion_v2.decision.turn_intent_bundle import (
    GROUP_MOOD_CHOICES,
    coerce_turn_intent_bundle,
)

from .group_observation import parse_moment
from .group_timing import clean_group_text


# Pure structural signals only (zero hardcoded Chinese interrogative/trouble wordlists).
_QUESTION_PUNCT_RE = re.compile(r"[?？]")
_CODE_OR_TRACE_RE = re.compile(
    r"Traceback\s*\(most recent call last\)|"
    r'File\s+"[^"]+",\s+line\s+\d+|'
    r"\b[A-Za-z_][A-Za-z0-9_]*(?:Error|Exception)\s*:",
)
_LAYA_HELP_REQUEST_SCORE = 88


def _resolve_group_mood(*, turn_intent_bundle=None, group_mood=None) -> str | None:
    if isinstance(group_mood, str):
        cleaned = group_mood.strip()
        if cleaned in GROUP_MOOD_CHOICES:
            return cleaned
    bundle = coerce_turn_intent_bundle(turn_intent_bundle)
    if bundle is not None and bundle.is_laya_bundle and bundle.has_head("group_mood"):
        return bundle.group_mood
    return None


def _bundle_is_urgent(turn_intent_bundle) -> bool:
    bundle = coerce_turn_intent_bundle(turn_intent_bundle)
    return bool(
        bundle is not None
        and bundle.is_laya_bundle
        and bundle.has_head("wake_urgency")
        and bundle.wake_urgency == "urgent"
    )


def _cooldown_active(at, bot_turns, cooldown_seconds) -> bool:
    if at is None or cooldown_seconds <= 0:
        return False
    returned = [when for turn in bot_turns
                if turn.get("reason") != "repeat" and turn.get("send_state") == "returned"
                and (when := parse_moment(turn.get("returned_at"))) is not None and when <= at]
    return bool(returned and (at - max(returned)).total_seconds() < cooldown_seconds)


def question_signal(
    text,
    *,
    recent=(),
    at=None,
    speaker_id="",
    bot_turns=(),
    cooldown_seconds=90,
    turn_intent_bundle=None,
    group_mood=None,
):
    """Score an unsolicited question; explicit calls are admitted separately.

    When Laya's ``group_mood`` is available (directly or via ``turn_intent_bundle``),
    use ``group_mood == "help_request"`` and ``TurnIntentBundle.wake_urgency``
    authoritatively. When offline/without Laya, fall back strictly to punctuation
    (``?`` / ``？``) and stack-trace structure — zero NLP wordlists.
    """
    body = clean_group_text(text)
    resolved_mood = _resolve_group_mood(
        turn_intent_bundle=turn_intent_bundle,
        group_mood=group_mood,
    )
    urgent = _bundle_is_urgent(turn_intent_bundle)
    if resolved_mood is not None:
        if resolved_mood == "help_request":
            notes = ["语义判定为群聊公开求助"]
            score = _LAYA_HELP_REQUEST_SCORE
            if urgent:
                score = min(100, score + 8)
                notes.append("语义判定为紧急求助")
            elif _cooldown_active(at, bot_turns, cooldown_seconds):
                score -= 8
                notes.append("近期已接话，答疑冷却降权")
            return {
                "score": min(100, max(0, score)),
                "public_help": True,
                "notes": notes,
                "group_mood": resolved_mood,
                "source": "laya_group_mood",
            }
        return {
            "score": 0,
            "public_help": False,
            "notes": [f"语义判定群聊氛围为 {resolved_mood}，非实质求助"],
            "group_mood": resolved_mood,
            "source": "laya_group_mood",
        }

    notes = []
    if len(body) < 4 or "```" in body:
        return {"score": 0, "public_help": False, "notes": ["缺少实质问题或求助"]}
    has_q_punct = bool(_QUESTION_PUNCT_RE.search(body))
    has_trace = bool(_CODE_OR_TRACE_RE.search(body))
    if not has_q_punct and not has_trace:
        return {"score": 0, "public_help": False, "notes": ["缺少实质问题或求助"]}

    # Punctuation is eligible for the existing opt-in semantic review. It
    # supplies no evidence about who was addressed, regardless of length.
    score = 58 if has_trace else 54
    notes.append("报错结构待语义复核" if has_trace else "疑问标点待语义复核")

    if at is not None:
        nearby = [item for item in recent
                  if (when := parse_moment(item.get("received_at"))) is not None
                  and 0 <= (at - when).total_seconds() <= 90]
        others = [item for item in nearby if item.get("speaker_id") != speaker_id]
        if others:
            score -= 8
            notes.append("其他成员正在交流")
        if _cooldown_active(at, bot_turns, cooldown_seconds):
            penalty = 0 if urgent else 20
            score -= penalty
            if penalty:
                notes.append("近期已接话，答疑冷却降权")
    return {"score": min(100, max(0, score)), "public_help": False, "notes": notes, "source": "structure"}
