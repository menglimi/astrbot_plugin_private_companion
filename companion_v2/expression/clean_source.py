"""Clean-source top-level plain-text extraction and low-risk habit auto-trial guards.

Clean-room pure domain module (zero AstrBot / host dependencies, zero topical wordlists):
1. ``extract_top_level_user_plain_text`` removes structural non-user envelopes
   (quoted replies, merged forwards, image/OCR captions, ASR voice transcripts,
   routing mention tags, and system/context blocks) before expression-learning
   sample pooling, without mutating stored raw durable sources.
2. ``is_low_risk_light_habit_for_auto_trial`` identifies high-confidence,
   corroborated, short surface-form habits (punctuation, particles, sentence
   rhythm, light diction) free of PII or sensitive intents so they can enter
   low-weight trial adoption while remaining one-click rejectable in the UI.
"""

from __future__ import annotations

from collections.abc import Mapping
import re
from typing import Any

AUTO_TRIAL_DECIDED_BY = "auto_trial_low_risk"
TRIAL_HABIT_SOFT_WEIGHT = 0.68
LOW_RISK_SURFACE_DIMENSIONS = frozenset({
    "punctuation",
    "emoji",
    "sentence_rhythm",
    "diction",
})
SENSITIVE_HABIT_INTENTS = frozenset({"intimacy", "boundary"})
MAX_AUTO_TRIAL_PATTERN_CHARS = 36

# Structural XML/HTML non-user envelopes (quoted replies, forwards, system blocks).
_PAIRED_NON_USER_TAG_RE = re.compile(
    r"<(?P<tag>Quoted\s+Message|quote|reply|forward|system_reminder|companion_[A-Za-z0-9_]+|"
    r"active_turn_context_carryover|companion_desktop_live_capture)(?:\s[^>]*)?>.*?</(?P=tag)\s*>",
    re.IGNORECASE | re.DOTALL,
)
_SELF_CLOSING_TAG_RE = re.compile(
    r"<(?:提及自己|pc_[A-Za-z0-9_:-]+)(?:\s[^>]*)?/?>",
    re.IGNORECASE,
)

# Entire-message voice STT or merged-forward headers that mark non-typed user text.
_WHOLE_MESSAGE_NON_TYPED_PREFIXES = (
    "[语音消息转写",
    "【语音消息转写",
    "[语音转文字",
    "【语音转文字",
    "[语音转写",
    "【合并转发",
    "[合并转发",
    "「合并转发聊天记录」",
)

# Inline structural media/quote/OCR/routing placeholders (bounded single-bracket spans).
_STRUCTURAL_BRACKET_SPAN_RE = re.compile(
    r"\[(?:"
    r"引用[^\]]{0,240}"
    r"|回复[^\]]{0,240}"
    r"|合并转发[^\]]{0,240}"
    r"|图片[^\]]{0,240}"
    r"|history_image[^\]]{0,240}"
    r"|OCR[^\]]{0,240}"
    r"|语音[^\]]{0,240}"
    r"|视频[^\]]{0,160}"
    r"|文件[^\]]{0,160}"
    r"|动画表情"
    r"|表情"
    r"|提及机器人"
    r"|提及账号\s+[^\]]{1,64}"
    r")\]"
    r"|【(?:"
    r"图片描述[^】]{0,400}"
    r"|图片转述[^】]{0,400}"
    r"|引用消息[^】]{0,400}"
    r"|合并转发[^】]{0,400}"
    r"|已送达主动消息[^】]{0,160}"
    r")】",
    re.IGNORECASE,
)

_PII_OR_HANDLE_RE = re.compile(r"\d{5,}|https?://|www\.|@[A-Za-z0-9_\u4e00-\u9fff]", re.IGNORECASE)
_WHITESPACE_RE = re.compile(r"[ \t\u3000]+")


def extract_top_level_user_plain_text(raw_text: str) -> str:
    """Extract only top-level user-typed plain text, returning ``""`` for pure media/quotes/STT."""
    if not isinstance(raw_text, str):
        return ""
    stripped_outer = raw_text.strip()
    if not stripped_outer:
        return ""
    if stripped_outer.startswith(_WHOLE_MESSAGE_NON_TYPED_PREFIXES):
        return ""

    cleaned = _PAIRED_NON_USER_TAG_RE.sub(" ", stripped_outer)
    cleaned = _SELF_CLOSING_TAG_RE.sub(" ", cleaned)

    kept_lines: list[str] = []
    in_forward_block = False
    for raw_line in cleaned.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        # Skip Markdown blockquotes and forwarded chat transcript lines.
        if line.startswith(">") or line.startswith("＞"):
            continue
        if line.startswith(("「合并转发", "【合并转发", "[合并转发", "--- 合并转发")):
            in_forward_block = True
            continue
        if in_forward_block:
            if line.startswith(("└", "├", "│", "—", "--")):
                continue
            # Exit forward block only if explicit closing marker appears.
            if line.endswith(("合并转发结束】", "合并转发结束]")):
                in_forward_block = False
            continue
        if line.startswith(_WHOLE_MESSAGE_NON_TYPED_PREFIXES):
            continue
        line = _STRUCTURAL_BRACKET_SPAN_RE.sub(" ", line)
        line = _WHITESPACE_RE.sub(" ", line).strip()
        if line:
            kept_lines.append(line)

    if not kept_lines:
        return ""
    joined = "\n".join(kept_lines).strip()
    # Reject bare punctuation/symbol leftovers left behind after stripping attachments/mentions.
    if not any(ch.isalnum() or "\u4e00" <= ch <= "\u9fff" or "\u3040" <= ch <= "\u30ff" for ch in joined):
        return ""
    return joined


def is_low_risk_light_habit_for_auto_trial(
    signal: Any,
    *,
    min_confidence: float = 0.82,
) -> bool:
    """Return True when *signal* is a safe, lightweight surface habit eligible for low-weight auto-trial."""
    dimension = str(getattr(signal, "dimension", "") or "").strip()
    if dimension not in LOW_RISK_SURFACE_DIMENSIONS:
        return False
    try:
        confidence = float(getattr(signal, "confidence", 0.0) or 0.0)
    except (TypeError, ValueError):
        return False
    if confidence < max(0.75, float(min_confidence)):
        return False
    handles = getattr(signal, "evidence_handles", ()) or ()
    if len(set(handles)) < 2:
        return False
    applicability = getattr(signal, "applicability", None)
    if isinstance(applicability, Mapping):
        intent = str(applicability.get("intent") or "any").strip().lower()
        if intent in SENSITIVE_HABIT_INTENTS:
            return False
    expression = getattr(signal, "expression", None)
    pattern = ""
    if isinstance(expression, Mapping):
        pattern = " ".join(str(expression.get("pattern") or "").split())
    proposal = " ".join(str(getattr(signal, "proposal", "") or "").split())
    surface_text = pattern or proposal
    if not surface_text or len(surface_text) > MAX_AUTO_TRIAL_PATTERN_CHARS:
        return False
    if _PII_OR_HANDLE_RE.search(f"{pattern} {proposal}"):
        return False
    return True


__all__ = [
    "AUTO_TRIAL_DECIDED_BY",
    "LOW_RISK_SURFACE_DIMENSIONS",
    "TRIAL_HABIT_SOFT_WEIGHT",
    "extract_top_level_user_plain_text",
    "is_low_risk_light_habit_for_auto_trial",
]
